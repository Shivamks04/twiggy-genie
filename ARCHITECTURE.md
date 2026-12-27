# Architecture

```mermaid
flowchart LR
  B[Browser] -- chat over SSE --> G[Genie agent<br>agent.py]
  G <-- tool calling --> L[Groq LLM]
  G -- MCP over HTTP --> M[MCP server /mcp<br>mcp_server.py]
  E[Claude / Cursor / tests] -- MCP + bearer token --> M
  B -- REST --> R[Commerce API<br>main.py]
  M --> C[commerce.py + safety.py]
  R --> C
  C --> P[(Postgres on Neon)]
```
One process keeps deployment simple. Genie still talks to the tools over real MCP with the user's token,
so it has no private path around the server's rules.

## Where safety lives
| Rule | Enforced in |
|---|---|
| Allergens, diet | `safety.violations`, on search, menu, add, preview and place |
| Closed or out-of-city restaurant | `commerce.add_to_cart`, `_check_cart` |
| No order without preview | `confirmation_id`: bound to user and cart fingerprint, expires in 5 min, single use (atomic update) |
| Over ₹2,000 | `preview_order` issues no id until acknowledged; Genie only acknowledges after the user says yes |
| User says yes | Genie's LLM has no `place_order` or `preview_order`; code calls them |
| Limits said in chat | `nlu.py` extracts them; `agent._guarded_args` overwrites the model's arguments |
| Prompt injection | Descriptions never reach a tool output; names pass `safety.clean_text` |

## Ask or act
Code asks when the message refers to an empty cart ("make it two") or names nothing ("something nice").
Otherwise the prompt tells the model to ask only if it has no dish, cuisine, taste, budget or meal to go on.

## Data model
```mermaid
erDiagram
  users ||--o{ tokens : has
  users ||--o{ cart_items : has
  users ||--o{ confirmations : gets
  users ||--o{ orders : places
  users ||--o| chats : has
  restaurants ||--o{ dishes : serves
  restaurants ||--o{ orders : receives
  dishes ||--o{ cart_items : in
```
`users` (profile), `tokens` (SHA-256 only), `cart_items`, `confirmations`, `orders` (price snapshot),
`chats` (short history, stated limits, pending confirmation). Passwords use salted PBKDF2.

## Trade-offs
- Order status is computed from elapsed time, so there is no worker to crash.
- The catalogue is cached in memory; it is static seed data.
- The MCP server is stateless, so restarts do not break clients.
- An over-budget cart (profile default) is warned about, not blocked; a limit stated in chat is blocked.
