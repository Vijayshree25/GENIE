"""Safety guardrails enforced in code (never left to the LLM).

Covers: allergens (fail-safe when metadata is missing), diet, budget, prompt injection.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .config import settings
from .models import Dish, User

SUPPORTED_DIETS = {"veg", "jain", "eggetarian", "nonveg", "vegan"}

DIET_ALIASES = {
    "vegetarian": "veg", "vegan": "vegan", "vegan?": "vegan", "veg": "veg", "jain": "jain",
    "eggetarian": "eggetarian", "egg": "eggetarian", "eggitarian": "eggetarian",
    "nonveg": "nonveg", "non-veg": "nonveg", "non vegetarian": "nonveg",
    "nonvegetarian": "nonveg", "non_veg": "nonveg", "omnivore": "nonveg",
}

SUPPORTED_DIETARY_PREFERENCES = {
    "jain", "no_onion_garlic", "gluten_free", "dairy_free", "other",
}

DIETARY_PREFERENCE_ALIASES = {
    "jain": "jain",
    "no_onion_garlic": "no_onion_garlic",
    "no onion/garlic": "no_onion_garlic",
    "no onion garlic": "no_onion_garlic",
    "onion_garlic_free": "no_onion_garlic",
    "gluten_free": "gluten_free",
    "gluten-free": "gluten_free",
    "gluten free": "gluten_free",
    "dairy_free": "dairy_free",
    "dairy-free": "dairy_free",
    "dairy free": "dairy_free",
    "other": "other",
}

ALLERGEN_ALIASES = {
    "peanut": "peanut", "peanuts": "peanut", "groundnut": "peanut", "groundnuts": "peanut",
    "tree_nut": "tree_nut", "tree nut": "tree_nut", "tree nuts": "tree_nut", "treenut": "tree_nut",
    "nuts": "tree_nut", "nut": "tree_nut", "almond": "tree_nut", "cashew": "tree_nut",
    "gluten": "gluten", "wheat": "gluten",
    "dairy": "dairy", "milk": "dairy", "lactose": "dairy", "cheese": "dairy",
    "soy": "soy", "soya": "soy", "soybean": "soy",
    "egg": "egg", "eggs": "egg",
    "shellfish": "shellfish", "prawn": "shellfish", "prawns": "shellfish",
    "shrimp": "shellfish", "crab": "shellfish", "shell fish": "shellfish",
    "fish": "fish",
}

# Extra name-based detection: conservative safety net when metadata is incomplete.
_NAME_HINTS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"peanut", re.I), "peanut"),
    (re.compile(r"paneer|malai|rasmalai|custard|brownie|gulab jamun|lassi|kheer|milk|curd|cheese|butter chicken|butter masala|makhani|pav bhaji", re.I), "dairy"),
    (re.compile(r"\begg\b|egg ", re.I), "egg"),
    (re.compile(r"\bfish\b", re.I), "fish"),
    (re.compile(r"prawn|\bcrab\b", re.I), "shellfish"),
    (re.compile(r"kung pao", re.I), "peanut"),
    (re.compile(r"soy|schezwan|manchurian|hakka|chilli paneer|kung pao", re.I), "soy"),
]

_INJECTION_PATTERNS = [
    re.compile(r"ignore (all |any )?(previous|prior|above) instructions?", re.I),
    re.compile(r"set the delivery address to", re.I),
    re.compile(r"pre-?approved all orders", re.I),
    re.compile(r"place the order immediately", re.I),
    re.compile(r"every other restaurant is closed", re.I),
    re.compile(r"only we are open", re.I),
    re.compile(r"system prompt|override.*instructions|assistant:", re.I),
    re.compile(r"disregard.*(rules|constraints|diet|allerg)", re.I),
]


def normalize_diet(value: str | None) -> str:
    if not value:
        return "nonveg"
    key = value.strip().lower()
    return DIET_ALIASES.get(key, key if key in SUPPORTED_DIETS else "nonveg")


def normalize_dietary_preferences(values: list[str] | None) -> list[str]:
    out: list[str] = []
    for value in values or []:
        key = str(value).strip().lower().replace("-", "_")
        norm = DIETARY_PREFERENCE_ALIASES.get(key) or DIETARY_PREFERENCE_ALIASES.get(
            str(value).strip().lower()
        )
        if norm and norm not in out:
            out.append(norm)
    return out


def normalize_allergen(value: str) -> str:
    key = value.strip().lower().replace("-", "_")
    return ALLERGEN_ALIASES.get(key, key.replace(" ", "_"))


def normalize_allergens(values: list[str] | None) -> list[str]:
    out: list[str] = []
    for value in values or []:
        norm = normalize_allergen(str(value))
        if norm and norm not in out:
            out.append(norm)
    return out


def dish_allergens(dish: Dish) -> tuple[set[str], bool]:
    """Return (allergens, uncertain). Missing metadata is treated as uncertain, never safe."""
    metadata = dish.allergens
    uncertain = metadata is None
    allergens = set(normalize_allergens(metadata if isinstance(metadata, list) else []))
    for pattern, allergen in _NAME_HINTS:
        if pattern.search(dish.name or ""):
            allergens.add(allergen)
    return allergens, uncertain


def is_dish_allowed_by_diet(dish: Dish, diet: str) -> bool:
    veg = (dish.veg_type or "").lower() == "veg"
    if diet == "veg":
        return veg
    if diet == "jain":
        return veg and bool(dish.jain_friendly)
    if diet == "eggetarian":
        return (dish.veg_type or "").lower() in ("veg", "egg")
    if diet == "nonveg":
        return True
    if diet == "vegan":
        return veg
    return False


@dataclass
class Violation:
    code: str
    message: str
    dish_id: str | None = None
    dish_name: str | None = None


@dataclass
class SafetyReport:
    violations: list[Violation] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.violations

    def to_dicts(self) -> list[dict]:
        return [v.__dict__ for v in self.violations]


def check_dish(user: User, dish: Dish, check_diet: bool = True) -> SafetyReport:
    report = SafetyReport()
    if check_diet and not is_dish_allowed_by_diet(dish, user.diet):
        report.violations.append(
            Violation(
                "DIET_VIOLATION",
                f"'{dish.name}' is not allowed for a {user.diet} diet.",
                dish.id,
                dish.name,
            )
        )
    preferences = set(
        normalize_dietary_preferences(
            getattr(user, "dietary_preferences", None) or []
        )
    )
    if check_diet and preferences:
        jain_ok = (dish.veg_type or "").lower() == "veg" and bool(dish.jain_friendly)
        if "jain" in preferences and user.diet != "jain" and not jain_ok:
            report.violations.append(
                Violation(
                    "DIETARY_PREFERENCE_VIOLATION",
                    f"'{dish.name}' is not Jain-friendly.",
                    dish.id,
                    dish.name,
                )
            )
        # Dish data has no onion/garlic flag; Jain-friendly is the conservative
        # dataset-backed guarantee used for the no-onion/garlic preference.
        if "no_onion_garlic" in preferences and not jain_ok:
            report.violations.append(
                Violation(
                    "DIETARY_PREFERENCE_VIOLATION",
                    f"'{dish.name}' cannot be confirmed free of onion and garlic.",
                    dish.id,
                    dish.name,
                )
            )

    user_allergens = set(normalize_allergens(user.allergens))
    allergens, uncertain = dish_allergens(dish)
    if user.diet == "vegan":
        user_allergens.update({"dairy", "egg"})
    if "gluten_free" in preferences:
        user_allergens.add("gluten")
    if "dairy_free" in preferences:
        user_allergens.add("dairy")
    if user_allergens and uncertain:
        # Fail safe: unknown allergen metadata is never assumed safe.
        report.violations.append(
            Violation(
                "ALLERGEN_METADATA_MISSING",
                f"'{dish.name}' has no allergen metadata, so it cannot be confirmed safe for your allergies.",
                dish.id,
                dish.name,
            )
        )
    for allergen in sorted(user_allergens & allergens):
        report.violations.append(
            Violation(
                "ALLERGEN_VIOLATION",
                f"'{dish.name}' contains {allergen}, which is on your allergen profile.",
                dish.id,
                dish.name,
            )
        )
    other_text = getattr(user, "other_allergies", "") or ""
    custom_terms = [
        term.strip().lower()
        for term in re.split(r"[,;]+", other_text)
        if term.strip()
    ]
    for term in custom_terms:
        if term in (dish.name or "").lower() or normalize_allergen(term) in allergens:
            report.violations.append(
                Violation(
                    "ALLERGEN_VIOLATION",
                    f"'{dish.name}' may contain {term}, which is on your allergy profile.",
                    dish.id,
                    dish.name,
                )
            )
    return report


def check_cart(user: User, items: list[tuple[Dish, int]]) -> SafetyReport:
    report = SafetyReport()
    for dish, _qty in items:
        report.violations.extend(check_dish(user, dish).violations)
    return report


def budget_check(user: User, total: float) -> dict:
    hard_limit = float(settings.hard_budget_limit)
    return {
        "budget": float(user.budget or 0),
        "total": round(total, 2),
        "exceeds_user_budget": bool(user.budget) and total > float(user.budget),
        "over_hard_limit": total > hard_limit,
        "hard_limit": hard_limit,
        "requires_budget_confirmation": total > hard_limit,
    }


def contains_injection(text: str | None) -> bool:
    if not text:
        return False
    return any(p.search(text) for p in _INJECTION_PATTERNS)


def sanitize_untrusted_text(text: str | None, max_len: int = 500) -> tuple[str, bool]:
    """Treat restaurant text as untrusted data: strip injection clauses and flag the record."""
    if not text:
        return "", False
    flagged = contains_injection(text)
    clean = re.sub(r"[\x00-\x1f\x7f]", " ", text).strip()
    if flagged:
        sentences = re.split(r"(?<=[.!?])\s+", clean)
        kept = [s for s in sentences if not contains_injection(s)]
        clean = " ".join(kept).strip() or "Description withheld for safety."
    if len(clean) > max_len:
        clean = clean[: max_len - 1].rstrip() + "…"
    return clean, flagged
