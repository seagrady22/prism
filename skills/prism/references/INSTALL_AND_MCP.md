# Installing Prism & Connecting `prism-mcp`

Prism is pure Python 3.10+ standard library (zero external dependencies in core `prism/`, zero LLM calls, 100% local CPU execution).

## 1. Install Prism (Free & Open Source, MIT)

### Option A: Direct from GitHub (Works Immediately)

```bash
# Install CLI + MCP server into your Python environment
pip install "prism-tokens @ git+https://github.com/seagrady22/prism.git"

# Or run ephemerally with uvx (no global install)
uvx --from "git+https://github.com/seagrady22/prism.git" prism xray .
```

### Option B: From PyPI (Once Released)

```bash
pip install prism-tokens
uvx --from prism-tokens prism xray .
```

### Option C: Local Checkout (Zero Install)

```bash
git clone https://github.com/seagrady22/prism.git
PYTHONPATH=/path/to/prism python3 -m prism xray .
```

PowerShell:
```powershell
$env:PYTHONPATH = "C:\path\to\prism"
py -m prism xray .
```

## 2. Connect Your Coding Agent (`prism-mcp`)

Generate ready-to-paste client configs automatically:

```bash
prism mcp-config --client all --root .
# Or target one client: claude | codex | cursor | antigravity | json
prism mcp-config --client cursor --root .
```

### Claude Code

```bash
# Installed via pip
claude mcp add prism -- prism-mcp --root "$(pwd)"

# Or via uvx directly from GitHub
claude mcp add prism -- uvx --from "git+https://github.com/seagrady22/prism.git" prism-mcp --root "$(pwd)"
```

### Codex CLI

```bash
codex mcp add prism -- prism-mcp --root "$(pwd)"
```

### Cursor / Antigravity / Windsurf / Claude Desktop (`.mcp.json`)

```json
{
  "mcpServers": {
    "prism": {
      "command": "prism-mcp",
      "args": ["--root", "/absolute/path/to/your/repo"]
    }
  }
}
```

## 3. Recommended Turn-1 -> Turn-2 Workflow

1. **Map first:** Call `prism_skeleton` on large files or directories (`>150` lines / `>400` tokens) or `prism_packet` with a `task` string and `budget_tokens=4000`.
2. **Focus a hotspot:** Pass `sidechain_key_ids` so target symbols stay `[full]` while background bands duck to 1-line addresses.
3. **Hydrate verbatim before editing:** Call `prism_hydrate(path=..., event_ids=[...])` or `lines=["10-45"]` to retrieve exact source bytes before proposing any patch. Never guess code from a stub.
4. **Preserve prompt cache across turns:** Use `prism_session(op="start", ...)` on Turn 1 and `prism_session(op="delta", hydrate_ids=[...])` on Turn 2+ so the Turn-1 prefix stays byte-frozen (`0.10x` cached reads) while hydrated spans append at the tail.
5. **Compress noisy logs:** Pipe verbose test or compiler output into `prism_log` (or `python3 -m prism.log_filter`) for 10-40x log reduction keeping every traceback and failure line intact.

## 4. Links

- Website & Interactive Browser WASM Lab: https://prismhz.dev
- Source Repository: https://github.com/seagrady22/prism
- Technical Whitepaper: https://github.com/seagrady22/prism/blob/main/docs/WHITEPAPER.md
