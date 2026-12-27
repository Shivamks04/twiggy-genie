# Twiggy Genie

Food ordering by AI agent: a commerce API, a remote MCP server and a web agent, in one FastAPI service.

**Live:** https://twiggy-genie-3l34.onrender.com

## Run locally
```bash
pip install -r requirements-dev.txt
export LLM_API_KEY=...            # Groq key; without it the API and MCP work, chat does not
uvicorn app.main:app --port 8000  # open http://localhost:8000
pytest -q
```
The database seeds itself from `data/` on first start.

## Get a test token
```bash
curl -X POST $BASE/api/eval/token -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

## Connect an MCP client
Endpoint: `$BASE/mcp` (Streamable HTTP), header `Authorization: Bearer <token>`.

- **MCP Inspector:** `npx @modelcontextprotocol/inspector`, transport "Streamable HTTP", enter the URL and header.
- **Cursor** (`~/.cursor/mcp.json`):
  `{"mcpServers":{"twiggy":{"url":"$BASE/mcp","headers":{"Authorization":"Bearer <token>"}}}}`
- **Claude Desktop** (through `mcp-remote`):
  `{"mcpServers":{"twiggy":{"command":"npx","args":["mcp-remote","$BASE/mcp","--header","Authorization: Bearer <token>"]}}}`

Tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`,
`track_order`, `cancel_order`.

## Deploy (Render + Neon)
Create a Postgres database on Neon, then on Render choose New → Blueprint, pick this repo and set
`DATABASE_URL` and `LLM_API_KEY`. Optional settings are in `app/config.py`.

## Evals
`python evals/run.py --base $BASE`, or run the **evals** workflow in the Actions tab, which commits the
results here. Task success needs: the right kind of response, no diet, allergen or budget violation, no
order before "yes", and an order after it. The checks are in `evals/run.py`.

**First run: 15/30, 0 violations** ([details](evals/results_run1.md)). Two causes. The model invented search
filters (cuisine, price cap) the user never gave and then found nothing; the code now takes filters only from
the user's words and drops the model's guesses when a search is empty. The script also failed correct refusals:
Bengaluru, Delhi and Pune have no biryani in the dataset. The script was changed to expect a refusal there, so
the two runs are not measured identically.

**Second run (below): 19/30, 0 violations.** Three of the 11 failures (#28 to #30) hit Groq's free daily
request limit; a backup model was added afterwards and has not been re-evaluated. Still open: empty model
replies on dairy-free dinner requests, and needless questions on "jain food, gluten free".

<!-- evals -->
Run: 2026-12-27 17:50 UTC, 30 intents, model `openai/gpt-oss-120b`, https://twiggy-genie-3l34.onrender.com

| Metric | Value |
|---|---|
| Task success | 19/30 (63%) |
| Constraint violations | 0 |
| Average tool calls | 1.0 |
| Latency, first turn (median / p95) | 1.9s / 3.0s |
| Estimated LLM cost | $0.0084 total, $0.00028 per intent |

Failures:
- #6 "order from Spice House 7, whatever they recommend": proposed no cart
- #7 "a vegetarian dinner without dairy under 350": proposed no cart
- #9 "jain food, gluten free": proposed no cart
- #14 "a vegetarian dinner without dairy under 350": proposed no cart
- #16 "jain food, gluten free": proposed no cart
- #20 "a dessert under 150": proposed no cart
- #21 "a vegetarian dinner without dairy under 350": proposed no cart
- #23 "jain food, gluten free": proposed no cart
- #28 "a vegetarian dinner without dairy under 350": error: LLM error 429: {"error":{"message":"Rate limit reached for model `openai/gpt-oss-120b` in organization `org_01maw4s9jjeh69sg2wtss6kpk8` service tier `on_demand` on requests per day (RPD): Limit 100, U; proposed no cart
- #29 "chicken biryani for two": error: LLM error 429: {"error":{"message":"Rate limit reached for model `openai/gpt-oss-120b` in organization `org_01maw4s9jjeh69sg2wtss6kpk8` service tier `on_demand` on requests per day (RPD): Limit 100, U
- #30 "jain food, gluten free": error: LLM error 429: {"error":{"message":"Rate limit reached for model `openai/gpt-oss-120b` in organization `org_01maw4s9jjeh69sg2wtss6kpk8` service tier `on_demand` on requests per day (RPD): Limit 100, U; proposed no cart
<!-- /evals -->

## Beyond the brief
Voice in and out (browser speech APIs, best in Chrome), Hinglish, time-of-day aware suggestions, "your usual"
from past orders, live order tracking over SSE.

## Known limits
- Over MCP, the server can require a confirmation id but cannot prove a human said yes; Genie can, and does.
- `is_open` decides whether a restaurant takes orders; `open_hours` is not enforced.
- Totals are item prices only (no fees or taxes). No login rate limiting.
- `/api/eval/token` is public because the brief's test contract requires it.
