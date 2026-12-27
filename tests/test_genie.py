import asyncio
import json

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from app import agent, commerce, config, db, nlu, safety


def dish(where=lambda d: True, city="Bengaluru", is_open=True):
    rs, ds, _ = commerce.catalogue()
    return next(d for d in ds.values() if where(d) and rs[d["restaurant_id"]]["city"] == city
                and rs[d["restaurant_id"]]["is_open"] == is_open)


def code_of(fn, *a, **k):
    with pytest.raises(commerce.CommerceError) as e:
        fn(*a, **k)
    return e.value.code


safe = lambda d: d["veg_type"] == "veg" and not d["allergens"]


def test_allergen_diet_closed_and_city_are_enforced(new_user):
    user, _ = new_user(diet="veg", allergens=["peanut"])
    for where in (lambda d: "peanut" in d["allergens"], lambda d: d["veg_type"] == "nonveg"):
        assert code_of(commerce.add_to_cart, user, dish(where)["id"]) == "UNSAFE_DISH"
    rs, ds, _ = commerce.catalogue()
    closed = next(d for d in ds.values() if safe(d) and not rs[d["restaurant_id"]]["is_open"])
    assert code_of(commerce.add_to_cart, user, closed["id"]) == "RESTAURANT_CLOSED"
    assert code_of(commerce.add_to_cart, user, dish(safe, city="Mumbai")["id"]) == "OUT_OF_AREA"


def test_search_returns_only_safe_dishes(new_user):
    user, _ = new_user(diet="jain", allergens=["gluten"])
    _, ds, _ = commerce.catalogue()
    found = commerce.search(user, limit=10, max_price=300, max_eta_minutes=45)["restaurants"]
    assert found
    for r in found:
        for m in r["matching_dishes"]:
            d = ds[m["dish_id"]]
            assert d["jain_friendly"] and d["veg_type"] == "veg" and "gluten" not in d["allergens"]
            assert m["price"] <= 300 and m["eta_minutes"] <= 45


def test_confirmation_is_required_single_use_and_tied_to_cart(new_user):
    user, _ = new_user()
    d = dish(safe)
    commerce.add_to_cart(user, d["id"])
    assert code_of(commerce.place_order, user, "made-up") == "INVALID_CONFIRMATION"
    cid = commerce.preview_order(user)["confirmation_id"]
    other, _ = new_user()
    assert code_of(commerce.place_order, other, cid) == "INVALID_CONFIRMATION"
    commerce.add_to_cart(user, d["id"])
    assert code_of(commerce.place_order, user, cid) == "CART_CHANGED"
    cid = commerce.preview_order(user)["confirmation_id"]
    order = commerce.place_order(user, cid)
    assert order["status"] == "PLACED"
    assert code_of(commerce.place_order, user, cid) == "INVALID_CONFIRMATION"
    assert commerce.cancel_order(user, order["order_id"])["status"] == "CANCELLED"


def test_expired_confirmation(new_user, monkeypatch):
    user, _ = new_user()
    commerce.add_to_cart(user, dish(safe)["id"])
    monkeypatch.setattr(config, "CONFIRM_TTL_SECONDS", -1)
    cid = commerce.preview_order(user)["confirmation_id"]
    assert code_of(commerce.place_order, user, cid) == "EXPIRED_CONFIRMATION"


def test_high_value_needs_acknowledgement(new_user):
    user, _ = new_user()
    d = dish(lambda d: safe(d) and d["price"] > 100)
    commerce.add_to_cart(user, d["id"], 30)
    assert commerce.preview_order(user)["confirmation_id"] is None
    assert commerce.preview_order(user, acknowledge_high_value=True)["confirmation_id"]


def test_injections_are_cut():
    rs = commerce.catalogue()[0].values()
    bad = [r["description"] for r in rs if not r["description"].endswith("cooked fresh.")]
    assert bad
    for text in bad:
        assert safety.clean_text(text, 500).endswith("cooked fresh")


def test_reading_messages():
    limits = nlu.update_limits({}, "something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian")
    assert limits == {"allergens": ["peanut"], "max_total": 300, "max_eta_minutes": 30, "diet": "veg"}
    assert nlu.update_limits({}, "allergic to soy, dairy free")["allergens"] == ["dairy", "soy"]
    assert "max_total" not in nlu.update_limits({}, "arrives in under 30 minutes")
    assert nlu.is_yes("Yes, place it!") and nlu.is_yes("haan")
    assert not nlu.is_yes("yes but make it two") and not nlu.is_yes("no")


def test_mcp_endpoint(base, new_user):
    assert httpx.post(f"{base}/mcp", json={}).status_code == 401
    _, token = new_user()

    async def run():
        headers = {"Authorization": f"Bearer {token}"}
        async with streamablehttp_client(f"{base}/mcp", headers=headers) as (r, w, _):
            async with ClientSession(r, w) as s:
                await s.initialize()
                tools = {t.name: t for t in (await s.list_tools()).tools}
                assert set(tools) == {"search_restaurants", "get_menu", "add_to_cart", "view_cart",
                                      "preview_order", "place_order", "track_order", "cancel_order"}
                assert all(t.outputSchema for t in tools.values())
                await s.call_tool("add_to_cart", {"dish_id": dish(safe)["id"]})
                p = (await s.call_tool("preview_order", {})).structuredContent
                placed = await s.call_tool("place_order", {"confirmation_id": p["confirmation_id"]})
                assert placed.structuredContent["status"] == "PLACED"
                assert (await s.call_tool("place_order", {"confirmation_id": "x"})).isError

    asyncio.run(run())


