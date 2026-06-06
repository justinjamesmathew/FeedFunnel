# Backlog

Prioritized feature backlog. Items flow from here into `current-sprint.md` based on ICE score.

Priority: P0 (blocking/essential) → P1 (strong value) → P2 (nice to have) → P3 (future)
Effort: S (small, < 1 session) | M (medium, 1–2 sessions) | L (large, 3+ sessions)

---

## P0 — Core Pipeline

| # | Item | Effort | Notes |
|---|------|--------|-------|
| 1 | Intelligence summary CLI (`python3 src/intelligence.py`) | S | Already exists, needs CLI wrapper |
| 2 | Config-driven article templates per subreddit | S | Voice/angle per source community |
| 3 | Test suite for cover_gen (unit + integration) | S | Brand config, Gemini, SVG paths |
| 4 | SQLite query CLI for saved posts | S | Ad-hoc analysis of ingested data |
| 5 | Blog channel: auto-draft from topic list | M | blog_writer.py integration |

---

## P1 — Channels & Automation

| # | Item | Effort | Notes |
|---|------|--------|-------|
| 6 | X/Twitter posting from queue | S | xurl CLI already available |
| 7 | LinkedIn auto-schedule (queue + approve) | S | Human-in-the-loop before post |
| 8 | Weekly intelligence digest (cron job) | S | Email or file delivery |
| 9 | Brand palette previewer CLI | S | Visualize brand.yaml palettes |
| 10 | Multi-post cover generation per batch | S | One cover per article in multi mode |

---

## P2 — Growth & SEO

| # | Item | Effort | Notes |
|---|------|--------|-------|
| 11 | Blog topic curator: cron-based refresh | S | Port from reddit-growth |
| 12 | SEO keyword extraction from RSS stream | M | LLM-based trending term mining |
| 13 | Blog content gap analysis | M | Compare topics vs. competitor coverage |
| 14 | Post performance tracking (views/engagement) | L | Requires publishing data |

---

## P3 — Future / Investigate

| # | Item | Effort | Notes |
|---|------|--------|-------|
| 15 | Multi-user workspace | L | Would need auth |
| 16 | AI model selection per channel | S | Config-driven |
| 17 | Weekly content calendar generation | M | NLP scheduling |
| 18 | PostgreSQL backend (beyond SQLite) | L | Scale option |
