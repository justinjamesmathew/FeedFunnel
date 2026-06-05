"""X/Twitter content generator — calibrated short-form drafts.

Takes intelligence signals (trends, pain points, competitor data) and
produces X-format drafts: hot takes, stat-driven tweets, threads.
"""

from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent

log = logging.getLogger("x_writer")

# ── content type definitions ─────────────────────────────────────────

CONTENT_TYPES = {
    "hot_take": {
        "description": "Single tweet with an opinion on a current trend",
        "optimal_length": "80-180 chars",
        "voice": "opinionated, punchy, slightly contrarian",
    },
    "stat_tweet": {
        "description": "Data-driven observation, usually from trend/pain point analysis",
        "optimal_length": "100-200 chars",
        "voice": "informative, evidence-backed",
    },
    "thread": {
        "description": "3-8 tweet series unpacking a theme",
        "optimal_length": "200-400 chars per tweet, 3-8 tweets total",
        "voice": "narrative, builds an argument across tweets",
    },
    "question": {
        "description": "Open-ended question to drive engagement",
        "optimal_length": "60-140 chars",
        "voice": "curious, conversational",
    },
}

# ── prompt templates ─────────────────────────────────────────────────

def _build_hot_take_prompt(
    trend: dict | None = None,
    pain_point: dict | None = None,
    competitor: dict | None = None,
    brand_voice: str | None = None,
) -> tuple[str, str]:
    """Build system + user prompt for a single hot take tweet."""

    signal_block = ""
    if trend:
        signal_block += (
            f"Trending signal: '{trend.get('term')}' is up {trend.get('change_pct', 0)}% "
            f"with {trend.get('recent_count', 0)} mentions in the last 72h.\n"
        )
    if pain_point:
        signal_block += (
            f"Pain point: '{pain_point.get('display_name')}' appears in "
            f"{pain_point.get('count', 0)} recent discussions.\n"
        )
    if competitor:
        signal_block += (
            f"Tool mention: '{competitor.get('tool')}' mentioned "
            f"{competitor.get('mention_count', 0)}x with "
            f"{competitor.get('sentiment_score', 50)}% positive sentiment.\n"
        )

    system = (
        "You write concise, opinionated tweets about AI coding agents and tools. "
        "Your audience is builders, developers, and AI practitioners. "
        "Ground claims in the provided signal. "
        "Keep it under 180 characters. No hashtags. No emoji unless it adds signal. "
        "Write like a smart colleague who's seen things — not a marketing bot. "
        "Return JSON only with keys: tweet_text, rationale."
    )
    if brand_voice:
        system += f"\nBrand voice notes: {brand_voice}"

    user = (
        "Write a single hot-take tweet (under 180 chars) reacting to this signal. "
        "Be opinionated but evidence-adjacent. No hype. No 'revolutionary' language.\n\n"
        f"{signal_block}\n"
        'Return JSON: {"tweet_text": "...", "rationale": "why this works"}'
    )
    return system, user


def _build_thread_prompt(
    trend: dict | None = None,
    pain_points: list[dict] | None = None,
    topics: list[dict] | None = None,
    brand_voice: str | None = None,
) -> tuple[str, str]:
    """Build prompts for a multi-tweet thread."""

    context_blocks = []
    if trend:
        context_blocks.append(
            f"Trending: '{trend['term']}' up {trend['change_pct']}% "
            f"({trend['recent_count']} mentions in 72h)"
        )
    if pain_points:
        top = pain_points[:3]
        context_blocks.append(
            "Pain points: " + ", ".join(f"{p['display_name']} ({p['count']}x)" for p in top)
        )
    if topics:
        top_t = topics[:3]
        context_blocks.append(
            "Topics: " + ", ".join(f"{t['display_name']} ({t['count']}x)" for t in top_t)
        )

    context = "\n".join(context_blocks)

    system = (
        "You write thoughtful X/Twitter threads about AI tools and engineering practice. "
        "Each tweet is self-contained but the series builds a coherent argument. "
        "No hashtags. Minimal emoji. Plain-spoken, evidence-adjacent. "
        "Return JSON only with keys: tweets (array of strings), hook_tweet, thread_summary. "
        "3-6 tweets total. Each tweet under 250 chars."
    )
    if brand_voice:
        system += f"\nBrand voice notes: {brand_voice}"

    user = (
        "Write a thread unpacking the following signal from community discussions. "
        "The thread should feel like field observations, not a report. "
        "Start with a hook tweet that makes someone stop scrolling.\n\n"
        f"{context}\n\n"
        'Return JSON: {"tweets": [...], "hook_tweet": "...", "thread_summary": "..."}'
    )
    return system, user