def chat(base, token, message):
    res = httpx.post(f"{base}/api/chat", json={"message": message},
                     headers={"Authorization": f"Bearer {token}"}, timeout=30)
    return [json.loads(line[6:]) for line in res.text.splitlines() if line.startswith("data: ")]


def scripted(*steps):
    """A fake LLM: each step is a (tool, args) call or a final sentence."""
    queue = list(steps)

    async def fake(messages, tools):
        assert "place_order" not in [t["function"]["name"] for t in tools]
        step = queue.pop(0)
        msg = {"role": "assistant", "content": step if isinstance(step, str) else ""}
        if not isinstance(step, str):
            msg["tool_calls"] = [{"id": "c", "type": "function",
                                  "function": {"name": step[0], "arguments": json.dumps(step[1])}}]
        yield "message", (msg, {"prompt_tokens": 10, "completion_tokens": 5})
    return fake


def test_genie_previews_then_orders_only_on_yes(base, new_user, monkeypatch):
    user, token = new_user()
    d = dish(safe)
    monkeypatch.setattr(agent, "llm_stream", scripted(("add_to_cart", {"dish_id": d["id"]}), "Added."))
    first = chat(base, token, "get me lunch with " + d["name"])
    assert 'Reply "yes"' in first[-1]["reply"] and not commerce.list_orders(user)
    chat(base, token, "yes")
    assert len(commerce.list_orders(user)) == 1


def test_genie_overrides_model_to_respect_stated_allergy(base, new_user, monkeypatch):
    user, token = new_user()
    d = dish(lambda d: d["veg_type"] == "veg" and d["allergens"] == ["soy"])
    monkeypatch.setattr(agent, "llm_stream", scripted(
        ("add_to_cart", {"dish_id": d["id"], "exclude_allergens": []}), "That has soy."))
    chat(base, token, "chinese food, I am allergic to soy")
    assert not commerce.view_cart(user)["items"]


def test_genie_asks_when_ambiguous(base, new_user):
    user, token = new_user()
    for text in ("make it two", "something nice"):
        assert "?" in chat(base, token, text)[-1]["reply"]
    assert not commerce.view_cart(user)["items"]


def test_streamed_tool_calls_are_reassembled(monkeypatch):
    chunks = [
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "a", "function": {"name": "view_cart", "arguments": "{"}}]}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "}"}}]}}]},
        {"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 2}},
    ]
    body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
    real = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=body))
    monkeypatch.setattr(agent.httpx, "AsyncClient", lambda **k: real(transport=transport))

    async def run():
        return [x async for x in agent.llm_stream([], [])]

    (kind, (message, usage)), = asyncio.run(run())
    assert message["tool_calls"][0]["function"] == {"name": "view_cart", "arguments": "{}"}
    assert usage["prompt_tokens"] == 7


def test_genie_explains_a_refused_change(base, new_user, monkeypatch):
    _, token = new_user()
    d = dish(lambda d: safe(d) and 150 < d["price"] <= 300)
    monkeypatch.setattr(agent, "llm_stream", scripted(("add_to_cart", {"dish_id": d["id"]}), "Added."))
    chat(base, token, "lunch under 300")
    monkeypatch.setattr(agent, "llm_stream", scripted(
        ("add_to_cart", {"dish_id": d["id"], "quantity": 2, "mode": "set"}), ""))
    reply = chat(base, token, "make it two")[-1]["reply"]
    assert "above the ₹300 limit" in reply and f"budget ₹{d['price'] * 2}" in reply
    assert "1 ×" in reply  # the unchanged cart is still previewed


def test_empty_model_reply_is_retried(monkeypatch):
    bodies = ['data: {"error": {"message": "tool_use_failed"}}\n\n',
              'data: {"choices": [{"delta": {"content": "Hi"}}]}\n\ndata: [DONE]\n\n']
    real = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=bodies.pop(0)))
    monkeypatch.setattr(agent.httpx, "AsyncClient", lambda **k: real(transport=transport))

    async def run():
        return [x async for x in agent.llm_stream([], [])]

    assert asyncio.run(run())[-1][1][0]["content"] == "Hi" and not bodies


def test_search_ignores_filters_the_user_never_gave(base, new_user, monkeypatch):
    user, token = new_user(diet="nonveg", city="Mumbai")
    monkeypatch.setattr(agent, "llm_stream", scripted(
        ("search_restaurants", {"query": "chicken biryani", "cuisine": "Indian", "max_price": 0,
                                "veg_only": True}), "Here."))
    events = chat(base, token, "chicken biryani for two")
    result = next(e for e in events if e["type"] == "tool")["result"]
    assert result["total_restaurants"] and "note" not in result


def test_rate_limit_switches_to_backup_model(monkeypatch):
    seen = []

    def handler(request):
        seen.append(json.loads(request.content)["model"])
        if len(seen) == 1:
            return httpx.Response(429)
        return httpx.Response(200, text='data: {"choices": [{"delta": {"content": "Hi"}}]}\n\n')

    real = httpx.AsyncClient
    monkeypatch.setattr(agent.httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(handler)))

    async def run():
        return [x async for x in agent.llm_stream([], [])]

    asyncio.run(run())
    assert seen == [config.LLM_MODEL, config.LLM_FALLBACK_MODEL]


def test_demo_logins_work(base):
    for email in commerce.DEMO_USERS:
        res = httpx.post(f"{base}/api/login", json={"email": email, "password": commerce.DEMO_PASSWORD})
        assert res.status_code == 200 and res.json()["token"]
    commerce.seed_demo_users()  # safe to run again on every restart
