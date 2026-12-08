"""
BM25 sparse vector builder for keyword search in Qdrant.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Sequence

from app.models.schemas import DocumentChunk

import structlog

logger = structlog.get_logger(__name__)


def _tokenize(text: str) -> list[str]:
    """Simple whitespace + punctuation tokenizer for multilingual text."""
    text = text.lower()
    tokens = re.findall(r'\b\w+\b', text, re.UNICODE)
    return tokens


class BM25SparseEncoder:
    """
    Builds sparse vectors compatible with Qdrant's sparse vector format.
    Maps tokens → integer indices via a vocabulary hash.
    """

    def __init__(self):
        self._vocab: dict[str, int] = {}
        self._idf: dict[str, float] = {}
        self._avg_dl: float = 0.0
        self._k1: float = 1.5
        self._b: float = 0.75

    def fit(self, chunks: Sequence[DocumentChunk]) -> None:
        """Build IDF statistics from a corpus of chunks."""
        n = len(chunks)
        df: Counter = Counter()
        total_length = 0

        for chunk in chunks:
            tokens = set(_tokenize(chunk.text))
            for token in tokens:
                df[token] += 1
                if token not in self._vocab:
                    self._vocab[token] = abs(hash(token)) % (2**31)
            total_length += len(_tokenize(chunk.text))

        self._avg_dl = total_length / max(n, 1)

        for token, freq in df.items():
            self._idf[token] = math.log((n - freq + 0.5) / (freq + 0.5) + 1.0)

    def encode(self, text: str) -> dict:
        """Encode text into a sparse vector {indices: [...], values: [...]}."""
        tokens = _tokenize(text)
        dl = len(tokens)
        tf = Counter(tokens)

        indices = []
        values = []

        for token, count in tf.items():
            if token in self._vocab:
                idx = self._vocab[token]
                idf = self._idf.get(token, 0.0)
                tf_score = (count * (self._k1 + 1)) / (count + self._k1 * (1 - self._b + self._b * dl / max(self._avg_dl, 1)))
                score = idf * tf_score

                if score > 0:
                    indices.append(idx)
                    values.append(score)

        return {"indices": indices, "values": values}

    def encode_query(self, query: str) -> dict:
        """Encode a query into a sparse vector (simpler TF weighting)."""
        tokens = _tokenize(query)
        tf = Counter(tokens)

        indices = []
        values = []

        for token, count in tf.items():
            idx = self._vocab.get(token) or abs(hash(token)) % (2**31)
            idf = self._idf.get(token, 1.0)
            score = idf * count

            if score > 0:
                indices.append(idx)
                values.append(score)

        return {"indices": indices, "values": values}
