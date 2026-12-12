"""Embedding providers and chunking.

* ``openai``  - real semantic embeddings (text-embedding-3-*, truncated to
  ``EMBEDDING_DIM`` via the API's ``dimensions`` parameter).
* ``hashing`` - local feature-hashing vectors (word + bigram). This is a
  *lexical* similarity signal that keeps the vector pipeline working offline;
  it is labelled as such and is not presented as semantic search.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from app.core.config import get_settings

log = logging.getLogger(__name__)
_TOKEN = re.compile(r"[a-z0-9]+")


@dataclass
class Chunk:
    index: int
    page_number: int | None
    content: str


def chunk_pages(pages: list[tuple[int, str]], header: str = "", size: int | None = None, overlap: int | None = None,
                max_chunks: int = 400) -> list[Chunk]:
    """Split page texts into overlapping chunks; each chunk carries document metadata in ``header``."""
    s = get_settings()
    size = size or s.embedding_chunk_chars
    overlap = overlap if overlap is not None else s.embedding_chunk_overlap
    chunks: list[Chunk] = []
    if header:
        chunks.append(Chunk(0, None, header))
    for page_no, text in pages:
        text = " ".join((text or "").split())
        start = 0
        while start < len(text) and len(chunks) < max_chunks:
            piece = text[start:start + size]
            chunks.append(Chunk(len(chunks), page_no, (header[:300] + "\n" if header else "") + piece))
            if start + size >= len(text):
                break
            start += size - overlap
        if len(chunks) >= max_chunks:
            log.info("chunk limit %s reached; remaining pages are not embedded", max_chunks)
            break
    return chunks


class EmbeddingProvider(ABC):
    model: str
    semantic: bool

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashingEmbeddings(EmbeddingProvider):
    semantic = False

    def __init__(self, dim: int):
        self.dim = dim
        self.model = f"hashing-bow-{dim}"

    def _vec(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        tokens = _TOKEN.findall(text.lower())
        feats = tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:], strict=False)]
        for f in feats:
            h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "little")
            vec[h % self.dim] += 1.0 if (h >> 63) & 1 else -1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]


class OpenAIEmbeddings(EmbeddingProvider):
    semantic = True

    def __init__(self) -> None:
        s = get_settings()
        if not s.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is required for EMBEDDING_PROVIDER=openai")
        self.model = s.embedding_model
        self.dim = s.embedding_dim
        self.url = s.openai_base_url.rstrip("/") + "/embeddings"
        self.headers = {"Authorization": f"Bearer {s.openai_api_key}"}
        self.timeout = s.llm_timeout_seconds

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=10), reraise=True)
    def _batch(self, texts: list[str]) -> list[list[float]]:
        resp = httpx.post(self.url, headers=self.headers, timeout=self.timeout,
                          json={"model": self.model, "input": texts, "dimensions": self.dim})
        resp.raise_for_status()
        data = sorted(resp.json()["data"], key=lambda d: d["index"])
        return [d["embedding"] for d in data]

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), 64):
            out.extend(self._batch([t[:8000] for t in texts[i:i + 64]]))
        return out


def get_embedding_provider() -> EmbeddingProvider | None:
    s = get_settings()
    if s.embedding_provider == "none":
        return None
    if s.embedding_provider == "openai":
        try:
            return OpenAIEmbeddings()
        except RuntimeError as exc:
            log.warning("%s - falling back to hashing embeddings", exc)
    return HashingEmbeddings(s.embedding_dim)


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)
