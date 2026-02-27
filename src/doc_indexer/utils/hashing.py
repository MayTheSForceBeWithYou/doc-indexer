"""Content hashing utilities."""
import hashlib


def sha256_str(text: str) -> str:
    """Return hex SHA-256 of a UTF-8 string."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    """Return hex SHA-256 of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def simhash(text: str, n_bits: int = 64) -> int:
    """Compute a 64-bit SimHash fingerprint for near-duplicate detection.

    Two documents with Hamming distance ≤ threshold are near-duplicates.
    """
    tokens = text.lower().split()
    # Build 3-grams (fall back to unigrams for short texts)
    if len(tokens) >= 3:
        grams = [" ".join(tokens[i : i + 3]) for i in range(len(tokens) - 2)]
    else:
        grams = tokens

    v = [0] * n_bits
    for gram in grams:
        h = int(hashlib.md5(gram.encode("utf-8")).hexdigest(), 16)
        for i in range(n_bits):
            if h & (1 << i):
                v[i] += 1
            else:
                v[i] -= 1

    result = 0
    for i in range(n_bits):
        if v[i] > 0:
            result |= 1 << i
    return result


def hamming_distance(a: int, b: int) -> int:
    """Count differing bits between two integers."""
    return bin(a ^ b).count("1")
