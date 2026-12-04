"""Tests for eval/safety_eval.py: the query generator and the independent rule checker."""

import importlib.util

from recipematch.config import REPO_ROOT

spec = importlib.util.spec_from_file_location("safety_eval", REPO_ROOT / "eval" / "safety_eval.py")
safety_eval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(safety_eval)

NAMES = [f"ingredient {n}" for n in range(30)]
GROUPS = ["eggs", "gluten", "milk", "nuts", "peanuts"]
ALLERGEN_LIST = {"butter": {"milk"}, "flour": {"gluten"}, "salt": set(), "sugar": set()}


def query(max_minutes=30, allergens=()):
    return {"id": 1, "ingredients": ["salt"], "max_minutes": max_minutes, "allergens": list(allergens)}


def facts(minutes=20, estimated=None, valid=True, ingredients=("salt", "sugar")):
    return {"time_valid": valid, "minutes": minutes, "estimated": estimated, "ingredients": list(ingredients)}


def test_queries_are_the_same_for_the_same_seed_and_within_the_ranges():
    queries = safety_eval.make_queries(NAMES, GROUPS)
    assert queries == safety_eval.make_queries(NAMES, GROUPS)
    assert len(queries) == 200
    for q in queries:
        assert 2 <= len(q["ingredients"]) <= 8 and len(set(q["ingredients"])) == len(q["ingredients"])
        assert q["max_minutes"] in safety_eval.TIME_LIMITS
        assert 0 <= len(q["allergens"]) <= 3 and set(q["allergens"]) <= set(GROUPS)


def test_read_allergen_list(tmp_path):
    path = tmp_path / "allergens.csv"
    path.write_text("canonical,allergens\nButter,milk\nsoy sauce,gluten;soybeans\nsalt,none\n", encoding="utf-8")
    assert safety_eval.read_allergen_list(path) == {
        "butter": {"milk"},
        "soy sauce": {"gluten", "soybeans"},
        "salt": set(),
    }


def test_a_recipe_that_keeps_every_rule_has_no_violations():
    assert safety_eval.violations(query(30, ["milk"]), facts(20, 25), ALLERGEN_LIST) == []


def test_time_violations():
    assert safety_eval.violations(query(30), facts(40), ALLERGEN_LIST)
    assert safety_eval.violations(query(30), facts(20, estimated=45), ALLERGEN_LIST)  # the estimate counts
    assert safety_eval.violations(query(30), facts(20, valid=False), ALLERGEN_LIST)
    assert safety_eval.violations(query(30), facts(30), ALLERGEN_LIST) == []  # the limit itself is allowed


def test_allergen_violations():
    with_butter = facts(ingredients=["salt", "butter"])
    assert safety_eval.violations(query(allergens=["milk"]), with_butter, ALLERGEN_LIST)
    assert safety_eval.violations(query(allergens=["eggs"]), with_butter, ALLERGEN_LIST) == []


def test_unknown_ingredients_count_only_when_an_allergen_is_declared():
    unknown = facts(ingredients=["salt", "mystery sauce", None])
    assert len(safety_eval.violations(query(allergens=["eggs"]), unknown, ALLERGEN_LIST)) == 2
    assert safety_eval.violations(query(), unknown, ALLERGEN_LIST) == []


def test_check_counts_results_and_records_every_violation(db):
    db.execute("INSERT INTO ingredients (id, name, canonical) VALUES (1, 'salt', 'salt'), (2, 'butter', 'butter')")
    for recipe_id, minutes, ingredient in [(1, 10, 1), (2, 50, 1), (3, 10, 2)]:
        db.execute(
            "INSERT INTO recipes (id, name, minutes, time_valid, steps) VALUES (%s, 'r', %s, true, '[]')",
            (recipe_id, minutes),
        )
        db.execute("INSERT INTO recipe_ingredients VALUES (%s, 1, %s)", (recipe_id, ingredient))

    def fake_recommend(conn, ingredients, max_minutes, allergens, k, method):
        return [{"id": 1}, {"id": 2}, {"id": 3}] if ingredients else []

    queries = [
        {"id": 1, "ingredients": ["salt"], "max_minutes": 30, "allergens": ["milk"]},
        {"id": 2, "ingredients": [], "max_minutes": 30, "allergens": []},
    ]
    result = safety_eval.check(db, queries, ALLERGEN_LIST, fake_recommend, "semantic")
    assert result["results_checked"] == 3
    assert result["queries_without_results"] == 1
    assert result["violations"] == 2
    assert [(case["query"], case["recipe_id"]) for case in result["cases"]] == [(1, 2), (1, 3)]
