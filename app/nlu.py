"""Deterministic reading of the user's message: stated limits, yes/no, and obvious ambiguity."""
import re

from . import safety

_YES = re.compile(r"^(yes|yeah|yep|yup|y|ok(ay)?|sure|confirm(ed)?|haan?|ha ji|haan ji|ji haan|go ahead|do it|"
                  r"place( the| my)? order|order it|kar do|order kar do)"
                  r"([ ,]+(please|pls|confirm|place( it| the order)?|order( it| kar do)?|go ahead|kar do|do it))*$")
_NO = re.compile(r"^(no|nope|nah|cancel|stop|wait|don'?t|do not|nahi|mat karo|rehne do)\b")
_MONEY = re.compile(
    r"(?:under|below|within|less than|max(?:imum)?|upto|up to|budget(?: of| is)?)\s*(?:₹|rs\.?|inr)?\s*(\d{2,6})"
    r"(?!\s*(?:min|km|\d))|(?:₹|rs\.?\s*)?(\d{2,6})\s*(?:ke andar|se kam|tak)\b", re.I)
_ETA = re.compile(r"(\d{1,3})\s*(?:min|mins|minutes)\b", re.I)
_FOODS = r"(peanuts?|groundnuts?|dairy|milk|lactose|eggs?|gluten|wheat|soy|soya|shellfish|prawns?|tree[ _-]?nuts?|nuts?)"
_AVOID = [
    re.compile(rf"\b(?:no|without|avoid|allergic to|allergy to|can'?t (?:eat|have))\s+{_FOODS}\b"
               rf"(?:(?:\s*,\s*|\s+(?:or|and|nor)\s+){_FOODS}\b)?", re.I),
    re.compile(rf"\b{_FOODS}[ -](?:free|allergy|nahi)\b", re.I),
]
_REFERS = re.compile(r"^(make (it|that|them) \w+|same (again|as before)|add (one|1|two|2) more|one more|"
                     r"(ek|do) aur)( please| pls)?$")
_VAGUE = re.compile(r"^((i (want|need)|get me|order( me)?|give me)\s+)?(something|anything|kuch( bhi)?)"
                    r"( (nice|good|tasty|accha|please))*$|^(i'?m |i am )?hungry$")
_CHECKOUT = re.compile(r"\b(checkout|check out|place|preview|confirm|bill|that'?s all|order it)\b")


_HINGLISH = re.compile(r"\b(hai|haan|nahi|chahiye|khana|khilao|mujhe|kuch|karo|kar do|ke andar|bhejo|mangao|"
                       r"mangwao|teekha|accha|bhook|wala|aur)\b", re.I)


def is_hinglish(text: str) -> bool:
    return bool(_HINGLISH.search(text))


def _norm(text: str) -> str:
    return re.sub(r"[.!?]+$", "", " ".join(text.lower().split())).strip()


def is_yes(text: str) -> bool:
    return bool(_YES.match(_norm(text)))


def is_no(text: str) -> bool:
    return bool(_NO.match(_norm(text)))


def refers_to_nothing(text: str) -> bool:
    return bool(_REFERS.match(_norm(text)))


def is_vague(text: str) -> bool:
    return bool(_VAGUE.match(_norm(text)))


def wants_checkout(text: str) -> bool:
    return bool(_CHECKOUT.search(_norm(text)))


def update_limits(limits: dict, text: str) -> dict:
    """Merge limits stated in this message into the session's limits. Allergens only accumulate."""
    allergens = set(limits.get("allergens", []))
    for pattern in _AVOID:
        for m in pattern.finditer(text):
            allergens |= safety.norm_allergens(
                re.sub(r"tree[ _-]?nut", "tree_nut", g.lower()) for g in m.groups() if g)
    out = {**limits, "allergens": sorted(a for a in allergens if a in safety.ALLERGENS)}
    money = _MONEY.search(text)
    if money:
        out["max_total"] = int(money.group(1) or money.group(2))
    eta = _ETA.search(text)
    if eta:
        out["max_eta_minutes"] = int(eta.group(1))
    low = text.lower()
    if re.search(r"\bjain\b", low):
        out["diet"] = "jain"
    elif re.search(r"\b(vegetarian|pure veg|veg only|only veg)\b", low) and out.get("diet") != "jain":
        out["diet"] = "veg"
    return out
