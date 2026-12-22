#!/usr/bin/env python3
"""Validate Prism's public AgentSkills suite & build Agensi.io-ready free ZIP bundles.

Zero external dependencies (Python 3.10+ stdlib only).
Checks:
  - AgentSkills.io SKILL.md frontmatter rules (name, description, license, compatibility, metadata)
  - Agensi.io packaging & hygiene rules (LF-only, no personal paths, no secrets, text-only skill assets)
  - .claude-plugin/plugin.json, .claude-plugin/marketplace.json, .claude-plugin/icon.png
  - Official MCP Registry server.json schema constraints
Builds deterministic ZIP archives (individual skills + full suite) and ready-to-paste listing copy.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
import zipfile
from pathlib import Path
from typing import Any

ALLOWED_FRONTMATTER_KEYS = {
    "name",
    "description",
    "license",
    "compatibility",
    "metadata",
    "allowed-tools",
}
ALLOWED_SKILL_SUFFIXES = {
    ".md",
    ".txt",
    ".json",
    ".toml",
    ".yaml",
    ".yml",
    ".py",
    ".sh",
    ".ps1",
}
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MCP_NAME_RE = re.compile(r"^[a-zA-Z0-9.-]+/[a-zA-Z0-9._-]+$")
FORBIDDEN_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("local_macos_path", re.compile(r"/Users/[A-Za-z0-9._-]+/")),
    ("local_linux_home", re.compile(r"/home/[A-Za-z0-9._-]+/")),
    ("local_windows_home", re.compile(r"C:\\Users\\[A-Za-z0-9._-]+\\")),
    ("secret_token", re.compile(r"\b(?:ghp_|gho_|github_pat_|sk-[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16})\b")),
    ("private_key", re.compile(r"BEGIN [A-Z ]*PRIVATE KEY")),
    ("pinned_claude_model", re.compile(r"\b(?:claude-opus-|claude-sonnet-|(?:opus|sonnet|haiku)\s*\d+\.\d+)\b", re.I)),
]
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)


def _unquote(val: str) -> str:
    val = val.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
        inner = val[1:-1]
        if val[0] == '"':
            inner = inner.replace('\\"', '"').replace("\\\\", "\\")
        return inner
    return val


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Minimal zero-dep YAML frontmatter parser for AgentSkills.io SKILL.md."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("Missing opening '---' YAML frontmatter delimiter")
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        raise ValueError("Missing closing '---' YAML frontmatter delimiter")

    fm: dict[str, Any] = {}
    current_map: str | None = None
    for raw_line in lines[1:end_idx]:
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        if raw_line.startswith(("  ", "\t")):
            if current_map is None or not isinstance(fm.get(current_map), dict):
                raise ValueError(f"Unexpected indented frontmatter line: {raw_line!r}")
            sub = raw_line.strip()
            if ":" not in sub:
                raise ValueError(f"Invalid nested mapping line: {raw_line!r}")
            sk, sv = sub.split(":", 1)
            fm[current_map][sk.strip()] = _unquote(sv)
            continue
        if ":" not in raw_line:
            raise ValueError(f"Invalid frontmatter line: {raw_line!r}")
        k, v = raw_line.split(":", 1)
        key = k.strip()
        val = v.strip()
        if val == "":
            fm[key] = {}
            current_map = key
        else:
            fm[key] = _unquote(val)
            current_map = None

    body = "\n".join(lines[end_idx + 1 :]).lstrip("\n")
    return fm, body


def read_pyproject_version(repo_root: Path) -> str:
    text = (repo_root / "pyproject.toml").read_text(encoding="utf-8")
    m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
    if not m:
        raise ValueError("Could not find version in pyproject.toml")
    return m.group(1)


def check_png_icon(icon_path: Path, errors: list[str]) -> None:
    if not icon_path.is_file():
        errors.append(f"Missing plugin icon: {icon_path}")
        return
    data = icon_path.read_bytes()
    if len(data) > 2 * 1024 * 1024:
        errors.append(f"Plugin icon exceeds 2MB: {len(data)} bytes")
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        errors.append(f"Plugin icon is not a valid PNG: {icon_path}")
        return
    width, height = struct.unpack(">II", data[16:24])
    if width != height or not (512 <= width <= 2048):
        errors.append(f"Plugin icon must be square 512..2048px, got {width}x{height}")


def validate_skill_dir(skill_dir: Path, expected_version: str, errors: list[str]) -> dict[str, Any]:
    skill_md = skill_dir / "SKILL.md"
    info: dict[str, Any] = {
        "name": skill_dir.name,
        "path": str(skill_md),
        "files": [],
    }
    if not skill_md.is_file():
        errors.append(f"Missing SKILL.md in {skill_dir}")
        return info

    raw = skill_md.read_bytes()
    if b"\r\n" in raw:
        errors.append(f"{skill_md}: contains CRLF line endings (must be LF-only)")
    text = raw.decode("utf-8")

    try:
        fm, body = parse_frontmatter(text)
    except ValueError as exc:
        errors.append(f"{skill_md}: {exc}")
        return info

    unknown_keys = sorted(set(fm.keys()) - ALLOWED_FRONTMATTER_KEYS)
    if unknown_keys:
        errors.append(f"{skill_md}: unrecognized AgentSkills.io frontmatter keys: {unknown_keys}")

    name = fm.get("name", "")
    if not isinstance(name, str) or not name:
        errors.append(f"{skill_md}: missing required 'name'")
    else:
        if len(name) > 64 or not NAME_RE.fullmatch(name):
            errors.append(f"{skill_md}: invalid skill name {name!r}")
        if name != skill_dir.name:
            errors.append(f"{skill_md}: frontmatter name {name!r} != folder name {skill_dir.name!r}")

    desc = fm.get("description", "")
    if not isinstance(desc, str) or not desc.strip():
        errors.append(f"{skill_md}: missing required 'description'")
    elif len(desc) > 1024:
        errors.append(f"{skill_md}: description length {len(desc)} > 1024")

    compat = fm.get("compatibility")
    if compat is not None and (not isinstance(compat, str) or len(compat) > 500):
        errors.append(f"{skill_md}: compatibility must be a string <= 500 chars")

    meta = fm.get("metadata")
    if not isinstance(meta, dict):
        errors.append(f"{skill_md}: missing metadata block")
    else:
        for mk, mv in meta.items():
            if not isinstance(mv, str):
                errors.append(f"{skill_md}: metadata.{mk} must be string")
        if meta.get("version") != expected_version:
            errors.append(
                f"{skill_md}: metadata.version={meta.get('version')!r} != pyproject {expected_version!r}"
            )

    if not body.strip():
        errors.append(f"{skill_md}: empty Markdown body")

    for file_path in sorted(p for p in skill_dir.rglob("*") if p.is_file()):
        rel = file_path.relative_to(skill_dir).as_posix()
        info["files"].append(rel)
        if file_path.suffix.lower() not in ALLOWED_SKILL_SUFFIXES:
            errors.append(f"{file_path}: disallowed non-text asset suffix {file_path.suffix!r}")
            continue
        f_raw = file_path.read_bytes()
        if b"\r\n" in f_raw:
            errors.append(f"{file_path}: contains CRLF line endings")
        f_text = f_raw.decode("utf-8")
        for label, pat in FORBIDDEN_PATTERNS:
            if pat.search(f_text):
                errors.append(f"{file_path}: failed hygiene scan ({label})")

    info["description"] = desc
    info["lines"] = len(text.splitlines())
    info["chars"] = len(text)
    return info


def validate_manifests(repo_root: Path, expected_version: str, errors: list[str]) -> None:
    plugin_path = repo_root / ".claude-plugin" / "plugin.json"
    market_path = repo_root / ".claude-plugin" / "marketplace.json"
    server_path = repo_root / "server.json"

    for p in (plugin_path, market_path, server_path):
        if not p.is_file():
            errors.append(f"Missing manifest: {p}")

    if plugin_path.is_file():
        pj = json.loads(plugin_path.read_text(encoding="utf-8"))
        for k in ("name", "version", "description", "license", "mcpServers"):
            if k not in pj:
                errors.append(f"{plugin_path}: missing required key {k!r}")
        if pj.get("version") != expected_version:
            errors.append(f"{plugin_path}: version {pj.get('version')!r} != {expected_version!r}")

    check_png_icon(repo_root / ".claude-plugin" / "icon.png", errors)

    if market_path.is_file():
        mj = json.loads(market_path.read_text(encoding="utf-8"))
        for k in ("name", "owner", "plugins"):
            if k not in mj:
                errors.append(f"{market_path}: missing required key {k!r}")
        if mj.get("metadata", {}).get("version") != expected_version:
            errors.append(
                f"{market_path}: metadata.version {mj.get('metadata', {}).get('version')!r} != {expected_version!r}"
            )
        if not mj.get("plugins"):
            errors.append(f"{market_path}: plugins array is empty")

    if server_path.is_file():
        sj = json.loads(server_path.read_text(encoding="utf-8"))
        for k in ("$schema", "name", "title", "description", "version", "repository", "packages"):
            if k not in sj:
                errors.append(f"{server_path}: missing key {k!r}")
        if not MCP_NAME_RE.fullmatch(str(sj.get("name", ""))):
            errors.append(f"{server_path}: invalid reverse-DNS MCP name {sj.get('name')!r}")
        if len(str(sj.get("title", ""))) > 100:
            errors.append(f"{server_path}: title exceeds 100 chars")
        if len(str(sj.get("description", ""))) > 100:
            errors.append(f"{server_path}: description exceeds 100 chars")
        if sj.get("version") != expected_version:
            errors.append(f"{server_path}: version {sj.get('version')!r} != {expected_version!r}")
        pkgs = sj.get("packages") or []
        if not pkgs or pkgs[0].get("registryType") != "pypi" or pkgs[0].get("transport", {}).get("type") != "stdio":
            errors.append(f"{server_path}: first package must be pypi stdio")


def _write_zip_entry(zf: zipfile.ZipFile, arcname: str, data: bytes) -> None:
    zi = zipfile.ZipInfo(filename=arcname, date_time=FIXED_ZIP_TIME)
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.external_attr = 0o644 << 16
    zf.writestr(zi, data)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_suite_readme(version: str, skills: list[dict[str, Any]]) -> str:
    rows = "\n".join(
        f"- **`{s['name']}`** (`{s['name']}/SKILL.md`) — {s['description']}" for s in skills
    )
    return (
        f"# Prism Free Agent Skills Suite (v{version})\n\n"
        "Zero-dependency, CPU-only pre-LLM token compression, codebase/AI-stack X-Ray audits, "
        "and Signal-Dense prompt linting for Claude Code, Cursor, Codex, Antigravity, Windsurf, and OpenClaw.\n\n"
        "## Included Skills (Free & Open Source, MIT)\n\n"
        f"{rows}\n\n"
        "## Quick Install\n\n"
        "```bash\n"
        "# Python CLI & <1k-token MCP server (Python 3.10+, zero dependencies)\n"
        "pip install \"prism-tokens @ git+https://github.com/seagrady22/prism.git\"\n\n"
        "# Skills CLI (skills.sh)\n"
        "npx skills add seagrady22/prism\n\n"
        "# Claude Code Plugin Marketplace (includes all Prism skills + zero-install prism-mcp)\n"
        "/plugin install prism --marketplace seagrady22/prism\n"
        "```\n\n"
        "## Links\n\n"
        "- Interactive Browser WASM Lab: https://prismhz.dev\n"
        "- GitHub Repository: https://github.com/seagrady22/prism\n"
        "- License: MIT\n"
    )


def build_submission_copy(version: str, bundles: list[dict[str, Any]]) -> str:
    bundle_lines = "\n".join(
        f"- `{b['filename']}` ({b['bytes']:,} bytes, SHA-256 `{b['sha256'][:16]}...`)"
        for b in bundles
    )
    return f"""# Prism Free Skill Submission Kit (v{version})

