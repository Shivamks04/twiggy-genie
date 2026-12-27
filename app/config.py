import os


def _db_url() -> str:
    url = os.getenv("DATABASE_URL", "sqlite:///genie.db")
    # Neon and others hand out postgres:// URLs; SQLAlchemy needs the driver named.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


DATABASE_URL = _db_url()
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
LLM_FALLBACK_MODEL = os.getenv("LLM_FALLBACK_MODEL", "openai/gpt-oss-20b")  # used on rate limits
PRICE_IN = float(os.getenv("LLM_PRICE_IN", "0.15"))    # USD per 1M input tokens
PRICE_OUT = float(os.getenv("LLM_PRICE_OUT", "0.60"))  # USD per 1M output tokens
SIM_STEP_SECONDS = int(os.getenv("SIM_STEP_SECONDS", "25"))
CONFIRM_TTL_SECONDS = int(os.getenv("CONFIRM_TTL_SECONDS", "300"))
HIGH_VALUE_LIMIT = 2000
PORT = int(os.getenv("PORT", "8000"))
SELF_MCP_URL = os.getenv("SELF_MCP_URL", f"http://127.0.0.1:{PORT}/mcp")
