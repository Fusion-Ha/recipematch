"""Tests for the semantic search and the BM25 baseline on a few hand-written recipes.

No database and no model download: a small bag-of-words encoder stands in for the
Sentence-Transformers model, and the texts are written here instead of read from the tables.
"""

import numpy as np
import pytest

from recipematch import bm25, embed_index

IDS = [10, 20, 30, 40]
TEXTS = [
    "Tomato soup. Ingredients: tomato, onion, garlic",
    "Chicken rice. Ingredients: chicken, rice, onion, garlic",
    "Chocolate cake. Ingredients: flour, sugar, cocoa, egg",
    "Garlic bread. Ingredients: bread, garlic, butter",
]
VOCABULARY = sorted({word for text in TEXTS for word in bm25.tokenize(text)})


def fake_encoder(texts):
    """Count how often each vocabulary word occurs and normalize, like a tiny embedding model."""
    vectors = np.array(
        [[bm25.tokenize(text).count(word) for word in VOCABULARY] for text in texts], dtype="float32"
    )
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.where(norms == 0, 1, norms)


@pytest.fixture(params=["semantic", "bm25"])
def search(request):
    """The search function of each system, built on the same recipes."""
    if request.param == "semantic":
        return embed_index.build_index(IDS, TEXTS, fake_encoder).search
    return bm25.build_index(IDS, TEXTS).search


def test_closest_recipe_ranks_first(search):
    results = search("Ingredients: chicken, rice", set(IDS), k=4)
    assert results[0][0] == 20


def test_results_are_sorted_best_first(search):
    scores = [score for _, score in search("Ingredients: garlic, onion", set(IDS), k=4)]
    assert scores == sorted(scores, reverse=True)


def test_only_allowed_ids_are_returned(search):
    results = search("Ingredients: chicken, rice", {10, 30}, k=4)
    assert {recipe_id for recipe_id, _ in results} <= {10, 30}
    assert results  # the allowed recipes are still returned


def test_k_limits_the_number_of_results(search):
    assert len(search("Ingredients: garlic", set(IDS), k=2)) == 2


def test_empty_allowed_set_or_unknown_ids_give_no_results(search):
    assert search("Ingredients: garlic", set(), k=3) == []
    assert search("Ingredients: garlic", {999}, k=3) == []


def test_k_larger_than_allowed_set_returns_what_is_allowed(search):
    assert len(search("Ingredients: garlic", {10, 20}, k=5)) == 2


def test_tokenize_lowercases_and_splits_on_non_letters():
    assert bm25.tokenize("Mac-and-Cheese, 2 eggs!") == ["mac", "and", "cheese", "eggs"]


def test_saved_index_can_be_loaded_again(tmp_path):
    semantic = embed_index.build_index(IDS, TEXTS, fake_encoder)
    embed_index.save_index(semantic, tmp_path)
    reloaded = embed_index.faiss.read_index(str(tmp_path / "recipes.faiss"))
    assert reloaded.ntotal == len(IDS)
    assert np.load(tmp_path / "recipe_ids.npy").tolist() == IDS


def test_missing_index_gives_a_helpful_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="embed_index"):
        embed_index.load_index(tmp_path)
