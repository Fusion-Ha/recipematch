"""Normalize ingredient names. The same function is used for recipe ingredients and user input.

Run from the backend folder, after the ingest:
    uv run python -m recipematch.normalize
fills ingredients.canonical for every ingredient. With --check-list FILE it also writes the
500 most common canonical names with their original spellings, for checking the synonym
list by hand.

Steps: lowercase; drop text in brackets and after the first comma ("lemon, juice of" ->
"lemon"); drop amounts, units, sizes and preparation words; make the last word singular with
spaCy's English lemmatizer; finally replace the name using the checked synonym list
(data/lexicon/synonyms.csv, columns variant,canonical). Synonyms match whole names only, so
"chicken broth" never becomes "chicken". A variant is either a normalized name ("scallion")
or an original spelling that the rules above would merge wrongly ("fresh coriander").
"""

from __future__ import annotations

import argparse
import csv
import re
from functools import lru_cache
from pathlib import Path

import psycopg
import spacy

from recipematch.config import load_settings
from recipematch.db import connect

CHECK_LIST_SIZE = 500
SYNONYMS_FILE = "synonyms.csv"

# Units and containers, removed only right after an amount ("2 cups flour" -> "flour"), so that
# names such as "gram flour" (chickpea flour) and "clove oil" keep their first word.
UNITS = {
    "cup", "cups", "c", "tablespoon", "tablespoons", "tbsp", "tbs", "tbl", "teaspoon",
    "teaspoons", "tsp", "ounce", "ounces", "oz", "fl", "fluid", "pound", "pounds", "lb", "lbs",
    "gram", "grams", "g", "kilogram", "kilograms", "kg", "milliliter", "milliliters", "ml",
    "liter", "liters", "litre", "litres", "l", "pint", "pints", "quart", "quarts", "gallon",
    "gallons", "pinch", "pinches", "dash", "dashes", "can", "cans", "package", "packages",
    "pkg", "packet", "packets", "jar", "jars", "bottle", "bottles", "container", "containers",
    "box", "boxes", "bag", "bags", "envelope", "envelopes", "slice", "slices", "bunch",
    "bunches", "handful", "clove", "cloves",
}
# Words that count as an amount besides numbers: "a pinch of salt", "an egg".
ARTICLES = {"a", "an"}
# Removed at the start even without an amount: "head of cabbage", "of fresh mint" (Food.com).
ALWAYS_LEADING = {"of", "head", "heads"}
# Words that describe size or preparation, not which ingredient it is.
PREPARATION_WORDS = {
    "beaten", "chopped", "diced", "minced", "sliced", "grated", "shredded", "melted",
    "softened", "peeled", "cubed", "halved", "quartered", "trimmed", "rinsed", "drained",
    "sifted", "crushed", "divided", "packed", "optional", "finely", "coarsely", "roughly",
    "thinly", "freshly", "lightly", "fresh", "large", "medium", "small", "jumbo",
}
PHRASES = re.compile(r"\bextra[- ]large\b|\bto taste\b")
BRACKETS = re.compile(r"\([^)]*\)|\[[^\]]*\]")
SIZES = re.compile(r"\b\d+(?:\.\d+)?\s*-?\s*(?:inch(?:es)?\b|in\.|\")")
AMOUNT = re.compile(r"^[\d½¼¾⅓⅔⅛]+(?:[./-][\d½¼¾⅓⅔⅛]+)*$")


def clean(text: str) -> str:
    """Lowercase and remove brackets, amounts, units, sizes and preparation words."""
    text = BRACKETS.sub(" ", text.lower()).split(",")[0]
    text = PHRASES.sub(" ", SIZES.sub(" ", text))
    words = text.split()
    after_amount = False
    # The last word is never removed: "2 cloves" -> "cloves", "jar" -> "jar".
    while len(words) > 1:
        word = words[0].rstrip(".")
        if AMOUNT.match(word) or word in ARTICLES:
            after_amount = True
        elif not (word in ALWAYS_LEADING or (after_amount and word in UNITS)):
            break
        words.pop(0)
    return " ".join(word for word in words if word not in PREPARATION_WORDS)


@lru_cache(maxsize=1)
def _spacy() -> tuple[spacy.language.Language, spacy.pipeline.Lemmatizer, set[str], set[str]]:
    """spaCy's tokenizer and English lemmatizer, with its lists of known nouns and irregular plurals."""
    nlp = spacy.load("en_core_web_sm", exclude=["tok2vec", "tagger", "parser", "attribute_ruler", "ner"])
    lemmatizer = nlp.get_pipe("lemmatizer")
    known_nouns = set(lemmatizer.lookups.get_table("lemma_index")["noun"])
    irregular_plurals = set(lemmatizer.lookups.get_table("lemma_exc")["noun"])
    return nlp, lemmatizer, known_nouns, irregular_plurals


def singular(text: str) -> str:
    """Make the last word, which names the ingredient, singular: "garlic cloves" -> "garlic clove".

    Only a word ending in "s" counts as plural (spaCy's irregular plurals would turn "cola"
    into "colon"). The word is treated as a noun, because part-of-speech tags are unreliable
    on short phrases, and is changed only when the result is a known English noun or an
    irregular plural, so "asparagus" and "molasses" stay as they are.
    """
    nlp, lemmatizer, known_nouns, irregular_plurals = _spacy()
    doc = nlp.make_doc(text)
    if not len(doc) or not doc[-1].text.isalpha() or not doc[-1].text.endswith("s"):
        return text
    last = doc[-1]
    last.pos_ = "NOUN"
    form = lemmatizer.rule_lemmatize(last)[0]
    if form != last.text and (form in known_nouns or last.text in irregular_plurals):
        return text[: last.idx] + form + text[last.idx + len(last.text):]
    return text


