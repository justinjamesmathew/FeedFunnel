"""Intelligence layer: trend detection, pain point clustering, competitor tracking.

Reads from the candidate_posts archive (fed by RSS ingestion) and produces
actionable signals for content generation across channels.
"""

from __future__ import annotations

import logging
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any

from src import database as db

log = logging.getLogger("intelligence")

# ── keyword taxonomies ───────────────────────────────────────────────

PAIN_POINT_KEYWORDS = [
    ("verification", r"\b(verify|review|check|audit|validat|proofread|double.?check)\b"),
    ("context_limits", r"\b(context window|token limit|truncat|memory loss|forget)\b"),
    ("cost", r"\b(cost|price|billing|spend|burn|expensive|cheap|rate.limit)\b"),
    ("reliability", r"\b(hallucinat|wrong|incorrect|bug|break|fail|error|crash|stuck|loop)\b"),
    ("integration", r"\b(setup|config|onboard|install|compat|migrat|legacy)\b"),
    ("security", r"\b(secur|privacy|data leak|sandbox|permission|auth)\b"),
    ("speed", r"\b(slow|latency|wait|takes long|timeout|respond)\b"),
    ("quality", r"\b(quality|accurac|result|output|useful|helpful|garbage|noise)\b"),
]

TOOL_KEYWORDS = [
    "claude code", "codex", "cursor", "aider", "copilot", "hermes",
    "claude", "openai", "anthropic", "gemini", "gpt-4", "gpt-4o",
    "claude sonnet", "claude opus", "deepseek", "llama", "qwen",
]

TOPIC_KEYWORDS = [
    ("multi_agent", r"\b(multi.?agent|orchestrat|coordinat|parallel|swarm)\b"),
    ("code_gen", r"\b(code gen|generate|writ(e|ing) code|automat|scaffold)\b"),
    ("agent_loop", r"\b(agent loop|feedback|iterate|self.?correct|retry)\b"),
    ("benchmark", r"\b(benchmark|eval|score|leaderboard|compare|test suite)\b"),
    ("workflow", r"\b(workflow|pipeli|process|CI|CD|deploy|ship)\b"),
    ("local", r"\b(local|offline|self.?host|on.?prem|private)\b"),
    ("open_source", r"\b(open.?source|MIT|Apache|GPL|github|repo)\b"),
    ("rag", r"\b(RAG|retriev|embed|vector|search|knowledge base)\b"),
    ("mcp", r"\b(MCP|protocol|plugin|extens|tool use|function call)\b"),
]

DISAGREEMENT_PATTERN = re.compile(
    r"\b(but|actually|however|counterpoint|that said|"
    r"not sure|disagree|ymmv|mileage|depends|"
    r"in practice|from experience|in our case)\b", re.I
)

# ── helpers ──────────────────────────────────────────────────────────


def _texts_since(since_ts: int) -> list[dict]:
    """Fetch candidate posts as {text, subreddit, title, created_utc} dicts."""
    with db.connect() as conn:
        rows = db.candidate_posts_since(conn, since_ts)
    return [
        {
            "text": f"{r['post_title']} {r['post_body'] or ''}",
            "subreddit": r["subreddit"],
            "title": r["post_title"],
            "created_utc": r["post_created_utc"],
            "post_id": r["post_id"],
        }
        for r in rows
    ]


def _split_windows(posts: list[dict], now: int, window_hours: int = 72) -> tuple[list[dict], list[dict]]:
    """Split posts into (recent_window, baseline_window)."""
    cutoff = now - (window_hours * 3600)
    recent = [p for p in posts if p["created_utc"] >= cutoff]
    baseline = [p for p in posts if p["created_utc"] < cutoff]
    return recent, baseline


# ── trend detection ──────────────────────────────────────────────────


def detect_trends(window_hours: int = 72, min_mentions: int = 3) -> list[dict[str, Any]]:
    """Find terms/tools spiking in the recent window vs baseline.

    Returns sorted list of trending signals:
    [{term, recent_count, baseline_count, change_pct, velocity}]
    """
    now = int(time.time())
    posts = _texts_since(now - (30 * 86400))  # last 30 days
    recent, baseline = _split_windows(posts, now, window_hours)

    def count_tokens(texts: list[str], terms: list[str]) -> Counter:
        c: Counter = Counter()
        for text in texts:
            lower = text.lower()
            for term in terms:
                if term in lower:
                    c[term] += 1
        return c

    recent_texts = [p["text"] for p in recent]
    baseline_texts = [p["text"] for p in baseline]

    rc = count_tokens(recent_texts, TOOL_KEYWORDS + ["vibe coding", "agent", "MCP"])
    bc = count_tokens(baseline_texts, TOOL_KEYWORDS + ["vibe coding", "agent", "MCP"])

    trends = []
    for term in rc:
        r = rc[term]
        b = bc.get(term, 0)
        if r < min_mentions:
            continue
        change_pct = ((r - b) / max(b, 1)) * 100
        trends.append({
            "term": term,
            "recent_count": r,
            "baseline_count": b,
            "change_pct": round(change_pct, 1),
            "velocity": round(change_pct / max(window_hours / 24, 1), 1),  # % change per day
        })

    trends.sort(key=lambda x: -x["velocity"])
    return trends


# ── pain point clustering ────────────────────────────────────────────


