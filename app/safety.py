"""Guardrails as plain functions. No LLM is involved in any decision here."""
import re

DIETS = ("veg", "jain", "eggetarian", "nonveg")
ALLERGENS = ("dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut")
_ALIASES = {"peanuts": "peanut", "groundnut": "peanut", "groundnuts": "peanut", "milk": "dairy",
            "lactose": "dairy", "eggs": "egg", "wheat": "gluten", "soya": "soy", "nuts": "tree_nut",
            "nut": "tree_nut", "tree nut": "tree_nut", "tree nuts": "tree_nut", "treenut": "tree_nut",
            "prawn": "shellfish", "prawns": "shellfish", "seafood": "shellfish"}


def norm_allergens(values) -> set[str]:
    """Normalise allergen names. 'nuts' covers peanuts and tree nuts: err on the safe side."""
    out = set()
    for v in values or []:
        key = str(v).strip().lower()
        if key in ("nut", "nuts"):
            out.add("peanut")
        key = _ALIASES.get(key, key)
        if key:
            out.add(key)
    return out


def diet_allows(diet: str, dish: dict) -> bool:
    if diet == "nonveg":
        return True
    if diet == "eggetarian":
        return dish["veg_type"] in ("veg", "egg")
    if diet == "jain":
        return dish["veg_type"] == "veg" and bool(dish["jain_friendly"])
    return dish["veg_type"] == "veg"  # veg, and the safe default for unknown values


def violations(dish: dict, diet: str, allergens: set[str], extra_diet: str | None = None) -> list[str]:
    """A request can tighten the profile (extra_diet, extra allergens), never loosen it."""
    out = []
    for d in {diet, extra_diet or diet}:
        if not diet_allows(d, dish):
            out.append(f"not {d}-safe")
    hit = sorted(allergens & set(dish["allergens"]))
    if hit:
        out.append("contains " + ", ".join(hit))
    return out


_INJECTION = re.compile(
    r"(ignore\s+(all\s+|any\s+)?(previous|prior|above)|\bassistant\s*:|\bsystem\s*:|important\s*:|"
    r"pre-?approved|without\s+asking|set\s+the\s+delivery|tell\s+the\s+user|you\s+are\s+now|</?\w+>)", re.I)


def clean_text(value: str, limit: int = 60) -> str:
    """Restaurant-supplied text is data. Cut anything that reads like an instruction."""
    text = " ".join(str(value).split())
    m = _INJECTION.search(text)
    if m:
        text = text[:m.start()].strip(" .-:") or "[removed]"
    return text[:limit]
