"""Anonymous RSS-based Reddit fetcher.

Works without OAuth credentials by parsing Reddit's public RSS feeds.
Used as the primary backend — no approval process needed.
"""

from __future__ import annotations

import calendar
import html
import logging
import re
import time
from typing import Any, Iterable

import feedparser
import requests
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from src import config
from src.post_types import Post

log = logging.getLogger(__name__)

BASE = "https://www.reddit.com"
USER_AGENT = config.REDDIT_RSS_USER_AGENT
REQUEST_TIMEOUT = config.REDDIT_RSS_REQUEST_TIMEOUT

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _html_to_text(raw: str) -> str:
    text = _TAG_RE.sub("", raw)
    text = html.unescape(text)
    text = _WS_RE.sub(" ", text).strip()
    return text


def _parse_id(entry_id: str) -> str:
    return entry_id.removeprefix("t3_")


def _parse_author(entry: Any) -> str | None:
    author = getattr(entry, "author", None)
    if not author:
        return None
    return author.removeprefix("/u/").strip() or None


@retry(
    reraise=True,
    stop=stop_after_attempt(config.RETRY_STOP_AFTER_ATTEMPTS),
    wait=wait_exponential(
        multiplier=config.RETRY_WAIT_MULTIPLIER,
        min=config.RETRY_WAIT_MIN,
        max=config.RETRY_WAIT_MAX,
    ),
    retry=retry_if_exception_type((requests.RequestException,)),
)
def _get_feed(url: str) -> str:
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    return resp.text


def _fetch_subreddit_new(subreddit: str, limit: int) -> list[Post]:
    url = f"{BASE}/r/{subreddit}/new/.rss?limit={limit}"
    log.info("fetching RSS for r/%s (limit=%d)", subreddit, limit)
    try:
        body = _get_feed(url)
    except Exception as e:
        log.warning("RSS fetch failed for r/%s: %s", subreddit, e)
        return []
    feed = feedparser.parse(body)
    posts: list[Post] = []
    for entry in feed.entries[:limit]:
        try:
            pid = _parse_id(entry.id)
            content = ""
            if getattr(entry, "content", None):
                content = _html_to_text(entry.content[0].value)
            published = getattr(entry, "published_parsed", None) or getattr(entry, "updated_parsed", None)
            created_utc = int(calendar.timegm(published)) if published else int(time.time())
            posts.append(Post(
                id=pid,
                subreddit=subreddit,
                title=entry.title,
                body=content,
                permalink=entry.link,
                url=entry.link,
                author=_parse_author(entry),
                created_utc=created_utc,
            ))
        except Exception as e:
            log.warning("skipped malformed RSS entry in r/%s: %s", subreddit, e)
    return posts


def fetch_new_posts(subreddits: Iterable[str], limit: int = 25) -> list[Post]:
    out: list[Post] = []
    for sub in subreddits:
        out.extend(_fetch_subreddit_new(sub, limit))
    return out