Ready-to-paste metadata and bundle paths for publishing Prism for free across skill directories, marketplaces, and awesome-lists.

## Built ZIP Archives
{bundle_lines}

---

## 1. Agensi.io (`https://www.agensi.io/dashboard/submit`)

- **Upload File:** `prism-skills-suite-v{version}.zip` *(or upload each individual ZIP separately for 3 listings)*
- **Pricing:** **Free**
- **Name:** `Prism — Token Skeletons, Repo X-Ray & Signal-Prompt Suite`
- **Summary:** `Cut coding-agent token spend 4-8x with lossless code maps, exact source hydration, CPU-only repo X-Rays, and pre-flight prompt linting.`
- **Categories (pick up to 3):** `Development`, `Code Review`, `Productivity`
- **Tags:** `token-compression`, `mcp`, `claude-code`, `cursor`, `code-review`, `static-analysis`, `prompt-engineering`, `zero-dependencies`
- **What it does / Description (Markdown):**
```markdown
**Give your coding agent the whole repo without paying for the whole repo.**

Prism is a free, MIT-licensed, zero-dependency Python 3.10+ toolkit and `<1k`-token MCP server (`prism-mcp`) that runs locally on CPU with zero LLM calls and zero external packages.

### Included Skills (5-in-1 Free Suite)
1. **`prism`** — 4-8x smaller code skeletons across 8 core languages (Python, C/C++/CUDA, TS/JS/TSX, Rust, Go, Zig, SQL, Markdown) + 1,247 lightweight extractors, with **100% byte-exact source hydration** on demand, byte-frozen KV-cache sessions, and 10-40x log compression.
2. **`prism-xray`** — 60-second static Repo X-Ray finding dependency cycles (with weakest edge to cut), untested architectural hubs, AI/LLM eval & dataset pipeline scars (`--llm`), Name-vs-Prime Phase Delta (`prism phase-delta`), and bias-free blind code review (`--blind`).
3. **`signal-prompt`** — Empirically validated 4-Part Signal-Dense Prompt Contract (Anchor, Passband, Boundary Invariants, De-Esser), deterministic pre-flight linter (`python3 -m prism.prompt_lint`), compact `<=55`-token decision cards, and rabbit-hole trajectory watchdog (`python3 -m prism.watchdog`).
4. **`helix`** — Git-tree rotation diffing code creation against dynamic acceptance criteria (`.ac`) burn-down with 1 additional Prism Tag-Team model in conjunction with Sealed-Programmable Linux (`SPL`).
5. **`double-helix`** — Dual-strand audit requiring strictly 2 additional models over `prism-mcp` inspecting Code, Prompt, AC, and SHA-256-pinned local datasets in conjunction with `SPL`.

### Quick Start
- Interactive Browser WASM Lab (your code never leaves the tab): https://prismhz.dev
- Source & Docs (MIT): https://github.com/seagrady22/prism
```

