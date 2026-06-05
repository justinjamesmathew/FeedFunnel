"""Central configuration — env-overridable defaults.

Every constant here can be overridden by setting the matching environment
variable. This file is the single source of truth for all tunables.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _str(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    return int(raw) if raw not in (None, "") else default


def _float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    return float(raw) if raw not in (None, "") else default


# ---------- RSS / scraper tunables ----------

REQUEST_TIMEOUT = _int("REQUEST_TIMEOUT", 25)
REDDIT_RSS_REQUEST_TIMEOUT = _int("REDDIT_RSS_REQUEST_TIMEOUT", 20)
REDDIT_RSS_USER_AGENT = _str(
    "REDDIT_RSS_USER_AGENT", "FeedFunnel/1.0 (+https://github.com/your-username/FeedFunnel)"
)

# ---------- retry (shared across all HTTP callers) ----------

RETRY_STOP_AFTER_ATTEMPTS = _int("RETRY_STOP_AFTER_ATTEMPTS", 3)
RETRY_WAIT_MIN = _int("RETRY_WAIT_MIN", 2)
RETRY_WAIT_MAX = _int("RETRY_WAIT_MAX", 30)
RETRY_WAIT_MULTIPLIER = _int("RETRY_WAIT_MULTIPLIER", 2)

# ---------- AI agent / content discovery config ----------

REDDIT_AI_AGENTS_SUBREDDITS = _str(
    "REDDIT_AI_AGENTS_SUBREDDITS",
    "ClaudeCode,LocalLLaMA,Singularity,AgentTools,Artificial,selfhosted",
)
REDDIT_AI_KEYWORDS = _str(
    "REDDIT_AI_KEYWORDS",
    "claude,codex,hermes agent,ai agent,coding agent,autonomous agent,LLM agent,agent workflow",
)

# ---------- filesystem paths ----------

DATA_DIR = ROOT / "data"