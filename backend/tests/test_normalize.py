import csv

import pytest

from recipematch.config import load_settings
from recipematch.normalize import (
    SYNONYMS_FILE,
    check_list,
    load_synonyms,
    normalize,
    normalize_many,
    write_check_list,
)

NO_SYNONYMS: dict[str, str] = {}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2 large eggs, beaten", "egg"),
        ("eggs", "egg"),
        ("extra large eggs", "egg"),
        ("1 (15 ounce) can black beans, drained", "black bean"),
        ("1/2 cup all-purpose flour", "all-purpose flour"),
        ("½ tsp salt", "salt"),
        ("2-3 tablespoons olive oil", "olive oil"),
        ("a pinch of salt", "salt"),
        ("salt to taste", "salt"),
        ("  Olive   Oil ", "olive oil"),
        ("3 cloves garlic, minced", "garlic"),
        ("garlic cloves", "garlic clove"),
        ("lemon, juice of", "lemon"),
        ("head of cabbage", "cabbage"),
        ("of fresh mint", "mint"),
        ("8-inch flour tortillas", "flour tortilla"),
        ("bay leaves", "bay leaf"),
    ],
)
def test_normalize_examples(text, expected):
    assert normalize(text, NO_SYNONYMS) == expected


@pytest.mark.parametrize(
    "text",
    [
        "chicken broth",
        "peanut oil",
        "peanut butter",
        "coconut milk",
        "ground beef",
        "hard-boiled egg",
        "extra virgin olive oil",
        "gram flour",
        "clove oil",
        "half and half milk",
        "four cheese blend",
    ],
)
def test_does_not_merge_different_ingredients(text):
    assert normalize(text, NO_SYNONYMS) == text


def test_units_are_removed_only_after_an_amount():
    assert normalize("2 g flour", NO_SYNONYMS) == "flour"
    assert normalize("an egg", NO_SYNONYMS) == "egg"
    assert normalize("gram flour", NO_SYNONYMS) == "gram flour"


def test_the_spice_cloves_is_not_garlic():
    assert normalize("ground cloves", NO_SYNONYMS) == "ground clove"
    assert normalize("2 cloves", NO_SYNONYMS) == "clove"
    assert normalize("3 cloves garlic", NO_SYNONYMS) == "garlic"


@pytest.mark.parametrize(
    "text",
    ["asparagus", "hummus", "molasses", "couscous", "swiss cheese", "cola", "2% low-fat milk", "7-up"],
)
def test_keeps_words_that_only_look_plural_and_numbers_that_are_part_of_the_name(text):
    assert normalize(text, NO_SYNONYMS) == text


def test_recipe_ingredient_and_user_input_get_the_same_name():
    assert normalize("eggs", NO_SYNONYMS) == normalize("2 large eggs, beaten", NO_SYNONYMS)


def test_the_last_word_is_never_removed():
    assert normalize("jar", NO_SYNONYMS) == "jar"
    assert normalize("fresh", NO_SYNONYMS) == "fresh"


def test_synonyms_replace_whole_names_only():
    synonyms = {"scallion": "green onion"}
    assert normalize("3 scallions, sliced", synonyms) == "green onion"
    assert normalize("scallion oil", synonyms) == "scallion oil"


def test_a_synonym_for_an_original_spelling_corrects_a_wrong_merge():
    synonyms = {"fresh coriander": "cilantro"}
    assert normalize("Fresh  Coriander", synonyms) == "cilantro"
    assert normalize("coriander", synonyms) == "coriander"


def test_normalize_many_gives_the_same_names_as_normalize():
    texts = ["eggs", "garlic cloves", "lemon, juice of", "chicken broth"]
    assert normalize_many(texts, NO_SYNONYMS) == [normalize(t, NO_SYNONYMS) for t in texts]


def test_load_synonyms_reads_lowercased_pairs(tmp_path):
    path = tmp_path / "synonyms.csv"
    path.write_text("variant,canonical\n Scallion ,Green Onion\n,\n", encoding="utf-8")
    assert load_synonyms(path) == {"scallion": "green onion"}


def test_load_synonyms_rejects_two_canonical_names_for_one_variant(tmp_path):
    path = tmp_path / "synonyms.csv"
    path.write_text("variant,canonical\nscallion,green onion\nscallion,onion\n", encoding="utf-8")
    with pytest.raises(ValueError, match="two canonical names"):
        load_synonyms(path)


def test_load_synonyms_rejects_chains(tmp_path):
    path = tmp_path / "synonyms.csv"
    path.write_text("variant,canonical\nscallion,green onion\ngreen onion,onion\n", encoding="utf-8")
    with pytest.raises(ValueError, match="both a variant and a canonical name"):
        load_synonyms(path)


def test_the_committed_synonym_list_is_valid():
    synonyms = load_synonyms(load_settings().lexicon_dir / SYNONYMS_FILE)
    assert synonyms["garlic clove"] == "garlic"
    assert synonyms["fresh coriander"] == "cilantro"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("3 cloves garlic, minced", "garlic"),
        ("2 cups all-purpose flour", "flour"),
        ("scallions", "green onion"),
        ("Parmigiano-Reggiano cheese", "parmesan cheese"),
    ],
)
def test_the_committed_synonym_list_is_applied_to_user_input(text, expected):
    assert normalize(text) == expected


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("peanut butter", "butter"),
        ("margarine", "butter"),
        ("coconut milk", "milk"),
        ("soymilk", "milk"),
        ("gram flour", "flour"),
        ("almond extract", "vanilla"),
    ],
)
def test_the_committed_synonym_list_keeps_ingredients_with_different_allergens_apart(first, second):
    assert normalize(first) != normalize(second)


def test_check_list_has_one_row_per_canonical_name_with_its_spellings():
    rows = [
        ("egg", 50000, "eggs", 33761),
        ("egg", 50000, "egg", 17304),
        ("salt", 40000, "salt", 40000),
    ]
    assert check_list(rows) == [
        [1, "egg", 50000, "eggs (33,761); egg (17,304)"],
        [2, "salt", 40000, "salt (40,000)"],
    ]


def test_write_check_list_adds_columns_for_the_hand_check(tmp_path):
    path = tmp_path / "check.csv"
    write_check_list([[1, "egg", 50000, "eggs (33,761)"]], path)
    with path.open(newline="", encoding="utf-8-sig") as file:
        rows = list(csv.reader(file))
    assert rows == [
        ["rank", "canonical", "recipes", "spellings", "same_as", "wrong_spellings"],
        ["1", "egg", "50000", "eggs (33,761)", "", ""],
    ]
