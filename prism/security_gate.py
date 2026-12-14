"""Zero-dependency Blue-Team path confinement & credential deny-list gate (`prism/security_gate.py`).

Shared by `prism.mcp_server` and `prism.tag_team` so credential/secret/database/document
deny-list policy lives in ONE authoritative leaf module (zero imports from other `prism.*` modules).
"""
from __future__ import annotations

__all__ = [
    "SecurityError",
    "matches_deny_list",
    "_DENY_EXACT_NAMES",
    "_ALLOW_ENV_EXCEPTIONS",
    "_DENY_SUFFIXES",
    "_DENY_KEY_PREFIXES",
    "_DENY_PATH_PAIRS",
    "_split_components_lower",
    "_matches_deny_list",
]

_DENY_EXACT_NAMES: frozenset[str] = frozenset(
    {
        ".env",
        ".envrc",
        ".secrets",
        ".claude.json",
        ".netrc",
        ".npmrc",
        ".pypirc",
        ".htpasswd",
        "credentials.json",
        "secrets.json",
        "authorized_keys",
        "known_hosts",
    }
)
_ALLOW_ENV_EXCEPTIONS: frozenset[str] = frozenset({".env.example"})
_DENY_SUFFIXES: tuple[str, ...] = (
    # Private keys / certificates / keystores
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".jks",
    ".keystore",
    ".ppk",
    ".p8",
    ".gpg",
    ".asc",
    # SQLite databases & journals
    ".db",
    ".db-wal",
    ".db-shm",
    ".sqlite",
    ".sqlite-wal",
    ".sqlite-shm",
    ".sqlite3",
    ".sqlite3-wal",
    ".sqlite3-shm",
    # Raw tabular / document formats (never bypass PII/schema peek gates like bin/peek.py)
    ".xlsx",
    ".xlsm",
    ".xls",
    ".csv",
    ".tsv",
    ".pdf",
    ".parquet",
    ".docx",
    ".doc",
)
_DENY_KEY_PREFIXES: tuple[str, ...] = (
    "id_rsa",
    "id_ed25519",
    "id_ecdsa",
    "id_dsa",
)
_DENY_PATH_PAIRS: frozenset[tuple[str, str]] = frozenset(
    {
        (".claude", "projects"),
        (".claude", "settings.local.json"),
        (".aws", "credentials"),
        (".ssh", "config"),
        (".git", "config"),
    }
)


class SecurityError(ValueError):
    """Raised when a path or input violates Blue-Team confinement or deny-list rules."""


def _split_components_lower(raw_path: str) -> list[str]:
    norm = raw_path.replace("\\", "/")
    return [part.lower() for part in norm.split("/") if part and part != "."]


def _matches_deny_list(raw_path: str) -> bool:
    """Return True if ANY component or basename violates the unconditional deny-list."""
    parts = _split_components_lower(raw_path)
    if not parts:
        return False

    # Block sensitive path pairs anywhere in path (case-insensitive)
    for idx in range(len(parts) - 1):
        if (parts[idx], parts[idx + 1]) in _DENY_PATH_PAIRS:
            return True

    # Block any directory or file segment matching .secrets*, .claude.json, or .env* (except .env.example)
    for part in parts:
        if part == ".secrets" or part.startswith(".secrets."):
            return True
        if part == ".claude.json":
            return True
        if (
            part == ".env"
            or part == ".envrc"
            or (part.startswith((".env.", ".env-", ".env_")) and part not in _ALLOW_ENV_EXCEPTIONS)
        ):
            return True

    base = parts[-1]
    if base in _ALLOW_ENV_EXCEPTIONS:
        return False
    if base in _DENY_EXACT_NAMES:
        return True
    if any(base.endswith(suf) for suf in _DENY_SUFFIXES):
        return True
    if any(base.startswith(pfx) for pfx in _DENY_KEY_PREFIXES):
        return True
    return False


matches_deny_list = _matches_deny_list
