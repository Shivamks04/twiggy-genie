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

<!-- evals -->
_Not yet run against the live model._
<!-- /evals -->

## Beyond the brief
Voice in and out (browser speech APIs, best in Chrome), Hinglish, time-of-day aware suggestions, "your usual"
from past orders, live order tracking over SSE.

## Known limits
- Over MCP, the server can require a confirmation id but cannot prove a human said yes; Genie can, and does.
- `is_open` decides whether a restaurant takes orders; `open_hours` is not enforced.
- Totals are item prices only (no fees or taxes). No login rate limiting.
- `/api/eval/token` is public because the brief's test contract requires it.
