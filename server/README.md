# FeedFunnel Server

Hosted backend for the FeedFunnel content pipeline. Connect via a thin MCP stdio client that proxies to the server — no local setup beyond a Python install.

---

## Quick start (for users)

### 1. Sign up

```
curl -X POST https://api.feedfunnel.dev/api/v1/signup \
  -H "Content-Type: application/json" \
  -d '{"email": "you@example.com"}'
```

Save the returned `api_key` — it is only shown once.

### 2. Install the MCP client

```bash
curl -O https://raw.githubusercontent.com/nousresearch/FeedFunnel/main/server/mcp_client.py
# Or copy it from the server/ directory in the repo
```

The MCP client is a single Python script (~100 lines). It reads `FEEDFUNNEL_SERVER_URL` and `FEEDFUNNEL_API_KEY` from environment variables.

### 3. Configure Claude Desktop

Edit `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "feedfunnel": {
      "command": "python3",
      "args": ["/absolute/path/to/mcp_client.py"],
      "env": {
        "FEEDFUNNEL_SERVER_URL": "https://api.feedfunnel.dev",
        "FEEDFUNNEL_API_KEY": "ff_sk_live_YOUR_API_KEY"
      }
    }
  }
}
```

Restart Claude Desktop.

### 4. Start using it

Open Claude and say:

> **"Configure my subreddits to ClaudeCode, LocalLLaMA, and selfhosted"**
> (Claude calls the `configure_subreddits` tool)

> **"Generate a LinkedIn article from what's trending"**
> (Claude calls `generate_linkedin_article` — runs RSS ingestion + AI synthesis)

> **"Change my brand primary color to orange"**
> (Claude calls `update_brand` — change is immediate for next cover image)

> **"What's my status?"**
> (Claude calls `get_status` — shows subreddits, brand settings)

---

## Available tools (9 total)

| Tool | Description |
|------|-------------|
| `get_intelligence_report` | Trend detection, pain points, competitor tracking |
| `generate_linkedin_article` | Long-form article from Reddit threads (--multi N, --cover) |
| `generate_x_drafts` | X/Twitter draft batch from trending content |
| `get_queue` | Pending drafts awaiting review |
| `configure_subreddits` | Set which subreddits to monitor |
| `get_status` | Account status, subreddits, brand overview |
| `get_brand` | View full brand config as YAML |
| `update_brand` | Update brand setting by dot-notation path |
| `reset_brand` | Restore brand to factory defaults |

---

## For developers: running your own instance

```bash
# 1. Clone the repo
git clone https://github.com/nousresearch/FeedFunnel
cd FeedFunnel

# 2. Set up the CLI components
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp server/.env.example .env
# Edit .env with your OpenRouter API key

# 3. Start the server
pip install -r server/requirements.txt
uvicorn server.app.main:app --reload

# 4. Sign up and connect
curl -X POST http://localhost:8000/api/v1/signup \
  -H "Content-Type: application/json" \
  -d '{"email":"test@example.com"}'
# Set the returned key in mcp_client.py or env vars
```

### Docker

```bash
docker compose -f server/docker-compose.yml up -d
```

### Railway deployment

1. Push the repo to GitHub
2. Create a new project at [railway.app](https://railway.app) from your GitHub repo
3. Set the root directory to `.` (the Dockerfile is at the repo root)
4. Add environment variables:
   - `OPENROUTER_API_KEY` — your OpenRouter API key
5. Add a persistent volume mounted at `/app/server/data` for the SQLite database
6. Deploy

The server listens on port `8000` by default. Railway sets `PORT` automatically.

---

## Rate limits

| Endpoint | Limit |
|----------|-------|
| `POST /api/v1/signup` | 5 requests/minute per IP |
| `POST /api/v1/tools/call` | 30 requests/minute per IP |
| All other endpoints | 60 requests/minute per IP |

---

## Architecture

```
Claude Desktop
     │
     ├── MCP (stdio) ──▶ mcp_client.py (thin local proxy)
                              │
                         HTTPS POST /api/v1/tools/call
                              │
                     ┌───────▼──────────────┐
                     │  FeedFunnel Server    │
                     │  (FastAPI + SQLite)   │
                     │                       │
                     │  shells out to src/   │
                     │  CLI modules          │
                     └──────────────────────┘
```

- **Client side**: ~100 lines of Python. Reads env vars. Speaks MCP stdio on one end, HTTPS on the other.
- **Server side**: FastAPI app with SQLite (tenants, configs, audit log). Runs the existing `src/` CLI modules via subprocess. Brand config is synced to `config/brand.yaml` before cover generation calls.
- **Auth**: API keys in `ff_sk_live_<hex>` format, SHA-256 hashed at rest. One key per tenant.
- **Data**: SQLite at `server/data/feedfunnel_server.db`. Persistent volume recommended.

---

## License

MIT (same as the FeedFunnel project).