"""Détection de doublons sans dépendance lourde (stdlib uniquement).

Score combiné = 0.5 * cosinus(trigrammes de caractères) + 0.5 * Jaccard(mots),
calculé sur un texte normalisé : minuscules, sans accents, sans ponctuation,
sans mots vides.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

STOPWORDS = set(
    """
    a au aux avec ce ces cet cette dans de des du elle en et eux il ils je la le les leur leurs lui ma mais me meme
    mes moi mon ne nos notre nous on ou par pas pour qu que qui sa se ses son sur ta te tes toi ton tu un une vos
    votre vous c d j l m n s t y ete etre avoir fait faire est sont a as ai avez ont sera plus moins tres bien
    aujourd hui aujourdhui ca cela si tout tous toute toutes comme donc alors aussi peu deja encore chaque quand
    the and of to in is it for on with your you
    """.split()
)

TRIGRAM_WEIGHT = 0.5
JACCARD_WEIGHT = 0.5


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(w for w in text.split() if w not in STOPWORDS and len(w) > 1)


def _trigrams(text: str) -> Counter:
    padded = f"  {text}  "
    return Counter(padded[i : i + 3] for i in range(len(padded) - 2))


def cosine_trigrams(a: str, b: str) -> float:
    ta, tb = _trigrams(a), _trigrams(b)
    if not ta or not tb:
        return 0.0
    dot = sum(ta[k] * tb[k] for k in ta.keys() & tb.keys())
    na = math.sqrt(sum(v * v for v in ta.values()))
    nb = math.sqrt(sum(v * v for v in tb.values()))
    return dot / (na * nb) if na and nb else 0.0


def jaccard_words(a: str, b: str) -> float:
    wa, wb = set(a.split()), set(b.split())
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


def similarity(a: str, b: str) -> float:
    na, nb = normalize(a), normalize(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return round(TRIGRAM_WEIGHT * cosine_trigrams(na, nb) + JACCARD_WEIGHT * jaccard_words(na, nb), 4)


def max_similarity(candidate: str, previous: list[str]) -> tuple[float, str | None]:
    """Renvoie (score max, conseil le plus proche) parmi les conseils précédents."""
    best, closest = 0.0, None
    for p in previous:
        s = similarity(candidate, p)
        if s > best:
            best, closest = s, p
    return best, closest


def is_duplicate(candidate: str, previous: list[str], threshold: float) -> tuple[bool, float, str | None]:
    score, closest = max_similarity(candidate, previous)
    return score > threshold, score, closest
