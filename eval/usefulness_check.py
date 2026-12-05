"""Usefulness check: do people actually want to cook the top 5 recipes?

Run from the backend folder, after the index is built (README step 7):
    uv run python ../eval/usefulness_check.py run
    uv run python ../eval/usefulness_check.py summarize

run        One session with one participant: ask for a participant number (no names), the
           ingredients they really have, their time limit and allergens, show the top 5 and ask
           "Would you actually cook this? (y/n)" for each (and a short reason for n). One row
           per recipe is appended to eval/usefulness/answers.csv.
summarize  Share of "yes" overall and per participant and the reasons given for "no", saved to
           eval/results/usefulness.json.

Read the question aloud exactly as written, do not explain or defend the results, and type the
participant's reason in their own words.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date
from pathlib import Path

from recipematch.allergens import ALLERGEN_GROUPS
from recipematch.config import REPO_ROOT
from recipematch.metrics import summarize_usefulness

ANSWERS_FILE = REPO_ROOT / "eval" / "usefulness" / "answers.csv"
RESULTS_FILE = REPO_ROOT / "eval" / "results" / "usefulness.json"
COLUMNS = ["participant", "date", "ingredients", "max_minutes", "allergens", "rank",
           "recipe_id", "name", "answer", "reason"]
QUESTION = "Would you actually cook this? (y/n) "


def parse_allergen_choice(text: str, codes: list[str]) -> list[str]:
    """Allergen codes for a comma-separated list of numbers from the numbered list; blank means
    none. Raises ValueError for anything that is not a number on the list."""
    chosen = []
    for part in text.replace(" ", "").split(","):
        if not part:
            continue
        if not part.isdigit() or not 1 <= int(part) <= len(codes):
            raise ValueError(f"{part!r} is not a number from 1 to {len(codes)}")
        code = codes[int(part) - 1]
        if code not in chosen:
            chosen.append(code)
    return chosen


def ask(prompt: str, check) -> object:
    """Keep asking until check(answer) returns a value; check raises ValueError to ask again."""
    while True:
        try:
            return check(input(prompt).strip())
        except ValueError as error:
            print(f"  {error}")


def ask_yes_no(prompt: str) -> bool:
    def check(text: str) -> bool:
        if text.lower() not in {"y", "n"}:
            raise ValueError("please answer y or n")
        return text.lower() == "y"

    return ask(prompt, check)


def append_rows(path: Path, rows: list[dict]) -> None:
    """Append rows to the answers file, writing the header when the file is new."""
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS)
        if is_new:
            writer.writeheader()
        writer.writerows(rows)


def run_session() -> None:
    from recipematch.db import connect
    from recipematch.rank import recommend

    def participant_number(text: str) -> str:
        if not text.isdigit():
            raise ValueError("enter a number, not a name")
        return text

    def positive_int(text: str) -> int:
        if not text.isdigit() or int(text) < 1:
            raise ValueError("enter a whole number of minutes, 1 or more")
        return int(text)

    def ingredient_list(text: str) -> list[str]:
        names = [part.strip() for part in text.split(",") if part.strip()]
        if not names:
            raise ValueError("enter at least one ingredient")
        return names

    participant = ask("Participant number (no names): ", participant_number)
    ingredients = ask("Ingredients you have (comma-separated): ", ingredient_list)
    max_minutes = ask("Maximum time in minutes: ", positive_int)
    codes = list(ALLERGEN_GROUPS)
    for number, code in enumerate(codes, start=1):
        print(f"  {number:2}. {ALLERGEN_GROUPS[code]} ({code})")
    allergens = ask("Allergies, as numbers separated by commas (blank for none): ",
                    lambda text: parse_allergen_choice(text, codes))

    with connect() as conn:
        results = recommend(conn, ingredients, max_minutes, allergens, k=5)
    if not results:
        print("No recipe passes the time and allergen rules for this person.")
        return
    rows = []
    for rank, recipe in enumerate(results, start=1):
        print(f"\n{rank}. {recipe['name']} ({recipe['minutes']} minutes)")
        print(f"   You have: {', '.join(recipe['used']) or 'none of the listed ingredients'}")
        print(f"   You need: {', '.join(recipe['missing']) or 'nothing else'}")
        cook = ask_yes_no(QUESTION)
        reason = "" if cook else input("   Why not? (a few words) ").strip()
        rows.append({
            "participant": participant, "date": date.today().isoformat(),
            "ingredients": "; ".join(ingredients), "max_minutes": max_minutes,
            "allergens": ";".join(allergens), "rank": rank, "recipe_id": recipe["id"],
            "name": recipe["name"], "answer": "y" if cook else "n", "reason": reason,
        })
    append_rows(ANSWERS_FILE, rows)
    print(f"\nSaved {len(rows)} answers to {ANSWERS_FILE}")


def run_summary() -> None:
    if not ANSWERS_FILE.is_file():
        sys.exit(f"error: no answers yet in {ANSWERS_FILE}; run at least one session first")
    summary = summarize_usefulness(ANSWERS_FILE)
    RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_FILE.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"{summary['participants']} participants, {summary['answers']} answers, "
          f"{summary['yes_share']:.0%} yes; wrote {RESULTS_FILE}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["run", "summarize"])
    args = parser.parse_args()
    run_session() if args.command == "run" else run_summary()


if __name__ == "__main__":
    main()
