"""Ring 3 Ollama /api/embed adapter implementing EmbedderPort, with an offline mock (FR-4001)."""

from __future__ import annotations

import hashlib
import math
import re

from alos.adapters.outbound._http import parse_http_base_url, post_json

_TOKEN = re.compile(r"[a-z0-9]+")
_MOCK_DIM = 256


def _mock_vector(text: str) -> list[float]:
    """Hashed bag-of-words vector: deterministic, offline, and topical enough for tests."""
    vec = [0.0] * _MOCK_DIM
    for tok in _TOKEN.findall(text.lower()):
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=4).digest()
        vec[int.from_bytes(digest, "big") % _MOCK_DIM] += 1.0
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


class OllamaEmbedder:
    """Local embeddings over Ollama ``POST /api/embed``, sent in batches, order preserved."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        model: str = "nomic-embed-text",
        *,
        mock_mode: bool = False,
        timeout: float = 60.0,
        batch_size: int = 32,
    ) -> None:
        self.base_url = parse_http_base_url(base_url, "Ollama")
        self.model, self.mock_mode = model.removeprefix("ollama/"), mock_mode
        self.timeout, self.batch_size = timeout, max(1, batch_size)

    def _batch(self, texts: list[str]) -> list[list[float]]:
        body = {"model": self.model, "input": texts, "truncate": True}
        code, data, reason = post_json(f"{self.base_url}/api/embed", body, timeout=self.timeout)
        if code >= 400:
            raise RuntimeError(f"Ollama HTTP {code}: {reason}")
        vecs = data.get("embeddings") or []
        if len(vecs) != len(texts):
            raise RuntimeError(f"Ollama embed returned {len(vecs)} vectors, expected {len(texts)}")
        return [[float(x) for x in v] for v in vecs]

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Return one vector per text, in input order."""
        if self.mock_mode:
            return [_mock_vector(t) for t in texts]
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            out.extend(self._batch(texts[i : i + self.batch_size]))
        return out
