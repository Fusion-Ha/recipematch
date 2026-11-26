"""Load the Food.com recipes into PostgreSQL.

Run from the backend folder:  uv run python -m recipematch.ingest

Cleaning rules:
- a recipe without a name or without ingredients is dropped;
- a listed time that is missing, 0 minutes or more than 24 hours is kept but marked as not valid.
Running the script again rebuilds the same tables from scratch.
"""

from __future__ import annotations

import ast
import json
import math
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import psycopg

from recipematch.config import load_settings
from recipematch.db import connect

MAX_VALID_MINUTES = 24 * 60
SCHEMA_PATH = Path(__file__).with_name("schema.sql")
RECIPES_FILE = "RAW_recipes.csv"


def parse_list(value: object) -> list[str] | None:
    """Parse a list written as a Python literal, e.g. "['salt', 'eggs']".

    Items are stripped and empty items removed. Returns None if the value is not such a list.
    """
    if not isinstance(value, str):
        return None
    try:
        parsed = ast.literal_eval(value)
    except (ValueError, SyntaxError):
        return None
    if not isinstance(parsed, list):
        return None
    return [str(item).strip() for item in parsed if str(item).strip()]


def is_time_valid(minutes: object) -> bool:
    """A listed time is valid when it is more than 0 and at most 24 hours."""
    try:
        value = float(minutes)
    except (TypeError, ValueError):
        return False
    return not math.isnan(value) and 0 < value <= MAX_VALID_MINUTES


@dataclass
class CleanResult:
    recipes: list[tuple[int, str, int | None, bool, str]]  # id, name, minutes, time_valid, steps
    ingredients: list[tuple[int, str]]  # id, name
    recipe_ingredients: list[tuple[int, int, int]]  # recipe id, position, ingredient id
    report: dict[str, int]


def clean_recipes(df: pd.DataFrame) -> CleanResult:
    """Apply the cleaning rules and build the rows for the three tables."""
    report = {"rows_read": len(df), "dropped_no_name": 0, "dropped_no_ingredients": 0}
    kept = []
    for row in df.itertuples(index=False):
        name = row.name.strip() if isinstance(row.name, str) else ""
        if not name:
            report["dropped_no_name"] += 1
            continue
        ingredients = parse_list(row.ingredients)
        if not ingredients:
            report["dropped_no_ingredients"] += 1
            continue
        steps = parse_list(row.steps) or []
        minutes = None if pd.isna(row.minutes) else int(row.minutes)
        kept.append((int(row.id), name, minutes, is_time_valid(row.minutes), steps, ingredients))

    names = sorted({item for *_, items in kept for item in items})
    ingredient_ids = {item: number for number, item in enumerate(names, start=1)}

    recipes = [(rid, name, minutes, valid, json.dumps(steps)) for rid, name, minutes, valid, steps, _ in kept]
    links = [
        (rid, position, ingredient_ids[item])
        for rid, *_, items in kept
        for position, item in enumerate(items, start=1)
    ]
    report["recipes_loaded"] = len(recipes)
    report["invalid_time"] = sum(1 for recipe in recipes if not recipe[3])
    report["distinct_ingredients"] = len(names)
    report["recipe_ingredient_rows"] = len(links)
    return CleanResult(recipes, [(i, n) for n, i in ingredient_ids.items()], links, report)


def load(result: CleanResult, conn: psycopg.Connection) -> None:
    """Recreate the tables and bulk-load the cleaned rows in one transaction."""
    with conn.transaction():
        conn.execute(SCHEMA_PATH.read_text(encoding="utf-8"))
        with conn.cursor() as cur:
            tables = [
                ("recipes (id, name, minutes, time_valid, steps)", result.recipes),
                ("ingredients (id, name)", result.ingredients),
                ("recipe_ingredients (recipe_id, position, ingredient_id)", result.recipe_ingredients),
            ]
            for target, rows in tables:
                with cur.copy(f"COPY {target} FROM STDIN") as copy:
                    for row in rows:
                        copy.write_row(row)


def main() -> None:
    path = load_settings().raw_dir / RECIPES_FILE
    result = clean_recipes(pd.read_csv(path))
    with connect() as conn:
        load(result, conn)
    for key, value in result.report.items():
        print(f"{key}: {value:,}")


if __name__ == "__main__":
    main()
