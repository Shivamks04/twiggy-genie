import os
import socket
import tempfile
import threading
import time

with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    PORT = s.getsockname()[1]
os.environ.update(DATABASE_URL=f"sqlite:///{tempfile.mkdtemp()}/t.db", PORT=str(PORT),
                  LLM_API_KEY="test", SIM_STEP_SECONDS="60", SELF_MCP_URL=f"http://127.0.0.1:{PORT}/mcp")

import httpx  # noqa: E402
import pytest  # noqa: E402
import uvicorn  # noqa: E402

from app import commerce  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def base():
    server = uvicorn.Server(uvicorn.Config(app, port=PORT, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{PORT}"
    server.should_exit = True


@pytest.fixture
def new_user(base):
    def make(**profile):
        profile = {"city": "Bengaluru", "diet": "veg", "allergens": [], "budget": 500, **profile}
        token = httpx.post(f"{base}/api/eval/token", json=profile).json()["token"]
        return commerce.user_for_token(token), token
    return make
