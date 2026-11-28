import math

import pytest

from recipematch.metrics import agreement, dcg, ndcg_at_k, relative_difference


def test_dcg_discounts_by_rank():
    # 2/log2(2) + 1/log2(3) + 0/log2(4) = 2 + 0.6309...
    assert dcg([2, 1, 0]) == pytest.approx(2 + 1 / math.log2(3))


def test_perfect_ranking_scores_one():
    assert ndcg_at_k([2, 2, 1, 0, 0], [2, 2, 1, 0, 0, 0]) == pytest.approx(1.0)


def test_worse_order_scores_less_than_one():
    # The same labels, best last: DCG = 0/1 + 1/log2(3) + 2/log2(4), ideal = 2/1 + 1/log2(3) + 0.
    expected = (1 / math.log2(3) + 2 / 2) / (2 + 1 / math.log2(3))
    assert ndcg_at_k([0, 1, 2], [2, 1, 0], k=3) == pytest.approx(expected)


def test_ideal_comes_from_the_whole_pool_not_the_system_results():
    # The system found one 1; the pool also holds a 2 and another 1 that the system missed.
    expected = dcg([1]) / dcg([2, 1])
    assert ndcg_at_k([1], [2, 1, 0], k=5) == pytest.approx(expected)


def test_only_the_top_k_labels_count():
    assert ndcg_at_k([2, 2, 2], [2, 2, 2], k=2) == pytest.approx(1.0)
    assert ndcg_at_k([0, 0, 2], [2, 0, 0], k=2) == 0.0


def test_pool_without_a_relevant_recipe_scores_zero():
    assert ndcg_at_k([0, 0], [0, 0, 0]) == 0.0


def test_agreement_perfect_and_chance_level():
    assert agreement([0, 1, 2, 1], [0, 1, 2, 1]) == pytest.approx(1.0)
    # Cohen's kappa for [0,0,1,1] against [0,1,0,1]: observed 0.5, expected 0.5 -> 0.
    assert agreement([0, 0, 1, 1], [0, 1, 0, 1]) == pytest.approx(0.0)


def test_agreement_is_undefined_when_everyone_gives_one_grade():
    assert agreement([1, 1, 1], [1, 1, 1]) is None
    assert agreement([], []) is None


def test_agreement_needs_the_same_items():
    with pytest.raises(ValueError):
        agreement([1, 2], [1])


def test_relative_difference():
    assert relative_difference(0.66, 0.60) == pytest.approx(0.10)
    assert relative_difference(0.5, 0.0) is None


def test_summarize_usefulness(tmp_path):
    from recipematch.metrics import summarize_usefulness

    answers = tmp_path / "answers.csv"
    answers.write_text(
        "participant,date,ingredients,max_minutes,allergens,rank,recipe_id,name,answer,reason\n"
        "1,2026-11-28,egg,30,,1,10,a,y,\n"
        "1,2026-11-28,egg,30,,2,11,b,n,Too many extra ingredients\n"
        "2,2026-11-28,rice,20,milk,1,12,c,n,too many extra ingredients\n"
        "2,2026-11-28,rice,20,milk,2,13,d,n,Not a meal\n",
        encoding="utf-8",
    )
    summary = summarize_usefulness(answers)
    assert summary["participants"] == 2
    assert summary["answers"] == 4
    assert summary["yes_share"] == 0.25
    assert summary["yes_share_per_participant"] == {"1": 0.5, "2": 0.0}
    assert summary["reasons_for_no"] == {"too many extra ingredients": 2, "not a meal": 1}
