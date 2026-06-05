"""Blog post generator — long-form articles with cover images.

Produces markdown files with YAML frontmatter ready for
Substack, Medium, Ghost, or any static site generator.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.cover_gen import generate_cover
from src.intelligence import full_report

log = logging.getLogger("blog_writer")

BLOG_DIR = ROOT / "data" / "blog_drafts"
BLOG_DIR.mkdir(parents=True, exist_ok=True)


# ── AI blog generation ──────────────────────────────────────────────


def _try_ai_blog_post(
    report: dict[str, Any],
    brand_voice: str | None = None,
    target_word_count: int = 1500,
) -> dict[str, Any] | None:
    """Generate a full blog post from intelligence signals via AI."""
    try:
        from src.linkedin_ai import OpenRouterClient

        client = OpenRouterClient()
    except Exception as exc:
        log.info("AI blog synthesis unavailable: %s", exc)
        return None

    # Build context from top signals
    trends = report.get("trends", [])[:3]
    pain_points = report.get("pain_points", [])[:3]
    competitors = report.get("competitors", [])[:5]
    topics = report.get("topics", [])[:5]

    context_parts = ["## Trending signals"]
    for t in trends:
        context_parts.append(f"- {t['term']}: +{t['change_pct']}% ({t['recent_count']} mentions)")

    if pain_points:
        context_parts.append("\n## Pain points in the community")
        for p in pain_points:
            context_parts.append(f"- {p['display_name']}: {p['count']} discussions")

    if competitors:
        context_parts.append("\n## Tool landscape")
        for c in competitors[:5]:
            context_parts.append(f"- {c['tool']}: {c['mention_count']} mentions, {c['sentiment_score']}% positive sentiment")

    if topics:
        context_parts.append("\n## Topics being discussed")
        for t in topics:
            context_parts.append(f"- {t['display_name']}: {t['count']} mentions")

    context = "\n".join(context_parts)

    system = (
        f"You write in-depth blog posts about AI tools and engineering practice "
        f"for a technical audience. Target {target_word_count} words. "
        f"Plain-spoken, evidence-driven, no hype. Ground every claim in real community signals. "
        f"The reader should feel like they're getting field intelligence, not marketing. "
        f"Return JSON only with keys: title, subtitle, sections (list of {{heading, body}}), "
        f"key_takeaways (list of strings), cover_image_prompt, tags (list of strings), estimated_read_minutes."
    )
    if brand_voice:
        system += f"\nBrand voice: {brand_voice}"

    user = (
        "Write a blog post synthesising the following community intelligence signals. "
        "Structure: hook the reader with the most surprising signal, unpack each finding, "
        "surface disagreements and caveats, end with actionable takeaways. "
        "Do NOT mention Reddit or specific threads — this reads as original analysis.\n\n"
        f"{context}"
    )

    try:
        resp = client.messages.create(
            model=client.model,
            max_tokens=3000,
            system=system,
            messages=[{"role": "user", "content": user}],
            temperature=0.7,
        )
        text = resp.content[0].text.strip()
        data = json.loads(text)

        # Validate required keys
        if not isinstance(data, dict) or "title" not in data or "sections" not in data:
            log.info("AI blog response missing required keys")
            return None

        data.setdefault("subtitle", "")
        data.setdefault("key_takeaways", [])
        data.setdefault("cover_image_prompt", "")
        data.setdefault("tags", ["AI", "coding tools"])
        data.setdefault("estimated_read_minutes", 8)

        return data

    except Exception as exc:
        log.info("AI blog call failed: %s", exc)
        return None


# ── fallback blog generation ────────────────────────────────────────


def _fallback_blog_post(report: dict[str, Any]) -> dict[str, Any]:
    """Template-based blog when AI is unavailable."""
    trends = report.get("trends", [])
    pain_points = report.get("pain_points", [])
    competitors = report.get("competitors", [])
    topics = report.get("topics", [])

    # Extract a theme
    top_trend = trends[0] if trends else {}
    top_pain = pain_points[0] if pain_points else {}
    title = f"What {top_trend.get('term', 'AI tooling').title()} Tells Us About Where Engineering Is Going"
    subtitle = f"Analysis based on {report.get('trends', [{}])[0].get('recent_count', 'recent')} community discussions"

    sections = [
        {
            "heading": "The Signal",
            "body": f"The most striking signal in the data is the surge in '{top_trend.get('term', 'AI tooling')}' — "
                    f"up {top_trend.get('change_pct', 0)}% with {top_trend.get('recent_count', 0)} mentions "
                    f"in the last 72 hours. This isn't random chatter; it reflects real shifts in tooling choices."
                    if top_trend else "Community discussions reveal clear patterns in how practitioners are adopting AI tools."
        },
        {
            "heading": "What Practitioners Are Dealing With",
            "body": f"The dominant pain point is '{top_pain.get('display_name', 'tooling friction')}' — "
                    f"appearing in {top_pain.get('count', 0)} recent threads. "
                    f"This isn't a niche complaint; it's the central tension across multiple communities."
                    if top_pain else "Across multiple communities, recurring themes point to workflow integration as the primary challenge."
        },
        {
            "heading": "The Competitive Landscape",
            "body": f"Among tools mentioned, the landscape shows clear leaders and emerging contenders. "
                    f"{competitors[0]['tool']} leads with {competitors[0]['mention_count']} mentions, "
                    f"while others are gaining ground. The sentiment data suggests no tool has solved the core workflow problem yet."
                    if len(competitors) >= 1 else "The tool landscape continues to evolve rapidly."
        },
        {
            "heading": "Where This Is Going",
            "body": f"The data points to several converging trends: {', '.join(t['display_name'] for t in topics[:3])}. "
                    f"The common thread is that the field is moving from 'which model is best' to 'how do we fit this into our workflow'." if topics else
                    "The trajectory is clear: integration and reliability matter more than raw capability."
        },
    ]

    return {
        "title": title,
        "subtitle": subtitle,
        "sections": sections,
        "key_takeaways": [
            f"'{top_trend.get('term', 'AI tooling')}' is the signal to watch right now" if top_trend else "Community signal points to workflow integration",
            f"'{top_pain.get('display_name', 'Tooling friction')}' remains the top unsolved problem" if top_pain else "Pain points cluster around reliability and cost",
            "The competitive landscape is still unsettled — no clear winner on workflow fit",
        ] if top_trend or top_pain else [
            "Community discussions reveal practical adoption patterns",
            "Workflow fit matters more than model benchmarks",
            "The tooling landscape remains fragmented",
        ],
        "cover_image_prompt": f"Editorial illustration: {title}",
        "tags": ["AI", "developer tools", "engineering"],
        "estimated_read_minutes": 6,
    }


# ── markdown renderer ────────────────────────────────────────────────


def render_blog_markdown(
    blog: dict[str, Any],
    cover_filename: str | None = None,
    author: str = "",
) -> str:
    """Render blog post as markdown with YAML frontmatter."""
    now = time.strftime("%Y-%m-%d")

    frontmatter = {
        "title": blog.get("title", ""),
        "date": now,
        "subtitle": blog.get("subtitle", ""),
        "tags": blog.get("tags", []),
        "cover_image": cover_filename or "",
        "estimated_read_minutes": blog.get("estimated_read_minutes", 8),
    }
    if author:
        frontmatter["author"] = author

    yaml_lines = ["---"]
    for key, val in frontmatter.items():
        if isinstance(val, list):
            yaml_lines.append(f"{key}:")
            for v in val:
                yaml_lines.append(f"  - {json.dumps(v)}")
        elif isinstance(val, str) and val:
            yaml_lines.append(f'{key}: "{val}"')
        elif isinstance(val, (int, float)):
            yaml_lines.append(f"{key}: {val}")
    yaml_lines.append("---\n")

    md = "\n".join(yaml_lines)

    # Add cover image — same directory as markdown, just use filename
    if cover_filename:
        md += f"![Cover]({cover_filename})\n\n"

    # Title + subtitle
    md += f"# {blog.get('title', '')}\n\n"
    if blog.get("subtitle"):
        md += f"*{blog['subtitle']}*\n\n"

    # Sections
    for sec in blog.get("sections", []):
        md += f"## {sec.get('heading', '')}\n\n"
        md += f"{sec.get('body', '')}\n\n"

    # Key takeaways
    takeaways = blog.get("key_takeaways", [])
    if takeaways:
        md += "## Key Takeaways\n\n"
        for t in takeaways:
            md += f"- {t}\n"
        md += "\n"

    md += "---\n"
    md += f"*Generated by FeedFunnel on {now}*\n"

    return md


# ── blog pipeline ────────────────────────────────────────────────────


def generate_blog_post(
    report: dict[str, Any] | None = None,
    brand_voice: str | None = None,
    cover_palette: str = "dark",
    prefer_ai_cover: bool = False,
    author: str = "",
    target_word_count: int = 1500,
) -> dict[str, Any]:
    """Full pipeline: intelligence → blog content → cover image → markdown file."""
    if report is None:
        report = full_report()

    # Generate blog content
    blog = _try_ai_blog_post(report, brand_voice, target_word_count)
    if blog is None:
        blog = _fallback_blog_post(report)

    # Derive slug early so cover image and markdown share the name
    slug = blog.get("title", "untitled").lower().replace(" ", "-")[:60]
    slug = "".join(c for c in slug if c.isalnum() or c in "-_")

    # Generate cover image — save it directly into BLOG_DIR so they're co-located
    cover_svg = _svg_cover_for_blog(
        title=blog.get("title", ""),
        subtitle=blog.get("subtitle", ""),
        palette=cover_palette,
    )
    cover_filename = f"{slug}-cover.svg"
    cover_path = BLOG_DIR / cover_filename
    cover_path.write_text(cover_svg)

    cover_result = {
        "cover_path": str(cover_path),
        "cover_type": "svg",
        "cover_palette": cover_palette,
        "cover_filename": cover_filename,
    }

    # Render markdown — cover path is just the filename (same directory)
    md = render_blog_markdown(blog, cover_filename, author)

    # Save markdown
    filename = f"{slug}.md"
    path = BLOG_DIR / filename
    path.write_text(md)

    return {
        "blog": blog,
        "cover": cover_result,
        "markdown_path": str(path),
        "filename": filename,
        "word_count": len(md.split()),
    }


def _svg_cover_for_blog(
    title: str,
    subtitle: str = "",
    palette: str = "dark",
) -> str:
    """Generate SVG cover string (without saving to file)."""
    from src.cover_gen import _svg_cover
    return _svg_cover(title, subtitle, palette=palette)


# ── CLI ──────────────────────────────────────────────────────────────


def run(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]

    import argparse
    from src.database import init_db

    parser = argparse.ArgumentParser(description="FeedFunnel blog generator")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--palette", default="dark", choices=["dark", "warm", "ocean", "midnight", "forest"],
                        help="Cover image color palette")
    parser.add_argument("--ai-cover", action="store_true", help="Try AI image generation for cover")
    parser.add_argument("--author", default="", help="Author name for byline")
    parser.add_argument("--words", type=int, default=1500, help="Target word count")
    args = parser.parse_args(argv)

    init_db()

    print("\n🔍 Gathering intelligence signals...")
    report = full_report()

    print("\n✍️  Generating blog post...")
    result = generate_blog_post(
        report=report,
        cover_palette=args.palette,
        prefer_ai_cover=args.ai_cover,
        author=args.author,
        target_word_count=args.words,
    )

    print(f"\n  Title: {result['blog']['title']}")
    print(f"  Words: {result['word_count']}")
    print(f"  Sections: {len(result['blog'].get('sections', []))}")
    print(f"  Cover: {result['cover']['cover_type']} → {result['cover']['cover_path']}")
    print(f"  Saved: {result['markdown_path']}")
    print(f"\n  Tags: {', '.join(result['blog'].get('tags', []))}")
    print()

    if not args.dry_run:
        print("=== POST PREVIEW ===\n")
        md = Path(result["markdown_path"]).read_text()
        # Show first ~500 chars
        body_start = md.index("---\n", 4) + 4 if "---\n" in md[4:] else 0
        print(md[body_start:body_start + 800])
        print("...\n")

    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    sys.exit(run())