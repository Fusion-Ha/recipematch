import pytest

from recipematch.hard_filter import allowed_names, check_allergen_codes, safe_recipe_ids

LEXICON = {
    "butter": frozenset({"milk"}),
    "flour": frozenset({"gluten"}),
    "egg": frozenset({"eggs"}),
    "salt": frozenset(),
    "sugar": frozenset(),
}

# id, listed minutes, time valid, canonical ingredient names ("mystery sauce" is not in LEXICON)
RECIPES = [
    (1, 10, True, ["flour", "salt", "sugar"]),
    (2, 30, True, ["butter", "sugar"]),
    (3, 20, True, ["salt", "mystery sauce"]),
    (4, 0, False, ["salt"]),
    (5, 15, True, ["egg", "salt"]),
    (6, 45, True, ["salt"]),
]


@pytest.fixture
def recipes(db):
    names = sorted({name for *_, ingredients in RECIPES for name in ingredients})
    ids = {name: number for number, name in enumerate(names, start=1)}
    for name, number in ids.items():
        db.execute("INSERT INTO ingredients (id, name, canonical) VALUES (%s, %s, %s)", (number, name, name))
    for recipe_id, minutes, valid, ingredients in RECIPES:
        db.execute(
            "INSERT INTO recipes (id, name, minutes, time_valid, steps) VALUES (%s, %s, %s, %s, '[]')",
            (recipe_id, f"recipe {recipe_id}", minutes, valid),
        )
        for position, name in enumerate(ingredients, start=1):
            db.execute("INSERT INTO recipe_ingredients VALUES (%s, %s, %s)", (recipe_id, position, ids[name]))
    return db


def test_time_limit_is_inclusive_and_invalid_times_are_excluded(recipes):
    assert safe_recipe_ids(recipes, 20, (), LEXICON) == {1, 3, 5}
    assert safe_recipe_ids(recipes, 30, (), LEXICON) == {1, 2, 3, 5}


def test_estimated_time_above_the_limit_excludes_a_recipe(recipes):
    recipes.execute("UPDATE recipes SET estimated_minutes = 40, effective_minutes = 40 WHERE id = 1")
    assert 1 not in safe_recipe_ids(recipes, 30, (), LEXICON)
    assert 1 in safe_recipe_ids(recipes, 40, (), LEXICON)


def test_recipe_with_a_declared_allergen_is_excluded(recipes):
    assert 2 not in safe_recipe_ids(recipes, 60, {"milk"}, LEXICON)
    assert 2 in safe_recipe_ids(recipes, 60, {"eggs"}, LEXICON)


def test_unknown_ingredient_is_unsafe_only_when_an_allergen_is_declared(recipes):
    assert 3 in safe_recipe_ids(recipes, 60, (), LEXICON)
    assert 3 not in safe_recipe_ids(recipes, 60, {"lupin"}, LEXICON)


def test_several_declared_allergens(recipes):
    assert safe_recipe_ids(recipes, 60, {"milk"}, LEXICON) == {1, 5, 6}
    assert safe_recipe_ids(recipes, 60, {"gluten", "eggs"}, LEXICON) == {2, 6}


def test_ingredient_without_a_canonical_name_is_unknown(recipes):
    recipes.execute("INSERT INTO ingredients (id, name, canonical) VALUES (99, 'new spelling', NULL)")
    recipes.execute("INSERT INTO recipe_ingredients VALUES (6, 2, 99)")
    assert 6 in safe_recipe_ids(recipes, 60, (), LEXICON)
    assert 6 not in safe_recipe_ids(recipes, 60, {"milk"}, LEXICON)


def test_invalid_input_is_rejected(recipes):
    with pytest.raises(ValueError, match="unknown allergen groups"):
        safe_recipe_ids(recipes, 60, {"dairy"}, LEXICON)
    with pytest.raises(ValueError, match="at least 1"):
        safe_recipe_ids(recipes, 0, (), LEXICON)


def test_allowed_names_leaves_out_declared_allergens_and_unknown_names():
    assert allowed_names(LEXICON, frozenset({"milk"})) == {"flour", "egg", "salt", "sugar"}
    assert allowed_names(LEXICON, frozenset({"milk", "gluten"})) == {"egg", "salt", "sugar"}


def test_check_allergen_codes_accepts_the_14_groups():
    assert check_allergen_codes(["milk", "sesame-seeds"]) == {"milk", "sesame-seeds"}
    with pytest.raises(ValueError):
        check_allergen_codes(["en:milk"])
