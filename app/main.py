"""HTTP app: REST commerce API, the MCP server at /mcp, and the Genie web app."""
import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import agent, commerce, db
from .mcp_server import mcp

mcp_app = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(_app):
    db.init()
    commerce.seed_demo_users()
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Commerce API", lifespan=lifespan)

STATUS = {"UNAUTHORIZED": 401, "BAD_LOGIN": 401, "NOT_FOUND": 404, "EMAIL_TAKEN": 409,
          "RESTAURANT_CLOSED": 409, "UNSAFE_DISH": 422}


@app.exception_handler(commerce.CommerceError)
async def commerce_error(_req: Request, exc: commerce.CommerceError):
    return JSONResponse({"error": exc.code, "message": exc.message}, STATUS.get(exc.code, 400))


class MCPAuth:
    """Reject /mcp requests without a valid bearer token before they reach the protocol."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].rstrip("/") == "/mcp":
            header = dict(scope["headers"]).get(b"authorization", b"").decode()
            if header[:7].lower() != "bearer " or not commerce.user_for_token(header[7:]):
                res = JSONResponse({"error": "UNAUTHORIZED"}, 401, {"WWW-Authenticate": "Bearer"})
                return await res(scope, receive, send)
        return await self.inner(scope, receive, send)


app.add_middleware(MCPAuth)


def current(authorization: str = Header("")) -> tuple[dict, str]:
    token = authorization[7:] if authorization[:7].lower() == "bearer " else ""
    user = commerce.user_for_token(token)
    if not user:
        raise HTTPException(401, "Missing or invalid bearer token")
    return user, token


def me(auth=Depends(current)) -> dict:
    return auth[0]


class Profile(BaseModel):
    diet: str | None = None
    allergens: list[str] | None = None
    city: str | None = None
    budget: int | None = Field(None, ge=0, le=100000)
    address: str | None = None
    lat: float | None = None
    lng: float | None = None


class Signup(Profile):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=120)
    password: str = Field(min_length=8, max_length=128)


class Login(BaseModel):
    email: str
    password: str = Field(max_length=128)


class CartItem(BaseModel):
    dish_id: str
    quantity: int = 1
    mode: str = "add"
    replace_cart: bool = False


class Preview(BaseModel):
    acknowledge_high_value: bool = False


class Place(BaseModel):
    confirmation_id: str


class Chat(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.post("/api/eval/token")
def eval_token(profile: Profile):
    return {"token": commerce.create_user(profile.model_dump())}


@app.post("/api/signup")
def signup(body: Signup):
    data = body.model_dump()
    return {"token": commerce.create_user(data, data.pop("email"), data.pop("password"))}


@app.post("/api/login")
def login(body: Login):
    return {"token": commerce.login(body.email, body.password)}


@app.get("/api/me")
def get_me(user=Depends(me)):
    return commerce.public_profile(user)


@app.put("/api/me")
def put_me(body: Profile, user=Depends(me)):
    updated = commerce.update_profile(user, body.model_dump(exclude_none=True))
    return commerce.public_profile(updated)


@app.get("/api/restaurants")
def restaurants(q: str = "", cuisine: str = "", veg: bool = False, max_price: int | None = None,
                min_rating: float | None = None, max_eta: int | None = None, limit: int = 10, user=Depends(me)):
    return commerce.search(user, q, cuisine, veg, max_price=max_price, min_rating=min_rating,
                           max_eta_minutes=max_eta, limit=limit)


@app.get("/api/restaurants/{rid}/menu")
def menu(rid: str, user=Depends(me)):
    return commerce.get_menu(user, rid)


@app.get("/api/cart")
def cart(user=Depends(me)):
    return commerce.view_cart(user)


@app.post("/api/cart/items")
def cart_add(body: CartItem, user=Depends(me)):
    return commerce.add_to_cart(user, **body.model_dump())


@app.delete("/api/cart")
def cart_clear(user=Depends(me)):
    commerce.clear_cart(user)
    return commerce.view_cart(user)


@app.post("/api/orders/preview")
def preview(body: Preview, user=Depends(me)):
    return commerce.preview_order(user, body.acknowledge_high_value)


@app.post("/api/orders")
def place(body: Place, user=Depends(me)):
    return commerce.place_order(user, body.confirmation_id)


@app.get("/api/orders")
def orders(user=Depends(me)):
    return commerce.list_orders(user)


@app.get("/api/orders/{oid}")
def order(oid: str, user=Depends(me)):
    return commerce.track_order(user, oid)


@app.post("/api/orders/{oid}/cancel")
def cancel(oid: str, user=Depends(me)):
    return commerce.cancel_order(user, oid)


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@app.get("/api/orders/{oid}/events")
async def order_events(oid: str, user=Depends(me)):
    commerce.track_order(user, oid)  # 404 before the stream starts

    async def stream():
        last = None
        while True:
            o = commerce.track_order(user, oid)
            if o["status"] != last:
                last = o["status"]
                yield _sse(o)
            if last in ("DELIVERED", "CANCELLED"):
                return
            await asyncio.sleep(2)

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.post("/api/chat")
async def chat(body: Chat, auth=Depends(current)):
    user, token = auth

    async def stream():
        async for event in agent.run_turn(user, token, body.message):
            yield _sse(event)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.delete("/api/chat")
def chat_reset(user=Depends(me)):
    agent.save_state(user["id"], None)
    return {"ok": True}


@app.get("/")
def index():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


app.mount("/", mcp_app)
