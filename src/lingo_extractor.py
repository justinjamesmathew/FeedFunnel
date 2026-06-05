"""Lingo extraction: build vocabulary/style profiles from archived posts.

Extracts recurring terms, phrases, and discursive patterns from Reddit
discussions so the article engine can write using community-consistent
language rather than generic AI phrasing.
"""

from __future__ import annotations

import logging
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any

from src import database as db

log = logging.getLogger("lingo_extractor")

# ── cleaners ──────────────────────────────────────────────────────────

_WS_RE = re.compile(r"\s+")
_PUNC_RE = re.compile(r"[^\w\s\-/+#@]")
_TOKEN_RE = re.compile(r"\b[a-zA-Z]{3,}\b")


def _clean(text: str) -> str:
    text = _WS_RE.sub(" ", text)
    text = _PUNC_RE.sub("", text)
    return text.strip().lower()


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(_clean(text))


# ── n-gram extraction ─────────────────────────────────────────────────


def extract_ngrams(
    texts: list[str],
    ns: list[int] | None = None,
    min_freq: int = 2,
) -> dict[int, list[tuple[str, int]]]:
    """Extract token-level n-grams (n=2 and n=3 by default) from a list of texts.

    Returns dict: {n: [(ngram_str, frequency), ...]}.
    """
    if ns is None:
        ns = [2, 3]
    all_tokens = [_tokenize(t) for t in texts]
    result: dict[int, Counter] = {n: Counter() for n in ns}

    for tokens in all_tokens:
        for n in ns:
            for i in range(len(tokens) - n + 1):
                ngram = " ".join(tokens[i : i + n])
                result[n][ngram] += 1

    return {
        n: [(phrase, freq) for phrase, freq in c.most_common() if freq >= min_freq]
        for n, c in result.items()
    }


# ── terminology discovery ─────────────────────────────────────────────

# Nouns/named-entities that occur consistently across posts
_TERM_PATTERN = re.compile(r"\b([A-Z][a-zA-Z0-9]+(?:\s+[A-Z][a-zA-Z0-9]+)*)\b")


def extract_terms(texts: list[str], min_freq: int = 2) -> list[tuple[str, int]]:
    """Find capitalized multi-word terms (tools, models, libraries) that recur."""
    counter: Counter = Counter()
    for text in texts:
        for m in _TERM_PATTERN.finditer(text):
            term = m.group(1).strip()
            if len(term.split()) > 3:
                continue
            if term.lower() in (
                "the", "this", "that", "these", "those", "there", "here",
                "what", "when", "where", "which", "while", "with", "will",
            ):
                continue
            if not any(c.isupper() for c in term):
                continue
            counter[term] += 1
    return [(t, f) for t, f in counter.most_common() if f >= min_freq]


# ── discourse patterns ────────────────────────────────────────────────

# Phrases that signal the way Reddit users introduce evidence, disagree,
# hedge, or emphasise.
_DISCOURSE_MARKERS = {
    "disagreement": re.compile(
        r"\b(actually|honestly|to be fair|in my experience|"
        r"that said|having said that|counterpoint|"
        r"i disagree|not sure|ymmv|your mileage may vary)\b",
        re.I,
    ),
    "hedging": re.compile(
        r"\b(kind of|sort of|i think|probably|maybe|might be|"
        r"seems like|feels like|i'd say|arguably|depending on)\b",
        re.I,
    ),
    "emphasis": re.compile(
        r"\b(honestly|literally|seriously|exactly|precisely|"
        r"especially|crucially|importantly|worth noting)\b",
        re.I,
    ),
    "evidence": re.compile(
        r"\b(i've found|in practice|from experience|in our case|"
        r"we switched|we tried|we moved|we use|running|tested|benchmarked)\b",
        re.I,
    ),
}


def discourse_profile(texts: list[str]) -> dict[str, float]:
    """Count discourse markers as fraction of total words across all texts."""
    total_words = sum(len(_tokenize(t)) for t in texts)
    if not total_words:
        return {}
    hits = {label: 0 for label in _DISCOURSE_MARKERS}
    for text in texts:
        lower = text.lower()
        for label, pattern in _DISCOURSE_MARKERS.items():
            hits[label] += len(pattern.findall(lower))
    return {
        label: round(count / total_words * 1000, 2)  # per 1k words
        for label, count in hits.items()
    }


# ── subreddit voice signature ─────────────────────────────────────────


def voice_profile(
    texts: list[str],
    ngram_ns: list[int] | None = None,
) -> dict[str, Any]:
    """Full profile: n-grams, terms, discourse markers."""
    if ngram_ns is None:
        ngram_ns = [2, 3]
    return {
        "ngrams": extract_ngrams(texts, ns=ngram_ns),
        "terms": extract_terms(texts),
        "discourse": discourse_profile(texts),
    }


# ── DB-backed helpers ─────────────────────────────────────────────────


def build_archive_profile(since_ts: int | None = None) -> dict[str, Any]:
    """Build voice profile from all candidate posts in the DB."""
    from src.database import connect

    with connect() as conn:
        if since_ts:
            rows = db.candidate_posts_since(conn, since_ts)
        else:
            rows = db.candidate_posts_since(conn, 0)

    texts = [f"{r['post_title']} {r['post_body'] or ''}" for r in rows]
    if not texts:
        return {"ngrams": {}, "terms": [], "discourse": {}, "post_count": 0, "subreddits": []}

    profile = voice_profile(texts)
    profile["post_count"] = len(rows)
    profile["subreddits"] = list({r["subreddit"] for r in rows})
    return profile


def subreddit_voice(subreddit: str) -> dict[str, Any]:
    """Voice profile limited to a single subreddit."""
    from src.database import connect

    with connect() as conn:
        rows = conn.execute(
            "SELECT post_title, post_body FROM candidate_posts WHERE subreddit = ?",
            (subreddit,),
        ).fetchall()

    texts = [f"{r['post_title']} {r['post_body'] or ''}" for r in rows]
    if not texts:
        return {"ngrams": {}, "terms": [], "discourse": {}, "post_count": 0}
    profile = voice_profile(texts)
    profile["post_count"] = len(rows)
    return profile


# ── CLI smoke test ────────────────────────────────────────────────────


def print_profile(profile: dict[str, Any]) -> None:
    print(f"Posts profiled: {profile.get('post_count', 0)}")
    if profile.get("subreddits"):
        print(f"Subreddits: {', '.join(profile['subreddits'])}")
    print()
    if profile.get("terms"):
        print(f"Top terms ({len(profile['terms'])}):")
        for t, f in profile["terms"][:20]:
            print(f"  {t:40s} x{f}")
        print()
    for n in (2, 3):
        ngrams = profile.get("ngrams", {}).get(n, [])
        if ngrams:
            print(f"Top {n}-grams:")
            for phrase, freq in ngrams[:15]:
                print(f"  {phrase:40s} x{freq}")
            print()
    disc = profile.get("discourse", {})
    if disc:
        print("Discourse markers (per 1k words):")
        total = sum(disc.values())
        for label, rate in sorted(disc.items(), key=lambda x: -x[1]):
            pct = round(rate / total * 100, 1) if total else 0
            print(f"  {label:15s} {rate:>6.2f}/1k  ({pct}%)")
        print()


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    sub = sys.argv[1] if len(sys.argv) > 1 else None

    if sub:
        profile = subreddit_voice(sub)
        print(f"\n=== Voice profile: r/{sub} ===\n")
    else:
        profile = build_archive_profile()
        print("\n=== Voice profile: all archived posts ===\n")
    print_profile(profile)