# ── AI-backed generation ─────────────────────────────────────────────


def _try_ai_generate(
    system: str, user: str, max_tokens: int = 300
) -> dict[str, Any] | None:
    try:
        from src.linkedin_ai import OpenRouterClient

        client = OpenRouterClient()
    except Exception as exc:
        log.info("X writer AI unavailable: %s", exc)
        return None

    try:
        resp = client.messages.create(
            model=client.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            temperature=0.75,
        )
        text = resp.content[0].text.strip()
        return json.loads(text)
    except Exception as exc:
        log.info("X writer AI call failed: %s", exc)
        return None


# ── public generators ────────────────────────────────────────────────


def generate_hot_take(
    trend: dict | None = None,
    pain_point: dict | None = None,
    competitor: dict | None = None,
    brand_voice: str | None = None,
) -> dict[str, Any] | None:
    """Generate a single hot-take tweet from a signal."""
    system, user = _build_hot_take_prompt(trend, pain_point, competitor, brand_voice)
    result = _try_ai_generate(system, user, max_tokens=200)
    if result:
        result["content_type"] = "hot_take"
    return result


def generate_thread(
    trend: dict | None = None,
    pain_points: list[dict] | None = None,
    topics: list[dict] | None = None,
    brand_voice: str | None = None,
) -> dict[str, Any] | None:
    """Generate a multi-tweet thread from signals."""
    system, user = _build_thread_prompt(trend, pain_points, topics, brand_voice)
    result = _try_ai_generate(system, user, max_tokens=800)
    if result:
        result["content_type"] = "thread"
    return result


def generate_content_batch(
    report: dict[str, Any],
    brand_voice: str | None = None,
    count: int = 3,
) -> list[dict[str, Any]]:
    """Generate a batch of X content of mixed types from a full intelligence report.

    Produces a mix of hot takes, stat tweets, and optionally a thread.
    """
    drafts: list[dict[str, Any]] = []

    trends = report.get("trends", [])
    pain_points = report.get("pain_points", [])
    competitors = report.get("competitors", [])
    topics = report.get("topics", [])

    # Hot takes from trends
    for t in trends[:count]:
        d = generate_hot_take(trend=t, brand_voice=brand_voice)
        if d:
            d["source_signal"] = f"trend: {t['term']}"
            drafts.append(d)
        if len(drafts) >= count:
            break

    # Hot takes from pain points
    for p in pain_points[:count]:
        d = generate_hot_take(pain_point=p, brand_voice=brand_voice)
        if d:
            d["source_signal"] = f"pain_point: {p['label']}"
            drafts.append(d)
        if len(drafts) >= count * 2:
            break

    # One thread from top signal
    if trends or pain_points:
        d = generate_thread(
            trend=trends[0] if trends else None,
            pain_points=pain_points[:3],
            topics=topics[:3],
            brand_voice=brand_voice,
        )
        if d:
            d["source_signal"] = "thread: top signals"
            drafts.append(d)

    return drafts


# ── human-in-the-loop queue ──────────────────────────────────────────


QUEUE_DIR = ROOT / "data" / "x_queue"
PUBLISHED_DIR = ROOT / "data" / "x_published"
REJECTED_DIR = ROOT / "data" / "x_rejected"


def _ensure_dirs() -> None:
    for d in [QUEUE_DIR, PUBLISHED_DIR, REJECTED_DIR]:
        d.mkdir(parents=True, exist_ok=True)


