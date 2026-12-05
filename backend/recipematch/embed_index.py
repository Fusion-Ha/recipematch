"""Semantic search: a FAISS index over sentence embeddings of the recipes.

Run from the backend folder, after the ingest, normalize and time-model steps:
    uv run python -m recipematch.embed_index
builds the index and saves it under data/index/ (not committed):
    recipes.faiss   the FAISS inner-product index, one vector per recipe
    recipe_ids.npy  the recipe id of each vector, in the same order
    model/          a copy of the Sentence-Transformers model, so the app runs offline

Each recipe becomes one text, "<name>. Ingredients: <canonical names in recipe order>". The
vectors are normalized, so the inner product is the cosine similarity.

search(query_text, allowed_ids, k) scores only the recipes the hard filter allowed.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import faiss
import numpy as np
import psycopg

from recipematch.config import load_settings
from recipematch.db import connect

MODEL_NAME = "all-MiniLM-L6-v2"
# The Hugging Face revision used for the reported results, so a new download gets the same model.
MODEL_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
BATCH_SIZE = 256

# An encoder turns a list of texts into a float32 matrix with one normalized row per text.
Encoder = Callable[[list[str]], np.ndarray]

# One row per recipe; the ingredient names are joined in their original order.
RECIPE_TEXTS_SQL = """
    SELECT r.id, r.name || '. Ingredients: ' || string_agg(i.canonical, ', ' ORDER BY ri.position)
    FROM recipes r
    JOIN recipe_ingredients ri ON ri.recipe_id = r.id
    JOIN ingredients i ON i.id = ri.ingredient_id
    GROUP BY r.id, r.name
    ORDER BY r.id
"""


def index_dir() -> Path:
    """Folder where the index and the model copy are stored."""
    return load_settings().data_dir / "index"


def recipe_texts(conn: psycopg.Connection) -> tuple[list[int], list[str]]:
    """Recipe ids and their search texts, in the same order. Shared with the BM25 baseline so
    that both searches see exactly the same text."""
    rows = conn.execute(RECIPE_TEXTS_SQL).fetchall()
    return [recipe_id for recipe_id, _ in rows], [text for _, text in rows]


def sentence_encoder(model) -> Encoder:
    """Wrap a Sentence-Transformers model as an encoder with normalized output."""

    def encode(texts: list[str]) -> np.ndarray:
        vectors = model.encode(
            texts, batch_size=BATCH_SIZE, normalize_embeddings=True, show_progress_bar=False
        )
        return np.asarray(vectors, dtype="float32")

    return encode


@dataclass
class SemanticIndex:
    """A FAISS index together with the recipe id of each vector and the query encoder."""

    index: faiss.Index
    recipe_ids: np.ndarray
    encoder: Encoder

    def search(self, query_text: str, allowed_ids: set[int], k: int) -> list[tuple[int, float]]:
        """The k best (recipe_id, cosine score) pairs among allowed_ids, best first."""
        if k < 1 or not allowed_ids:
            return []
        # FAISS identifies vectors by position, so translate the allowed ids to positions and
        # let FAISS skip every other vector while it searches.
        positions = np.flatnonzero(np.isin(self.recipe_ids, list(allowed_ids))).astype("int64")
        if positions.size == 0:
            return []
        params = faiss.SearchParameters(sel=faiss.IDSelectorBatch(positions))
        query = self.encoder([query_text])
        scores, found = self.index.search(query, min(k, positions.size), params=params)
        return [
            (int(self.recipe_ids[position]), float(score))
            for position, score in zip(found[0], scores[0])
            if position != -1
        ]


def build_index(recipe_ids: list[int], texts: list[str], encoder: Encoder) -> SemanticIndex:
    """Encode every text and put the vectors in an exact inner-product index."""
    vectors = encoder(texts)
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)
    return SemanticIndex(index, np.asarray(recipe_ids, dtype="int64"), encoder)


def save_index(semantic: SemanticIndex, folder: Path) -> None:
    """Write the index and the recipe ids to the folder."""
    folder.mkdir(parents=True, exist_ok=True)
    faiss.write_index(semantic.index, str(folder / "recipes.faiss"))
    np.save(folder / "recipe_ids.npy", semantic.recipe_ids)


def load_model(source: str, revision: str | None = None):
    """Load a Sentence-Transformers model on the CPU (imported here: it is slow to import).
    revision picks the Hugging Face version when source is a model name, not a folder."""
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(source, device="cpu", revision=revision)


def load_index(folder: Path) -> SemanticIndex:
    """Load the saved index and the offline model copy from the folder."""
    model_folder = folder / "model"
    if not (folder / "recipes.faiss").is_file() or not model_folder.is_dir():
        raise FileNotFoundError(
            f"no search index in {folder}; build it with: uv run python -m recipematch.embed_index"
        )
    index = faiss.read_index(str(folder / "recipes.faiss"))
    recipe_ids = np.load(folder / "recipe_ids.npy")
    return SemanticIndex(index, recipe_ids, sentence_encoder(load_model(str(model_folder))))


_loaded: SemanticIndex | None = None


def search(query_text: str, allowed_ids: set[int], k: int) -> list[tuple[int, float]]:
    """Semantic search over allowed_ids. The index and the model are loaded on the first call
    and reused afterwards."""
    global _loaded
    if _loaded is None:
        _loaded = load_index(index_dir())
    return _loaded.search(query_text, allowed_ids, k)


def main() -> None:
    """Build the index from the database and save it with a copy of the model."""
    started = time.time()
    with connect() as conn:
        recipe_ids, texts = recipe_texts(conn)
    model = load_model(MODEL_NAME, MODEL_REVISION)
    semantic = build_index(recipe_ids, texts, sentence_encoder(model))
    folder = index_dir()
    save_index(semantic, folder)
    model.save(str(folder / "model"))
    print(f"recipes indexed: {len(recipe_ids):,} in {time.time() - started:.0f} s, saved to {folder}")


if __name__ == "__main__":
    main()
