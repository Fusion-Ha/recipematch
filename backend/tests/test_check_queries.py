import importlib.util
import json

from recipematch.config import REPO_ROOT

spec = importlib.util.spec_from_file_location("check_queries", REPO_ROOT / "eval" / "check_queries.py")
check_queries = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_queries)


def line(**overrides):
    query = {"id": 6, "ingredients": ["chicken breast", "rice"], "max_minutes": 30, "allergens": ["milk"]}
    return json.dumps({**query, **overrides})


def problems(*lines):
    return check_queries.check_queries(list(lines))


def test_a_good_file_has_no_problems():
    assert problems(line(), line(id=7, max_minutes=45)) == []


def test_invalid_json_and_missing_fields():
    assert "not valid JSON" in problems("{oops")[0]
    assert "missing field(s) allergens" in problems('{"id": 1, "ingredients": ["a"], "max_minutes": 5}')[0]


def test_ids_must_be_1_to_50_and_unique():
    assert "id 51" in problems(line(id=51))[0]
    assert "already used on line 1" in problems(line(), line())[0]


def test_unknown_allergen_and_bad_time():
    assert "unknown allergen" in problems(line(allergens=["bananas"]))[0]
    assert "max_minutes" in problems(line(max_minutes=0))[0]
    assert "max_minutes" in problems(line(max_minutes=2.5))[0]
    assert "max_minutes" in problems(line(max_minutes=True))[0]


def test_duplicate_queries_are_found_even_with_another_id_or_order():
    same = line(id=8, ingredients=["rice", "chicken breast"])
    assert "same query as line 1" in problems(line(), same)[0]
