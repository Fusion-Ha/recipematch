"""Format check of the hand-written test queries. It only reports problems; it never changes
the file and never suggests queries.

Run from the backend folder:
    uv run python ../eval/check_queries.py
    uv run python ../eval/check_queries.py path/to/other_queries.jsonl

Checked: every line is valid JSON with the fields id, ingredients, max_minutes and allergens;
ids are whole numbers from 1 to 50 and appear once; no two queries are identical; allergen
codes are among the 14 groups; time limits are positive whole numbers.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from recipematch.allergens import ALLERGEN_GROUPS
from recipematch.config import REPO_ROOT

DEFAULT_FILE = REPO_ROOT / "eval" / "queries" / "test_queries.jsonl"
FIELDS = ("id", "ingredients", "max_minutes", "allergens")
ID_RANGE = range(1, 51)


def is_whole_number(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def check_queries(lines: list[str]) -> list[str]:
    """Problems found in the lines of a queries file, as readable sentences (empty when fine)."""
    problems: list[str] = []
    seen_ids: dict[int, int] = {}
    seen_queries: dict[str, int] = {}
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            query = json.loads(line)
        except json.JSONDecodeError as error:
            problems.append(f"line {number}: not valid JSON ({error.msg})")
            continue
        if not isinstance(query, dict):
            problems.append(f"line {number}: not a JSON object")
            continue
        missing = [field for field in FIELDS if field not in query]
        if missing:
            problems.append(f"line {number}: missing field(s) {', '.join(missing)}")
            continue
        query_id = query["id"]
        if not is_whole_number(query_id) or query_id not in ID_RANGE:
            problems.append(f"line {number}: id {query_id!r} is not a whole number from 1 to 50")
        elif query_id in seen_ids:
            problems.append(f"line {number}: id {query_id} already used on line {seen_ids[query_id]}")
        else:
            seen_ids[query_id] = number
        ingredients = query["ingredients"]
        if not (
            isinstance(ingredients, list)
            and ingredients
            and all(isinstance(item, str) and item.strip() for item in ingredients)
        ):
            problems.append(f"line {number}: ingredients must be a non-empty list of non-empty strings")
        if not is_whole_number(query["max_minutes"]) or query["max_minutes"] < 1:
            problems.append(f"line {number}: max_minutes {query['max_minutes']!r} is not a positive whole number")
        allergens = query["allergens"]
        if not isinstance(allergens, list):
            problems.append(f"line {number}: allergens must be a list")
        else:
            unknown = [code for code in allergens if code not in ALLERGEN_GROUPS]
            if unknown:
                problems.append(f"line {number}: unknown allergen code(s) {unknown}")
        if isinstance(ingredients, list) and isinstance(allergens, list):
            key = json.dumps([sorted(map(str, ingredients)), query["max_minutes"], sorted(map(str, allergens))])
            if key in seen_queries:
                problems.append(f"line {number}: same query as line {seen_queries[key]}")
            else:
                seen_queries[key] = number
    return problems


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_FILE
    if not path.is_file():
        sys.exit(f"error: {path} does not exist")
    lines = path.read_text(encoding="utf-8").splitlines()
    problems = check_queries(lines)
    count = sum(1 for line in lines if line.strip())
    if problems:
        print("\n".join(problems))
        sys.exit(f"{len(problems)} problem(s) in {count} queries")
    print(f"{count} queries, no problems")


if __name__ == "__main__":
    main()
