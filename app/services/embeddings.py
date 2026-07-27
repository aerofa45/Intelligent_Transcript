import hashlib
import math
import re

from openai import AsyncOpenAI

from app.core.config import get_settings

TOKEN_RE = re.compile(r"[a-z0-9]+")


def _local_embedding(text: str, dimensions: int) -> list[float]:
    """Create a deterministic, private lexical embedding for zero-cost local search."""
    vector = [0.0] * dimensions
    tokens = TOKEN_RE.findall(text.lower())
    for token in tokens:
        digest = hashlib.blake2b(token.encode(), digest_size=8).digest()
        bucket = int.from_bytes(digest[:4], "big") % dimensions
        sign = 1.0 if digest[4] & 1 else -1.0
        vector[bucket] += sign
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


async def embed_texts(texts: list[str]) -> list[list[float]]:
    settings = get_settings()
    if not settings.openai_api_key:
        return [_local_embedding(text, settings.embedding_dimensions) for text in texts]
    client = AsyncOpenAI(api_key=settings.openai_api_key)
    result = await client.embeddings.create(model=settings.embedding_model, input=texts)
    return [item.embedding for item in result.data]
