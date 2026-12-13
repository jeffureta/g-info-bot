"""Credential and workspace path configuration for gctl."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import Any

from gctl import AuthMissingError

DEFAULT_KEY_PATH = Path.home() / ".config" / "gctl" / "openrouter.key"
DEFAULT_GEMINI_KEY_PATH = Path.home() / ".config" / "gctl" / "gemini.key"
FALLBACK_KEY_PATH = Path.home() / ".config" / "metactl" / "openrouter.key"
DEFAULT_DATA_DIR = Path.cwd() / "data"


def get_db_path(data_dir: Path | None = None) -> Path:
    base = data_dir or DEFAULT_DATA_DIR
    return base / "g.db"


def get_catalog_cache_path(data_dir: Path | None = None) -> Path:
    base = data_dir or DEFAULT_DATA_DIR
    return base / "catalog_cache.json"


def check_key_permissions(key_path: Path | None = None) -> bool:
    """Return True if key_path exists and has 0600 permissions."""
    path = key_path or DEFAULT_KEY_PATH
    if not path.exists():
        return False
    return stat.S_IMODE(path.stat().st_mode) == 0o600


def save_api_key(api_key: str, key_path: Path | None = None) -> Path:
    """Atomically write OpenRouter API key with 0600 permissions."""
    cleaned = api_key.strip()
    if not cleaned:
        raise AuthMissingError("API key cannot be empty.")
    path = key_path or DEFAULT_KEY_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(cleaned + "\n", encoding="utf-8")
    os.chmod(tmp_path, 0o600)
    tmp_path.replace(path)
    return path


def _read_key_file(path: Path) -> str | None:
    if path.exists():
        file_key = path.read_text(encoding="utf-8").strip()
        if file_key:
            return file_key
    return None


def load_api_key(
    key_path: Path | None = None,
    fallback_key_path: Path | None = None,
) -> str:
    """Load OpenRouter API key from OPENROUTER_API_KEY, gctl key, or metactl fallback."""
    env_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if env_key:
        return env_key
    primary = key_path or DEFAULT_KEY_PATH
    primary_val = _read_key_file(primary)
    if primary_val:
        return primary_val
    fallback = fallback_key_path or FALLBACK_KEY_PATH
    fallback_val = _read_key_file(fallback)
    if fallback_val:
        return fallback_val
    raise AuthMissingError(
        "OpenRouter API key not found. Set OPENROUTER_API_KEY or run 'gctl auth set'."
    )


def resolve_key_status(
    key_path: Path | None = None,
    fallback_key_path: Path | None = None,
) -> dict[str, Any]:
    """Return structured status of API key availability and source."""
    primary = key_path or DEFAULT_KEY_PATH
    fallback = fallback_key_path or FALLBACK_KEY_PATH

    if os.environ.get("OPENROUTER_API_KEY", "").strip():
        return {
            "configured": True,
            "source": "env",
            "key_path": str(primary),
            "permissions_0600": check_key_permissions(primary),
        }
    if _read_key_file(primary):
        return {
            "configured": True,
            "source": "gctl",
            "key_path": str(primary),
            "permissions_0600": check_key_permissions(primary),
        }
    if _read_key_file(fallback):
        return {
            "configured": True,
            "source": "metactl_fallback",
            "key_path": str(fallback),
            "permissions_0600": check_key_permissions(fallback),
        }
    return {
        "configured": False,
        "source": "missing",
        "key_path": str(primary),
        "permissions_0600": False,
    }


def save_gemini_api_key(api_key: str, key_path: Path | None = None) -> Path:
    """Atomically write Google AI Studio (Gemini) API key with 0600 permissions."""
    return save_api_key(api_key, key_path=key_path or DEFAULT_GEMINI_KEY_PATH)


def load_gemini_api_key(key_path: Path | None = None) -> str:
    """Load Gemini API key from GEMINI_API_KEY env var or gctl gemini.key."""
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key
    primary = key_path or DEFAULT_GEMINI_KEY_PATH
    primary_val = _read_key_file(primary)
    if primary_val:
        return primary_val
    raise AuthMissingError(
        "Gemini API key not found. Set GEMINI_API_KEY or run 'gctl auth set --provider gemini'."
    )


def resolve_gemini_key_status(key_path: Path | None = None) -> dict[str, Any]:
    """Return structured status of Gemini API key availability and source."""
    primary = key_path or DEFAULT_GEMINI_KEY_PATH
    if os.environ.get("GEMINI_API_KEY", "").strip():
        return {
            "configured": True,
            "source": "env",
            "key_path": str(primary),
            "permissions_0600": check_key_permissions(primary),
        }
    if _read_key_file(primary):
        return {
            "configured": True,
            "source": "gctl",
            "key_path": str(primary),
            "permissions_0600": check_key_permissions(primary),
        }
    return {
        "configured": False,
        "source": "missing",
        "key_path": str(primary),
        "permissions_0600": False,
    }
