"""Ranking evaluation: semantic search against the BM25 baseline (success criterion 2).

Run from the backend folder, after the index is built (README step 7):
    uv run python ../eval/ndcg_eval.py pool
    uv run python ../eval/ndcg_eval.py score

pool   For each test query, take the top 5 of the semantic ranking and of BM25 (both rank the
       same recipes that pass the hard filter), merge them without duplicates, shuffle them
       with a fixed seed and write two labelling sheets that do not show which system found a
       recipe. Which system found each recipe, and at which rank, goes to eval/labels/pool.json.
score  Read the two filled sheets, compute NDCG@5 for each system and Cohen's kappa on the
       queries both people labelled, and write eval/results/ranking.json.

Queries 1-10 are labelled by both people (their grades are averaged); 11-30 only by Abdulazeiz
and 31-50 only by Omar.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from pathlib import Path

from recipematch.config import REPO_ROOT
from recipematch.metrics import agreement, ndcg_at_k, relative_difference

EVAL_DIR = REPO_ROOT / "eval"
QUERIES_FILE = EVAL_DIR / "queries" / "test_queries.jsonl"
LABELS_DIR = EVAL_DIR / "labels"
POOL_FILE = LABELS_DIR / "pool.json"
RESULTS_FILE = EVAL_DIR / "results" / "ranking.json"

K = 5
SEED = 42
TARGET_GAIN = 0.10  # semantic NDCG@5 must be at least 10% above BM25
SHARED_IDS = set(range(1, 11))
LABELLERS = {
    "abdulazeiz": set(range(1, 31)),
    "omar": SHARED_IDS | set(range(31, 51)),
}
SHEET_COLUMNS = ["query_id", "query", "recipe_id", "recipe_name", "ingredients", "label"]


# ---------------------------------------------------------------- pooling


def describe_query(query: dict) -> str:
    """The query as one line a labeller can read."""
    allergens = ", ".join(query["allergens"]) if query["allergens"] else "none"
    return f"has: {', '.join(query['ingredients'])} | max {query['max_minutes']} min | allergens: {allergens}"


def merge_pool(semantic: list[dict], bm25: list[dict], rng: random.Random) -> tuple[list[dict], dict]:
    """Merge the two top lists into one shuffled list without duplicates.

    Returns the recipes (as returned by recommend) and, per recipe id, the rank each system gave
    it (None when that system did not return it).
    """
    recipes: dict[int, dict] = {}
    found: dict[int, dict] = {}
    for system, results in (("semantic", semantic), ("bm25", bm25)):
        for rank, recipe in enumerate(results, start=1):
            recipes.setdefault(recipe["id"], recipe)
            found.setdefault(recipe["id"], {"semantic": None, "bm25": None})[system] = rank
    merged = list(recipes.values())
    rng.shuffle(merged)
    return merged, found


def sheet_rows(query: dict, merged: list[dict]) -> list[dict]:
    """Labelling-sheet rows for one query; the label column is left empty for the labeller."""
    return [
        {
            "query_id": query["id"],
            "query": describe_query(query),
            "recipe_id": recipe["id"],
            "recipe_name": recipe["name"],
            "ingredients": ", ".join(recipe["used"] + recipe["missing"]),
            "label": "",
        }
        for recipe in merged
    ]


def write_sheet(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=SHEET_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def load_queries(path: Path = QUERIES_FILE) -> list[dict]:
    """The test queries, one JSON object per line."""
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


def run_pool() -> None:
    from recipematch.db import connect
    from recipematch.rank import recommend

    queries = load_queries()
    rng = random.Random(SEED)
    rows_by_query: dict[int, list[dict]] = {}
    pool: dict[str, dict] = {}
    with connect() as conn:
        for query in queries:
            args = (conn, query["ingredients"], query["max_minutes"], query["allergens"])
            semantic = recommend(*args, k=K, method="semantic")
            bm25 = recommend(*args, k=K, method="bm25")
            merged, found = merge_pool(semantic, bm25, rng)
            rows_by_query[query["id"]] = sheet_rows(query, merged)
            pool[str(query["id"])] = {str(recipe_id): ranks for recipe_id, ranks in found.items()}
            print(f"query {query['id']}: {len(merged)} recipes to label")
    for name, ids in LABELLERS.items():
        rows = [row for qid in sorted(ids) for row in rows_by_query.get(qid, [])]
        write_sheet(LABELS_DIR / f"{name}.csv", rows)
        print(f"wrote {LABELS_DIR / f'{name}.csv'} ({len(rows)} rows)")
    POOL_FILE.write_text(json.dumps(pool, indent=2), encoding="utf-8")
    print(f"wrote {POOL_FILE}")


# ---------------------------------------------------------------- scoring


def read_labels(path: Path) -> dict[tuple[int, int], int]:
    """Labels of one sheet as {(query_id, recipe_id): label}. Raises ValueError for a missing
    label or one that is not 0, 1 or 2."""
    labels: dict[tuple[int, int], int] = {}
    with path.open(newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            raw = row["label"].strip()
            if raw not in {"0", "1", "2"}:
                raise ValueError(f"{path.name}: query {row['query_id']}, recipe {row['recipe_id']} "
                                 f"has label {raw!r}; use 0, 1 or 2")
            labels[(int(row["query_id"]), int(row["recipe_id"]))] = int(raw)
    return labels


def combine_labels(sheets: dict[str, dict[tuple[int, int], int]]) -> dict[tuple[int, int], float]:
    """One grade per (query, recipe): the mean over the labellers who graded it."""
    grades: dict[tuple[int, int], list[int]] = {}
    for labels in sheets.values():
        for key, label in labels.items():
            grades.setdefault(key, []).append(label)
    return {key: sum(values) / len(values) for key, values in grades.items()}


def system_ranking(found: dict[str, dict], system: str) -> list[int]:
    """Recipe ids of one system's top results for a query, in rank order."""
    ranked = [(ranks[system], int(recipe_id)) for recipe_id, ranks in found.items() if ranks[system]]
    return [recipe_id for _, recipe_id in sorted(ranked)]


