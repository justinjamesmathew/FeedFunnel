"""LinkedIn article engine for AI agents/tools content.

Synthesizes Reddit threads into structured LinkedIn article drafts.
Supports single-thread and multi-post thematic synthesis.
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import config as cfg
from src.database import init_db
from src.reddit_candidate_posts import fetch_candidate_posts

log = logging.getLogger("linkedin_article_engine")


# ---------- helpers ----------

def _clean_comment(text: str, limit: int = 500) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def select_thread(posts: list[dict]) -> dict:
    if not posts:
        raise ValueError("No candidate posts returned.")
    return posts[0]


# ---------- single-thread synthesis ----------


def synthesize_article_with_comments(thread: dict) -> dict[str, Any]:
    """Build article from a single thread (no comment fetch — RSS doesn't support it)."""
    article: dict[str, Any] = {}
    article["source_thread"] = {
        "subreddit": thread.get("subreddit", ""),
        "title": thread.get("title", ""),
        "url": thread.get("url", ""),
        "post_id": thread.get("post_id", ""),
        "body": _clean_comment(thread.get("body", "") or "", limit=1500),
        "num_comments": 0,
    }

    ai_result = _try_ai_synthesis(article["source_thread"])
    if ai_result:
        article.update(ai_result)
    else:
        article.update(_fallback_synthesis(article["source_thread"]))

    article["cover_image_prompt"] = (
        "Minimal editorial illustration for an article about AI coding agents used by real software teams. "
        "Clean, modern, neutral palette, no faces, no logos, no sci-fi chrome. Single focused subject, "
        "negative space, high legibility as a LinkedIn article cover."
    )
    article["source_thread"].pop("body", None)
    return article


def _try_ai_synthesis(source: dict[str, Any]) -> dict[str, Any] | None:
    try:
        from src.linkedin_ai import OpenRouterClient
        client = OpenRouterClient()
    except Exception as exc:
        log.info("AI synthesis unavailable: %s", exc)
        return None

    title = source.get("title", "")
    body = source.get("body", "") or ""
    context = f"Post: {title}\n\nPost body:\n{body}\n"

    system = (
        "You write concise, opinionated LinkedIn articles about AI tools and agents. "
        "Ground claims in the provided discussion. Keep it plain-spoken, avoid hype and corporate phrasing. "
        "Return JSON only with keys: title, subtitle, sections, quotes, tool_checklist, references. "
        "sections must be a list of objects with heading and body. tool_checklist is a list of objects with name, check, fit. "
        "quotes is a list of short verbatim snippets. references is a list of objects with label and url."
    )
    user = (
        "Synthesize a LinkedIn article draft from this Reddit discussion. "
        "Prefer evidence over generic claims. Surface disagreements and caveats. "
        "The article should feel supported by real community discussion.\n\n"
        f"{context}"
    )
    try:
        resp = client.messages.create(
            model=client.model, max_tokens=1800,
            system=system, messages=[{"role": "user", "content": user}],
            temperature=0.7,
        )
        text = resp.content[0].text.strip()
    except Exception as exc:
        log.info("AI synthesis call failed: %s", exc)
        return None

    return _parse_ai_article_json(text, source.get("url", ""))


def _parse_ai_article_json(text: str, url: str) -> dict[str, Any] | None:
    try:
        data = json.loads(text)
    except Exception:
        return None
    if not isinstance(data, dict) or "sections" not in data or "title" not in data:
        return None
    data.setdefault("subtitle", "")
    data.setdefault("quotes", [])
    data.setdefault("tool_checklist", [])
    data.setdefault("references", [{"label": "Source thread", "url": url}])
    return data


# ---------- multi-post synthesis ----------


def synthesize_from_multiple_posts(
    posts: list[dict],
    lingo_profile: dict | None = None,
) -> dict[str, Any]:
    """Synthesize a thematic article from multiple related posts."""
    article: dict[str, Any] = {}
    article["source_posts"] = [
        {"subreddit": p.get("subreddit", ""), "title": p.get("title", ""),
         "url": p.get("url", ""), "post_id": p.get("post_id", ""),
         "body": _clean_comment(p.get("body", "") or "", limit=800)}
        for p in posts
    ]
    article["source_posts_count"] = len(posts)
    article["source_subreddits"] = sorted({p.get("subreddit", "") for p in posts})

    ai_result = _try_multi_post_synthesis(article["source_posts"], lingo_profile)
    if ai_result:
        article.update(ai_result)
    else:
        article.update(_fallback_multi_post_synthesis(article["source_posts"]))

    article["cover_image_prompt"] = (
        "Minimal editorial illustration for an article about AI coding agents. "
        "Clean, modern, neutral palette, no faces, no logos, no sci-fi chrome. "
        "Multiple concepts arranged side-by-side, negative space."
    )
    return article


def _try_multi_post_synthesis(
    source_posts: list[dict], lingo_profile: dict | None = None
) -> dict[str, Any] | None:
    try:
        from src.linkedin_ai import OpenRouterClient
        client = OpenRouterClient()
    except Exception as exc:
        log.info("AI synthesis unavailable: %s", exc)
        return None

    chunks = []
    for i, p in enumerate(source_posts, 1):
        chunks.append(f"[{i}] r/{p.get('subreddit','')}: {p.get('title','')}\n{str(p.get('body',''))[:600]}")
    context = "\n\n".join(chunks)

    lingo_block = ""
    if lingo_profile and lingo_profile.get("post_count", 0) > 5:
        parts = []
        terms = lingo_profile.get("terms", [])[:15]
        ngrams = lingo_profile.get("ngrams", {}).get(2, [])[:15]
        disc = lingo_profile.get("discourse", {})
        if terms:
            parts.append("Recurring terminology: " + ", ".join(f'"{t}"' for t, _ in terms))
        if ngrams:
            parts.append("Common phrasing: " + ", ".join(f'"{p}"' for p, _ in ngrams))
        if disc:
            style = sorted(disc.items(), key=lambda x: -x[1])
            parts.append(f"Discourse style favors: {', '.join(label for label, _ in style[:3])}")
        if parts:
            lingo_block = "\n\nCommunity signals:\n" + "\n".join(parts)

    system = (
        "You write concise, opinionated LinkedIn articles about AI tools and agents. "
        "Ground claims in the provided discussions. Keep it plain-spoken, avoid hype. "
        "This is a MULTI-POST synthesis — do NOT reference any single Reddit thread directly. "
        "Instead, discuss the theme or practice that emerges across all the posts. "
        "Return JSON only with these exact keys:\n"
        '  "title": string,\n'
        '  "subtitle": string,\n'
        '  "sections": list of objects, each with "heading" and "body" (NOT "content"),\n'
        '  "actionable_advice": array of short strings (NOT a single string),\n'
        '  "references": list of objects with "label" and "url"\n'
        "No other keys."
    )
    if lingo_block:
        system += lingo_block

    user = (
        "Synthesize a LinkedIn article that discusses the overarching theme across these discussions. "
        "Prefer evidence over generic claims. Surface disagreements. "
        "DO NOT mention 'Reddit', 'Redditors', 'a thread', or any specific post.\n\n"
        f"{context}"
    )

    try:
        resp = client.messages.create(
            model=client.model, max_tokens=2000,
            system=system, messages=[{"role": "user", "content": user}],
            temperature=0.7,
        )
        text = resp.content[0].text.strip()
        data = json.loads(text)
        data.setdefault("subtitle", "")
        data.setdefault("actionable_advice", [])
        data.setdefault("references", [])
        return data
    except Exception as exc:
        log.info("Multi-post AI synthesis failed: %s", exc)
        return None


# ---------- fallback templates ----------


def _fallback_synthesis(source: dict[str, Any]) -> dict[str, Any]:
    title = source.get("title", "What builders are learning about AI coding agents")
    subtitle = "Real observations from engineering communities about AI tools in practice."

    return {
        "title": title,
        "subtitle": subtitle,
        "sections": [
            {"heading": "The signal", "body": "This discussion reflects real practitioner experience with AI coding tools."},
            {"heading": "What it means", "body": "The conversation centers on practical use, workflow fit, and reliability — not benchmarks."},
            {"heading": "Caveats", "body": "Adoption still requires a verification step. Trust depends on repeatable outcomes."},
        ],
        "quotes": [],
        "tool_checklist": [{"name": "AI coding agent", "check": "Evaluate on a real repo", "fit": "Start with a review loop"}],
        "references": [{"label": "Source thread", "url": source.get("url", "")}],
    }


def _fallback_multi_post_synthesis(source_posts: list[dict]) -> dict[str, Any]:
    subs = sorted({p.get("subreddit", "") for p in source_posts})
    return {
        "title": "What builders are learning about AI coding agents",
        "subtitle": "Across several engineering communities, the same patterns keep appearing.",
        "sections": [
            {"heading": "The recurring theme", "body": f"Across {len(source_posts)} recent discussions, practitioners care more about workflow integration and trust than benchmark scores."},
            {"heading": "Common threads", "body": "Topics include verification overhead, cost management, and the tension between speed and correctness."},
            {"heading": "Caveats", "body": "None of these are solved problems. The discussions reveal persistent friction."},
        ],
        "actionable_advice": [
            "Evaluate tools on workflow fit, not benchmark scores",
            "Budget for verification time as a first-class cost",
            "Start with one agent before scaling to multi-agent",
        ],
        "references": [{"label": p.get("title", "")[:60], "url": p.get("url", "")} for p in source_posts[:5]],
    }


# ---------- rendering ----------


def render_article_for_copying(article: dict) -> str:
    out = [article.get("title", ""), "",
           article.get("subtitle", ""), ""]
    for sec in article.get("sections", []):
        body = sec.get("body") or sec.get("content", "")
        out.extend([sec.get("heading", ""), "", body, ""])
    if article.get("quotes"):
        out.extend(["What people said", ""] + [f'- "{q}"' for q in article["quotes"]] + [""])
    out.extend(["Tool Fit Check", ""] +
               [f'- {t.get("name","")}: {t.get("check","")}' for t in article.get("tool_checklist", [])] +
               ["", "References", ""] +
               [f'- {c.get("label","")}: {c.get("url","")}' for c in article.get("references", [])] +
               ["", "Cover image", "", article.get("cover_image_prompt", ""), ""])
    return "\n".join(out)


def _render_multi_article(article: dict) -> str:
    out = [article.get("title", ""), "", article.get("subtitle", ""), ""]
    for sec in article.get("sections", []):
        body = sec.get("body") or sec.get("content", "")
        out.extend([sec.get("heading", ""), "", body, ""])
    if article.get("actionable_advice"):
        items = article["actionable_advice"]
        if isinstance(items, str):
            items = [items]
        out.extend(["Actionable advice", ""] + [f"- {a}" for a in items] + [""])
    if article.get("references"):
        out.extend(["Sources", ""] +
                   [f'- {c.get("label","")}: {c.get("url","")}' for c in article["references"]] + [""])
    out.extend(["Cover image", "", article.get("cover_image_prompt", ""), ""])
    return "\n".join(out)


# ---------- CLI ----------


def run(argv=None):
    parser = argparse.ArgumentParser(description="FeedFunnel LinkedIn article engine")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--max-threads", type=int, default=40)
    parser.add_argument("--article-out", default=str(ROOT / "data" / "latest_article.json"))
    parser.add_argument("--multi", type=int, default=0,
                        help="Synthesize from N top posts instead of a single thread")
    parser.add_argument("--lingo", action="store_true",
                        help="Inject community language profile into AI synthesis")
    parser.add_argument("--profile", action="store_true",
                        help="Print lingo profile from archived posts and exit")
    parser.add_argument("--cover", action="store_true",
                        help="Generate a cover image (AI via OpenRouter if available, SVG fallback)")
    parser.add_argument("--cover-no-ai", action="store_true",
                        help="Force SVG cover even if AI API is available")
    args = parser.parse_args(argv)

    init_db()

    # Profile mode
    if args.profile:
        from src.lingo_extractor import build_archive_profile, print_profile
        print("\n=== Voice profile ===\n")
        print_profile(build_archive_profile())
        return 0

    posts = fetch_candidate_posts(max_posts=args.max_threads)
    if not posts:
        print("No candidate posts found.")
        return 1

    # Multi-post mode
    if args.multi >= 2:
        selected = posts[:args.multi]
        print(f"\nMulti-post synthesis: {len(selected)} threads\n")
        for i, p in enumerate(selected, 1):
            print(f"  [{i}] r/{p['subreddit']}: {p['title']}")
        print()

        lingo_profile = None
        if args.lingo:
            from src.lingo_extractor import build_archive_profile
            lingo_profile = build_archive_profile()

        article = synthesize_from_multiple_posts(selected, lingo_profile)
        out_path = Path(args.article_out).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(article, indent=2))

        # ── cover image ────────────────────────────────────────────
        cover_path = None
        if args.cover:
            try:
                from src.cover_gen import generate_cover

                cover_result = generate_cover(
                    title=article.get("title", ""),
                    subtitle=article.get("subtitle", ""),
                    cover_prompt=article.get("cover_image_prompt"),
                    prefer_ai=not args.cover_no_ai,
                    article_type="analysis",
                )
                cover_path = cover_result.get("cover_path")
            except Exception as exc:
                log.warning("Cover generation skipped: %s", exc)

        # Log to DB
        try:
            from src import database as db
            with db.connect() as conn:
                post_ids = [p.get("post_id", "") for p in selected if p.get("post_id")]
                db.insert_article_generation(conn, article_id=article.get("title", "")[:64],
                                             source_post_ids=post_ids, article_json=json.dumps(article),
                                             generation_type="multi")
        except Exception:
            pass

        print("\n=== MULTI-POST ARTICLE ===\n")
        print(_render_multi_article(article))
        print(f"\nSaved: {out_path}")
        if cover_path:
            print(f"Cover: {cover_path}")
        return 0

    # Single-thread mode
    best = select_thread(posts)
    print(f"Thread: {best['title']}")
    article = synthesize_article_with_comments(best)

    out_path = Path(args.article_out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(article, indent=2))

    # ── cover image ────────────────────────────────────────────
    cover_path = None
    if args.cover:
        try:
            from src.cover_gen import generate_cover

            cover_result = generate_cover(
                title=article.get("title", ""),
                subtitle=article.get("subtitle", ""),
                cover_prompt=article.get("cover_image_prompt"),
                prefer_ai=not args.cover_no_ai,
                article_type="analysis",
            )
            cover_path = cover_result.get("cover_path")
        except Exception as exc:
            log.warning("Cover generation skipped: %s", exc)

    try:
        from src import database as db
        with db.connect() as conn:
            pid = best.get("post_id", "")
            db.insert_article_generation(conn, article_id=article.get("title", "")[:64],
                                         source_post_ids=[pid] if pid else [],
                                         article_json=json.dumps(article), generation_type="single")
    except Exception:
        pass

    print("\n=== ARTICLE ===\n")
    print(render_article_for_copying(article))
    print(f"\nSaved: {out_path}")
    if cover_path:
        print(f"Cover: {cover_path}")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    sys.exit(run())