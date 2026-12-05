import importlib.util

import pytest

from recipematch.config import REPO_ROOT

spec = importlib.util.spec_from_file_location("usefulness_check", REPO_ROOT / "eval" / "usefulness_check.py")
usefulness_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(usefulness_check)

CODES = ["gluten", "crustaceans", "eggs"]


def test_allergen_choice_maps_numbers_to_codes_and_blank_to_none():
    assert usefulness_check.parse_allergen_choice("1, 3", CODES) == ["gluten", "eggs"]
    assert usefulness_check.parse_allergen_choice("", CODES) == []
    assert usefulness_check.parse_allergen_choice("2,2", CODES) == ["crustaceans"]


@pytest.mark.parametrize("text", ["0", "4", "milk"])
def test_allergen_choice_rejects_numbers_off_the_list(text):
    with pytest.raises(ValueError):
        usefulness_check.parse_allergen_choice(text, CODES)


def test_append_rows_writes_the_header_once(tmp_path):
    path = tmp_path / "answers.csv"
    row = dict.fromkeys(usefulness_check.COLUMNS, "x")
    usefulness_check.append_rows(path, [row])
    usefulness_check.append_rows(path, [row])
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3 and lines[0].startswith("participant,date")


def test_summary_without_answers_exits_with_a_message(tmp_path, monkeypatch):
    monkeypatch.setattr(usefulness_check, "ANSWERS_FILE", tmp_path / "answers.csv")
    with pytest.raises(SystemExit, match="run at least one session"):
        usefulness_check.run_summary()
