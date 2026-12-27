"""The commerce domain. REST, MCP and Genie all go through these functions."""
import hashlib
import hmac
import json
import math
import secrets
import time
from functools import lru_cache

from sqlalchemy import delete, insert, select, update

from . import config, db, safety


class CommerceError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code, self.message = code, message


# ---------- catalogue (static, so cached) ----------
@lru_cache(maxsize=1)
def catalogue():
    with db.engine.connect() as c:
        rs = {r["id"]: dict(r) for r in c.execute(select(db.restaurants)).mappings()}
        ds = {d["id"]: dict(d) for d in c.execute(select(db.dishes).order_by(db.dishes.c.id)).mappings()}
    menus: dict[str, list] = {}
    for d in ds.values():
        menus.setdefault(d["restaurant_id"], []).append(d)
    return rs, ds, menus


@lru_cache(maxsize=1)
def city_centres() -> dict:
    rs = catalogue()[0].values()
    out = {}
    for city in sorted({r["city"] for r in rs}):
        here = [r for r in rs if r["city"] == city]
        out[city] = (sum(r["lat"] for r in here) / len(here), sum(r["lng"] for r in here) / len(here))
    return out


def travel_minutes(user: dict, r: dict) -> int:
    """Haversine distance at an average city speed of 20 km/h (3 minutes per km)."""
    a, b, c, d = map(math.radians, (user["lat"], user["lng"], r["lat"], r["lng"]))
    h = math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2
    return math.ceil(12742 * math.asin(math.sqrt(h)) * 3)


# ---------- auth and profile ----------
def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _hash_password(password: str, salt: bytes) -> str:
    return salt.hex() + "$" + hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000).hex()


def _profile_values(p: dict) -> dict:
    cities = city_centres()
    city = next((c for c in cities if c.lower() == str(p.get("city", "")).strip().lower()), None)
    if p.get("city") and not city:
        raise CommerceError("BAD_CITY", f"We serve: {', '.join(cities)}")
    city = city or "Bengaluru"
    diet = str(p.get("diet", "veg")).lower().replace("-", "").replace("_", "")
    if diet not in safety.DIETS:
        raise CommerceError("BAD_DIET", f"Diet must be one of {safety.DIETS}")
    allergens = safety.norm_allergens(p.get("allergens"))
    if allergens - set(safety.ALLERGENS):
        raise CommerceError("BAD_ALLERGEN", f"Known allergens: {safety.ALLERGENS}")
    lat, lng = cities[city]
    if p.get("lat") is not None and p.get("lng") is not None:
        lat, lng = float(p["lat"]), float(p["lng"])
    return {"city": city, "diet": diet, "allergens": sorted(allergens), "lat": lat, "lng": lng,
            "budget": int(p["budget"] if p.get("budget") is not None else 500),
            "address": str(p.get("address") or f"Central {city}")[:200]}


def issue_token(user_id: int) -> str:
    token = "tg_" + secrets.token_urlsafe(32)
    with db.engine.begin() as c:
        c.execute(insert(db.tokens).values(token_hash=_hash_token(token), user_id=user_id))
    return token


def create_user(profile: dict, email: str | None = None, password: str | None = None) -> str:
    values = _profile_values(profile)
    email = (email or f"eval-{secrets.token_hex(8)}@test.invalid").strip().lower()
    values["email"] = email
    values["password_hash"] = _hash_password(password, secrets.token_bytes(16)) if password else ""
    with db.engine.begin() as c:
        if c.execute(select(db.users.c.id).where(db.users.c.email == email)).first():
            raise CommerceError("EMAIL_TAKEN", "That email is already registered")
        uid = c.execute(insert(db.users).values(**values)).inserted_primary_key[0]
    return issue_token(uid)