def score_queries(pool: dict[str, dict], grades: dict[tuple[int, int], float]) -> dict[str, dict[int, float]]:
    """NDCG@5 of each system for each query: {"semantic": {query_id: ndcg}, "bm25": {...}}.
    Raises ValueError when a pooled recipe has no grade (a row was removed from a sheet)."""
    ungraded = [(int(q), int(r)) for q, found in pool.items() for r in found if (int(q), int(r)) not in grades]
    if ungraded:
        raise ValueError(f"{len(ungraded)} pooled recipes have no label; first (query, recipe): {ungraded[0]}")
    scores: dict[str, dict[int, float]] = {"semantic": {}, "bm25": {}}
    for qid_text, found in pool.items():
        qid = int(qid_text)
        pool_labels = [grades[(qid, int(recipe_id))] for recipe_id in found]
        for system in scores:
            labels = [grades[(qid, recipe_id)] for recipe_id in system_ranking(found, system)]
            scores[system][qid] = ndcg_at_k(labels, pool_labels, K)
    return scores


def mean(values) -> float:
    values = list(values)
    return sum(values) / len(values) if values else 0.0


def shared_agreement(sheets: dict[str, dict[tuple[int, int], int]]) -> float | None:
    """Cohen's kappa between the two labellers on the queries both labelled."""
    first, second = (sheets[name] for name in LABELLERS)
    keys = sorted(key for key in first if key[0] in SHARED_IDS and key in second)
    return agreement([first[key] for key in keys], [second[key] for key in keys])


def run_score() -> None:
    pool = json.loads(POOL_FILE.read_text(encoding="utf-8"))
    sheets = {name: read_labels(LABELS_DIR / f"{name}.csv") for name in LABELLERS}
    grades = combine_labels(sheets)
    scores = score_queries(pool, grades)
    semantic, bm25 = mean(scores["semantic"].values()), mean(scores["bm25"].values())
    gain = relative_difference(semantic, bm25)
    result = {
        "k": K,
        "queries": len(pool),
        "ndcg_at_5_semantic": semantic,
        "ndcg_at_5_bm25": bm25,
        "relative_difference": gain,
        "target": TARGET_GAIN,
        "target_met": gain is not None and gain >= TARGET_GAIN,
        "cohen_kappa_shared_queries": shared_agreement(sheets),
        "per_query": {
            str(qid): {"semantic": scores["semantic"][qid], "bm25": scores["bm25"][qid]}
            for qid in sorted(scores["semantic"])
        },
    }
    RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_FILE.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"NDCG@5 semantic {semantic:.3f}, BM25 {bm25:.3f}, difference {gain:+.1%}"
          if gain is not None else f"NDCG@5 semantic {semantic:.3f}, BM25 {bm25:.3f}")
    print(f"target (+{TARGET_GAIN:.0%}) met: {result['target_met']}; kappa on queries 1-10: "
          f"{result['cohen_kappa_shared_queries']}")
    print(f"wrote {RESULTS_FILE}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["pool", "score"])
    args = parser.parse_args()
    try:
        run_pool() if args.command == "pool" else run_score()
    except (FileNotFoundError, ValueError) as error:
        sys.exit(f"error: {error}")


if __name__ == "__main__":
    main()
