"""
Tool execution — shells out to FeedFunnel's CLI modules.

Each tool maps to an existing `python -m src.<module>` command.
Runs inside the FeedFunnel project's venv, scoped to the tenant's config.
"""

import json
import os
import subprocess
import shlex
from pathlib import Path
from typing import Any

from .models import get_tenant_config

# Resolve FeedFunnel project root and venv Python
FEEDFUNNEL_DIR = Path(__file__).resolve().parent.parent.parent  # server/../ = repo root
VENV_PYTHON = FEEDFUNNEL_DIR / ".venv" / "bin" / "python"
if not VENV_PYTHON.exists():
    # fallback: system python
    VENV_PYTHON = "python3"

# ── Tool registrations ─────────────────────────────────────

TOOL_DEFINITIONS = [
    {
        "name": "get_intelligence_report",
        "description": "Run trend detection, pain point clusters, and competitor tracking across your configured subreddits. Returns a text report of what's spiking, recurring problems, and tool mentions.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "generate_linkedin_article",
        "description": "Generate a LinkedIn long-form article from trending Reddit threads in your tracked subreddits. Optionally synthesize multiple threads into one thematic article with --multi.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "multi": {
                    "type": "integer",
                    "description": "Number of threads to synthesize (default: 1, max: 5)",
                    "default": 1
                },
                "cover": {
                    "type": "boolean",
                    "description": "Generate a brand-compliant cover image (default: true)",
                    "default": True
                }
            },
            "required": []
        }
    },
    {
        "name": "generate_x_drafts",
        "description": "Generate a batch of X/Twitter draft posts from trending Reddit content. Returns draft text for review.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "count": {
                    "type": "integer",
                    "description": "Number of drafts to generate (default: 5)",
                    "default": 5
                }
            },
            "required": []
        }
    },
    {
        "name": "get_queue",
        "description": "List all pending drafts awaiting your review in the approval queue.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "configure_subreddits",
        "description": "Set which subreddits FeedFunnel should monitor. Replaces the current list entirely. Examples: ['ClaudeCode', 'LocalLLaMA', 'selfhosted'].",
        "inputSchema": {
            "type": "object",
            "properties": {
                "subreddits": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of subreddit names to track (without r/ prefix)"
                }
            },
            "required": ["subreddits"]
        }
    },
    {
        "name": "get_status",
        "description": "Show your FeedFunnel account status: tracked subreddits, current brand config, and plan.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "get_brand",
        "description": "View your current brand configuration. Returns the full brand settings including colors, typography, design rules, and article type templates.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "update_brand",
        "description": "Update a brand setting by dot-notation path. Examples: 'brand.colors.primary' = '#ff6600', 'brand.typography.heading.family' = 'Inter', 'brand.design_language.rules' = ['new rule 1', 'new rule 2']. Pass an empty string to clear text fields.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "key_path": {
                    "type": "string",
                    "description": "Dot-notation path to the setting, e.g. 'brand.colors.primary', 'brand.logo.text'"
                },
                "value": {
                    "description": "The new value. Can be a string, number, boolean, list, or dict depending on the key."
                }
            },
            "required": ["key_path", "value"]
        }
    },
    {
        "name": "reset_brand",
        "description": "Reset brand configuration to factory defaults (FeedFunnel brand with blue accent, dark mode).",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "required": []
        }
    }
]


def _run_cli(args: list[str], timeout: int = 180) -> str:
    """Run a FeedFunnel CLI command and return stdout. Raises on failure."""
    cmd = [str(VENV_PYTHON), "-m"] + args
    result = subprocess.run(
        cmd,
        cwd=str(FEEDFUNNEL_DIR),
        capture_output=True,
        text=True,
        timeout=timeout
    )
    if result.returncode != 0:
        stderr = result.stderr.strip() or "(no stderr)"
        raise RuntimeError(f"Command failed (exit {result.returncode}):\n{stderr}")
    return result.stdout.strip()


def _run_intelligence_report(tenant_id: str) -> dict:
    """Run the intelligence module and return formatted report."""
    # First ensure we have data — run ingestion if empty
    posts = get_tenant_config(tenant_id, "post_count") or 0
    if posts == 0:
        return {
            "content": [{
                "type": "text",
                "text": "No posts ingested yet. Generate some content first with `generate_linkedin_article` or `generate_x_drafts`, which will automatically fetch Reddit data."
            }]
        }

    output = _run_cli(["src.intelligence"])
    return {"content": [{"type": "text", "text": output}]}


def _run_linkedin_article(tenant_id: str, args: dict) -> dict:
    multi = min(args.get("multi", 1), 5)
    cover = args.get("cover", True)

    cli_args = ["src.linkedin_article_engine", "--multi", str(multi)]
    if cover:
        cli_args.append("--cover")
        _sync_brand_to_disk(tenant_id)  # ensure CLI picks up current brand

    output = _run_cli(cli_args, timeout=300)
    return {"content": [{"type": "text", "text": output}]}


def _run_x_drafts(tenant_id: str, args: dict) -> dict:
    count = min(args.get("count", 5), 20)
    output = _run_cli(["src.x_content_engine", "generate", "--count", str(count)], timeout=300)
    return {"content": [{"type": "text", "text": output}]}


def _run_queue(tenant_id: str) -> dict:
    try:
        output = _run_cli(["src.x_content_engine", "queue"])
    except RuntimeError:
        output = "No drafts in the queue."
    return {"content": [{"type": "text", "text": output}]}