def save_to_queue(draft: dict[str, Any]) -> str:
    """Save a draft as a JSON file in the review queue. Returns filename."""
    _ensure_dirs()
    timestamp = int(time.time())
    content_type = draft.get("content_type", "tweet")
    filename = f"{timestamp}_{content_type}_{len(list(QUEUE_DIR.iterdir()))}.json"
    path = QUEUE_DIR / filename

    draft["_meta"] = {
        "created_at": timestamp,
        "filename": filename,
        "status": "pending",
        "content_type": content_type,
    }

    path.write_text(json.dumps(draft, indent=2))
    log.info("Saved X draft: %s", filename)
    return filename


def list_queue(status: str = "pending") -> list[dict[str, Any]]:
    """List drafts in queue, optionally filtered by status."""
    _ensure_dirs()
    drafts = []
    for f in sorted(QUEUE_DIR.glob("*.json")):
        d = json.loads(f.read_text())
        if d.get("_meta", {}).get("status") == status or status == "all":
            d["_meta"]["filepath"] = str(f)
            drafts.append(d)
    return drafts


def approve_draft(filename: str) -> bool:
    """Mark a draft as approved (moves to approved state; ready for posting)."""
    path = QUEUE_DIR / filename
    if not path.exists():
        log.warning("Draft not found: %s", filename)
        return False
    d = json.loads(path.read_text())
    d["_meta"]["status"] = "approved"
    d["_meta"]["approved_at"] = int(time.time())
    path.write_text(json.dumps(d, indent=2))
    return True


def reject_draft(filename: str) -> bool:
    """Move a draft to the rejected directory."""
    path = QUEUE_DIR / filename
    if not path.exists():
        return False
    d = json.loads(path.read_text())
    d["_meta"]["status"] = "rejected"
    d["_meta"]["rejected_at"] = int(time.time())
    reject_path = REJECTED_DIR / filename
    reject_path.write_text(json.dumps(d, indent=2))
    path.unlink()
    return True


def mark_published(filename: str, post_id: str | None = None) -> bool:
    """Move a published draft to the archive."""
    path = QUEUE_DIR / filename
    if not path.exists():
        return False
    d = json.loads(path.read_text())
    d["_meta"]["status"] = "published"
    d["_meta"]["published_at"] = int(time.time())
    if post_id:
        d["_meta"]["post_id"] = post_id
    pub_path = PUBLISHED_DIR / filename
    pub_path.write_text(json.dumps(d, indent=2))
    path.unlink()
    return True


# ── CLI ──────────────────────────────────────────────────────────────


def print_queue(status: str = "pending") -> None:
    drafts = list_queue(status)
    if not drafts:
        print(f"No {status} drafts in queue.")
        return
    print(f"\n{'='*60}")
    print(f"  X QUEUE — {status.upper()} ({len(drafts)} drafts)")
    print(f"{'='*60}")
    for i, d in enumerate(drafts, 1):
        meta = d.get("_meta", {})
        content_type = meta.get("content_type", "tweet")
        preview = ""
        if content_type == "thread":
            tweets = d.get("tweets", [])
            preview = tweets[0][:60] + "..." if tweets else "(empty thread)"
        else:
            preview = d.get("tweet_text", "")[:80]
        print(f"\n  [{i}] ({content_type}) {preview}")
        print(f"      File: {meta.get('filename')}")
        print(f"      Created: {meta.get('created_at')}")
        print(f"      Signal: {d.get('source_signal', 'none')}")
    print()


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    cmd = sys.argv[1] if len(sys.argv) > 1 else "generate"

    if cmd == "queue":
        print_queue(sys.argv[2] if len(sys.argv) > 2 else "pending")
    elif cmd == "generate":
        from src.intelligence import full_report

        report = full_report()
        from src.intelligence import print_report
        print_report(report)

        drafts = generate_content_batch(report)
        print(f"\nGenerated {len(drafts)} drafts")
        for d in drafts:
            fname = save_to_queue(d)
            ct = d.get("content_type", "tweet")
            preview = d.get("tweet_text", d.get("tweets", [""])[0])[:60]
            print(f"  \u2713 {fname}  [{ct}] {preview}...")
        print(f"\nReview: python -m src.x_writer queue")
    else:
        print("Commands: generate, queue, queue [status]")
