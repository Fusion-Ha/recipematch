"""Recommend recipes: normalize, apply the hard filter, then rank only the allowed recipes.

recommend() is the one entry point used by the API and by the evaluation scripts. The order
matters for safety: the rules in hard_filter run first and produce the allowed ids, and the
search can only return ids from that set, so no ranking score can let a recipe through that
breaks a rule.
"""

from __future__ import annotations

from collections.abc import Callable

import psycopg

from recipematch import bm25, embed_index
from recipematch.hard_filter import safe_recipe_ids
from recipematch.normalize import normalize

# A search function takes the query text, the allowed ids and k, and returns (id, score) pairs.
SearchFunction = Callable[[str, set[int], int], list[tuple[int, float]]]

METHODS = {"semantic": embed_index.search, "bm25": bm25.search}

RECIPE_SQL = """
    SELECT r.id, r.name, COALESCE(r.effective_minutes, r.minutes),
           array_agg(i.canonical ORDER BY ri.position)
    FROM recipes r
    JOIN recipe_ingredients ri ON ri.recipe_id = r.id
    JOIN ingredients i ON i.id = ri.ingredient_id
    WHERE r.id = ANY(%s)
    GROUP BY r.id, r.name, r.effective_minutes, r.minutes
"""


def normalize_ingredients(ingredients: list[str]) -> list[str]:
    """Normalize the user's ingredients with the same function as the recipes, dropping empty
    results and repeats (the first spelling's order is kept)."""
    names = (normalize(text) for text in ingredients if text.strip())
    return list(dict.fromkeys(name for name in names if name))


def split_used_missing(recipe_ingredients: list[str], wanted: set[str]) -> tuple[list[str], list[str]]:
    """Split a recipe's ingredient names into those the user has and those the user needs."""
    names = list(dict.fromkeys(recipe_ingredients))
    return [n for n in names if n in wanted], [n for n in names if n not in wanted]


def recommend(
    conn: psycopg.Connection,
    ingredients: list[str],
    max_minutes: int,
    allergens: list[str],
    k: int = 5,
    method: str = "semantic",
    search_function: SearchFunction | None = None,
) -> list[dict]:
    """Up to k recipes for the user's ingredients, best first.

    Each result has id, name, minutes (the effective time the time rule checked, or the listed
    time before time_model predict has run), used (the
    recipe's ingredients the user has) and missing (the rest). method is "semantic" (FAISS) or
    "bm25" (the baseline); search_function replaces both, for tests. Raises ValueError for an
    unknown method, an unknown allergen code or max_minutes below 1.
    """
    if search_function is None:
        if method not in METHODS:
            raise ValueError(f"unknown method: {method!r}; use one of {sorted(METHODS)}")
        search_function = METHODS[method]
    wanted = normalize_ingredients(ingredients)
    allowed = safe_recipe_ids(conn, max_minutes, allergens)
    if not wanted or not allowed:
        return []
    ranked = search_function("Ingredients: " + ", ".join(wanted), allowed, k)
    # Never return a recipe the rules did not allow, whatever the search function gave back.
    ranked = [(recipe_id, score) for recipe_id, score in ranked if recipe_id in allowed][:k]
    rows = {
        recipe_id: (name, minutes, names)
        for recipe_id, name, minutes, names in conn.execute(RECIPE_SQL, ([r for r, _ in ranked],))
    }
    results = []
    for recipe_id, _ in ranked:
        name, minutes, names = rows[recipe_id]
        used, missing = split_used_missing(names, set(wanted))
        results.append({"id": recipe_id, "name": name, "minutes": minutes, "used": used, "missing": missing})
    return results
