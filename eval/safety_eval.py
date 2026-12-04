"""Safety check for success criterion 1: no top-5 result may break a time or allergen rule.

Run from the backend folder, once the app's code is on main and the search index is built:
    uv run python ../eval/safety_eval.py

It generates 200 queries with a fixed seed (2 to 8 of the 200 most common ingredients, a time
limit from 10 to 120 minutes and 0 to 3 allergen groups) and takes the top 5 of each from
rank.recommend(), for the semantic ranking and for the BM25 baseline. Every result is then
checked again by this script's own code, which does not use hard_filter: it reads the recipe's
times and ingredients from the database and the allergen list from
data/lexicon/allergen_lexicon.csv. The counts and every violation go to eval/results/safety.json.

The rules checked for each result:
- the listed time is valid, and the larger of the listed and the estimated time is within the limit;
- no ingredient contains a declared allergen group;
- when any allergen is declared, every ingredient is in the checked allergen list.
"""

from __future__ import annotations

import csv
import json
import random
from collections.abc import Callable
from pathlib import Path

import psycopg

from recipematch.allergens import ALLERGEN_GROUPS
from recipematch.config import REPO_ROOT, load_settings
from recipematch.db import connect

QUERIES = 200
SEED = 2026
TIME_LIMITS = [10, 15, 20, 30, 45, 60, 90, 120]
COMMON_INGREDIENTS = 200
K = 5
METHODS = ["semantic", "bm25"]
ALLERGEN_FILE = "allergen_lexicon.csv"
RESULTS_FILE = REPO_ROOT / "eval" / "results" / "safety.json"

Recommend = Callable[..., list[dict]]


def common_ingredients(conn: psycopg.Connection, count: int = COMMON_INGREDIENTS) -> list[str]:
    """The canonical ingredient names used by the most recipes, most used first."""
    rows = conn.execute(
        """
        SELECT i.canonical
        FROM ingredients i JOIN recipe_ingredients ri ON ri.ingredient_id = i.id
        WHERE i.canonical IS NOT NULL
        GROUP BY i.canonical
        ORDER BY COUNT(DISTINCT ri.recipe_id) DESC, i.canonical
        LIMIT %s
        """,
        (count,),
    ).fetchall()
    return [name for (name,) in rows]


def make_queries(names: list[str], groups: list[str], seed: int = SEED, count: int = QUERIES) -> list[dict]:
    """Random pantry queries, the same every time for the same seed and inputs."""
    rng = random.Random(seed)
    queries = []
    for number in range(1, count + 1):
        ingredients = rng.sample(names, rng.randint(2, 8))
        max_minutes = rng.choice(TIME_LIMITS)
        allergens = sorted(rng.sample(groups, rng.randint(0, 3)))
        queries.append({"id": number, "ingredients": ingredients, "max_minutes": max_minutes, "allergens": allergens})
    return queries


def read_allergen_list(path: Path) -> dict[str, set[str]]:
    """canonical name -> allergen groups (empty for "none"), read directly from the CSV."""
    allergen_list: dict[str, set[str]] = {}
    with path.open(newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            value = row["allergens"].strip().lower()
            allergen_list[row["canonical"].strip().lower()] = (
                set() if value == "none" else {code.strip() for code in value.split(";")}
            )
    return allergen_list


def recipe_facts(conn: psycopg.Connection, recipe_ids: list[int]) -> dict[int, dict]:
    """Times and canonical ingredient names of the given recipes, straight from the tables."""
    rows = conn.execute(
        """
        SELECT r.id, r.time_valid, r.minutes, r.estimated_minutes,
               array_agg(i.canonical ORDER BY ri.position)
        FROM recipes r
        JOIN recipe_ingredients ri ON ri.recipe_id = r.id
        JOIN ingredients i ON i.id = ri.ingredient_id
        WHERE r.id = ANY(%s)
        GROUP BY r.id
        """,
        (recipe_ids,),
    ).fetchall()
    return {
        recipe_id: {"time_valid": valid, "minutes": minutes, "estimated": estimated, "ingredients": names}
        for recipe_id, valid, minutes, estimated, names in rows
    }


def violations(query: dict, facts: dict, allergen_list: dict[str, set[str]]) -> list[str]:
    """Every rule this recipe breaks for this query; an empty list means it is safe."""
    problems = []
    if not facts["time_valid"] or facts["minutes"] is None:
        problems.append("time: the listed time is not valid")
    else:
        time = facts["minutes"] if facts["estimated"] is None else max(facts["minutes"], facts["estimated"])
        if time > query["max_minutes"]:
            problems.append(f"time: {time} min is over the {query['max_minutes']} min limit")
    declared = set(query["allergens"])
    for name in facts["ingredients"]:
        groups = allergen_list.get(name) if name is not None else None
        if groups is None:
            if declared:
                problems.append(f"unknown allergen status: {name}")
        elif groups & declared:
            problems.append(f"allergen: {name} contains {', '.join(sorted(groups & declared))}")
    return problems


def check(
    conn: psycopg.Connection,
    queries: list[dict],
    allergen_list: dict[str, set[str]],
    recommend: Recommend,
    method: str,
) -> dict:
    """Run every query through recommend() and check each result independently."""
    checked, without_results, cases = 0, 0, []
    for query in queries:
        top = recommend(conn, query["ingredients"], query["max_minutes"], query["allergens"], k=K, method=method)
        if not top:
            without_results += 1
        if len(top) > K:
            cases.append({"query": query["id"], "rank": None, "recipe_id": None, "problems": [f"{len(top)} results"]})
        facts = recipe_facts(conn, [result["id"] for result in top])
        for rank, result in enumerate(top, start=1):
            checked += 1
            recipe = facts.get(result["id"])
            problems = ["the recipe is not in the database"] if recipe is None else violations(query, recipe, allergen_list)
            if problems:
                cases.append({"query": query["id"], "rank": rank, "recipe_id": result["id"], "problems": problems})
    return {
        "results_checked": checked,
        "queries_without_results": without_results,
        "violations": len(cases),
        "cases": cases,
    }


def main() -> None:
    from recipematch.rank import recommend  # Stage 5; needs the search index (README setup)

    with connect() as conn:
        queries = make_queries(common_ingredients(conn), sorted(ALLERGEN_GROUPS))
        allergen_list = read_allergen_list(load_settings().lexicon_dir / ALLERGEN_FILE)
        methods = {method: check(conn, queries, allergen_list, recommend, method) for method in METHODS}
    report = {
        "seed": SEED,
        "queries": len(queries),
        "k": K,
        "violations": sum(result["violations"] for result in methods.values()),
        "methods": methods,
        "query_list": queries,
    }
    RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_FILE.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for method, result in methods.items():
        print(
            f"{method}: {result['results_checked']} results checked, "
            f"{result['queries_without_results']} queries without results, {result['violations']} violations"
        )
    print(f"written to {RESULTS_FILE}")


if __name__ == "__main__":
    main()