def login(email: str, password: str) -> str:
    with db.engine.connect() as c:
        u = c.execute(select(db.users).where(db.users.c.email == email.strip().lower())).mappings().first()
    if u and u["password_hash"]:
        salt = bytes.fromhex(u["password_hash"].split("$")[0])
        if hmac.compare_digest(_hash_password(password, salt), u["password_hash"]):
            return issue_token(u["id"])
    raise CommerceError("BAD_LOGIN", "Wrong email or password")


def user_for_token(token: str) -> dict | None:
    q = (select(db.users).join(db.tokens, db.tokens.c.user_id == db.users.c.id)
         .where(db.tokens.c.token_hash == _hash_token(token or "")))
    with db.engine.connect() as c:
        row = c.execute(q).mappings().first()
    return dict(row) if row else None


def update_profile(user: dict, changes: dict) -> dict:
    merged = {**user, **{k: v for k, v in changes.items() if v is not None}}
    if changes.get("city") and changes["city"] != user["city"] and changes.get("lat") is None:
        merged["lat"] = merged["lng"] = None
    values = _profile_values(merged)
    with db.engine.begin() as c:
        c.execute(update(db.users).where(db.users.c.id == user["id"]).values(**values))
    return {**user, **values}


def public_profile(u: dict) -> dict:
    return {k: u[k] for k in ("email", "address", "city", "diet", "allergens", "budget")}


