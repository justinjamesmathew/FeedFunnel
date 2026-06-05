# Contributing to FeedFunnel

## Quick Start

```bash
git clone https://github.com/your-username/FeedFunnel
cd FeedFunnel
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Add your OpenRouter API key to .env
```

## Development

1. **Build the archive first** — always run a fetch before testing:
   ```bash
   python -m src.x_content_engine generate
   ```

2. **Test without posting** — use `--dry-run` where available

3. **Inspect data**:
   ```bash
   python -m src.intelligence
   python -m src.linkedin_article_engine --profile
   ```

## Adding a New Content Type

1. Add generator function in `src/x_writer.py`
2. Wire into `generate_content_batch()`
3. Add rendering in the queue CLI

## Principles

- **Human in the loop** — nothing posts automatically
- **Evidence-adjacent** — content grounded in real community discussion
- **Plain-spoken** — no hype, no corporate speak
- **Configurable** — brand voice in YAML, not code

## Before Submitting a PR

- No hardcoded paths or personal data
- `.env.example` is up to date
- Generated content is in `data/` and gitignored
- Modules compile: `python -c "from src.x_content_engine import main"`