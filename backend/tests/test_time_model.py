import numpy as np
import pytest

from recipematch.time_model import (
    FEATURES,
    number_value,
    parse_durations,
    recipe_features,
    split_indices,
    store_estimates,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("bake for 1 hour 15 minutes", [75]),
        ("for an hour and 15 minutes", [75]),
        ("simmer 20-25 minutes", [25]),
        ("marinate 2 - 6 hours in refrigerator", [360]),
        ("cook 1 to 1 1 / 2 minutes", [1.5]),
        ("let rise 1 1 / 2 hours", [90]),
        ("about half an hour", [30]),
        ("cook 30 seconds", [0.5]),
        ("refrigerate 2 days", [2880]),
        ("2 hrs", [120]),
        ("45 mins", [45]),
        ("boil 10 minutes, then 5 minutes more", [10, 5]),
        ("bake at 350 degrees in a 9-inch pan", []),
        ("stir often", []),
    ],
)
def test_parse_durations(text, expected):
    assert parse_durations(text) == pytest.approx(expected)


def test_number_value_reads_spaced_fractions_and_words():
    assert number_value("1 1 / 2") == 1.5
    assert number_value("3 / 4") == 0.75
    assert number_value("twenty") == 20


def test_recipe_features_never_use_the_listed_time():
    features = dict(zip(FEATURES, recipe_features(["bake at 350 for 1 hour", "refrigerate overnight"], 7)))
    assert features["steps"] == 2
    assert features["ingredients"] == 7
    assert features["bake"] == 1
    assert features["overnight"] == 1
    assert features["duration_total"] == 60
    assert not any("minutes" in name or "tag" in name for name in FEATURES)


def test_split_is_fixed_and_covers_every_recipe_once():
    first, second = split_indices(1000), split_indices(1000)
    assert all(np.array_equal(first[name], second[name]) for name in first)
    assert [len(first[name]) for name in ("train", "validation", "test")] == [700, 150, 150]
    assert sorted(np.concatenate(list(first.values()))) == list(range(1000))


def test_effective_time_is_the_larger_time_and_only_for_valid_times(db):
    for recipe_id, minutes, valid in [(1, 30, True), (2, 30, True), (3, 0, False)]:
        db.execute(
            "INSERT INTO recipes (id, name, minutes, time_valid, steps) VALUES (%s, 'r', %s, %s, '[]')",
            (recipe_id, minutes, valid),
        )
    store_estimates(db, {1: 45, 2: 10, 3: 20})
    rows = db.execute("SELECT id, minutes, estimated_minutes, effective_minutes FROM recipes ORDER BY id").fetchall()
    assert rows == [(1, 30, 45, 45), (2, 30, 10, 30), (3, 0, 20, None)]
    assert all(effective >= minutes for _, minutes, _, effective in rows if effective is not None)
