"""Shared dataclass for posts across all platform clients."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class Post:
    """Normalised post/thread across any platform."""

    id: str
    subreddit: str
    title: str
    body: str
    permalink: str
    url: str
    author: str | None = None
    created_utc: int = 0
    num_comments: int = 0
    # hatches for extra fields without subclassing
    _extra: dict[str, Any] | None = None