---

## 2. ClawHub (`https://clawhub.ai`)

```bash
npm i -g clawhub
clawhub login
# Publish each skill folder from the repo root:
clawhub publish skills/prism
clawhub publish skills/prism-xray
clawhub publish skills/signal-prompt
clawhub publish skills/helix
clawhub publish skills/double-helix
```

---

## 3. skills.sh (Vercel Labs) & Claude Code Marketplace

Once pushed to `seagrady22/prism`:
```bash
# Registers on skills.sh leaderboard automatically on install:
npx skills add seagrady22/prism

# Native Claude Code 1-step marketplace install (skills + zero-install prism-mcp):
/plugin install prism --marketplace seagrady22/prism
```

---

## 4. Official MCP Registry (`https://registry.modelcontextprotocol.io`)

1. Publish `prism-tokens` to PyPI (via `.github/workflows/publish-pypi.yml`) with `<!-- mcp-name: io.github.seagrady22/prism -->` in `README.md`.
2. Run `mcp-publisher login github && mcp-publisher publish` from repo root (reads `server.json`).

---

## 5. Awesome-List PR Entry Snippets

- **Awesome Agent / Claude Skills (`ComposioHQ/awesome-claude-skills`, `VoltAgent/claude-code-skills`, `hesreallyhim/awesome-claude-code`, `travisvn/awesome-claude-skills`, `BehiSecc/awesome-claude-skills`):**
```markdown
- **[seagrady22/prism](https://github.com/seagrady22/prism)** - Zero-dependency token skeletons (4-8x smaller code maps with 100% byte-exact hydration), static repo/LLM X-Ray audits, and pre-flight prompt linting (`prism`, `prism-xray`, `signal-prompt`).
```

