import json
import math

import pandas as pd

from recipematch.ingest import clean_recipes, is_time_valid, parse_list


def test_parse_list_reads_python_literal_lists():
    assert parse_list("['winter squash', ' honey ', '']") == ["winter squash", "honey"]


def test_parse_list_rejects_values_that_are_not_lists():
    assert parse_list(math.nan) is None
    assert parse_list("not a list [") is None
    assert parse_list("'just a string'") is None


def test_time_validity_rules():
    assert is_time_valid(30)
    assert is_time_valid(1440)
    assert not is_time_valid(0)
    assert not is_time_valid(1441)
    assert not is_time_valid(2147483647)
    assert not is_time_valid(math.nan)


def make_frame(rows):
    columns = ["name", "id", "minutes", "steps", "ingredients"]
    return pd.DataFrame(rows, columns=columns)


def test_clean_recipes_applies_the_rules():
    df = make_frame(
        [
            ["quick omelette", 1, 10, "['beat eggs', 'cook']", "['eggs', 'butter']"],
            [math.nan, 2, 20, "['mix']", "['flour']"],
            ["no ingredients", 3, 15, "['wait']", "[]"],
            ["zero minutes", 4, 0, "[]", "['eggs']"],
            ["unknown time", 5, math.nan, "[]", "['eggs']"],
        ]
    )
    result = clean_recipes(df)

    assert result.report == {
        "rows_read": 5,
        "dropped_no_name": 1,
        "dropped_no_ingredients": 1,
        "recipes_loaded": 3,
        "invalid_time": 2,
        "distinct_ingredients": 2,
        "recipe_ingredient_rows": 4,
    }
    assert [r[0] for r in result.recipes] == [1, 4, 5]
    assert [r[3] for r in result.recipes] == [True, False, False]
    assert result.recipes[2][2] is None
    assert json.loads(result.recipes[0][4]) == ["beat eggs", "cook"]


def test_ingredient_ids_are_shared_and_deterministic():
    df = make_frame(
        [
            ["a", 1, 10, "[]", "['eggs', 'butter']"],
            ["b", 2, 10, "[]", "['butter']"],
        ]
    )
    result = clean_recipes(df)

    assert result.ingredients == [(1, "butter"), (2, "eggs")]
    assert result.recipe_ingredients == [(1, 1, 2), (1, 2, 1), (2, 1, 1)]
