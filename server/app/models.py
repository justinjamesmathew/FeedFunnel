"""
FeedFunnel Server — data models and SQLite schema.

Single-tenant for MVP. One user, one SQLite database in the data directory.
If we add multi-tenant, we switch to one SQLite file per tenant or PostgreSQL.
"""

import sqlite3
import json
import os
from pathlib import Path
from datetime import datetime, timezone

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DB_PATH = DATA_DIR / "feedfunnel_server.db"


def get_db() -> sqlite3.Connection:
    """Get a database connection. Creates schema on first call."""
    DATA_DIR.mkdir(exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    _ensure_schema(conn)
    return conn


def _ensure_schema(conn: sqlite3.Connection):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS tenants (
            id              TEXT PRIMARY KEY,
            email           TEXT UNIQUE NOT NULL,
            name            TEXT DEFAULT '',
            plan            TEXT DEFAULT 'free',
            is_active       INTEGER DEFAULT 1,
            created_at      TEXT DEFAULT (datetime('now')),
            updated_at      TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS api_keys (
            id              TEXT PRIMARY KEY,
            tenant_id       TEXT NOT NULL REFERENCES tenants(id),
            key_hash        TEXT NOT NULL,
            key_prefix      TEXT NOT NULL,
            label           TEXT DEFAULT 'default',
            last_used_at    TEXT,
            created_at      TEXT DEFAULT (datetime('now')),
            revoked_at      TEXT
        );

        CREATE TABLE IF NOT EXISTS tenant_configs (
            id              TEXT PRIMARY KEY,
            tenant_id       TEXT NOT NULL REFERENCES tenants(id),
            config_key      TEXT NOT NULL,
            config_value    TEXT NOT NULL,
            updated_at      TEXT DEFAULT (datetime('now')),
            UNIQUE(tenant_id, config_key)
        );

        CREATE TABLE IF NOT EXISTS audit_log (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            tenant_id       TEXT NOT NULL REFERENCES tenants(id),
            action          TEXT NOT NULL,
            details         TEXT,
            occurred_at     TEXT DEFAULT (datetime('now'))
        );

        CREATE INDEX IF NOT EXISTS idx_api_keys_tenant ON api_keys(tenant_id);
        CREATE INDEX IF NOT EXISTS idx_configs_tenant ON tenant_configs(tenant_id);
        CREATE INDEX IF NOT EXISTS idx_audit_tenant ON audit_log(tenant_id, occurred_at DESC);
    """)


# ── Default config values ─────────────────────────────────

DEFAULT_BRAND = {
    "brand": {
        "name": "FeedFunnel",
        "tagline": "Reddit insights → calibrated content",
        "colors": {
            "primary": "#38bdf8",
            "secondary": "#0f172a",
            "surface": "#1e293b",
            "text": "#f1f5f9",
            "muted": "#94a3b8",
            "accent_gradient": {
                "start": "#38bdf8",
                "end": "#818cf8"
            }
        },
        "typography": {
            "heading": {
                "family": "system-ui, -apple-system, sans-serif",
                "weight": 700,
                "size": 48,
                "letter_spacing": "-0.02em"
            },
            "subtitle": {
                "family": "system-ui, -apple-system, sans-serif",
                "weight": 400,
                "size": 42,
                "letter_spacing": "-0.01em"
            },
            "body": {
                "family": "system-ui, -apple-system, sans-serif",
                "weight": 400,
                "size": 18
            },
            "meta": {
                "family": "system-ui, -apple-system, sans-serif",
                "weight": 300,
                "size": 14
            }
        },
        "logo": {
            "text": "FeedFunnel",
            "placement": "bottom-left",
            "opacity": 0.4
        },
        "design_language": {
            "style": "minimal-editorial",
            "description": "Clean, modern, editorial illustrations with geometric abstraction and generous negative space.",
            "rules": [
                "No faces, no human figures",
                "Logos and text are not permitted in the image",
                "No sci-fi chrome, no futuristic UI elements",
                "Single focused subject with generous negative space",
                "Max two accent colours per cover",
                "Dark backgrounds preferred",
                "Abstract geometric shapes over literal depictions"
            ],
            "prohibited_subjects": [
                "faces",
                "human figures",
                "logos",
                "text overlays",
                "sci-fi chrome",
                "photorealistic humans",
                "computer screens",
                "keyboards"
            ],
            "signature_element": "A subtle thin accent bar at the top edge"
        },
        "templates": {
            "analysis": {"layout": "data-bars", "palette": "dark", "description": "Data-driven pieces — bar charts and structure"},
            "opinion": {"layout": "rings", "palette": "midnight", "description": "Editorial / opinion — concentric rings for depth"},
            "tutorial": {"layout": "geometric", "palette": "ocean", "description": "How-to / guides — overlapping shapes for process"},
            "comparison": {"layout": "network", "palette": "warm", "description": "Tool comparisons — nodes and connection edges"},
            "prediction": {"layout": "wave", "palette": "forest", "description": "Trends / forecasts — sine waves for motion"},
            "default": {"layout": "minimal", "palette": "dark", "description": "Fallback — clean and simple"}
        }
    }
}

DEFAULT_SUBREDDITS = [
    "ClaudeCode", "LocalLLaMA", "Singularity",
    "AgentTools", "Artificial", "selfhosted"
]


def create_tenant(tenant_id: str, email: str) -> dict:
    """Create a new tenant with default configs."""
    conn = get_db()
    conn.execute(
        "INSERT INTO tenants (id, email) VALUES (?, ?)",
        (tenant_id, email)
    )
    conn.execute(
        "INSERT INTO tenant_configs (id, tenant_id, config_key, config_value) VALUES (?, ?, 'subreddits', ?)",
        (f"{tenant_id}_subreddits", tenant_id, json.dumps(DEFAULT_SUBREDDITS))
    )
    conn.execute(
        "INSERT INTO tenant_configs (id, tenant_id, config_key, config_value) VALUES (?, ?, 'brand', ?)",
        (f"{tenant_id}_brand", tenant_id, json.dumps(DEFAULT_BRAND))
    )
    conn.commit()
    return {"id": tenant_id, "email": email, "plan": "free"}


def get_tenant(tenant_id: str) -> dict | None:
    conn = get_db()
    row = conn.execute("SELECT * FROM tenants WHERE id = ?", (tenant_id,)).fetchone()
    if not row:
        return None
    return dict(row)


def get_tenant_by_email(email: str) -> dict | None:
    conn = get_db()
    row = conn.execute("SELECT * FROM tenants WHERE email = ?", (email,)).fetchone()
    return dict(row) if row else None


def get_tenant_config(tenant_id: str, config_key: str) -> dict | list | None:
    conn = get_db()
    row = conn.execute(
        "SELECT config_value FROM tenant_configs WHERE tenant_id = ? AND config_key = ?",
        (tenant_id, config_key)
    ).fetchone()
    if not row:
        return None
    return json.loads(row["config_value"])


def set_tenant_config(tenant_id: str, config_key: str, value: dict | list):
    conn = get_db()
    conn.execute(
        """INSERT INTO tenant_configs (id, tenant_id, config_key, config_value, updated_at)
           VALUES (?, ?, ?, ?, datetime('now'))
           ON CONFLICT(tenant_id, config_key) DO UPDATE SET
               config_value = excluded.config_value,
               updated_at = excluded.updated_at""",
        (f"{tenant_id}_{config_key}", tenant_id, config_key, json.dumps(value))
    )
    conn.commit()


def log_audit(tenant_id: str, action: str, details: dict | None = None):
    conn = get_db()
    conn.execute(
        "INSERT INTO audit_log (tenant_id, action, details) VALUES (?, ?, ?)",
        (tenant_id, action, json.dumps(details) if details else None)
    )
    conn.commit()