- **Awesome MCP Servers (`punkpeye/awesome-mcp-servers`, `glama.ai/mcp`, `smithery.ai`):**
```markdown
- **[seagrady22/prism](https://github.com/seagrady22/prism)** 🐍 🏠 - Zero-dependency `<1k`-token MCP server (`prism-mcp`) giving coding agents 4-8x smaller lossless code skeletons, exact line hydration, frozen KV-cache sessions, log compression, and repo X-Ray audits locally on CPU.
```
"""


def build_bundles(repo_root: Path, out_dir: Path, version: str, skills: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    license_bytes = (repo_root / "LICENSE").read_bytes()
    skills_root = repo_root / "skills"
    bundles: list[dict[str, Any]] = []

    # 1. Combined 3-skill suite ZIP (Agensi.io skill pack)
    suite_name = f"prism-skills-suite-v{version}.zip"
    suite_path = out_dir / suite_name
    with zipfile.ZipFile(suite_path, "w") as zf:
        _write_zip_entry(zf, "README.md", build_suite_readme(version, skills).encode("utf-8"))
        _write_zip_entry(zf, "LICENSE", license_bytes)
        for s in skills:
            sdir = skills_root / s["name"]
            for rel in s["files"]:
                _write_zip_entry(zf, f"{s['name']}/{rel}", (sdir / rel).read_bytes())
    bundles.append(
        {
            "kind": "suite",
            "filename": suite_name,
            "path": str(suite_path),
            "bytes": suite_path.stat().st_size,
            "sha256": _sha256_file(suite_path),
        }
    )

    # 2. Individual skill ZIPs (single-skill uploads for Agensi.io / LobeHub / etc.)
    for s in skills:
        sname = s["name"]
        zip_name = f"{sname}-v{version}.zip"
        zip_path = out_dir / zip_name
        sdir = skills_root / sname
        with zipfile.ZipFile(zip_path, "w") as zf:
            _write_zip_entry(zf, f"{sname}/LICENSE", license_bytes)
            for rel in s["files"]:
                _write_zip_entry(zf, f"{sname}/{rel}", (sdir / rel).read_bytes())
        bundles.append(
            {
                "kind": "skill",
                "skill": sname,
                "filename": zip_name,
                "path": str(zip_path),
                "bytes": zip_path.stat().st_size,
                "sha256": _sha256_file(zip_path),
            }
        )

    copy_path = out_dir / "AGENSI_SUBMISSION_COPY.md"
    copy_path.write_text(build_submission_copy(version, bundles), encoding="utf-8")
    return bundles


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate Prism skills/manifests and build Agensi.io ZIP bundles.")
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parent.parent, help="Prism repo root")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output directory for ZIP bundles (default: <repo>/.prism_hub/seo/bundles)",
    )
    parser.add_argument("--check", action="store_true", help="Fail non-zero on any validation error (default behavior)")
    parser.add_argument("--no-build", action="store_true", help="Validate only; do not write ZIP bundles")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    args = parser.parse_args(argv)

    repo_root = args.repo.resolve()
    out_dir = (args.out_dir or (repo_root / ".prism_hub" / "seo" / "bundles")).resolve()
    errors: list[str] = []

    version = read_pyproject_version(repo_root)
    skills_root = repo_root / "skills"
    skill_dirs = sorted(p for p in skills_root.iterdir() if p.is_dir()) if skills_root.is_dir() else []
    if not skill_dirs:
        errors.append(f"No skill directories found under {skills_root}")

    skills = [validate_skill_dir(sd, version, errors) for sd in skill_dirs]
    validate_manifests(repo_root, version, errors)

    bundles: list[dict[str, Any]] = []
    if not errors and not args.no_build:
        bundles = build_bundles(repo_root, out_dir, version, skills)

    payload = {
        "ok": not errors,
        "version": version,
        "skills": skills,
        "bundles": bundles,
        "errors": errors,
    }

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        status = "PASS" if not errors else "FAIL"
        print(f"Prism Skill Bundle Check: {status} (v{version}, {len(skills)} skills)")
        for s in skills:
            print(f"  - {s['name']}: {s.get('lines', 0)} lines, {s.get('chars', 0)} chars, files={s['files']}")
        for b in bundles:
            print(f"  [ZIP] {b['path']} ({b['bytes']:,} bytes, sha256={b['sha256'][:12]})")
        if errors:
            print("Errors:")
            for e in errors:
                print(f"  ! {e}")

    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
