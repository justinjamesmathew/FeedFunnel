#!/usr/bin/env python3
"""
FeedFunnel MCP Client — thin stdio proxy to the hosted server.

Installation:
  1. Save this file as ~/feedfunnel_mcp_client.py
  2. Edit SERVER_URL and API_KEY below
  3. Add to claude_desktop_config.json (see instructions below)

claude_desktop_config.json entry:
  {
    "mcpServers": {
      "feedfunnel": {
        "command": "python3",
        "args": ["/absolute/path/to/feedfunnel_mcp_client.py"]
      }
    }
  }

Environment variables (override values below):
  FEEDFUNNEL_SERVER_URL   — e.g. https://api.feedfunnel.dev
  FEEDFUNNEL_API_KEY      — your API key (ff_sk_live_...)
"""

import json
import os
import sys

import httpx

# ── Configuration ──────────────────────────────────────────
# Set these, or use environment variables FEEDFUNNEL_SERVER_URL and FEEDFUNNEL_API_KEY

SERVER_URL = os.environ.get(
    "FEEDFUNNEL_SERVER_URL",
    "https://api.feedfunnel.dev"  # change this to your server's URL
)

API_KEY = os.environ.get(
    "FEEDFUNNEL_API_KEY",
    "ff_sk_live_YOUR_API_KEY_HERE"  # replace with your actual key
)

# ── Tool definitions (cached from server) ──────────────────

TOOLS_CACHE: list[dict] | None = None


def fetch_tools() -> list[dict]:
    """Fetch available tools from the server."""
    global TOOLS_CACHE
    resp = httpx.post(
        f"{SERVER_URL}/api/v1/tools/list",
        headers={"Authorization": f"Bearer {API_KEY}"},
        timeout=30
    )
    resp.raise_for_status()
    data = resp.json()
    TOOLS_CACHE = data.get("tools", [])
    return TOOLS_CACHE


def call_tool(name: str, arguments: dict) -> dict:
    """Execute a tool on the server."""
    resp = httpx.post(
        f"{SERVER_URL}/api/v1/tools/call",
        headers={"Authorization": f"Bearer {API_KEY}"},
        json={"name": name, "arguments": arguments},
        timeout=300
    )
    if resp.status_code == 401:
        return {
            "isError": True,
            "content": [{"type": "text", "text": "Authentication failed. Check your API key."}]
        }
    if resp.status_code == 402:
        return {
            "isError": True,
            "content": [{"type": "text", "text": "Plan requires payment. Visit feedfunnel.dev/pricing."}]
        }
    resp.raise_for_status()
    return resp.json()


# ── MCP stdio transport ────────────────────────────────────


def handle_message(msg: dict) -> dict:
    """Handle a single JSON-RPC message from the MCP client."""
    msg_id = msg.get("id")
    method = msg.get("method")

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "feedfunnel", "version": "0.1.0"}
            }
        }

    if method == "notifications/initialized":
        return None  # no response for notifications

    if method == "tools/list":
        fetch_tools()
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {"tools": TOOLS_CACHE or []}
        }

    if method == "tools/call":
        params = msg.get("params", {})
        name = params.get("name", "")
        arguments = params.get("arguments", {})
        result = call_tool(name, arguments)
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": result
        }

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"}
    }


def main():
    # Fetch tools once on startup so Claude gets them immediately
    try:
        fetch_tools()
    except Exception as e:
        # Silently continue — Claude will call tools/list and we'll try again
        pass

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue

        try:
            response = handle_message(msg)
        except Exception as e:
            response = {
                "jsonrpc": "2.0",
                "id": msg.get("id"),
                "error": {"code": -32603, "message": str(e)}
            }

        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()