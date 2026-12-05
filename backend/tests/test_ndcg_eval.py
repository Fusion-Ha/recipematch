"""Tests for the pure functions of eval/ndcg_eval.py (pooling, label combining, scoring)."""

import importlib.util
import random

import pytest

from recipematch.config import REPO_ROOT

spec = importlib.util.spec_from_file_location("ndcg_eval", REPO_ROOT / "eval" / "ndcg_eval.py")
ndcg_eval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ndcg_eval)


def recipe(recipe_id):
    return {"id": recipe_id, "name": f"r{recipe_id}", "minutes": 10, "used": ["egg"], "missing": ["salt"]}


def test_merge_pool_removes_duplicates_and_records_both_ranks():
    semantic = [recipe(1), recipe(2)]
    bm25 = [recipe(2), recipe(3)]
    merged, found = ndcg_eval.merge_pool(semantic, bm25, random.Random(0))
    assert sorted(r["id"] for r in merged) == [1, 2, 3]
    assert found[2] == {"semantic": 2, "bm25": 1}
    assert found[1] == {"semantic": 1, "bm25": None}
    assert found[3] == {"semantic": None, "bm25": 2}


def test_sheet_rows_hide_the_system_and_leave_the_label_empty():
    query = {"id": 7, "ingredients": ["egg"], "max_minutes": 15, "allergens": []}
    rows = ndcg_eval.sheet_rows(query, [recipe(1)])
    assert list(rows[0]) == ndcg_eval.SHEET_COLUMNS
    assert rows[0]["label"] == ""
    assert "semantic" not in str(rows).lower() and "bm25" not in str(rows).lower()


def test_system_ranking_follows_that_systems_rank_order():
    found = {"1": {"semantic": 2, "bm25": None}, "2": {"semantic": 1, "bm25": 1}, "3": {"semantic": None, "bm25": 2}}
    assert ndcg_eval.system_ranking(found, "semantic") == [2, 1]
    assert ndcg_eval.system_ranking(found, "bm25") == [2, 3]


def test_combine_labels_averages_the_two_labellers():
    sheets = {"abdulazeiz": {(1, 10): 2, (11, 20): 1}, "omar": {(1, 10): 0, (31, 30): 2}}
    grades = ndcg_eval.combine_labels(sheets)
    assert grades == {(1, 10): 1.0, (11, 20): 1.0, (31, 30): 2.0}


def test_score_queries_prefers_the_system_that_ranks_the_good_recipe_first():
    pool = {"1": {"10": {"semantic": 1, "bm25": 2}, "20": {"semantic": 2, "bm25": 1}}}
    grades = {(1, 10): 2.0, (1, 20): 0.0}
    scores = ndcg_eval.score_queries(pool, grades)
    assert scores["semantic"][1] == pytest.approx(1.0)
    assert scores["bm25"][1] < 1.0


def test_read_labels_rejects_missing_or_invalid_labels(tmp_path):
    sheet = tmp_path / "sheet.csv"
    sheet.write_text("query_id,query,recipe_id,recipe_name,ingredients,label\n1,q,5,n,i,\n", encoding="utf-8")
    with pytest.raises(ValueError, match="use 0, 1 or 2"):
        ndcg_eval.read_labels(sheet)
    sheet.write_text("query_id,query,recipe_id,recipe_name,ingredients,label\n1,q,5,n,i,2\n", encoding="utf-8")
    assert ndcg_eval.read_labels(sheet) == {(1, 5): 2}


def test_shared_agreement_uses_only_queries_1_to_10():
    sheets = {
        "abdulazeiz": {(1, 1): 0, (2, 1): 2, (3, 1): 1, (11, 1): 2},
        "omar": {(1, 1): 0, (2, 1): 2, (3, 1): 1, (31, 1): 0},
    }
    assert ndcg_eval.shared_agreement(sheets) == pytest.approx(1.0)


def test_a_pooled_recipe_without_a_label_gives_a_clear_error():
    pool = {"1": {"10": {"semantic": 1, "bm25": None}}}
    with pytest.raises(ValueError, match="have no label"):
        ndcg_eval.score_queries(pool, {})
