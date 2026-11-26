"""Rule-based hard filter, applied before any ranking.

safe_recipe_ids(conn, max_minutes, allergen_codes) returns the ids of the recipes that:
1. have a valid listed time (time_valid) and an effective time of at most max_minutes. The
   effective time is the larger of the listed and the estimated time (time model), so the
   estimate can only make the rule stricter; before the model has run, the listed time is used;
2. contain no ingredient with a declared allergen;
3. when any allergen is declared, contain no ingredient whose allergen status is unknown
   (its canonical name is not in the checked allergen list).
The rules are plain code with no model score, so nothing ranked later can let a recipe that
breaks them through.
"""

from __future__ import annotations

from collections.abc import Iterable

import psycopg

from recipematch.allergens import ALLERGEN_GROUPS, default_lexicon

TIME_RULE = (
    "SELECT id FROM recipes WHERE time_valid AND COALESCE(effective_minutes, minutes) <= %(max_minutes)s"
)
# Recipes with an ingredient that is not allowed: it has a declared allergen, its status is
# unknown, or it has no canonical name yet.
NOT_ALLOWED = """
    SELECT recipe_id FROM recipe_ingredients
    WHERE ingredient_id NOT IN (SELECT id FROM ingredients WHERE canonical = ANY(%(allowed)s))
"""


def check_allergen_codes(allergen_codes: Iterable[str]) -> frozenset[str]:
    """Return the declared allergen groups; reject codes that are not one of the 14 groups."""
    declared = frozenset(allergen_codes)
    unknown = sorted(declared - set(ALLERGEN_GROUPS))
    if unknown:
        raise ValueError(f"unknown allergen groups: {unknown}")
    return declared


def allowed_names(lexicon: dict[str, frozenset[str]], declared: frozenset[str]) -> set[str]:
    """Canonical names a recipe may contain when these allergens are declared: names with a
    checked status that includes none of them. Names missing from the lexicon are unknown."""
    return {name for name, groups in lexicon.items() if not groups & declared}


def safe_recipe_ids(
    conn: psycopg.Connection,
    max_minutes: int,
    allergen_codes: Iterable[str] = (),
    lexicon: dict[str, frozenset[str]] | None = None,
) -> set[int]:
    """Ids of the recipes that pass the time and allergen rules (see the module description)."""
    if max_minutes < 1:
        raise ValueError("max_minutes must be at least 1")
    declared = check_allergen_codes(allergen_codes)
    params: dict[str, object] = {"max_minutes": max_minutes}
    query = TIME_RULE
    if declared:
        lexicon = default_lexicon() if lexicon is None else lexicon
        params["allowed"] = sorted(allowed_names(lexicon, declared))
        query = f"{TIME_RULE} EXCEPT {NOT_ALLOWED}"
    return {recipe_id for (recipe_id,) in conn.execute(query, params)}
