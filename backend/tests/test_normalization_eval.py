"""Tests for the pure functions of eval/normalization_eval.py (sampling, sheet rows, scoring)."""

import importlib.util

import pytest

from recipematch.config import REPO_ROOT

spec = importlib.util.spec_from_file_location("normalization_eval", REPO_ROOT / "eval" / "normalization_eval.py")
normalization_eval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(normalization_eval)

KEYS = [(recipe, position) for recipe in range(1, 101) for position in range(1, 11)]


def test_the_sample_is_the_same_for_the_same_seed_and_has_no_repeats():
    picked = normalization_eval.pick_lines(KEYS, size=200)
    assert picked == normalization_eval.pick_lines(list(reversed(KEYS)), size=200)
    assert len(picked) == len(set(picked)) == 200
    assert picked != normalization_eval.pick_lines(KEYS, size=200, seed=1)


def test_sheet_rows_are_numbered_and_leave_correct_empty():
    names = {(5, 2): ("2 large eggs, beaten", "egg"), (9, 1): ("chicken broth", "chicken broth")}
    rows = normalization_eval.sheet_rows([(9, 1), (5, 2)], names)
    assert [row["line_id"] for row in rows] == [1, 2]
    assert rows[1]["ingredient_line"] == "2 large eggs, beaten" and rows[1]["normalized_name"] == "egg"
    assert all(row["correct"] == "" for row in rows)
    assert list(rows[0]) == normalization_eval.SHEET_COLUMNS


def write_sheet(path, values, bom=False):
    lines = [",".join(normalization_eval.SHEET_COLUMNS)]
    lines += [f"{n},{n},1,line {n},name {n},{value}" for n, value in enumerate(values, start=1)]
    path.write_text(("﻿" if bom else "") + "\n".join(lines) + "\n", encoding="utf-8")


def test_summary_counts_correct_names_and_lists_the_wrong_ones(tmp_path):
    sheet = tmp_path / "check.csv"
    write_sheet(sheet, ["1"] * 9 + ["0"], bom=True)
    summary = normalization_eval.summarize(normalization_eval.read_checks(sheet))
    assert summary["correct"] == 9 and summary["lines"] == 10
    assert summary["share_correct"] == 0.9 and summary["target_met"]
    assert summary["marked_wrong"] == [{"line_id": 10, "ingredient_line": "line 10", "normalized_name": "name 10"}]


def test_below_the_target_is_not_met(tmp_path):
    sheet = tmp_path / "check.csv"
    write_sheet(sheet, ["1"] * 8 + ["0", "0"])
    assert not normalization_eval.summarize(normalization_eval.read_checks(sheet))["target_met"]


def test_an_empty_or_other_value_gives_a_clear_error(tmp_path):
    sheet = tmp_path / "check.csv"
    write_sheet(sheet, ["1", ""])
    with pytest.raises(ValueError, match="line 2"):
        normalization_eval.read_checks(sheet)
