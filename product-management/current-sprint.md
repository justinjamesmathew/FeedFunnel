# Current Sprint — Phase 1: Foundation

**Started:** 2026-06-06
**Goal:** Core pipeline working end-to-end with brand system, SEO topic curation, and disciplined workflow.

---

## Priority Scores (ICE: Impact × Confidence × Ease, 1–5 each, max 125)

### Done (this sprint)

| Score | Item | I × C × E | Notes |
|-------|------|-----------|-------|
| 64 | Gemini AI cover backend | 4 × 4 × 4 | Verified: auto-pads to 1200×630 |
| 80 | Brand guidance system (brand.yaml + BrandConfig) | 4 × 5 × 4 | Verified: SVG + Gemini both respect brand |
| 60 | SVG fallback cover layouts (6 layouts, 5 palettes) | 3 × 5 × 4 | Pre-existing, verified with brand |
| 48 | --cover / --cover-no-ai CLI flags | 3 × 4 × 4 | Wired into linkedin_article_engine |
| 60 | Fix section-body / actionable_advice rendering | 4 × 5 × 3 | Handles list+string, body+content keys |
| 36 | Fix circular import (src/types.py → post_types.py) | 3 × 4 × 3 | Blocked test discovery |

### In progress

| Score | # | Item | I × C × E | Size |
|-------|---|------|-----------|------|
| 60 | 1 | Product management scaffold (sprint, backlog, features/) | 5 × 3 × 4 | S |
| 48 | 2 | AGENTS.md with task lifecycle + tests-first rules | 4 × 3 × 4 | S |
| 60 | 3 | SEO blog topic curator adapted for FeedFunnel's audience | 5 × 4 × 3 | S |

### Next (scored, ready to pull)

| Score | # | Item | I × C × E | Size |
|-------|---|------|-----------|------|
| 80 | 5 | Intelligence summary report (CLI command) | 4 × 5 × 4 | S |
| 60 | 6 | Config-driven article templates (per-subreddit voice) | 4 × 3 × 5 | S |
| 48 | 7 | Test suite for cover_gen (unit + integration) | 4 × 3 × 4 | S |
| 45 | 8 | SQLite query CLI for saved posts | 3 × 3 × 5 | S |
| 36 | 9 | Blog channel: automated draft generation from topics | 4 × 3 × 3 | M |
| 30 | 10 | LinkedIn multi-post scheduling (queue + approve) | 3 × 2 × 5 | S |

### Backlog candidates (unscored)

- X/Twitter posting integration via xurl
- LinkedIn auto-posting via LinkedIn API OAuth
- Weekly intelligence digest (cron + email)
- Brand palette previewer CLI
- Multi-user workspace support
- AI model selection per channel (config-driven)
