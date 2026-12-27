# Walkthrough notes (read, then open each file named)

**30-second summary.** One FastAPI service: commerce logic, an MCP server at /mcp and a chat agent that uses
that same MCP server. Safety is in code, so a confused or manipulated model cannot break a rule.

**Structure.** `commerce.py` domain, `safety.py` rules, `mcp_server.py` typed tools, `agent.py` LLM loop,
`nlu.py` reads limits and yes/no, `main.py` HTTP.

**Why does the confirmation id live in code?** A prompt is a request; a model can ignore it or be tricked.
The id is checked by the server: right user, unused, unexpired, and the cart unchanged since preview.

**How does the agent decide to ask or act?** See "Ask or act" in ARCHITECTURE.md.

**What broke while building?** GitHub CI failed on the first push (pytest exit code 4): `pytest` could not import
the `app` package, though `python -m pytest` worked locally because it adds the current folder to the path.
Fixed with `pythonpath = .` in pytest.ini. Also, a closed-restaurant test
looked only in Bengaluru, where none matched; it now searches every city.

On the live site, two more: a refused cart change gave no reason (now stated by code), and an empty model reply
showed as "Done." (now retried, with an honest message if it still fails).

**One eval failure and what you changed.** First run 15/30. Intent #8 (chicken biryani for two, Mumbai): the dish exists but the agent found nothing.
The model was adding search filters the user never gave. Filters now come only from the user's words, and empty
searches are retried without the model's guesses. Also fixed the eval: some biryani refusals were correct.

**Where did AI help?** Say it plainly: Claude wrote the code, tests and docs from the brief; you set up
accounts, deployed, ran the evals and reviewed. Change this if you edit more.
