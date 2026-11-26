import csv

import pytest

from recipematch.allergens import (
    ALLERGEN_GROUPS,
    default_lexicon,
    load_lexicon,
    load_taxonomy,
    parse_allergens,
    suggest,
    write_check_list,
)
from recipematch.normalize import normalize

TAXONOMY_SAMPLE = """# sample in the Open Food Facts taxonomy format
en: none, allergens-free

en: gluten, cereals containing gluten, wheat, oats
fr: gluten, blé

en: crustaceans, shrimp

en: eggs, egg, egg whites

en: fish, salmon

en: peanuts, peanut

en: soybeans, soy

en: milk, butter, cheese

en: nuts, almonds, walnuts

en: celery

en: mustard

en: sesame seeds, sesame

en: sulphur dioxide and sulphites, sulfites

en: lupin

en: molluscs, oysters

en: kiwi
"""


def test_there_are_14_groups():
    assert len(ALLERGEN_GROUPS) == 14


def test_parse_allergens():
    assert parse_allergens("milk; eggs") == {"milk", "eggs"}
    assert parse_allergens("none") == frozenset()
    for bad in ["", "dairy", "none;milk"]:
        with pytest.raises(ValueError):
            parse_allergens(bad)


def test_load_lexicon_reads_rows_and_reports_bad_lines(tmp_path):
    path = tmp_path / "lexicon.csv"
    path.write_text("canonical,allergens\nButter,milk\nsalt,none\n", encoding="utf-8")
    assert load_lexicon(path) == {"butter": {"milk"}, "salt": frozenset()}
    path.write_text("canonical,allergens\nsalt,none\nsalt,none\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 3: 'salt' appears twice"):
        load_lexicon(path)
    path.write_text("canonical,allergens\nbutter,dairy\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 2"):
        load_lexicon(path)


@pytest.mark.parametrize(
    ("text", "group"),
    [
        ("butter", "milk"),
        ("ghee", "milk"),
        ("pesto", "milk"),
        ("pesto", "nuts"),
        ("mayonnaise", "eggs"),
        ("soy sauce", "soybeans"),
        ("soy sauce", "gluten"),
        ("Worcestershire sauce", "fish"),
        ("fish sauce", "fish"),
        ("tahini", "sesame-seeds"),
        ("peanut oil", "peanuts"),
    ],
)
def test_the_committed_list_catches_hidden_allergens(text, group):
    assert group in default_lexicon()[normalize(text)]


def test_load_taxonomy_reads_the_14_groups_with_normalized_english_names(tmp_path):
    path = tmp_path / "allergens.txt"
    path.write_text(TAXONOMY_SAMPLE, encoding="utf-8")
    taxonomy = load_taxonomy(path)
    assert set(taxonomy) == set(ALLERGEN_GROUPS)
    assert "egg white" in taxonomy["eggs"]
    assert "almond" in taxonomy["nuts"]


def test_load_taxonomy_rejects_a_file_without_all_groups(tmp_path):
    path = tmp_path / "allergens.txt"
    path.write_text("en: milk, butter\n", encoding="utf-8")
    with pytest.raises(ValueError, match="groups not found"):
        load_taxonomy(path)


def test_suggest_matches_whole_words_only(tmp_path):
    path = tmp_path / "allergens.txt"
    path.write_text(TAXONOMY_SAMPLE, encoding="utf-8")
    taxonomy = load_taxonomy(path)
    assert suggest("soy sauce", taxonomy) == ["soybeans"]
    assert suggest("whole wheat flour", taxonomy) == ["gluten"]
    assert suggest("buckwheat", taxonomy) == []
    # Suggestions are only a starting point: this one needs the check by hand.
    assert suggest("peanut butter", taxonomy) == ["milk", "peanuts"]


def test_write_check_list_shows_suggested_and_checked_groups(tmp_path):
    taxonomy_path = tmp_path / "allergens.txt"
    taxonomy_path.write_text(TAXONOMY_SAMPLE, encoding="utf-8")
    path = tmp_path / "check.csv"
    lexicon = {"butter": frozenset({"milk"}), "salt": frozenset()}
    write_check_list([("salt", 9), ("butter", 5), ("ketchup", 3)], load_taxonomy(taxonomy_path), lexicon, path)
    with path.open(newline="", encoding="utf-8-sig") as file:
        rows = list(csv.reader(file))
    assert rows == [
        ["rank", "canonical", "recipes", "suggested", "allergens"],
        ["1", "salt", "9", "", "none"],
        ["2", "butter", "5", "milk", "milk"],
        ["3", "ketchup", "3", "", ""],
    ]