def pain_point_clusters(window_hours: int = 72) -> list[dict[str, Any]]:
    """Cluster posts by pain point keyword matches.

    Returns: [{label, display_name, count, sample_titles}]
    """
    now = int(time.time())
    posts = _texts_since(now - (window_hours * 3600))
    clusters: dict[str, list[str]] = {}

    for post in posts:
        lower = post["text"].lower()
        for label, pattern in PAIN_POINT_KEYWORDS:
            if re.search(pattern, lower):
                clusters.setdefault(label, []).append(post["title"])

    result = []
    label_names = {
        "verification": "Verification overhead",
        "context_limits": "Context window limits",
        "cost": "Cost management",
        "reliability": "Reliability / bugs",
        "integration": "Setup & integration friction",
        "security": "Security & privacy concerns",
        "speed": "Speed / latency",
        "quality": "Output quality concerns",
    }
    for label, titles in sorted(clusters.items(), key=lambda x: -len(x[1])):
        result.append({
            "label": label,
            "display_name": label_names.get(label, label),
            "count": len(titles),
            "sample_titles": titles[:5],
        })

    return result


# ── competitor mention tracking ──────────────────────────────────────


def competitor_mentions(window_hours: int = 72) -> list[dict[str, Any]]:
    """Tool mention counts + sentiment proxy from disagreement markers.

    Returns: [{tool, mention_count, posts_mentioning, sentiment_score}]
    """
    now = int(time.time())
    posts = _texts_since(now - (window_hours * 3600))
    tool_data: dict[str, dict[str, Any]] = {}

    for post in posts:
        lower = post["text"].lower()
        for tool in TOOL_KEYWORDS:
            if tool in lower:
                entry = tool_data.setdefault(tool, {"count": 0, "disagreement_count": 0, "sample_urls": []})
                entry["count"] += 1
                if DISAGREEMENT_PATTERN.search(lower):
                    entry["disagreement_count"] += 1
                if len(entry["sample_urls"]) < 3 and post.get("post_id"):
                    entry["sample_urls"].append(post["post_id"])

    result = []
    for tool, data in sorted(tool_data.items(), key=lambda x: -x[1]["count"]):
        total = data["count"]
        disc = data["disagreement_count"]
        # sentiment proxy: higher disagreement = more contested = lower sentiment
        sentiment = round((1 - (disc / max(total, 1))) * 100, 1)
        result.append({
            "tool": tool,
            "mention_count": total,
            "posts_mentioning": total,
            "contention_rate": round(disc / max(total, 1) * 100, 1),
            "sentiment_score": sentiment,
        })

    return result


# ── topic distribution ───────────────────────────────────────────────


def topic_distribution(window_hours: int = 72) -> list[dict[str, Any]]:
    """What topics are being discussed right now."""
    now = int(time.time())
    posts = _texts_since(now - (window_hours * 3600))
    topics: dict[str, int] = {}

    for post in posts:
        lower = post["text"].lower()
        for label, pattern in TOPIC_KEYWORDS:
            if re.search(pattern, lower):
                topics[label] = topics.get(label, 0) + 1

    display_names = {
        "multi_agent": "Multi-agent orchestration",
        "code_gen": "Code generation",
        "agent_loop": "Agent loops / iteration",
        "benchmark": "Benchmarks & evals",
        "workflow": "Workflow & pipeline",
        "local": "Local / offline / privacy",
        "open_source": "Open source",
        "rag": "RAG / retrieval",
        "mcp": "Plugins / MCP / tool use",
    }

    return [
        {"label": label, "display_name": display_names.get(label, label), "count": count}
        for label, count in sorted(topics.items(), key=lambda x: -x[1])
    ]


# ── full intelligence report ─────────────────────────────────────────


def full_report(window_hours: int = 72) -> dict[str, Any]:
    """All signals in one dict."""
    return {
        "trends": detect_trends(window_hours=window_hours),
        "pain_points": pain_point_clusters(window_hours=window_hours),
        "competitors": competitor_mentions(window_hours=window_hours),
        "topics": topic_distribution(window_hours=window_hours),
        "window_hours": window_hours,
    }


# ── CLI ──────────────────────────────────────────────────────────────


def print_report(report: dict[str, Any]) -> None:
    print(f"\n{'='*60}")
    print(f"  INTELLIGENCE REPORT (last {report['window_hours']}h)")
    print(f"{'='*60}")

    if report.get("trends"):
        print(f"\n  🔥 TRENDING (velocity = % change/day)")
        print(f"  {'─'*50}")
        for t in report["trends"][:10]:
            arrow = "▲" if t["change_pct"] > 0 else "▼"
            print(f"  {arrow} {t['term']:25s} {t['recent_count']:>3d}x  "
                  f"+{t['change_pct']:+.1f}%  {t['velocity']:.1f}/day")

    if report.get("pain_points"):
        print(f"\n  💥 PAIN POINT CLUSTERS")
        print(f"  {'─'*50}")
        for p in report["pain_points"]:
            bar = "█" * min(p["count"] // 2, 30)
            print(f"  {p['display_name']:30s} {p['count']:>3d}  {bar}")
            if p.get("sample_titles"):
                for t in p["sample_titles"][:2]:
                    print(f"    └ {t[:70]}")

    if report.get("competitors"):
        print(f"\n  🏢 COMPETITOR MENTIONS")
        print(f"  {'─'*50}")
        for c in report["competitors"][:10]:
            bar = "█" * min(c["mention_count"], 30)
            sent = "😊" if c["sentiment_score"] >= 60 else "😐" if c["sentiment_score"] >= 40 else "😠"
            print(f"  {c['tool']:25s} {c['mention_count']:>3d}x {bar}  {sent} {c['sentiment_score']:.0f}%")

    if report.get("topics"):
        print(f"\n  📊 TOPIC DISTRIBUTION")
        print(f"  {'─'*50}")
        for t in report["topics"]:
            bar = "▓" * min(t["count"] // 2, 30)
            print(f"  {t['display_name']:30s} {t['count']:>3d}  {bar}")

    print()


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    report = full_report()
    print_report(report)