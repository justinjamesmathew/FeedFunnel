"""X/Twitter content engine — orchestrator for the full pipeline.

Usage:
  python -m src.x_content_engine generate    # Generate draft batch from latest signals
  python -m src.x_content_engine queue       # View pending queue
  python -m src.x_content_engine approve <idx>  # Approve a draft
  python -m src.x_content_engine reject <idx>   # Reject a draft
  python -m src.x_content_engine post <idx>     # Post approved draft
  python -m src.x_content_engine status      # Overview of pipeline state
  python -m src.x_content_engine plan        # Generate content plan
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
load_dotenv()

from src import database as db
from src.intelligence import full_report

CONFIG_FILE = ROOT / "config" / "x_profile.yaml"

log = logging.getLogger("x_content_engine")

def load_config() -> dict[str, Any]:
    try:
        import yaml
        if CONFIG_FILE.exists():
            with open(CONFIG_FILE) as f:
                return yaml.safe_load(f) or {}
    except Exception:
        pass
    return {}

def default_config() -> dict[str, Any]:
    return {
        "brand": {"name": "", "handle": "", "voice": "Thoughtful builder sharing practical observations.", "topics": ["AI coding agents", "developer tools"]},
        "posting": {"cadence": "3/day", "max_per_day": 3, "preferred_times": ["08:00", "12:00", "17:00"], "content_mix": {"hot_take": 0.4, "stat_tweet": 0.2, "thread": 0.2, "question": 0.2}},
        "generation": {"max_trends": 3, "max_pain_points": 3, "drafts_per_batch": 5, "window_hours": 72},
    }

def run_generate(config: dict | None = None) -> int:
    if config is None:
        config = load_config()
    gen_cfg = config.get("generation", default_config()["generation"])
    from src.intelligence import full_report
    from src.x_writer import generate_content_batch, save_to_queue
    db.init_db()
    report = full_report(window_hours=gen_cfg.get("window_hours", 72))
    brand_voice = config.get("brand", {}).get("voice")
    drafts = generate_content_batch(report=report, brand_voice=brand_voice, count=gen_cfg.get("drafts_per_batch", 3))
    if not drafts:
        print("No drafts generated.")
        return 1
    print(f"\nGenerated {len(drafts)} drafts:\n")
    for d in drafts:
        fname = save_to_queue(d)
        ct = d.get("content_type", "tweet")
        preview = d.get("tweet_text", d.get("tweets", [""])[0])[:80]
        print(f"  \u2713 {fname}")
        print(f"    Type: {ct} | Signal: {d.get('source_signal', 'none')}")
        print(f"    Preview: {preview}\n")
    print(f"Review: python -m src.x_content_engine queue")
    return 0

def run_queue(status: str = "pending") -> int:
    from src.x_writer import list_queue
    drafts = list_queue(status)
    if not drafts:
        print(f"No {status} drafts.")
        return 0
    print(f"\n{'='*60}")
    print(f"  X DRAFT QUEUE — {status.upper()} ({len(drafts)} items)")
    print(f"{'='*60}")
    for i, d in enumerate(drafts, 1):
        meta = d.get("_meta", {})
        ct = meta.get("content_type", "tweet")
        fname = meta.get("filename", "")
        ts = meta.get("created_at", 0)
        when = time.strftime("%a %b %d %H:%M", time.localtime(ts))
        preview = (d.get("tweets", [""])[0] if ct == "thread" else d.get("tweet_text", ""))[:80]
        print(f"\n  [{i}] {fname}")
        print(f"      {when} | {ct} | {d.get('source_signal', '')}")
        print(f"      \"{preview}\"")
    print(f"\nCommands: approve <idx> | reject <idx> | post <idx>")
    return 0

def _resolve_draft(ref: str) -> str | None:
    from src.x_writer import list_queue
    drafts = list_queue("pending") + list_queue("approved")
    for d in drafts:
        fn = d.get("_meta", {}).get("filename", "")
        if fn == ref:
            return fn
    try:
        idx = int(ref) - 1
        if 0 <= idx < len(drafts):
            return drafts[idx].get("_meta", {}).get("filename")
    except ValueError:
        pass
    return None

def run_approve(ref: str) -> int:
    from src.x_writer import approve_draft
    fn = _resolve_draft(ref)
    if not fn:
        print(f"Draft not found: {ref}"); return 1
    if approve_draft(fn):
        print(f"\u2713 Approved: {fn}"); return 0
    return 1

def run_reject(ref: str) -> int:
    from src.x_writer import reject_draft
    fn = _resolve_draft(ref)
    if not fn:
        print(f"Draft not found: {ref}"); return 1
    if reject_draft(fn):
        print(f"\u2717 Rejected: {fn}"); return 0
    return 1

def run_post(ref: str) -> int:
    from src.x_writer import list_queue, mark_published, QUEUE_DIR
    fn = _resolve_draft(ref)
    if not fn:
        print(f"Draft not found: {ref}"); return 1
    path = QUEUE_DIR / fn
    if not path.exists():
        print(f"File not found: {path}"); return 1
    draft = json.loads(path.read_text())
    meta = draft.get("_meta", {})
    if meta.get("status") not in ("approved", "pending"):
        print(f"Status is '{meta.get('status')}' — need 'approved'."); return 1
    ct = draft.get("content_type", "tweet")
    print(f"\nAbout to post:")
    if ct == "thread":
        for i, t in enumerate(draft.get("tweets", []), 1):
            print(f"  [{i}] {t}")
    else:
        print(f"  {draft.get('tweet_text', '')}")
    confirm = input("Post this to X? (y/N): ").strip().lower()
    if confirm != "y":
        print("Cancelled."); return 1
    try:
        if ct == "thread":
            tweets = draft.get("tweets", [])
            post_ids = []
            for i, tweet in enumerate(tweets):
                cmd = ["xurl", "post", tweet] if i == 0 else ["xurl", "reply", post_ids[-1], tweet]
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
                if result.returncode != 0:
                    print(f"Post {i+1} failed: {result.stderr}"); return 1
                try:
                    resp = json.loads(result.stdout)
                    post_ids.append(resp.get("data", {}).get("id", ""))
                except (json.JSONDecodeError, KeyError):
                    pass
                print(f"  \u2713 Posted tweet {i+1}/{len(tweets)}")
            mark_published(fn, post_id=post_ids[0] if post_ids else None)
            print(f"\n\u2713 Thread posted! ({len(tweets)} tweets)")
        else:
            text = draft.get("tweet_text", "")
            result = subprocess.run(["xurl", "post", text], capture_output=True, text=True, timeout=30)
            if result.returncode != 0:
                print(f"Post failed: {result.stderr}"); return 1
            try:
                resp = json.loads(result.stdout)
                post_id = resp.get("data", {}).get("id", "")
            except (json.JSONDecodeError, KeyError):
                post_id = None
            mark_published(fn, post_id=post_id)
            print(f"\u2713 Posted! ID: {post_id or 'unknown'}")
    except FileNotFoundError:
        print("xurl CLI not found."); return 1
    except Exception as exc:
        print(f"Post failed: {exc}"); return 1
    return 0

def run_status() -> int:
    from src.x_writer import list_queue
    from src.intelligence import full_report
    pending = list_queue("pending")
    approved = list_queue("approved")
    published = list_queue("published")
    today = int(time.time()) - 86400
    published_today = [d for d in published if d.get("_meta", {}).get("published_at", 0) > today]
    print(f"\n{'='*60}")
    print(f"  X CONTENT PIPELINE STATUS")
    print(f"{'='*60}")
    print(f"  Queue:     {len(pending)} pending, {len(approved)} approved")
    print(f"  Published: {len(published)} total, {len(published_today)} today\n")
    report = full_report(window_hours=72)
    if report.get("trends"):
        print(f"  \U0001f525 Top trends:")
        for t in report["trends"][:5]:
            print(f"     {t['term']:25s} +{t['change_pct']:+.1f}% ({t['recent_count']} mentions)")
    if report.get("pain_points"):
        print(f"  \U0001f4a5 Top pain points:")
        for p in report["pain_points"][:5]:
            print(f"     {p['display_name']:30s} {p['count']}x")
    print(f"\n  Commands: generate | queue | plan")
    return 0

def run_plan() -> int:
    from src.intelligence import full_report
    report = full_report(window_hours=72)
    config = load_config()
    brand = config.get("brand", default_config()["brand"])
    print(f"\n{'='*60}")
    print(f"  CONTENT PLAN — {brand.get('handle', brand.get('name', 'X'))}")
    print(f"{'='*60}\n")
    if report.get("trends"):
        print(f"  \U0001f525 Trends worth covering:")
        for t in report["trends"][:5]:
            print(f"     {t['term']:25s} \u25b2 +{t['change_pct']:.0f}%")
    if report.get("pain_points"):
        print(f"\n  \U0001f4a5 Pain points (engaging questions):")
        for p in report["pain_points"][:3]:
            print(f"     {p['display_name']} ({p['count']} recent)")
    print(f"\n  Channel commands: generate | blog | status")
    print(f"  Blog: python -m src.x_content_engine blog --palette warm")
    return 0


def run_blog(argv: list[str] | None = None) -> int:
    """Generate a blog post with cover image."""
    from src.blog_writer import run as run_blog_writer
    return run_blog_writer(argv)


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    if not argv:
        print("Commands: generate | queue [status] | approve <idx> | reject <idx> | post <idx> | status | plan")
        return 1
    cmd = argv[0]
    cmds = {"generate": run_generate, "queue": lambda: run_queue(argv[1] if len(argv) > 1 else "pending"),
            "approve": lambda: run_approve(argv[1]) if len(argv) >= 2 else print("Need <idx>") or 1,
            "reject": lambda: run_reject(argv[1]) if len(argv) >= 2 else print("Need <idx>") or 1,
            "post": lambda: run_post(argv[1]) if len(argv) >= 2 else print("Need <idx>") or 1,
            "status": run_status, "plan": run_plan, "blog": lambda: run_blog(argv[1:])}
    fn = cmds.get(cmd)
    if fn:
        return fn() if callable(fn) else 1
    print(f"Unknown: {cmd}"); return 1

if __name__ == "__main__":
    sys.exit(main())
