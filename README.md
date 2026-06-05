# FeedFunnel

Turn Reddit community discussions into calibrated content for X/Twitter, LinkedIn, and blogs.

## Why

Reddit is the world's most candid focus group. Every thread is an unfiltered conversation about what's actually breaking, what people are actually using, and how they talk about it. FeedFunnel ingests that signal and turns it into content that sounds like a real practitioner — because it's grounded in real discussions.

## Architecture

```
    Reddit RSS (11+ subreddits)
             │
       ┌─────▼──────┐
       │  Ingestion  │  ← fetches & persists all candidate posts
       │  + SQLite   │     to a local archive
       └─────┬──────┘
             │
    ┌────────▼─────────────────────┐
    │     Intelligence Layer        │
    │                               │
    │  • Trend detection            │  what's spiking vs baseline
    │  • Pain point clusters        │  recurring problems across threads
    │  • Competitor tracking        │  tool mention counts + sentiment
    │  • Topic distribution         │  what's being discussed right now
    │  • Language/voice profiling   │  community n-grams, terminology
    └────────┬─────────────────────┘
             │
    ┌────────▼─────────────────────┐
    │     Content Generators        │
    │                               │
    │  📱 X/Twitter                 │  hot takes, threads, stat tweets
    │  🔗 LinkedIn                  │  long-form articles
    │  📝 Blog                      │  deep-dive posts (coming soon)
    └────────┬─────────────────────┘
             │
    ┌────────▼─────────────────────┐
    │  Human-in-the-Loop Queue      │
    │                               │
    │  • Drafts saved to JSON files │
    │  • Review, approve, reject    │
    │  • Post to X via CLI          │
    └──────────────────────────────┘
```

## Quick Start

```bash
# 1. Clone
git clone https://github.com/your-username/FeedFunnel
cd FeedFunnel

# 2. Set up
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. Configure
cp .env.example .env
# Edit .env with your OpenRouter API key (free models available)

# 4. Ingest + generate
python -m src.x_content_engine generate

# 5. Review and post
python -m src.x_content_engine queue
python -m src.x_content_engine approve 1
python -m src.x_content_engine post 1
```

## CLI Reference

```bash
# Intelligence
python -m src.intelligence                     # Full trend/pain/competitor report
python -m src.linkedin_article_engine --profile # Voice profile from archive

# LinkedIn articles
python -m src.linkedin_article_engine                   # Single-thread article
python -m src.linkedin_article_engine --multi 5         # Multi-post thematic
python -m src.linkedin_article_engine --multi 3 --lingo # + voice injection

# X/Twitter content
python -m src.x_content_engine generate    # Generate draft batch
python -m src.x_content_engine queue       # Review queue
python -m src.x_content_engine approve N   # Approve draft N
python -m src.x_content_engine reject N    # Reject draft N
python -m src.x_content_engine post N      # Post to X (confirms first)
python -m src.x_content_engine status      # Pipeline overview
python -m src.x_content_engine plan        # Content calendar
```

## Configuration

Edit `config/x_profile.yaml` to define your brand voice, topics, and posting schedule.

## Project Structure

```
├── src/
│   ├── intelligence.py          # Trend, pain point, competitor analysis
│   ├── x_writer.py              # X content generator + queue manager
│   ├── x_content_engine.py      # X pipeline orchestrator
│   ├── linkedin_article_engine.py  # LinkedIn article generator
│   ├── lingo_extractor.py       # Community voice profiling
│   ├── database.py              # SQLite persistence layer
│   ├── reddit_candidate_posts.py # Post fetching + persistence
│   ├── reddit_rss.py            # RSS backend
│   ├── linkedin_ai.py           # OpenRouter AI client
│   ├── config.py                # Environment configuration
│   └── types.py                 # Shared dataclasses
├── config/
│   └── x_profile.yaml           # Brand/voice/posting config
├── data/
│   ├── feedfunnel.db            # Post archive
│   ├── x_queue/                 # Pending X drafts
│   └── x_published/             # Published content log
├── .env.example                 # Environment template
├── requirements.txt
├── LICENSE
└── CONTRIBUTING.md
```

## License

MIT