"""
FeedFunnel Server — FastAPI application.

Single-tenant MVP. Provides:
- POST /api/v1/signup       — Create a tenant, get API key
- POST /api/v1/tools/call   — Execute an MCP tool
- GET  /api/v1/tools/list   — List available MCP tools
- GET  /api/v1/status       — Account status and usage
- POST /api/v1/keys         — List / revoke API keys

Protected endpoints require Authorization: Bearer <api_key>.
"""

from __future__ import annotations

import json
import os
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

# Ensure server package is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.auth import create_api_key, validate_api_key, list_api_keys, revoke_api_key
from app.models import create_tenant, get_tenant, get_tenant_by_email, get_tenant_config, set_tenant_config, log_audit, DEFAULT_BRAND, DEFAULT_SUBREDDITS
from app.tools import get_tool_definitions, execute_tool

# ── App setup ──────────────────────────────────────────────

limiter = Limiter(key_func=get_remote_address, default_limits=["60/minute"])

app = FastAPI(
    title="FeedFunnel Server",
    version="0.1.0",
    description="Hosted backend for the FeedFunnel content pipeline. Connect via MCP client (stdio → HTTP proxy)."
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

security = HTTPBearer()

# ── Auth dependency ────────────────────────────────────────

async def resolve_tenant(credentials: HTTPAuthorizationCredentials = Depends(security)) -> str:
    tenant_id = validate_api_key(credentials.credentials)
    if not tenant_id:
        raise HTTPException(status_code=401, detail="Invalid or revoked API key")
    return tenant_id


# ── Endpoints ──────────────────────────────────────────────

@app.get("/")
async def root():
    return {
        "service": "FeedFunnel Server",
        "version": "0.1.0",
        "docs": "/docs",
        "signup": "POST /api/v1/signup",
        "connect": "See https://github.com/nousresearch/FeedFunnel/tree/main/server for MCP client setup"
    }


@app.post("/api/v1/signup")
@limiter.limit("5/minute")
async def signup(request: Request):
    """Create a new account. Returns an API key (shown once)."""
    body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    email = body.get("email", "").strip().lower()
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="A valid email address is required.")

    existing = get_tenant_by_email(email)
    if existing:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    tenant_id = secrets.token_hex(16)
    create_tenant(tenant_id, email)
    api_key = create_api_key(tenant_id, label="default")

    log_audit(tenant_id, "account.created", {"email": email})

    return JSONResponse({
        "tenant_id": tenant_id,
        "email": email,
        "api_key": api_key,
        "api_key_label": "default",
        "note": "Save this API key — it will not be shown again.",
        "server_url": str(request.base_url).rstrip("/"),
        "next_steps": [
            "1. Download the MCP client: https://github.com/nousresearch/FeedFunnel/tree/main/server",
            "2. Add the client to your claude_desktop_config.json as a stdio MCP server",
            "3. Start Claude and say: 'Configure my subreddits' or 'Generate a LinkedIn article'"
        ]
    }, status_code=201)


@app.post("/api/v1/tools/list")
async def tools_list(tenant_id: str = Depends(resolve_tenant)):
    """List available MCP tool definitions."""
    return {"tools": get_tool_definitions()}


@app.post("/api/v1/tools/call")
@limiter.limit("30/minute")
async def tools_call(request: Request, tenant_id: str = Depends(resolve_tenant)):
    """Execute an MCP tool. Body: {"name": "...", "arguments": {...}}"""
    body = await request.json()
    name = body.get("name")
    arguments = body.get("arguments", {})

    if not name:
        raise HTTPException(status_code=400, detail="Tool 'name' is required.")

    log_audit(tenant_id, f"tool.called", {"tool": name, "args": arguments})
    result = execute_tool(tenant_id, name, arguments)

    # Track usage count in audit log
    log_audit(tenant_id, "usage.increment", {"tool": name})

    return result


@app.post("/api/v1/status")
async def status(tenant_id: str = Depends(resolve_tenant)):
    """Account status and usage."""
    from app.tools import _run_status  # reuse the tool
    return _run_status(tenant_id, {})


@app.post("/api/v1/keys/list")
async def keys_list(tenant_id: str = Depends(resolve_tenant)):
    """List all API keys for this account."""
    return {"keys": list_api_keys(tenant_id)}


@app.post("/api/v1/keys/revoke")
async def keys_revoke(request: Request, tenant_id: str = Depends(resolve_tenant)):
    """Revoke an API key by ID."""
    body = await request.json()
    key_id = body.get("key_id")
    if not key_id:
        raise HTTPException(status_code=400, detail="key_id is required.")
    ok = revoke_api_key(key_id, tenant_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Key not found or already revoked.")
    return {"ok": True, "key_id": key_id}


# ── Health ─────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}