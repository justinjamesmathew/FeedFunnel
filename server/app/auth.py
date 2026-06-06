"""
API key generation and validation.

Generates keys in the format: ff_sk_live_<32-hex-chars>
Stores SHA-256 hash, returns full key exactly once on creation.
"""

import hashlib
import secrets
from datetime import datetime, timezone

from .models import get_db, log_audit

PREFIX = "ff_sk_live"


def generate_api_key() -> tuple[str, str]:
    """Generate (full_key, key_hash)."""
    raw = secrets.token_hex(32)
    full_key = f"{PREFIX}_{raw}"
    key_hash = hashlib.sha256(full_key.encode()).hexdigest()
    return full_key, key_hash


def create_api_key(tenant_id: str, label: str = "default") -> str:
    """Create a new API key for a tenant. Returns the full key (show once)."""
    full_key, key_hash = generate_api_key()
    key_id = secrets.token_hex(12)
    key_prefix = full_key[:15]  # e.g. "ff_sk_live_a1b2c3"

    conn = get_db()
    conn.execute(
        "INSERT INTO api_keys (id, tenant_id, key_hash, key_prefix, label) VALUES (?, ?, ?, ?, ?)",
        (key_id, tenant_id, key_hash, key_prefix, label)
    )
    conn.commit()
    log_audit(tenant_id, "api_key.created", {"key_id": key_id, "label": label})
    return full_key


def validate_api_key(raw_key: str) -> str | None:
    """Validate a raw API key. Returns tenant_id if valid, None otherwise."""
    if not raw_key or not raw_key.startswith(PREFIX):
        return None

    key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
    conn = get_db()
    row = conn.execute(
        """SELECT api_keys.tenant_id, tenants.is_active
           FROM api_keys JOIN tenants ON api_keys.tenant_id = tenants.id
           WHERE api_keys.key_hash = ? AND api_keys.revoked_at IS NULL AND tenants.is_active = 1""",
        (key_hash,)
    ).fetchone()

    if not row:
        return None

    # Update last_used_at
    conn.execute(
        "UPDATE api_keys SET last_used_at = ? WHERE key_hash = ?",
        (datetime.now(timezone.utc).isoformat(), key_hash)
    )
    conn.commit()

    return row["tenant_id"]


def revoke_api_key(key_id: str, tenant_id: str) -> bool:
    conn = get_db()
    cur = conn.execute(
        "UPDATE api_keys SET revoked_at = datetime('now') WHERE id = ? AND tenant_id = ?",
        (key_id, tenant_id)
    )
    conn.commit()
    log_audit(tenant_id, "api_key.revoked", {"key_id": key_id})
    return cur.rowcount > 0


def list_api_keys(tenant_id: str) -> list[dict]:
    conn = get_db()
    rows = conn.execute(
        "SELECT id, key_prefix, label, last_used_at, created_at, revoked_at FROM api_keys WHERE tenant_id = ? ORDER BY created_at DESC",
        (tenant_id,)
    ).fetchall()
    return [dict(r) for r in rows]