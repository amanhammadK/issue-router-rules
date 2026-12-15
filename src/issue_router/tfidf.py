"""Transparent pure-stdlib TF-IDF cosine similarity scorer for ticket routing."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_./-]*")

DEFAULT_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "but",
        "by",
        "for",
        "from",
        "has",
        "have",
        "in",
        "into",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "our",
        "that",
        "the",
        "their",
        "this",
        "to",
        "was",
        "we",
        "were",
        "with",
        "when",
        "where",
        "which",
        "while",
    }
)


def tokenize(text: str, stopwords: frozenset[str] = DEFAULT_STOPWORDS) -> list[str]:
    """Extract normalized lowercase tokens from text, expanding compound delimiters."""
    raw_tokens = _TOKEN_RE.findall(text.lower())
    tokens: list[str] = []
    for tok in raw_tokens:
        cleaned = tok.strip("._/-")
        if not cleaned or len(cleaned) < 2:
            continue
        if cleaned not in stopwords:
            tokens.append(cleaned)
        # Also emit sub-parts for snake_case / kebab-case / dot.paths so
        # e.g. `oauth_token` matches both `oauth_token` and `oauth` / `token`.
        if any(sep in cleaned for sep in ("_", "-", ".", "/")):
            for part in re.split(r"[_./-]+", cleaned):
                if len(part) >= 2 and part not in stopwords and part != cleaned:
                    tokens.append(part)
    return tokens


class TfIdfScorer:
    """Smooth-IDF, sublinear-TF cosine similarity scorer with per-term explanations."""

    def __init__(
        self,
        corpus_documents: Iterable[str] = (),
        stopwords: frozenset[str] = DEFAULT_STOPWORDS,
    ) -> None:
        self._stopwords = stopwords
        self._doc_count = 0
        self._doc_freq: Counter[str] = Counter()
        self.fit_documents(corpus_documents)

    @property
    def document_count(self) -> int:
        return self._doc_count

    def fit_documents(self, documents: Iterable[str]) -> None:
        """Update document frequencies from an iterable of reference texts."""
        for doc in documents:
            terms = set(tokenize(doc, self._stopwords))
            if not terms:
                continue
            self._doc_count += 1
            for term in terms:
                self._doc_freq[term] += 1

    def idf(self, term: str) -> float:
        """Compute smooth inverse document frequency: log((1 + N) / (1 + df)) + 1."""
        df = self._doc_freq.get(term, 0)
        return math.log((1.0 + self._doc_count) / (1.0 + df)) + 1.0

    def vectorize(self, tokens: Sequence[str]) -> dict[str, float]:
        """Convert token sequence into an L2-normalized TF-IDF vector."""
        if not tokens:
            return {}
        counts = Counter(tokens)
        weighted: dict[str, float] = {}
        norm_sq = 0.0
        for term, freq in counts.items():
            tf = 1.0 + math.log(freq)
            val = tf * self.idf(term)
            weighted[term] = val
            norm_sq += val * val
        if norm_sq <= 0.0:
            return {}
        inv_norm = 1.0 / math.sqrt(norm_sq)
        return {term: val * inv_norm for term, val in weighted.items()}

    def score_keywords(
        self,
        ticket_text: str,
        keywords: Sequence[str],
    ) -> tuple[float, dict[str, float]]:
        """Score a ticket against a keyword list using TF-IDF cosine similarity.

        Returns `(similarity_score, term_contributions)` where `similarity_score`
        is in `[0.0, 1.0]` and `term_contributions` maps each matched term to its
        exact additive contribution to the cosine dot product.
        """
        if not ticket_text.strip() or not keywords:
            return 0.0, {}

        doc_tokens = tokenize(ticket_text, self._stopwords)
        query_tokens: list[str] = []
        for kw in keywords:
            query_tokens.extend(tokenize(kw, self._stopwords))

        if not doc_tokens or not query_tokens:
            return 0.0, {}

        doc_vec = self.vectorize(doc_tokens)
        query_vec = self.vectorize(query_tokens)

        contributions: dict[str, float] = {}
        total = 0.0
        for term, q_weight in query_vec.items():
            d_weight = doc_vec.get(term)
            if d_weight is not None:
                contrib = q_weight * d_weight
                contributions[term] = contrib
                total += contrib

        # Sort contributions descending for transparent reporting
        ordered = dict(sorted(contributions.items(), key=lambda kv: (-kv[1], kv[0])))
        return min(1.0, max(0.0, total)), ordered
