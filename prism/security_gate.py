"""Zero-dependency Blue-Team credential/secret deny-list gate (`prism/security_gate.py`).

Owns `SecurityError` and the unconditional sensitive-path deny-list shared by
`prism.mcp_server` and `prism.tag_team` (zero imports from other `prism.*` modules).
Filesystem `realpath` root confinement is enforced by `prism.mcp_server`.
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
    "_STACKED_SUFFIXES",
    "_split_components_lower",
    "_matches_deny_list",
]

_DENY_EXACT_NAMES: frozenset[str] = frozenset(
    {
        ".env",
        ".envrc",
        ".secrets",
        ".claude.json",
        ".credentials.json",
        ".netrc",
        ".npmrc",
        ".pypirc",
        ".htpasswd",
        ".git-credentials",
        ".pgpass",
        "credentials.json",
        "secrets.json",
        "authorized_keys",
        "known_hosts",
    }
)
_ALLOW_ENV_EXCEPTIONS: frozenset[str] = frozenset({".env.example"})
_DENY_SUFFIXES: tuple[str, ...] = (
    # Private keys / certificates / keystores / tokens / env files / infrastructure state
    ".env",
    ".token",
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
    ".tfstate",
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
_STACKED_SUFFIXES: tuple[str, ...] = (
    "~",
    ".bak",
    ".backup",
    ".old",
    ".orig",
    ".tmp",
    ".swp",
    ".gz",
    ".bz2",
    ".xz",
    ".zip",
    ".zst",
    ".enc",
    ".save",
    ".copy",
)
_DENY_KEY_PREFIXES: tuple[str, ...] = (
    "id_rsa",
    "id_ed25519",
    "id_ecdsa",
    "id_dsa",
)
_DENY_CREDENTIAL_DIRS: frozenset[str] = frozenset({".aws", ".ssh"})
_DENY_PATH_PAIRS: frozenset[tuple[str, str]] = frozenset(
    {
        (".claude", "projects"),
        (".claude", "settings.local.json"),
        (".claude", ".credentials.json"),
        (".claude", "credentials.json"),
        (".codex", "auth.json"),
        (".aws", "credentials"),
        (".aws", "config"),
        (".ssh", "config"),
        (".git", "config"),
        (".kube", "config"),
        (".docker", "config.json"),
    }
)


class SecurityError(ValueError):
    """Raised when a path or input violates Blue-Team confinement or deny-list rules."""


def _normalize_component(part: str) -> str:
    """Normalize a single path component: lowercase, strip Windows ADS (`::$DATA`) & trailing dots/spaces."""
    low = part.lower()
    # Preserve Windows drive prefix like `c:` while stripping alternate data streams (`file::$DATA`)
    if not (len(low) == 2 and low[1] == ":" and low[0].isalpha()):
        low = low.split(":", 1)[0]
    return low.rstrip(". ")


def _split_components_lower(raw_path: str) -> list[str]:
    norm = raw_path.replace("\\", "/")
    out: list[str] = []
    for raw_part in norm.split("/"):
        if not raw_part or raw_part == ".":
            continue
        cleaned = _normalize_component(raw_part)
        if cleaned:
            out.append(cleaned)
    return out


def _matches_base_deny(base: str) -> bool:
    """Check a normalized basename (plus stacked `.bak`/`.gz`/etc. peels) against the deny-list."""
    cand = base
    for _ in range(6):
        if cand in _ALLOW_ENV_EXCEPTIONS:
            return False
        if (
            cand == ".env"
            or cand == ".envrc"
            or cand == ".secrets"
            or cand.startswith(".secrets.")
            or (cand.startswith((".env.", ".env-", ".env_")) and cand not in _ALLOW_ENV_EXCEPTIONS)
        ):
            return True
        if cand in _DENY_EXACT_NAMES:
            return True
        if any(cand.endswith(suf) for suf in _DENY_SUFFIXES):
            return True
        if any(cand.startswith(pfx) for pfx in _DENY_KEY_PREFIXES):
            return True
        peeled = False
        for suf in _STACKED_SUFFIXES:
            if cand.endswith(suf) and len(cand) > len(suf):
                cand = cand[: -len(suf)].rstrip(". ")
                peeled = True
                break
        if not peeled:
            break
    return False


def _matches_deny_list(raw_path: str) -> bool:
    """Return True if ANY component or basename violates the unconditional deny-list."""
    parts = _split_components_lower(raw_path)
    if not parts:
        return False

    # Block sensitive path pairs anywhere in path (case-insensitive, including stacked suffixes on target file)
    for idx in range(len(parts) - 1):
        p0, p1 = parts[idx], parts[idx + 1]
        if (p0, p1) in _DENY_PATH_PAIRS:
            return True
        cand = p1
        for _ in range(4):
            peeled = False
            for suf in _STACKED_SUFFIXES:
                if cand.endswith(suf) and len(cand) > len(suf):
                    cand = cand[: -len(suf)].rstrip(". ")
                    peeled = True
                    if (p0, cand) in _DENY_PATH_PAIRS:
                        return True
                    break
            if not peeled:
                break

    # Block any directory or file segment matching credential dirs (.aws/, .ssh/), .secrets*, .claude.json, or .env*
    for idx, part in enumerate(parts):
        if idx < len(parts) - 1 and part in _DENY_CREDENTIAL_DIRS:
            return True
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

    return _matches_base_deny(parts[-1])


matches_deny_list = _matches_deny_list
