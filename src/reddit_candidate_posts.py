"""Candidate post fetching with keyword scoring and DB persistence."""

from __future__ import annotations

import logging
import time
from typing import Any

from src import config as cfg
from src import database as db
from src import reddit_rss
from src.lingo_extractor import extract_ngrams

log = logging.getLogger("reddit_candidate_posts")

AI_AGENT_SUBREDDITS = [
    s.strip() for s in cfg.REDDIT_AI_AGENTS_SUBREDDITS.split(",") if s.strip()
]
AI_AGENT_KEYWORDS = [
    s.strip().lower() for s in cfg.REDDIT_AI_KEYWORDS.split(",") if s.strip()
]
TOOL_NAMES = ["claude code", "codex", "hermes", "cursor", "aider", "copilot", "openai codex"]


def _score_post(title: str, subreddit: str, score_hint: int = 0) -> float:
    text = f"{title} /r/{subreddit}".lower()
    sc = float(score_hint)
    for kw in AI_AGENT_KEYWORDS:
        if kw in text:
            sc += 1.0
    for tool in TOOL_NAMES:
        if tool in text:
            sc += 2.0
    return min(sc, 10.0)


def _persist_candidates(posts: list) -> None:
    """Save all fetched posts to DB and extract n-grams."""
    try:
        db.init_db()
        with db.connect() as conn:
            for post in posts:
                created = getattr(post, "created_utc", int(time.time()))
                if isinstance(created, float):
                    created = int(created)
                db.insert_candidate_post(
                    conn,
                    post_id=post.id,
                    subreddit=post.subreddit,
                    post_title=post.title,
                    post_body=post.body or "",
                    post_url=post.url,
                    post_created_utc=created,
                    score=float(_score_post(post.title, post.subreddit)),
                    author=getattr(post, "author", None),
                )
                text = f"{post.title} {post.body or ''}"
                ngrams_all = extract_ngrams([text], ns=[2, 3], min_freq=1)
                flat = []
                for n, items in ngrams_all.items():
                    flat.extend((ng, n) for ng, _ in items)
                if flat:
                    db.insert_ngrams(conn, post_id=post.id, ngrams=flat)
    except Exception as exc:
        log.warning("Candidate post persistence skipped: %s", exc)


def fetch_candidate_posts(max_posts: int = 60) -> list[dict[str, object]]:
    """Fetch and score candidate posts from RSS. Persists all to DB."""
    posts = reddit_rss.fetch_new_posts(AI_AGENT_SUBREDDITS, limit=50)

    _persist_candidates(posts)

    candidates: list[dict[str, object]] = []
    seen: set[tuple[str, str]] = set()
    for post in posts:
        key = (post.subreddit, post.title)
        if key in seen:
            continue
        seen.add(key)
        sc = _score_post(post.title, post.subreddit)
        if sc >= 2.5:
            candidates.append(
                {
                    "score": sc,
                    "subreddit": post.subreddit,
                    "title": post.title,
                    "url": post.url,
                    "post_id": post.id,
                    "body": post.body or "",
                }
            )
    candidates.sort(key=lambda x: x["score"], reverse=True)
    return candidates[:max_posts]