def load_synonyms(path: Path) -> dict[str, str]:
    """Read variant -> canonical pairs. A variant may appear once and may not be a canonical name."""
    synonyms: dict[str, str] = {}
    with path.open(newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            variant, canonical = row["variant"].strip().lower(), row["canonical"].strip().lower()
            if not variant or not canonical:
                continue
            if synonyms.get(variant, canonical) != canonical:
                raise ValueError(f"{path.name}: '{variant}' has two canonical names")
            synonyms[variant] = canonical
    chained = sorted(set(synonyms) & set(synonyms.values()))
    if chained:
        raise ValueError(f"{path.name}: these names are both a variant and a canonical name: {chained}")
    return synonyms


@lru_cache(maxsize=1)
def default_synonyms() -> dict[str, str]:
    """The synonym list in data/lexicon; empty until the hand-checked file is added."""
    path = load_settings().lexicon_dir / SYNONYMS_FILE
    return load_synonyms(path) if path.is_file() else {}


def normalize(text: str, synonyms: dict[str, str] | None = None) -> str:
    """Normalize one ingredient name, e.g. "2 large eggs, beaten" -> "egg"."""
    synonyms = default_synonyms() if synonyms is None else synonyms
    original = " ".join(text.lower().split())
    # A synonym for the original spelling corrects a wrong merge ("fresh coriander" is cilantro,
    # but the cleaning rules alone would make it "coriander").
    if original in synonyms:
        return synonyms[original]
    # If cleaning removes every word (e.g. the Food.com ingredient "fresh"), keep the text.
    name = singular(clean(text)) or original
    return synonyms.get(name, name)


def normalize_many(texts: list[str], synonyms: dict[str, str] | None = None) -> list[str]:
    """Normalize several names with the same synonym list."""
    synonyms = default_synonyms() if synonyms is None else synonyms
    return [normalize(text, synonyms) for text in texts]


def fill_canonical(conn: psycopg.Connection) -> int:
    """Set ingredients.canonical for every ingredient; returns the number of canonical names."""
    rows = conn.execute("SELECT id, name FROM ingredients ORDER BY id").fetchall()
    canonical = normalize_many([name for _, name in rows])
    with conn.transaction(), conn.cursor() as cur:
        cur.executemany(
            "UPDATE ingredients SET canonical = %s WHERE id = %s",
            [(name, ingredient_id) for (ingredient_id, _), name in zip(rows, canonical)],
        )
    return len(set(canonical))


def check_list(rows: list[tuple[str, int, str, int]]) -> list[list[object]]:
    """Group (canonical, recipes, spelling, recipes with that spelling) rows into one row per
    canonical name: rank, canonical, recipes, spellings. Rows must be sorted by rank."""
    table: list[list[object]] = []
    for canonical, recipes, spelling, spelling_recipes in rows:
        if not table or table[-1][1] != canonical:
            table.append([len(table) + 1, canonical, recipes, []])
        table[-1][3].append(f"{spelling} ({spelling_recipes:,})")
    return [[rank, canonical, recipes, "; ".join(spellings)] for rank, canonical, recipes, spellings in table]


def fetch_check_list(conn: psycopg.Connection, size: int = CHECK_LIST_SIZE) -> list[list[object]]:
    """The most common canonical names by number of recipes, with their original spellings."""
    rows = conn.execute(
        """
        WITH top AS (
            SELECT i.canonical, COUNT(DISTINCT ri.recipe_id) AS recipes
            FROM ingredients i JOIN recipe_ingredients ri ON ri.ingredient_id = i.id
            GROUP BY i.canonical
            ORDER BY recipes DESC, i.canonical
            LIMIT %s
        ), spellings AS (
            SELECT i.canonical, i.name, COUNT(DISTINCT ri.recipe_id) AS recipes
            FROM ingredients i JOIN recipe_ingredients ri ON ri.ingredient_id = i.id
            WHERE i.canonical IN (SELECT canonical FROM top)
            GROUP BY i.canonical, i.name
        )
        SELECT top.canonical, top.recipes, spellings.name, spellings.recipes
        FROM top JOIN spellings USING (canonical)
        ORDER BY top.recipes DESC, top.canonical, spellings.recipes DESC, spellings.name
        """,
        (size,),
    ).fetchall()
    return check_list(rows)


def write_check_list(table: list[list[object]], path: Path) -> None:
    """Write the check list as CSV (UTF-8 with BOM so that Excel shows accents correctly).
    The last two columns are filled in by hand during the synonym check."""
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(["rank", "canonical", "recipes", "spellings", "same_as", "wrong_spellings"])
        writer.writerows(row + ["", ""] for row in table)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Fill ingredients.canonical with normalized names.")
    parser.add_argument(
        "--check-list",
        type=Path,
        metavar="FILE",
        help=f"also write the {CHECK_LIST_SIZE} most common canonical names to this CSV file",
    )
    args = parser.parse_args(argv)
    with connect() as conn:
        canonical_names = fill_canonical(conn)
        print(f"synonyms applied: {len(default_synonyms()):,}")
        print(f"canonical names: {canonical_names:,}")
        if args.check_list:
            table = fetch_check_list(conn)
            write_check_list(table, args.check_list)
            print(f"check list: {len(table)} names written to {args.check_list}")


if __name__ == "__main__":
    main()
