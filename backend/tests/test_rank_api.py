"""Tests for recommend() (against a temporary database schema) and for the API."""

import pytest
from fastapi.testclient import TestClient

from recipematch import api, rank
from recipematch.rank import recommend, split_used_missing

# id, listed minutes, canonical ingredient names
RECIPES = [
    (1, 10, ["flour", "salt", "sugar"]),
    (2, 30, ["butter", "sugar"]),
    (3, 20, ["chicken", "rice", "salt"]),
    (4, 90, ["chicken", "rice", "onion"]),
]


@pytest.fixture
def recipes(db):
    names = sorted({name for *_, ingredients in RECIPES for name in ingredients})
    ids = {name: number for number, name in enumerate(names, start=1)}
    for name, number in ids.items():
        db.execute("INSERT INTO ingredients (id, name, canonical) VALUES (%s, %s, %s)", (number, name, name))
    for recipe_id, minutes, ingredients in RECIPES:
        db.execute(
            "INSERT INTO recipes (id, name, minutes, time_valid, steps, effective_minutes)"
            " VALUES (%s, %s, %s, true, '[]', %s)",
            (recipe_id, f"recipe {recipe_id}", minutes, minutes),
        )
        for position, name in enumerate(ingredients, start=1):
            db.execute("INSERT INTO recipe_ingredients VALUES (%s, %s, %s)", (recipe_id, position, ids[name]))
    return db


def everything_first(query, allowed, k):
    """A stand-in search that ignores the allowed ids on purpose: it returns every recipe, so
    the test shows that recommend() itself keeps only allowed recipes."""
    return [(4, 0.9), (3, 0.8), (2, 0.7), (1, 0.6)][:k]


def test_split_used_missing_keeps_order_and_drops_repeats():
    used, missing = split_used_missing(["rice", "salt", "rice", "onion"], {"rice", "onion"})
    assert used == ["rice", "onion"]
    assert missing == ["salt"]


def test_recommend_returns_only_allowed_ids_in_rank_order(recipes):
    # No allergen is declared, so only the time rule applies: recipe 4 takes 90 minutes and is
    # dropped even though the stand-in search ranks it first.
    results = recommend(recipes, ["chicken"], 30, [], search_function=everything_first)
    assert [r["id"] for r in results] == [3, 2, 1]


def test_recommend_reports_used_and_missing(recipes):
    results = recommend(recipes, ["2 large Chicken", "rice"], 30, [], search_function=everything_first)
    first = results[0]
    assert first["id"] == 3
    assert first["used"] == ["chicken", "rice"]
    assert first["missing"] == ["salt"]
    assert first["minutes"] == 20


def test_recommend_respects_k(recipes):
    assert len(recommend(recipes, ["chicken"], 120, [], k=2, search_function=everything_first)) == 2


def test_recommend_with_no_usable_ingredient_returns_nothing(recipes):
    assert recommend(recipes, ["  "], 30, [], search_function=everything_first) == []


def test_recommend_rejects_bad_input(recipes):
    with pytest.raises(ValueError):
        recommend(recipes, ["chicken"], 0, [], search_function=everything_first)
    with pytest.raises(ValueError):
        recommend(recipes, ["chicken"], 30, ["not-an-allergen"], search_function=everything_first)
    with pytest.raises(ValueError):
        recommend(recipes, ["chicken"], 30, [], method="magic")


# ---- API: the database and the recommender are replaced by stand-ins ----


@pytest.fixture
def client(monkeypatch):
    api.app.dependency_overrides[api.get_connection] = lambda: None
    fake = [{"id": n, "name": f"r{n}", "minutes": 10, "used": [], "missing": []} for n in range(5)]
    monkeypatch.setattr(api, "recommend", lambda conn, ingredients, max_minutes, allergens, k, **_: fake[:k])
    yield TestClient(api.app)
    api.app.dependency_overrides.clear()


def test_valid_request_returns_results_and_note(client):
    response = client.post("/recommend", json={"ingredients": ["egg"], "max_minutes": 30, "allergens": ["milk"]})
    assert response.status_code == 200
    body = response.json()
    assert len(body["results"]) <= 5
    assert body["note"] == "Results are guidance, not medical advice."


@pytest.mark.parametrize(
    "payload",
    [
        {"ingredients": [], "max_minutes": 30, "allergens": []},
        {"ingredients": ["  "], "max_minutes": 30, "allergens": []},
        {"ingredients": ["egg"] * 31, "max_minutes": 30, "allergens": []},
        {"ingredients": ["egg"], "max_minutes": 0, "allergens": []},
        {"ingredients": ["egg"], "max_minutes": 1441, "allergens": []},
        {"ingredients": ["egg"], "max_minutes": 30, "allergens": ["bananas"]},
    ],
)
def test_invalid_input_returns_422(client, payload):
    assert client.post("/recommend", json=payload).status_code == 422


def test_filter_value_error_becomes_422(client, monkeypatch):
    def reject(*args, **kwargs):
        raise ValueError("rejected")

    monkeypatch.setattr(api, "recommend", reject)
    response = client.post("/recommend", json={"ingredients": ["egg"], "max_minutes": 30, "allergens": []})
    assert response.status_code == 422


def test_allergens_lists_the_14_groups(client):
    groups = client.get("/allergens").json()
    assert len(groups) == 14
    assert "milk" in {group["code"] for group in groups}
    assert all(group["name"] for group in groups)


def test_missing_search_index_gives_503_with_the_build_command(client, monkeypatch):
    def no_index(*args, **kwargs):
        raise FileNotFoundError("no search index; build it with: uv run python -m recipematch.embed_index")

    monkeypatch.setattr(api, "recommend", no_index)
    response = client.post("/recommend", json={"ingredients": ["egg"], "max_minutes": 30, "allergens": []})
    assert response.status_code == 503
    assert "embed_index" in response.json()["detail"]


def test_minutes_fall_back_to_the_listed_time_before_predictions(recipes):
    recipes.execute("UPDATE recipes SET effective_minutes = NULL")
    results = recommend(recipes, ["chicken"], 30, [], search_function=everything_first)
    assert [r["minutes"] for r in results] == [20, 30, 10]
