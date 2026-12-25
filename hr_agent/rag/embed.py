"""Turns text into vectors with a local model, no API key needed.

EmbeddingGemma was trained with a short instruction in front of every text, a different
one for questions and for documents. Leaving it out or swapping them still gives vectors,
only worse ones, so the rest of the app calls these two functions and never the model.
"""

from functools import lru_cache

import numpy as np
from fastembed import TextEmbedding

from hr_agent.config import get_settings
from hr_agent.rag.load import normalize
from hr_agent.schemas import Chunk

QUESTION = "task: search result | query: {text}"
DOCUMENT = "title: {title} | text: {text}"

BATCH_SIZE = 4   # a bigger batch isn't faster on a CPU, it only takes more memory


def embed_chunks(chunks: list[Chunk]) -> list[np.ndarray]:
    return _embed([DOCUMENT.format(title=c.title or "none", text=c.text) for c in chunks])


def embed_question(text: str) -> np.ndarray:
    return _embed([QUESTION.format(text=normalize(text))])[0]


@lru_cache
def _model() -> TextEmbedding:
    """Loaded on first use. The very first time it also downloads about 1.2 GB."""
    s = get_settings()
    return TextEmbedding(s.embedding_model, cache_dir=str(s.model_cache_dir))


def _embed(texts: list[str]) -> list[np.ndarray]:
    dim = get_settings().embedding_dim
    vectors = []
    for vector in _model().embed(texts, batch_size=BATCH_SIZE):
        if len(vector) != dim:
            raise ValueError(f"The model returns {len(vector)} numbers, EMBEDDING_DIM says {dim}")
        vectors.append(vector / np.linalg.norm(vector))   # length 1, so a dot product is the cosine
    return vectors
