"""Evaluation metrics: NDCG@k for the ranking comparison and Cohen's kappa for labeller agreement.

Relevance labels are 0 (poor), 1 (partial) and 2 (good), written by people (see
docs/labelling_guidelines.md).
"""

from __future__ import annotations

import csv
import math
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from sklearn.metrics import cohen_kappa_score


def dcg(labels: Sequence[float]) -> float:
    """Discounted cumulative gain of labels listed in rank order (rank 1 first).

    The gain of a label is the label itself, discounted by log2(rank + 1).
    """
    return sum(label / math.log2(rank + 1) for rank, label in enumerate(labels, start=1))


def ndcg_at_k(system_labels: Sequence[float], pool_labels: Sequence[float], k: int = 5) -> float:
    """NDCG@k of one query: the DCG of the system's top-k labels divided by the DCG of the best
    k labels in the query's pool (every recipe that was labelled for this query).

    system_labels are in the system's rank order. A query whose pool has no relevant recipe at
    all (the ideal DCG is 0) scores 0.0, so it counts against both systems equally.
    """
    ideal = dcg(sorted(pool_labels, reverse=True)[:k])
    if ideal == 0:
        return 0.0
    return dcg(list(system_labels)[:k]) / ideal


def agreement(labels_a: Sequence[int], labels_b: Sequence[int]) -> float | None:
    """Cohen's kappa between two labellers who graded the same items in the same order.

    Returns None when kappa is undefined (no items, or both labellers always gave one and the
    same grade).
    """
    if len(labels_a) != len(labels_b):
        raise ValueError("both labellers must grade the same items")
    if not labels_a:
        return None
    if len(set(labels_a) | set(labels_b)) == 1:
        return None
    return float(cohen_kappa_score(labels_a, labels_b))


def relative_difference(system: float, baseline: float) -> float | None:
    """(system - baseline) / baseline, e.g. 0.10 means 10% higher; None when the baseline is 0."""
    if baseline == 0:
        return None
    return (system - baseline) / baseline


def summarize_usefulness(answers_csv: Path) -> dict:
    """Summary of the usefulness check from eval/usefulness/answers.csv.

    Each row is one recipe shown to one participant, with the answer "y" or "n" to "Would you
    actually cook this?" and, for "n", a short reason. Returns the number of participants and
    answers, the share of "yes" overall and per participant, and how often each reason was given.
    """
    answers: list[tuple[str, bool]] = []
    reasons: Counter[str] = Counter()
    with answers_csv.open(newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            said_yes = row["answer"].strip().lower().startswith("y")
            answers.append((row["participant"].strip(), said_yes))
            reason = row["reason"].strip().lower()
            if not said_yes and reason:
                reasons[reason] += 1
    per_participant: dict[str, list[bool]] = {}
    for participant, said_yes in answers:
        per_participant.setdefault(participant, []).append(said_yes)
    return {
        "participants": len(per_participant),
        "answers": len(answers),
        "yes_share": sum(yes for _, yes in answers) / len(answers) if answers else 0.0,
        "yes_share_per_participant": {p: sum(v) / len(v) for p, v in sorted(per_participant.items())},
        "reasons_for_no": dict(reasons.most_common()),
    }
