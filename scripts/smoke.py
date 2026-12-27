"""Check a deployed server's token endpoint, MCP auth and order flow with the official MCP client.

    python scripts/smoke.py https://your-app.onrender.com
"""
import asyncio
import sys

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

BASE = sys.argv[1].rstrip("/")


async def main():
    assert httpx.post(f"{BASE}/mcp", json={}, timeout=90).status_code == 401, "/mcp open without a token"
    for email in ("veg@demo.twiggy.test", "nonveg@demo.twiggy.test"):
        httpx.post(f"{BASE}/api/login", json={"email": email, "password": "genie-demo-123"},
                   timeout=90).raise_for_status()
    profile = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}
    token = httpx.post(f"{BASE}/api/eval/token", json=profile, timeout=90).raise_for_status().json()["token"]
    async with streamablehttp_client(f"{BASE}/mcp", headers={"Authorization": f"Bearer {token}"}) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()

            async def call(name, **args):
                res = await s.call_tool(name, args)
                assert not res.isError, f"{name}: {res.content}"
                return res.structuredContent

            tools = [t.name for t in (await s.list_tools()).tools]
            found = await call("search_restaurants", max_price=300)
            top = found["restaurants"][0]
            await call("get_menu", restaurant_id=top["restaurant_id"])
            await call("add_to_cart", dish_id=top["matching_dishes"][0]["dish_id"])
            await call("view_cart")
            assert (await s.call_tool("place_order", {"confirmation_id": "fake"})).isError
            cid = (await call("preview_order"))["confirmation_id"]
            order = await call("place_order", confirmation_id=cid)
            await call("track_order", order_id=order["order_id"])
            cancelled = await call("cancel_order", order_id=order["order_id"])
            print(f"::notice::OK: {len(tools)} tools, ordered and cancelled ({cancelled['status']})")


try:
    asyncio.run(main())
except BaseException as exc:
    while getattr(exc, "exceptions", None):
        exc = exc.exceptions[0]
    print(f"::error::{type(exc).__name__}: {str(exc)[:300]}")
    sys.exit(1)
