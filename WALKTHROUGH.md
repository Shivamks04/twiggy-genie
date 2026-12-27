# Walkthrough notes (read, then open each file named)

**30-second summary.** One FastAPI service: commerce logic, an MCP server at /mcp and a chat agent that uses
that same MCP server. Safety is in code, so a confused or manipulated model cannot break a rule.

**Structure.** `commerce.py` domain, `safety.py` rules, `mcp_server.py` typed tools, `agent.py` LLM loop,
`nlu.py` reads limits and yes/no, `main.py` HTTP.

**Why does the confirmation id live in code?** A prompt is a request; a model can ignore it or be tricked.
The id is checked by the server: right user, unused, unexpired, and the cart unchanged since preview.

**How does the agent decide to ask or act?** See "Ask or act" in ARCHITECTURE.md.

**What broke while building?** A test for closed restaurants found no match: it looked for one in Bengaluru,
and the fix was to search every city. Be ready to say what broke during your own deploy.

**One eval failure and what you changed.** Fill this in after the first real eval run (evals/results.md).
Do not invent one.

**Where did AI help?** Say it plainly: Claude wrote the code, tests and docs from the brief; you set up
accounts, deployed, ran the evals and reviewed. Change this if you edit more.
