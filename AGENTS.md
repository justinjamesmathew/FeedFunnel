# FeedFunnel — AI Coding Guidelines

This document defines how AI agents should plan, execute, verify, and communicate when working on the FeedFunnel codebase.

---

## Project Overview

FeedFunnel turns Reddit community discussions into calibrated content for X/Twitter, LinkedIn, and blogs.

- **Runtime**: Python 3.10+
- **Database**: SQLite (via built-in `sqlite3`)
- **AI**: OpenRouter (DeepSeek V4 Flash) for text, Gemini 2.5 Flash for images
- **Reddit backend**: RSS (anonymous, no auth)
- **Cover generation**: Gemini AI → OpenRouter → SVG fallback
- **Cover dimensions**: 1200×630 landscape (LinkedIn format)
- **Brand config**: `config/brand.yaml`

---

## Operating Principles (Non-Negotiable)

0. **Check the sprint**: Before starting work, read `product-management/current-sprint.md` and pick the next incomplete item.
1. **Tests first — ALWAYS**: Before writing ANY feature/fix code, write the tests that will verify it. Write tests before implementation, not after. If you catch yourself implementing first, STOP, write the tests, then continue.
2. **Run tests locally before committing — ALWAYS**: After implementation, run the test suite and confirm all tests pass BEFORE committing. Never commit untested code.
3. **Document every feature**: After implementation and testing, create/update a feature doc in `product-management/features/`. Include: what it does, how it works (user → config → backend → output), files involved, and product decisions with rationale.
4. **Correctness over cleverness**: Prefer boring, readable solutions.
5. **Smallest change that works**: Don't refactor adjacent code unless necessary.
6. **Follow existing patterns**: Check `src/` structure before introducing new abstractions.
7. **Prove it works**: Run the pipeline end-to-end, inspect output, verify correctness.
8. **Be explicit about uncertainty**: If something cannot be verified, say so.
9. **Todo list is mandatory for every task**: At the START of every task (before any code is read or written), create a todo list using the todo tool. Include at minimum:
   - "Write tests for [feature]"
   - "Implement [feature]"
   - "Run tests locally and confirm pass"
   - "Commit and push"
   - "Write feature documentation"
   - "Update sprint"
   Mark each item `in_progress` before starting, `completed` when done. Before reporting completion, verify all items are completed.

---

## Task Lifecycle (follow this order)

> **Common mistakes:** Jumping to implementation without tests first. Marking "done" without documentation. Not creating a todo list.

1. **Pick from sprint**: Read `product-management/current-sprint.md`, pick next incomplete item.
2. **Create todo list** ⚠️: Before any other work, create tasks for every step below. This is mandatory.
3. **Plan**: Enter plan mode for multi-file changes, new integrations, or schema changes. Include verification steps.
4. **Write tests first** ⚠️: Before implementing, write tests that define expected behavior. Do not proceed to step 5 without completing this.
   - Unit tests in `tests/` using Python's `unittest` or `pytest`
   - Integration tests that exercise the actual pipeline end-to-end
5. **Implement**: Write the minimal code to make the tests pass.
6. **Run tests locally** ⚠️: Execute tests and confirm they pass before committing. Fix until green.
7. **Commit and push**: Atomic commit with clear message.
8. **Test end-to-end**: Run the actual pipeline (`python3 src/linkedin_article_engine.py --multi 1 --cover`) and inspect the output.
9. **Write feature documentation**: Create/update a feature doc in `product-management/features/`. Include what it does, how it works, files involved, product decisions, and known limitations.
10. **Update sprint**: Mark the item complete in `product-management/current-sprint.md`.
11. **Final check**: Run todo list. If any tasks are not `completed`, go back and finish them. Only report "done" when all tasks show `completed`.

---

## Project-Specific Conventions

### Source Structure

```
src/
├── blog_writer.py              # Blog markdown generation
├── config.py                   # Configuration loading
├── cover_gen.py                # Cover image generation (Gemini + SVG)
├── database.py                 # SQLite persistence
├── intelligence.py             # Trend detection, pain points, competitors
├── lingo_extractor.py          # Community n-gram / terminology extraction
├── linkedin_ai.py              # OpenRouter AI client for LinkedIn
├── linkedin_article_engine.py  # Multi-post synthesis + article generation
├── post_types.py               # Post type definitions (was types.py)
├── reddit_candidate_posts.py   # Candidate post discovery
├── reddit_rss.py               # Reddit RSS ingestion
├── x_content_engine.py         # X/Twitter content generation
└── x_writer.py                 # X/Twitter posting format
```

### Key Dependencies

- **AI text**: DeepSeek V4 Flash via OpenRouter (`deepseek/deepseek-v4-flash`) — free, fast
- **AI images**: Gemini 2.5 Flash via Google AI Studio (`gemini-2.5-flash-image`) — Google API key in Hermes auth.json
- **Database**: SQLite, stored in project root
- **Cover output**: `data/covers/` (gitignored)
- **Article output**: `data/` (gitignored)

### API Keys (do NOT commit)

- `OPENROUTER_API_KEY` — in `.env` file
- Gemini API key — in `~/.hermes/auth.json` under `credential_pool.gemini[0].access_token`

---

## Verification Before "Done"

A task is **NOT complete** until ALL of these are true:

1. **Tests written**: New behavior has test coverage (written BEFORE implementation)
2. **Tests executed locally**: All tests pass (not just assumed)
3. **Committed and pushed**: Code is on main
4. **End-to-end verification**: Pipeline ran and output inspected
5. **Sprint updated**: Item marked complete in `current-sprint.md`
6. **Feature documented**: Feature doc exists in `product-management/features/`

---

## Self-Improvement

After corrections or mistakes:
- Add entry to `product-management/lessons.md` with:
  - Failure mode
  - Detection signal
  - Prevention rule
