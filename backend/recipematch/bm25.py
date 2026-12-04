"""BM25 keyword baseline over the same recipe texts as the semantic search.

It exists to be compared with the semantic ranking (success criterion 2); the app itself ranks
with embed_index. The statistics are built once, from every recipe, on the first call; each
search then scores only the recipes the hard filter allowed, so both systems rank the same
safe recipes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
from rank_bm25 import BM25Okapi

from recipematch.db import connect
from recipematch.embed_index import recipe_texts

WORDS = re.compile(r"[a-z]+")


def tokenize(text: str) -> list[str]:
    """Lowercase the text and split it into words made of letters."""
    return WORDS.findall(text.lower())


@dataclass
class Bm25Index:
    """BM25 statistics together with the recipe id of each document."""

    bm25: BM25Okapi
    recipe_ids: np.ndarray

    def search(self, query_text: str, allowed_ids: set[int], k: int) -> list[tuple[int, float]]:
        """The k best (recipe_id, BM25 score) pairs among allowed_ids, best first."""
        if k < 1 or not allowed_ids:
            return []
        positions = np.flatnonzero(np.isin(self.recipe_ids, list(allowed_ids)))
        if positions.size == 0:
            return []
        scores = np.asarray(self.bm25.get_batch_scores(tokenize(query_text), positions.tolist()))
        # A stable sort keeps recipes with equal scores in id order, so results are repeatable.
        best = np.argsort(-scores, kind="stable")[:k]
        return [(int(self.recipe_ids[positions[i]]), float(scores[i])) for i in best]


def build_index(recipe_ids: list[int], texts: list[str]) -> Bm25Index:
    """Tokenize every text and compute the BM25 statistics."""
    return Bm25Index(BM25Okapi([tokenize(text) for text in texts]), np.asarray(recipe_ids, dtype="int64"))


_loaded: Bm25Index | None = None


def search(query_text: str, allowed_ids: set[int], k: int) -> list[tuple[int, float]]:
    """BM25 search over allowed_ids. The index is built from the database on the first call
    (about a minute for all recipes) and reused afterwards."""
    global _loaded
    if _loaded is None:
        with connect() as conn:
            recipe_ids, texts = recipe_texts(conn)
        _loaded = build_index(recipe_ids, texts)
    return _loaded.search(query_text, allowed_ids, k)
