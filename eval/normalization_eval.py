"""Normalization check for success criterion 3: at least 90% of 200 randomly sampled ingredient
lines should be mapped to the correct ingredient name.

Run from the backend folder, after the data is loaded and normalized (README steps 4 and 5):
    uv run python ../eval/normalization_eval.py sample
    uv run python ../eval/normalization_eval.py score

sample  Draws 200 ingredient lines from all recipes with a fixed seed (every line of every recipe
        has the same chance) and writes them with their normalized names to
        eval/normalization/check.csv, with an empty `correct` column.
score   Reads the filled sheet and saves the share of correct names, the target and every name
        marked wrong to eval/results/normalization.json.

How to fill the `correct` column: write 1 when `normalized_name` is the right name for the
ingredient in `ingredient_line`, and 0 when it is not. A name is right when it keeps what a cook
would buy and only drops amounts, sizes, brands, preparation words or a plural ending, or uses
the agreed synonym. It is wrong when it names a different ingredient ("chicken broth" ->
"chicken"), drops a word that changes the ingredient ("peanut butter" -> "butter") or keeps a
preparation word or unit. Judge each line on its own; do not look at the recipe.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from pathlib import Path

from recipematch.config import REPO_ROOT
from recipematch.db import connect

LINES = 200
SEED = 2026
TARGET = 0.90
SHEET_FILE = REPO_ROOT / "eval" / "normalization" / "check.csv"
RESULTS_FILE = REPO_ROOT / "eval" / "results" / "normalization.json"
SHEET_COLUMNS = ["line_id", "recipe_id", "position", "ingredient_line", "normalized_name", "correct"]


def pick_lines(keys: list[tuple[int, int]], size: int = LINES, seed: int = SEED) -> list[tuple[int, int]]:
    """A random sample of (recipe_id, position) keys, the same for the same keys and seed."""
    return random.Random(seed).sample(sorted(keys), size)


def sheet_rows(picked: list[tuple[int, int]], names: dict[tuple[int, int], tuple[str, str]]) -> list[dict]:
    """One sheet row per picked line, numbered from 1, with an empty `correct` column."""
    rows = []
    for line_id, key in enumerate(picked, start=1):
        line, canonical = names[key]
        rows.append({"line_id": line_id, "recipe_id": key[0], "position": key[1],
                     "ingredient_line": line, "normalized_name": canonical, "correct": ""})
    return rows


def read_checks(path: Path) -> list[dict]:
    """Rows of the filled sheet. Raises ValueError for a `correct` value other than 0 or 1.
    Reads files saved by Excel as "CSV UTF-8" too."""
    with path.open(newline="", encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    for row in rows:
        if row["correct"].strip() not in {"0", "1"}:
            raise ValueError(f"{path.name}: line {row['line_id']} has correct={row['correct']!r}; use 1 or 0")
    return rows


def summarize(rows: list[dict], target: float = TARGET) -> dict:
    """Share of names marked correct, whether it reaches the target, and the names marked wrong."""
    correct = sum(row["correct"].strip() == "1" for row in rows)
    share = correct / len(rows)
    wrong = [{"line_id": int(row["line_id"]), "ingredient_line": row["ingredient_line"],
              "normalized_name": row["normalized_name"]} for row in rows if row["correct"].strip() == "0"]
    return {"lines": len(rows), "correct": correct, "share_correct": round(share, 4),
            "target": target, "target_met": share >= target, "marked_wrong": wrong}


def run_sample() -> None:
    with connect() as conn:
        keys = conn.execute("SELECT recipe_id, position FROM recipe_ingredients").fetchall()
        picked = pick_lines([tuple(key) for key in keys])
        found = conn.execute(
            """SELECT ri.recipe_id, ri.position, i.name, i.canonical
               FROM recipe_ingredients ri JOIN ingredients i ON i.id = ri.ingredient_id
               WHERE (ri.recipe_id, ri.position) IN (SELECT * FROM unnest(%s::int[], %s::int[]))""",
            ([key[0] for key in picked], [key[1] for key in picked]),
        ).fetchall()
    names = {(recipe_id, position): (name, canonical) for recipe_id, position, name, canonical in found}
    rows = sheet_rows(picked, names)
    SHEET_FILE.parent.mkdir(parents=True, exist_ok=True)
    with SHEET_FILE.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=SHEET_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {len(rows)} lines from {len(keys)} to {SHEET_FILE}")


def run_score() -> None:
    summary = summarize(read_checks(SHEET_FILE))
    RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_FILE.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"{summary['correct']} of {summary['lines']} correct ({summary['share_correct']:.1%}), "
          f"target {TARGET:.0%} {'met' if summary['target_met'] else 'not met'}; saved {RESULTS_FILE}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["sample", "score"])
    args = parser.parse_args()
    run_sample() if args.command == "sample" else run_score()


if __name__ == "__main__":
    main()
