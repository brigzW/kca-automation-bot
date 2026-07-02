"""
security.py
===========
Fernet encryption vault for .env secrets.

Key is stored in secrets/vault.key — separate from playwright_data/
so wiping the browser session never loses your encryption key.

USAGE:
  python security.py --encrypt    # encrypt .env → vault.env, delete .env
  python security.py --decrypt    # decrypt vault.env → .env (for editing)
  python security.py --verify     # confirm vault.env is readable
  python security.py --rotate     # generate new key, re-encrypt
"""

import argparse
import sys
from pathlib import Path

from cryptography.fernet import Fernet

# ── Paths ─────────────────────────────────────────────────────────────────────
KEY_DIR    = Path("secrets")          # separate from playwright_data/
KEY_PATH   = KEY_DIR / "vault.key"
VAULT_PATH = Path("vault.env")
ENV_PATH   = Path(".env")

KEY_DIR.mkdir(exist_ok=True)


# ══════════════════════════════════════════════════════════════════════════════
# KEY MANAGEMENT
# ══════════════════════════════════════════════════════════════════════════════

def _load_or_create_key() -> bytes:
    if KEY_PATH.exists():
        return KEY_PATH.read_bytes()
    return _generate_key()


def _generate_key() -> bytes:
    key = Fernet.generate_key()
    KEY_PATH.write_bytes(key)
    try:
        KEY_PATH.chmod(0o600)
    except Exception:
        pass  # Windows doesn't support Unix permissions — that's fine
    print(f"✅ New key generated → {KEY_PATH}")
    print(f"⚠️  NEVER commit {KEY_PATH} to git!")
    return key


def _get_fernet() -> Fernet:
    if not KEY_PATH.exists():
        print(f"❌ Key not found at {KEY_PATH}")
        print("   Run: python security.py --encrypt  (first-time setup)")
        sys.exit(1)
    return Fernet(KEY_PATH.read_bytes())


# ══════════════════════════════════════════════════════════════════════════════
# COMMANDS
# ══════════════════════════════════════════════════════════════════════════════

def encrypt():
    if not ENV_PATH.exists():
        print(f"❌ {ENV_PATH} not found — nothing to encrypt.")
        sys.exit(1)

    key   = _load_or_create_key()
    token = Fernet(key).encrypt(ENV_PATH.read_bytes())
    VAULT_PATH.write_bytes(token)
    print(f"✅ Encrypted → {VAULT_PATH}  ({len(token)} bytes)")

    ENV_PATH.unlink()
    print(f"🗑️  Deleted plaintext {ENV_PATH}")
    print()
    print("Next steps:")
    print(f"  • Add {VAULT_PATH} to git  (encrypted — safe to commit)")
    print(f"  • Add secrets/ to .gitignore  (contains the key — NEVER commit)")
    print(f"  • Add playwright_data/ to .gitignore  (browser session)")


def decrypt():
    if not VAULT_PATH.exists():
        print(f"❌ {VAULT_PATH} not found — run --encrypt first.")
        sys.exit(1)
    data = _get_fernet().decrypt(VAULT_PATH.read_bytes())
    ENV_PATH.write_bytes(data)
    print(f"✅ Decrypted → {ENV_PATH}")
    print(f"⚠️  Edit {ENV_PATH}, then run --encrypt again.")
    print(f"⚠️  Delete {ENV_PATH} when done.")


def verify():
    if not VAULT_PATH.exists():
        print(f"❌ {VAULT_PATH} not found.")
        sys.exit(1)
    try:
        data  = _get_fernet().decrypt(VAULT_PATH.read_bytes()).decode("utf-8")
        lines = [l for l in data.splitlines() if l.strip() and not l.startswith("#")]
        keys  = [l.split("=")[0].strip() for l in lines if "=" in l]
        print(f"✅ vault.env decrypts successfully")
        print(f"   Keys found ({len(keys)}):")
        for k in keys:
            print(f"     • {k}")
    except Exception as e:
        print(f"❌ Decryption failed: {e}")
        print(f"   Key: {KEY_PATH} ({'exists' if KEY_PATH.exists() else 'MISSING'})")
        sys.exit(1)


def rotate():
    if not VAULT_PATH.exists():
        print(f"❌ {VAULT_PATH} not found.")
        sys.exit(1)
    try:
        data = _get_fernet().decrypt(VAULT_PATH.read_bytes())
        print("✅ Decrypted with old key")
    except Exception as e:
        print(f"❌ Could not decrypt: {e}")
        sys.exit(1)

    backup = KEY_PATH.with_suffix(".key.bak")
    KEY_PATH.rename(backup)
    print(f"   Old key backed up → {backup}")

    token = Fernet(_generate_key()).encrypt(data)
    VAULT_PATH.write_bytes(token)
    print(f"✅ Re-encrypted with new key → {VAULT_PATH}")
    print(f"   Delete backup when confirmed: {backup}")


# ══════════════════════════════════════════════════════════════════════════════
# RUNTIME LOADER (called by loader.py)
# ══════════════════════════════════════════════════════════════════════════════

def load_secrets() -> dict:
    if not VAULT_PATH.exists():
        if ENV_PATH.exists():
            return _parse(ENV_PATH.read_text(encoding="utf-8"))
        return {}
    try:
        data = _get_fernet().decrypt(VAULT_PATH.read_bytes()).decode("utf-8")
        return _parse(data)
    except Exception as e:
        import logging
        logging.getLogger(__name__).error("Failed to decrypt vault.env: %s", e)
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


# ══════════════════════════════════════════════════════════════════════════════
# CLI
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="KCAU Bot — .env encryption vault")
    group  = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--encrypt", action="store_true")
    group.add_argument("--decrypt", action="store_true")
    group.add_argument("--verify",  action="store_true")
    group.add_argument("--rotate",  action="store_true")
    args = parser.parse_args()

    if args.encrypt:  encrypt()
    elif args.decrypt: decrypt()
    elif args.verify:  verify()
    elif args.rotate:  rotate()