def _run_configure_subreddits(tenant_id: str, args: dict) -> dict:
    from .models import set_tenant_config, log_audit
    subreddits = args.get("subreddits", [])
    if not subreddits:
        return {"content": [{"type": "text", "text": "No subreddits provided. List at least one."}]}

    # Clean up names (strip r/ prefix, whitespace)
    cleaned = [s.strip().removeprefix("r/") for s in subreddits]
    set_tenant_config(tenant_id, "subreddits", cleaned)
    log_audit(tenant_id, "subreddits.configured", {"subreddits": cleaned})

    return {"content": [{"type": "text", "text": f"✅ Now tracking {len(cleaned)} subreddits: {', '.join(cleaned)}. Run `get_intelligence_report` or generate content to start using them."}]}


def _run_status(tenant_id: str, args: dict | None = None) -> dict:
    from .models import get_tenant, get_tenant_config

    tenant = get_tenant(tenant_id)
    subreddits = get_tenant_config(tenant_id, "subreddits") or []
    brand = get_tenant_config(tenant_id, "brand") or {}

    lines = [
        f"🔑 FeedFunnel — Account Status",
        f"   Plan: {tenant['plan']}",
        f"   Subreddits ({len(subreddits)}): {', '.join(subreddits)}",
        f"   Brand colors primary: {brand.get('brand', {}).get('colors', {}).get('primary', 'default')}",
        f"   Design rules: {len(brand.get('brand', {}).get('design_language', {}).get('rules', []))} configured",
    ]
    return {"content": [{"type": "text", "text": "\n".join(lines)}]}


# ── Brand helpers ──────────────────────────────────────────

BRAND_FILE = FEEDFUNNEL_DIR / "config" / "brand.yaml"


def _sync_brand_to_disk(tenant_id: str):
    """Write the tenant's brand config to config/brand.yaml so CLI modules pick it up."""
    from .models import get_tenant_config
    import yaml

    brand = get_tenant_config(tenant_id, "brand") or {}
    BRAND_FILE.write_text(yaml.dump(brand, default_flow_style=False, allow_unicode=True))


def _deep_set(obj: dict, keys: list[str], value) -> dict:
    """Set a value at a nested key path, creating intermediate dicts as needed."""
    current = obj
    for key in keys[:-1]:
        if key not in current or not isinstance(current[key], dict):
            current[key] = {}
        current = current[key]
    current[keys[-1]] = value
    return obj


def _run_get_brand(tenant_id: str, args: dict | None = None) -> dict:
    from .models import get_tenant_config
    import yaml

    brand = get_tenant_config(tenant_id, "brand")
    if not brand:
        return {"content": [{"type": "text", "text": "No brand configured yet. Default brand will be applied on first cover generation."}]}

    text = yaml.dump(brand, default_flow_style=False, allow_unicode=True)
    return {"content": [{"type": "text", "text": f"```yaml\n{text}\n```"}]}


def _run_update_brand(tenant_id: str, args: dict) -> dict:
    from .models import get_tenant_config, set_tenant_config, log_audit, DEFAULT_BRAND

    key_path = args.get("key_path", "")
    value = args.get("value", "")

    if not key_path:
        return {"content": [{"type": "text", "text": "key_path is required. Example: 'brand.colors.primary' = '#ff6600'"}]}

    keys = key_path.strip(".").split(".")
    current = get_tenant_config(tenant_id, "brand") or dict(DEFAULT_BRAND)

    # Validate the key path exists in the brand structure
    check = current
    try:
        for k in keys:
            check = check[k]
    except (KeyError, TypeError):
        return {"content": [{"type": "text", "text": f"Invalid key path '{key_path}'. Use get_brand to see available keys."}]}

    # Set the value
    _deep_set(current, keys, value)
    set_tenant_config(tenant_id, "brand", current)
    _sync_brand_to_disk(tenant_id)
    log_audit(tenant_id, "brand.updated", {"key": key_path, "value": str(value)[:100]})

    return {"content": [{"type": "text", "text": f"✅ Updated {key_path} = {value}. The change is active immediately for new cover images and articles."}]}


def _run_reset_brand(tenant_id: str, args: dict | None = None) -> dict:
    from .models import set_tenant_config, log_audit, DEFAULT_BRAND

    set_tenant_config(tenant_id, "brand", DEFAULT_BRAND)
    _sync_brand_to_disk(tenant_id)
    log_audit(tenant_id, "brand.reset", {})
    return {"content": [{"type": "text", "text": "✅ Brand reset to factory defaults."}]}


# ── Router ─────────────────────────────────────────────────

TOOL_ROUTER = {
    "get_intelligence_report": _run_intelligence_report,
    "generate_linkedin_article": _run_linkedin_article,
    "generate_x_drafts": _run_x_drafts,
    "get_queue": _run_queue,
    "configure_subreddits": _run_configure_subreddits,
    "get_status": _run_status,
    "get_brand": _run_get_brand,
    "update_brand": _run_update_brand,
    "reset_brand": _run_reset_brand,
}


def execute_tool(tenant_id: str, tool_name: str, arguments: dict) -> dict:
    """Execute a tool and return the MCP-formatted response."""
    handler = TOOL_ROUTER.get(tool_name)
    if not handler:
        return {
            "isError": True,
            "content": [{"type": "text", "text": f"Unknown tool: {tool_name}"}]
        }
    try:
        return handler(tenant_id, arguments)
    except Exception as e:
        return {
            "isError": True,
            "content": [{"type": "text", "text": f"Error executing {tool_name}: {e}"}]
        }


def get_tool_definitions() -> list[dict]:
    return TOOL_DEFINITIONS