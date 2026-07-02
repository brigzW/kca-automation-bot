"""
loader.py
=========
Runtime secret loader — decrypts vault.env using secrets/vault.key.

Usage in all files:
    from loader import load_env_encrypted
    load_env_encrypted()

Falls back to plaintext .env if vault doesn't exist (dev/first-run mode).
Key stored in secrets/vault.key — safe from playwright_data/ wipes.
"""

import os
import logging
from pathlib import Path

from cryptography.fernet import Fernet

log = logging.getLogger(__name__)

KEY_PATH   = Path("secrets/vault.key")
VAULT_PATH = Path("vault.env")
ENV_PATH   = Path(".env")


def load_env_encrypted():
    """
    Decrypts vault.env and injects secrets into os.environ.
    Skips keys already set (GitHub Actions / system env vars take priority).
    Falls back to .env if vault doesn't exist.
    """
    secrets  = _read_secrets()
    injected = 0

    if not secrets:
        log.warning(
            "No secrets loaded — neither vault.env nor .env found. "
            "If running in CI, ensure GitHub Secrets are configured."
        )
        return

    for key, value in secrets.items():
        if key not in os.environ:
            os.environ[key] = value
            injected += 1

    log.debug("Loaded %d secret(s) (%d already in environment)", injected, len(secrets) - injected)


# Keep old name as alias so nothing breaks if called elsewhere
load_secrets = load_env_encrypted


def _read_secrets() -> dict:
    # ── Vault mode ────────────────────────────────────────────────────────────
    if VAULT_PATH.exists() and KEY_PATH.exists():
        try:
            data = Fernet(KEY_PATH.read_bytes()).decrypt(VAULT_PATH.read_bytes()).decode("utf-8")
            return _parse(data)
        except Exception as e:
            log.error("Failed to decrypt vault.env: %s\nRun: python security.py --verify", e)
            return {}

    # ── Dev fallback ──────────────────────────────────────────────────────────
    if ENV_PATH.exists():
        return _parse(ENV_PATH.read_text(encoding="utf-8"))

    return {}


def _parse(text: str) -> dict:
    result = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        result[key.strip()] = value.strip().strip('"').strip("'")
    return result