DEMO_PASSWORD = "genie-demo-123"  # public on purpose: test logins listed in the README
DEMO_USERS = {
    "veg@demo.twiggy.test": {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
    "nonveg@demo.twiggy.test": {"diet": "nonveg", "allergens": [], "city": "Mumbai", "budget": 800},
}


def seed_demo_users() -> None:
    for email, profile in DEMO_USERS.items():
        try:
            create_user(profile, email, DEMO_PASSWORD)
        except CommerceError as exc:
            if exc.code != "EMAIL_TAKEN":
                raise


# ---------- search and menus ----------
def _blocked(user: dict, exclude_allergens) -> set[str]:
    return set(user["allergens"]) | safety.norm_allergens(exclude_allergens)


def dish_view(d: dict) -> dict:
    return {"dish_id": d["id"], "name": safety.clean_text(d["name"]), "price": d["price"],
            "veg_type": d["veg_type"], "spice_level": d["spice_level"], "allergens": d["allergens"],
            "rating": d["rating"], "prep_minutes": d["prep_minutes"]}


def restaurant_view(user: dict, r: dict) -> dict:
    return {"restaurant_id": r["id"], "name": safety.clean_text(r["name"]), "city": r["city"],
            "cuisine": r["cuisine"], "rating": r["rating"], "is_open": r["is_open"],
            "travel_minutes": travel_minutes(user, r)}


def search(user: dict, query: str = "", cuisine: str = "", veg_only: bool = False,
           diet: str | None = None, exclude_allergens=None, max_price: int | None = None,
           min_rating: float | None = None, max_eta_minutes: int | None = None,
           min_spice: int | None = None, max_spice: int | None = None, limit: int = 5) -> dict:
    """Restaurants in the user's city that are open and have at least one dish safe for them."""
    rs, _, menus = catalogue()
    blocked = _blocked(user, exclude_allergens)
    if veg_only and diet != "jain":
        diet = "veg"
    words = query.lower().split()
    results = []
    for r in rs.values():
        if r["city"] != user["city"] or not r["is_open"]:
            continue
        if cuisine and cuisine.lower() not in r["cuisine"].lower():
            continue
        if min_rating and r["rating"] < min_rating:
            continue
        travel = travel_minutes(user, r)
        name_hit = bool(words) and query.lower() in r["name"].lower()
        matches = []
        for d in menus.get(r["id"], []):
            if safety.violations(d, user["diet"], blocked, diet):
                continue
            if words and not name_hit and not all(w in d["name"].lower() for w in words):
                continue
            if max_price is not None and d["price"] > max_price:
                continue
            if min_spice and d["spice_level"] < min_spice:
                continue
            if max_spice and d["spice_level"] > max_spice:
                continue
            if max_eta_minutes and d["prep_minutes"] + travel > max_eta_minutes:
                continue
            matches.append(d)
        if matches:
            matches.sort(key=lambda d: (-d["rating"], d["price"]))
            top = [{**dish_view(d), "eta_minutes": d["prep_minutes"] + travel} for d in matches[:3]]
            results.append({**restaurant_view(user, r), "matching_dishes": top})
    results.sort(key=lambda x: (-x["rating"], x["travel_minutes"]))
    return {"total_restaurants": len(results), "restaurants": results[:max(1, min(limit, 10))]}


def get_menu(user: dict, restaurant_id: str, exclude_allergens=None, diet: str | None = None) -> dict:
    rs, _, menus = catalogue()
    r = rs.get(restaurant_id)
    if not r:
        raise CommerceError("NOT_FOUND", "No such restaurant")
    blocked = _blocked(user, exclude_allergens)
    items = menus.get(restaurant_id, [])
    safe = [dish_view(d) for d in items if not safety.violations(d, user["diet"], blocked, diet)]
    return {**restaurant_view(user, r), "dishes": safe, "hidden_unsafe_dishes": len(items) - len(safe)}


# ---------- cart ----------
def _cart_rows(c, uid: int) -> list:
    q = select(db.cart_items).where(db.cart_items.c.user_id == uid).order_by(db.cart_items.c.dish_id)
    return list(c.execute(q).mappings())


def view_cart(user: dict) -> dict:
    rs, ds, _ = catalogue()
    with db.engine.connect() as c:
        rows = _cart_rows(c, user["id"])
    items = [{"dish_id": x["dish_id"], "name": safety.clean_text(ds[x["dish_id"]]["name"]),
              "quantity": x["quantity"], "unit_price": ds[x["dish_id"]]["price"],
              "line_total": ds[x["dish_id"]]["price"] * x["quantity"]} for x in rows]
    total = sum(i["line_total"] for i in items)
    out = {"items": items, "total": total, "budget": user["budget"], "over_budget": total > user["budget"],
           "restaurant_id": None, "restaurant_name": None, "eta_minutes": None}
    if rows:
        r = rs[ds[rows[0]["dish_id"]]["restaurant_id"]]
        out.update(restaurant_id=r["id"], restaurant_name=safety.clean_text(r["name"]),
                   eta_minutes=max(ds[x["dish_id"]]["prep_minutes"] for x in rows) + travel_minutes(user, r))
    return out


def add_to_cart(user: dict, dish_id: str, quantity: int = 1, mode: str = "add", replace_cart: bool = False,
                exclude_allergens=None, diet: str | None = None, max_total: int | None = None) -> dict:
    """mode 'add' increases the quantity, 'set' replaces it (0 removes the dish)."""
    rs, ds, _ = catalogue()
    dish = ds.get(dish_id)
    if not dish:
        raise CommerceError("NOT_FOUND", "No such dish")
    if mode not in ("add", "set"):
        raise CommerceError("BAD_MODE", "mode must be 'add' or 'set'")
    if quantity < 0 or quantity > 50 or (quantity == 0 and mode == "add"):
        raise CommerceError("BAD_QUANTITY", "Quantity must be 1 to 50 (0 only with mode='set')")
    r = rs[dish["restaurant_id"]]
    if quantity:
        if not r["is_open"]:
            raise CommerceError("RESTAURANT_CLOSED", f"{r['name']} is closed and can't take orders")
        if r["city"] != user["city"]:
            raise CommerceError("OUT_OF_AREA", f"That restaurant is in {r['city']}; you are in {user['city']}")
        bad = safety.violations(dish, user["diet"], _blocked(user, exclude_allergens), diet)
        if bad:
            raise CommerceError("UNSAFE_DISH", f"{dish['name']}: {'; '.join(bad)}. Not added.")
    with db.engine.begin() as c:
        rows = {x["dish_id"]: x["quantity"] for x in _cart_rows(c, user["id"])}
        if quantity and any(ds[i]["restaurant_id"] != r["id"] for i in rows):
            if not replace_cart:
                raise CommerceError("DIFFERENT_RESTAURANT",
                                    "Cart has items from another restaurant. Ask the user, then use replace_cart=true.")
            rows = {}
        new = quantity if mode == "set" else rows.get(dish_id, 0) + quantity
        rows[dish_id] = new
        rows = {i: q for i, q in rows.items() if q > 0}
        if new > 50:
            raise CommerceError("BAD_QUANTITY", "At most 50 of one dish")
        total = sum(ds[i]["price"] * q for i, q in rows.items())
        if max_total is not None and quantity and total > max_total:
            raise CommerceError("OVER_LIMIT", f"Cart would be ₹{total}, above the ₹{max_total} limit. Not added.")
        c.execute(delete(db.cart_items).where(db.cart_items.c.user_id == user["id"]))
        if rows:
            c.execute(insert(db.cart_items),
                      [{"user_id": user["id"], "dish_id": i, "quantity": q} for i, q in rows.items()])
    return view_cart(user)


def clear_cart(user: dict) -> None:
    with db.engine.begin() as c:
        c.execute(delete(db.cart_items).where(db.cart_items.c.user_id == user["id"]))


# ---------- preview / place / track / cancel ----------
def _check_cart(user: dict, cart: dict, exclude_allergens, diet, max_total) -> str:
    """Re-run every rule against the cart as it is now; return a fingerprint of it."""
    rs, ds, _ = catalogue()
    if not cart["items"]:
        raise CommerceError("EMPTY_CART", "The cart is empty")
    if not rs[cart["restaurant_id"]]["is_open"]:
        raise CommerceError("RESTAURANT_CLOSED", "This restaurant is closed and can't take orders")
    blocked = _blocked(user, exclude_allergens)
    for i in cart["items"]:
        bad = safety.violations(ds[i["dish_id"]], user["diet"], blocked, diet)
        if bad:
            raise CommerceError("UNSAFE_DISH", f"{i['name']}: {'; '.join(bad)}. Remove it first.")
    if max_total is not None and cart["total"] > max_total:
        raise CommerceError("OVER_LIMIT", f"Cart is ₹{cart['total']}, above the ₹{max_total} limit")
    facts = [[(i["dish_id"], i["quantity"], i["unit_price"]) for i in cart["items"]], user["address"],
             user["city"], user["diet"], sorted(blocked), diet]
    return hashlib.sha256(json.dumps(facts).encode()).hexdigest()


def preview_order(user: dict, acknowledge_high_value: bool = False, exclude_allergens=None,
                  diet: str | None = None, max_total: int | None = None) -> dict:
    cart = view_cart(user)
    _check_cart(user, cart, exclude_allergens, diet, max_total)
    out = {"cart": cart, "delivery_address": user["address"], "confirmation_id": None,
           "needs_high_value_ack": False, "expires_in_seconds": None, "warnings": []}
    if cart["over_budget"]:
        out["warnings"].append(f"Total ₹{cart['total']} is above your usual budget of ₹{user['budget']}.")
    if cart["total"] > config.HIGH_VALUE_LIMIT and not acknowledge_high_value:
        out["needs_high_value_ack"] = True
        out["warnings"].append(
            f"Total is above ₹{config.HIGH_VALUE_LIMIT}. Ask the user to approve this amount, then call "
            "preview_order again with acknowledge_high_value=true.")
        return out
    cid = "cnf_" + secrets.token_urlsafe(16)
    # Store the constraints so place_order re-checks exactly what was previewed.
    rules = {"x": sorted(safety.norm_allergens(exclude_allergens)), "d": diet, "m": max_total}
    fingerprint = _check_cart(user, cart, exclude_allergens, diet, max_total) + "|" + json.dumps(rules)
    with db.engine.begin() as c:
        c.execute(insert(db.confirmations).values(
            id=cid, user_id=user["id"], cart_hash=fingerprint,
            expires_at=time.time() + config.CONFIRM_TTL_SECONDS, used=False))
    out.update(confirmation_id=cid, expires_in_seconds=config.CONFIRM_TTL_SECONDS)
    return out


def place_order(user: dict, confirmation_id: str) -> dict:
    t = db.confirmations
    with db.engine.connect() as c:
        conf = c.execute(select(t).where(t.c.id == confirmation_id, t.c.user_id == user["id"])).mappings().first()
    if not conf or conf["used"]:
        raise CommerceError("INVALID_CONFIRMATION", "Unknown or already used confirmation id. Call preview_order.")
    if conf["expires_at"] < time.time():
        raise CommerceError("EXPIRED_CONFIRMATION", "Confirmation expired. Call preview_order again.")
    fingerprint, rules = conf["cart_hash"].split("|", 1)
    rules = json.loads(rules)
    cart = view_cart(user)
    if _check_cart(user, cart, rules["x"], rules["d"], rules["m"]) != fingerprint:
        raise CommerceError("CART_CHANGED", "Cart or profile changed since the preview. Call preview_order again.")
    oid = "ORD-" + secrets.token_hex(5).upper()
    with db.engine.begin() as c:
        # Single use, atomically: two concurrent calls cannot both win.
        if c.execute(update(t).where(t.c.id == confirmation_id, t.c.used.is_(False)).values(used=True)).rowcount != 1:
            raise CommerceError("INVALID_CONFIRMATION", "Confirmation id already used")
        c.execute(insert(db.orders).values(
            id=oid, user_id=user["id"], restaurant_id=cart["restaurant_id"], items=cart["items"],
            total=cart["total"], eta_minutes=cart["eta_minutes"], created_at=time.time(), cancelled=False))
        c.execute(delete(db.cart_items).where(db.cart_items.c.user_id == user["id"]))
    return track_order(user, oid)


STATUSES = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")


def _order_view(o: dict) -> dict:
    # The simulator is a pure function of elapsed time, so it survives restarts.
    step = int((time.time() - o["created_at"]) // max(config.SIM_STEP_SECONDS, 1))
    status = "CANCELLED" if o["cancelled"] else STATUSES[min(step, len(STATUSES) - 1)]
    name = catalogue()[0][o["restaurant_id"]]["name"]
    return {"order_id": o["id"], "status": status, "restaurant_id": o["restaurant_id"],
            "restaurant_name": safety.clean_text(name), "items": o["items"], "total": o["total"],
            "eta_minutes": o["eta_minutes"]}


def list_orders(user: dict, limit: int = 10) -> list[dict]:
    q = (select(db.orders).where(db.orders.c.user_id == user["id"])
         .order_by(db.orders.c.created_at.desc()).limit(limit))
    with db.engine.connect() as c:
        return [_order_view(dict(o)) for o in c.execute(q).mappings()]


def track_order(user: dict, order_id: str | None = None) -> dict:
    q = select(db.orders).where(db.orders.c.user_id == user["id"])
    q = q.where(db.orders.c.id == order_id) if order_id else q.order_by(db.orders.c.created_at.desc())
    with db.engine.connect() as c:
        o = c.execute(q).mappings().first()
    if not o:
        raise CommerceError("NOT_FOUND", "No such order")
    return _order_view(dict(o))


def cancel_order(user: dict, order_id: str) -> dict:
    order = track_order(user, order_id)
    if order["status"] not in ("PLACED", "ACCEPTED"):
        raise CommerceError("TOO_LATE", f"Order is {order['status']}; it can only be cancelled before preparation")
    with db.engine.begin() as c:
        c.execute(update(db.orders).where(db.orders.c.id == order_id, db.orders.c.user_id == user["id"])
                  .values(cancelled=True))
    return track_order(user, order_id)
