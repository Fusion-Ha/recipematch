"""The 14 major allergen groups and the checked allergen list for ingredients.

data/lexicon/allergen_lexicon.csv has one row per checked canonical ingredient name, with all
the allergen groups it contains, or "none":

    canonical,allergens
    butter,milk
    soy sauce,gluten;soybeans
    salt,none

A canonical name that is not in the file has unknown allergen status; the hard filter treats
it as unsafe whenever the user declares any allergen.

Run from the backend folder, after the normalize step:
    uv run python -m recipematch.allergens --check-list FILE
writes the 500 most common canonical names with the groups suggested by the Open Food Facts
allergens taxonomy (data/raw/openfoodfacts/allergens.txt) and their status in the checked
list, and prints how many recipes have a known status for every ingredient.
"""

from __future__ import annotations

import argparse
import csv
import re
from functools import lru_cache
from pathlib import Path

import psycopg

from recipematch.config import load_settings
from recipematch.db import connect
from recipematch.normalize import CHECK_LIST_SIZE, normalize

# The 14 major allergen groups. The codes are the Open Food Facts taxonomy ids without "en:".
ALLERGEN_GROUPS = {
    "gluten": "Cereals containing gluten",
    "crustaceans": "Crustaceans",
    "eggs": "Eggs",
    "fish": "Fish",
    "peanuts": "Peanuts",
    "soybeans": "Soybeans",
    "milk": "Milk",
    "nuts": "Tree nuts",
    "celery": "Celery",
    "mustard": "Mustard",
    "sesame-seeds": "Sesame seeds",
    "sulphur-dioxide-and-sulphites": "Sulphur dioxide and sulphites",
    "lupin": "Lupin",
    "molluscs": "Molluscs",
}
NONE = "none"
LEXICON_FILE = "allergen_lexicon.csv"
TAXONOMY_FILE = Path("openfoodfacts") / "allergens.txt"


def parse_allergens(value: str) -> frozenset[str]:
    """Parse "milk;eggs" or "none" into a set of group codes (empty for "none")."""
    codes = [code.strip() for code in value.strip().lower().split(";") if code.strip()]
    if codes == [NONE]:
        return frozenset()
    unknown = [code for code in codes if code not in ALLERGEN_GROUPS]
    if not codes or unknown:
        raise ValueError(f"not allergen groups: {value!r}")
    return frozenset(codes)


def load_lexicon(path: Path) -> dict[str, frozenset[str]]:
    """Read the checked allergen list: canonical name -> allergen groups (empty set = none)."""
    lexicon: dict[str, frozenset[str]] = {}
    with path.open(newline="", encoding="utf-8") as file:
        for line, row in enumerate(csv.DictReader(file), start=2):
            name = row["canonical"].strip().lower()
            if not name:
                raise ValueError(f"{path.name} line {line}: empty canonical name")
            if name in lexicon:
                raise ValueError(f"{path.name} line {line}: '{name}' appears twice")
            try:
                lexicon[name] = parse_allergens(row["allergens"])
            except ValueError as error:
                raise ValueError(f"{path.name} line {line}: {error}") from None
    return lexicon


@lru_cache(maxsize=1)
def default_lexicon() -> dict[str, frozenset[str]]:
    """The checked allergen list in data/lexicon."""
    return load_lexicon(load_settings().lexicon_dir / LEXICON_FILE)


def load_taxonomy(path: Path) -> dict[str, list[str]]:
    """English names and synonyms of the 14 groups from the Open Food Facts allergens taxonomy,
    normalized like ingredient names ("egg whites" -> "egg white").

    In the taxonomy file, each entry is a block of lines; its "en:" line lists the English name
    first (which gives the id, e.g. "sesame seeds" -> "sesame-seeds") and then the synonyms.
    """
    taxonomy: dict[str, list[str]] = {}
    for block in re.split(r"\n\s*\n", path.read_text(encoding="utf-8")):
        for line in block.splitlines():
            if line.startswith("en:"):
                names = [name.strip().lower() for name in line[3:].split(",") if name.strip()]
                code = names[0].replace(" ", "-")
                if code in ALLERGEN_GROUPS:
                    taxonomy[code] = [normalize(name, {}) for name in names]
    missing = sorted(set(ALLERGEN_GROUPS) - set(taxonomy))
    if missing:
        raise ValueError(f"{path.name}: groups not found in the taxonomy: {missing}")
    return taxonomy


def suggest(canonical: str, taxonomy: dict[str, list[str]]) -> list[str]:
    """Groups whose taxonomy name or synonym appears as whole words in the canonical name.

    Only a starting point for the check by hand: it misses "flour" (gluten) and wrongly
    suggests milk for "peanut butter".
    """
    words = f" {canonical} "
    return sorted(code for code, names in taxonomy.items() if any(f" {name} " in words for name in names))


def check_list_rows(conn: psycopg.Connection, size: int = CHECK_LIST_SIZE) -> list[tuple[str, int]]:
    """The most common canonical names with their number of recipes."""
    return conn.execute(
        """
        SELECT i.canonical, COUNT(DISTINCT ri.recipe_id) AS recipes
        FROM ingredients i JOIN recipe_ingredients ri ON ri.ingredient_id = i.id
        GROUP BY i.canonical
        ORDER BY recipes DESC, i.canonical
        LIMIT %s
        """,
        (size,),
    ).fetchall()


def recipes_with_known_status(conn: psycopg.Connection, lexicon: dict[str, frozenset[str]]) -> tuple[int, int]:
    """(recipes whose every ingredient is in the checked list, all recipes)."""
    known, total = conn.execute(
        """
        SELECT COUNT(*) FILTER (WHERE NOT EXISTS (
                   SELECT 1 FROM recipe_ingredients ri JOIN ingredients i ON i.id = ri.ingredient_id
                   WHERE ri.recipe_id = r.id AND NOT (i.canonical = ANY(%s)))),
               COUNT(*)
        FROM recipes r
        """,
        (sorted(lexicon),),
    ).fetchone()
    return known, total


def write_check_list(
    rows: list[tuple[str, int]],
    taxonomy: dict[str, list[str]],
    lexicon: dict[str, frozenset[str]],
    path: Path,
) -> None:
    """Write rank, canonical, recipes, suggested groups and the checked status (empty = unknown)."""
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(["rank", "canonical", "recipes", "suggested", "allergens"])
        for rank, (canonical, recipes) in enumerate(rows, start=1):
            status = lexicon.get(canonical)
            checked = "" if status is None else (";".join(sorted(status)) or NONE)
            writer.writerow([rank, canonical, recipes, ";".join(suggest(canonical, taxonomy)), checked])


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Check the allergen list against the database.")
    parser.add_argument(
        "--check-list",
        type=Path,
        metavar="FILE",
        help=f"write the {CHECK_LIST_SIZE} most common canonical names with suggested and checked groups",
    )
    args = parser.parse_args(argv)
    lexicon = default_lexicon()
    with connect() as conn:
        known, total = recipes_with_known_status(conn, lexicon)
        print(f"checked ingredient names: {len(lexicon):,}")
        print(f"recipes with a known allergen status for every ingredient: {known:,} of {total:,}")
        if args.check_list:
            taxonomy = load_taxonomy(load_settings().raw_dir / TAXONOMY_FILE)
            rows = check_list_rows(conn)
            write_check_list(rows, taxonomy, lexicon, args.check_list)
            print(f"check list: {len(rows)} names written to {args.check_list}")


if __name__ == "__main__":
    main()
