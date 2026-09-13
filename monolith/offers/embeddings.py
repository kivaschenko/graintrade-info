import math
import re

DIMENSIONS = 64


def text_to_embedding(text: str) -> list[float]:
    vector = [0.0] * DIMENSIONS
    for token in re.findall(r"[\w\-]+", (text or "").lower()):
        idx = hash(token) % DIMENSIONS
        vector[idx] += 1.0
    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0:
        return vector
    return [v / norm for v in vector]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b:
        return 0.0
    return sum(x * y for x, y in zip(a, b))
