import math

from app.services.embeddings import _local_embedding


def test_local_embedding_is_deterministic_and_normalized():
    first = _local_embedding("dynamic programming graph", 64)
    second = _local_embedding("dynamic programming graph", 64)
    assert first == second
    assert math.isclose(math.sqrt(sum(value * value for value in first)), 1.0)


def test_local_embedding_preserves_shared_term_similarity():
    left = _local_embedding("python graph algorithm", 256)
    related = _local_embedding("graph algorithm tutorial", 256)
    unrelated = _local_embedding("cooking bread recipe", 256)
    related_score = sum(a * b for a, b in zip(left, related, strict=True))
    unrelated_score = sum(a * b for a, b in zip(left, unrelated, strict=True))
    assert related_score > unrelated_score
