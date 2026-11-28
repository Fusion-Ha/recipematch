"""Evaluation metrics: NDCG@k for the ranking comparison and Cohen's kappa for labeller agreement.

Relevance labels are 0 (poor), 1 (partial) and 2 (good), written by people (see
docs/labelling_guidelines.md).
"""

from __future__ import annotations

import math
from collections.abc import Sequence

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
