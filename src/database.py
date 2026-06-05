"""SQLite persistence for FeedFunnel — candidate posts, article generations, n-grams."""

from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "feedfunnel.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS candidate_posts (
    post_id TEXT PRIMARY KEY,
    subreddit TEXT NOT NULL,
    post_title TEXT NOT NULL,
    post_body TEXT,
    post_url TEXT NOT NULL,
    post_created_utc INTEGER NOT NULL,
    score REAL NOT NULL,
    fetched_at INTEGER NOT NULL,
    num_comments INTEGER DEFAULT 0,
    author TEXT
);

CREATE TABLE IF NOT EXISTS post_ngrams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id TEXT NOT NULL,
    ngram TEXT NOT NULL,
    n INTEGER NOT NULL,
    frequency INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY(post_id) REFERENCES candidate_posts(post_id)
);

CREATE TABLE IF NOT EXISTS article_generations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    article_id TEXT NOT NULL,
    source_post_ids TEXT NOT NULL,
    article_json TEXT NOT NULL,
    model_used TEXT,
    generation_type TEXT,
    created_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_candidate_posts_fetched ON candidate_posts(fetched_at);
CREATE INDEX IF NOT EXISTS idx_candidate_posts_subreddit ON candidate_posts(subreddit);
CREATE INDEX IF NOT EXISTS idx_post_ngrams_n ON post_ngrams(n);
CREATE INDEX IF NOT EXISTS idx_post_ngrams_post ON post_ngrams(post_id);
CREATE INDEX IF NOT EXISTS idx_article_generations_created ON article_generations(created_at);
"""


@contextmanager
def connect(db_path: Path | str = DEFAULT_DB_PATH) -> Iterator[sqlite3.Connection]:
    """Open a connection with foreign keys on and dict-like rows."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | str = DEFAULT_DB_PATH) -> None:
    """Create (or migrate) the database schema."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with connect(db_path) as conn:
        conn.executescript(SCHEMA)


# ---------- candidate posts ----------


def insert_candidate_post(
    conn: sqlite3.Connection,
    *,
    post_id: str,
    subreddit: str,
    post_title: str,
    post_body: str,
    post_url: str,
    post_created_utc: int,
    score: float,
    num_comments: int = 0,
    author: str | None = None,
) -> None:
    conn.execute(
        """
        INSERT OR REPLACE INTO candidate_posts
            (post_id, subreddit, post_title, post_body, post_url, post_created_utc,
             score, fetched_at, num_comments, author)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            post_id, subreddit, post_title, post_body or "", post_url,
            post_created_utc, score, int(time.time()), num_comments, author,
        ),
    )


def candidate_posts_since(conn: sqlite3.Connection, since_ts: int) -> list[sqlite3.Row]:
    cur = conn.execute(
        """
        SELECT * FROM candidate_posts
        WHERE fetched_at >= ?
        ORDER BY score DESC, fetched_at DESC
        """,
        (since_ts,),
    )
    return cur.fetchall()


def candidate_posts_grouped_by_subreddit(
    conn: sqlite3.Connection, since_ts: int
) -> dict[str, list[sqlite3.Row]]:
    rows = candidate_posts_since(conn, since_ts)
    groups: dict[str, list[sqlite3.Row]] = {}
    for r in rows:
        groups.setdefault(r["subreddit"], []).append(r)
    return groups


# ---------- article generations ----------


def insert_article_generation(
    conn: sqlite3.Connection,
    *,
    article_id: str,
    source_post_ids: list[str],
    article_json: str,
    model_used: str | None = None,
    generation_type: str = "single",
) -> None:
    conn.execute(
        """
        INSERT INTO article_generations
            (article_id, source_post_ids, article_json, model_used, generation_type, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            article_id, ",".join(source_post_ids), article_json,
            model_used, generation_type, int(time.time()),
        ),
    )


def recent_article_generations(
    conn: sqlite3.Connection, limit: int = 10
) -> list[sqlite3.Row]:
    cur = conn.execute(
        "SELECT * FROM article_generations ORDER BY created_at DESC LIMIT ?",
        (limit,),
    )
    return cur.fetchall()


# ---------- n-grams ----------


def insert_ngrams(
    conn: sqlite3.Connection, *, post_id: str, ngrams: list[tuple[str, int]]
) -> None:
    """Insert (ngram_text, n) pairs for a post. Clears existing ngrams for the post first."""
    conn.execute("DELETE FROM post_ngrams WHERE post_id = ?", (post_id,))
    conn.executemany(
        "INSERT INTO post_ngrams (post_id, ngram, n, frequency) VALUES (?, ?, ?, 1)",
        [(post_id, ng, n) for ng, n in ngrams],
    )


def top_ngrams(
    conn: sqlite3.Connection, n: int = 2, since_ts: int | None = None, limit: int = 50
) -> list[sqlite3.Row]:
    """Most frequent n-grams of length N."""
    if since_ts:
        cur = conn.execute(
            """
            SELECT pn.ngram, COUNT(*) AS freq
            FROM post_ngrams pn
            JOIN candidate_posts cp ON cp.post_id = pn.post_id
            WHERE pn.n = ? AND cp.fetched_at >= ?
            GROUP BY pn.ngram
            ORDER BY freq DESC
            LIMIT ?
            """,
            (n, since_ts, limit),
        )
    else:
        cur = conn.execute(
            """
            SELECT pn.ngram, COUNT(*) AS freq
            FROM post_ngrams pn
            WHERE pn.n = ?
            GROUP BY pn.ngram
            ORDER BY freq DESC
            LIMIT ?
            """,
            (n, limit),
        )
    return cur.fetchall()


def subreddit_ngrams(
    conn: sqlite3.Connection, subreddit: str, n: int = 2, limit: int = 30
) -> list[sqlite3.Row]:
    """Distinctive n-grams for a specific subreddit."""
    cur = conn.execute(
        """
        SELECT pn.ngram, COUNT(*) AS freq
        FROM post_ngrams pn
        JOIN candidate_posts cp ON cp.post_id = pn.post_id
        WHERE pn.n = ? AND cp.subreddit = ?
        GROUP BY pn.ngram
        ORDER BY freq DESC
        LIMIT ?
        """,
        (n, subreddit, limit),
    )
    return cur.fetchall()