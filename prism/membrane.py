"""Pure-stdlib `<1 ms` AST Membrane Detector & Valence-0 Scope Router (`prism.membrane`).

Maps a codebase's architectural boundaries without any LLM calls, external dependencies,
or repository-specific hints, partitioning structural seams into the Membrane Triple:

  - **Exterior (`E_M`):** Parent base classes calling overridden leaves, shared state/registry
    modules ranked strictly by intra-repo import/reference fan-in.
  - **Boundary (`∂M`):** Public & `@abstractmethod` ABI contracts that subtrees plug into
    and that must not be silently renamed or broken.
  - **Interior (`I_M`):** Concrete leaf spans where silent non-raising defects hide.

Also provides deterministic `<1 ms` scope routing (`recommend_scope`: `surgical` vs `wide`)
so Lost-Wax Reasoning (`prism reason --membrane --scope auto|surgical|wide`) matches its
blast radius to the task before casting.
"""
from __future__ import annotations

import ast
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from prism.skeleton import extract_file_skeleton, hydrate_spans

__all__ = [
    "SCOPE_CHOICES",
    "extract_membrane",
    "extract_membrane_from_repo",
    "recommend_scope",
]

SCOPE_CHOICES: tuple[str, ...] = ("auto", "surgical", "wide")

_SKIP_TOP_DIRS: frozenset[str] = frozenset({
    "examples", "docs", "scripts", "bench", "benchmarks", "build", "dist",
    "node_modules", ".venv", "venv", "__pycache__",
})

_WIDE_TASK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("deprecation_or_migration", re.compile(r"\b(deprecat\w*|migrat\w*|drop\s+support|remove\s+deprecated)\b", re.IGNORECASE)),
    ("cross_module_refactor", re.compile(r"\b(refactor\w*|restructur\w*|consolidat\w*|unif\w*|sweep|rename\w*\s+across)\b", re.IGNORECASE)),
    ("shared_architecture", re.compile(r"\b(across\s+all|every\s+subclass|all\s+subclasses|all\s+transports|shared\s+index|shared\s+registry|plugin\s+registry|multi[- ]file)\b", re.IGNORECASE)),
)

_SURGICAL_TASK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("targeted_bugfix", re.compile(r"\b(fix\b|bug\b|crash\w*|regression|edge\s+case|typo|off[- ]by[- ]one|null|none|empty)\b", re.IGNORECASE)),
    ("error_or_grammar_contract", re.compile(r"\b(error\s+message|invalid\s+syntax|caret|tokenizer|parser\s+error|reject\w*|escape|security|injection)\b", re.IGNORECASE)),
)

_STOP_QUERY: frozenset[str] = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "self", "def", "class",
    "import", "test", "tests", "true", "false", "none", "return", "when", "into",
})


def _is_test_path(rel: str) -> bool:
    p = Path(rel)
    parts = [x.lower() for x in p.parts]
    return (
        "tests" in parts
        or "test" in parts
        or p.name.lower().startswith("test")
        or p.name.lower().endswith("_test.py")
    )


def _cap_block(text: str, max_chars: int) -> str:
    s = str(text or "")
    if len(s) <= max_chars:
        return s
    cut = s.rfind("\n", 0, max_chars)
    if cut < max_chars // 2:
        cut = max_chars
    return s[:cut] + "\n... [truncated]"


def _query_terms(text: str) -> set[str]:
    out: set[str] = set()
    for tok in re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", str(text or "")):
        parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z]|$)|[0-9]+", tok)
        for p in (tok, *parts):
            pl = p.lower()
            if len(pl) >= 3 and pl not in _STOP_QUERY:
                out.add(pl)
    return out


def extract_membrane(
    sources: Mapping[str, str],
    all_events: Sequence[Any],
    focus_ids: Sequence[str],
    *,
    max_chars: int = 4200,
) -> dict[str, Any]:
    """Pure-AST `<1 ms` Membrane Detector (zero LLM calls, zero repo-specific keywords).

    Climbs UP from `focus_ids` using only domain-agnostic AST graph topology:
      1. Inheritance edges (`Sub -> Base`) + ancestor `@abstractmethod` ABI contracts (`∂M`).
      2. Ancestor methods that directly invoke an overridden leaf method (`Base.m -> self.<leaf>`)
         or compact ancestor public helpers referenced by leaves (`E_M`).
      3. Compact shared modules (`<= 320` lines) ranked purely by intra-repo import/reference fan-in (`E_M`).
    """
    ev_by_id = {ev.event_id: ev for ev in all_events}
    class_info: dict[str, dict[str, Any]] = {}
    file_defs: dict[str, set[str]] = {}
    file_tokens: dict[str, set[str]] = {}

    for rel, src in sources.items():
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        names: set[str] = set()
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                bases: list[str] = []
                for b in node.bases:
                    if isinstance(b, ast.Name):
                        bases.append(b.id)
                    elif isinstance(b, ast.Attribute):
                        bases.append(b.attr)
                methods: dict[str, tuple[int, int]] = {}
                abstract_methods: list[str] = []
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        methods[item.name] = (item.lineno, getattr(item, "end_lineno", item.lineno))
                        for dec in item.decorator_list:
                            dname = (
                                dec.id
                                if isinstance(dec, ast.Name)
                                else (dec.attr if isinstance(dec, ast.Attribute) else "")
                            )
                            if "abstract" in dname.lower():
                                abstract_methods.append(item.name)
                class_info[node.name] = {
                    "path": rel,
                    "bases": bases,
                    "methods": methods,
                    "abstract_methods": abstract_methods,
                }
                names.add(node.name)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not node.name.startswith("_"):
                    names.add(node.name)
            elif isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and len(tgt.id) >= 4:
                        names.add(tgt.id)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and len(node.target.id) >= 4:
                names.add(node.target.id)
        file_defs[rel] = names
        file_tokens[rel] = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,}", src))

    # Extract leaf classes, method names, and body tokens from focus symbols
    leaf_classes: set[str] = set()
    leaf_method_names: set[str] = set()
    leaf_body_tokens: set[str] = set()
    for cid in focus_ids:
        ev = ev_by_id.get(cid)
        if not ev:
            continue
        sym = cid.split("::")[-1]
        if "." in sym:
            cls_name, meth_name = sym.split(".", 1)
            leaf_classes.add(cls_name)
            leaf_method_names.add(meth_name)
        elif sym in class_info:
            leaf_classes.add(sym)
        src_lines = sources.get(ev.path, "").splitlines()
        body = "\n".join(src_lines[ev.start_line - 1 : ev.end_line])
        leaf_body_tokens.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", body))

    # 1. Climb inheritance graph upward from leaf classes
    ancestors: list[dict[str, str]] = []
    seen_anc: set[str] = set()
    queue = list(sorted(leaf_classes))
    while queue:
        cur = queue.pop(0)
        info = class_info.get(cur)
        if not info:
            continue
        for bname in info["bases"]:
            if bname in class_info:
                ancestors.append({"sub": cur, "base": bname, "base_path": class_info[bname]["path"]})
                if bname not in seen_anc:
                    seen_anc.add(bname)
                    queue.append(bname)

    abi_contracts: list[str] = []
    for anc_name in sorted(seen_anc):
        for am in class_info.get(anc_name, {}).get("abstract_methods") or ():
            abi_contracts.append(f"{anc_name}.{am}")

    trunk_summary: list[str] = []
    if ancestors:
        trunk_summary.append(
            "Inheritance hierarchy above leaves (E_M): "
            + ", ".join(f"{a['sub']} -> {a['base']} ({a['base_path']})" for a in ancestors[:8])
        )
    if abi_contracts:
        trunk_summary.append(
            "Boundary ABI contracts (∂M — DO NOT rename or break signatures): " + ", ".join(abi_contracts[:10])
        )

    # 2. Pure call-graph climb on ancestor / subclassed base classes
    all_subclassed: set[str] = {
        b for info in class_info.values() for b in info["bases"] if b in class_info
    }
    strict_bases = list(dict.fromkeys([*sorted(seen_anc), *(c for c in sorted(leaf_classes) if c in all_subclassed)]))
    ranked_methods: list[tuple[int, str, dict[str, Any], str]] = []
    for cname in strict_bases:
        cinfo = class_info.get(cname)
        if not cinfo:
            continue
        crel = cinfo["path"]
        clines = sources.get(crel, "").splitlines()
        is_strict_anc = cname in seen_anc
        for mname, (sline, eline) in cinfo["methods"].items():
            ev_id = f"{crel}::{cname}.{mname}"
            if ev_id not in ev_by_id or (eline - sline) > 110:
                continue
            mbody = "\n".join(clines[sline - 1 : eline])
            if "NotImplementedError" in mbody or ((eline - sline) <= 2 and "pass" in mbody):
                continue
            calls_leaf = any(
                (f"self.{lm}(" in mbody or f".{lm}(" in mbody)
                for lm in leaf_method_names
                if lm != mname
            )
            referenced_by_leaf = mname in leaf_body_tokens and not mname.startswith("__")
            is_public_helper = (not mname.startswith("_")) and (eline - sline) <= 35
            if is_strict_anc and calls_leaf:
                prio, why = 0, "ancestor calling overridden leaf"
            elif calls_leaf:
                prio, why = 1, "base method calling leaf"
            elif is_strict_anc and referenced_by_leaf:
                prio, why = 2, "ancestor method referenced by leaf"
            elif is_strict_anc and is_public_helper:
                prio, why = 3, "compact ancestor public API"
            else:
                continue
            meta = {"event_id": ev_id, "why": why, "start_line": sline, "end_line": eline}
            ranked_methods.append((prio, ev_id, meta, f"  - Owning seam `{ev_id}` ({why}, lines {sline}-{eline})"))

    ranked_methods.sort(key=lambda x: (x[0], x[1]))
    seen_m: set[str] = set()
    exterior_methods: list[dict[str, Any]] = []
    trunk_event_ids: list[str] = []
    for _, ev_id, meta, sline_txt in ranked_methods:
        if ev_id in seen_m:
            continue
        seen_m.add(ev_id)
        if len(trunk_event_ids) < 6:
            trunk_event_ids.append(ev_id)
            exterior_methods.append(meta)
        if len(exterior_methods) <= 8:
            trunk_summary.append(sline_txt)

    # 3. Compact shared modules ranked purely by intra-repo import/reference fan-in
    ranked_files: list[tuple[int, int, str, dict[str, Any], str]] = []
    all_other_files = list(sources.keys())
    for rel, src in sorted(sources.items()):
        if Path(rel).name == "__init__.py":
            continue
        n_lines = len(src.splitlines())
        if n_lines > 320 or n_lines < 3:
            continue
        defs = file_defs.get(rel, set())
        stem = Path(rel).stem
        if not defs:
            continue
        ref_hits = sorted(d for d in defs if d in leaf_body_tokens and len(d) >= 4)
        fan_in = 0
        for other in all_other_files:
            if other == rel:
                continue
            otoks = file_tokens.get(other, set())
            if stem in otoks or (defs & otoks):
                fan_in += 1
        if ref_hits or fan_in >= 2:
            hit_desc = ", ".join(ref_hits[:5]) if ref_hits else f"fan_in={fan_in}"
            prio = 0 if (ref_hits and fan_in >= 2) else (1 if ref_hits else 2)
            fmeta = {"path": rel, "lines": n_lines, "fan_in": fan_in, "symbols": ref_hits[:6]}
            ranked_files.append((
                prio,
                -fan_in,
                rel,
                fmeta,
                f"  - Shared module `{rel}` ({n_lines} lines, fan_in={fan_in}; symbols: {hit_desc})",
            ))

    ranked_files.sort(key=lambda x: (x[0], x[1], x[2]))
    shared_modules = [fmeta for _, _, _, fmeta, _ in ranked_files[:3]]
    trunk_files = [m["path"] for m in shared_modules]
    for _, _, _, _, sline_txt in ranked_files[:4]:
        trunk_summary.append(sline_txt)

    summary_text = (
        "=== ARCHITECTURAL MEMBRANE MAP (E_M / ∂M SEAMS ABOVE LEAVES) ===\n" + "\n".join(trunk_summary[:14])
        if trunk_summary
        else ""
    )

    blocks: list[str] = [summary_text] if summary_text else []
    hydrated_ids: list[str] = []
    method_budget = max_chars // 2 if trunk_files else max_chars
    file_budget = max_chars - method_budget if trunk_event_ids else max_chars

    used_m = 0
    if trunk_event_ids:
        for h in hydrate_spans(all_events, sources, trunk_event_ids):
            numbered = "\n".join(f"{h.start_line + i:4d}: {ln}" for i, ln in enumerate(h.source.splitlines()))
            blk = f"### Trunk Seam Span: {h.event_id} (lines {h.start_line}-{h.end_line})\n{numbered}"
            if used_m + len(blk) <= method_budget or used_m == 0:
                clipped = _cap_block(blk, max(1000, method_budget - used_m))
                blocks.append(clipped)
                used_m += len(clipped)
                hydrated_ids.append(h.event_id)

    used_f = 0
    per_file = max(1100, file_budget // max(1, len(trunk_files)))
    for rel in trunk_files:
        src = sources[rel]
        numbered = "\n".join(f"{i+1:4d}: {ln}" for i, ln in enumerate(src.splitlines()))
        blk = f"### Trunk Seam File: {rel}\n{numbered}"
        remaining = file_budget - used_f
        if remaining >= 600:
            clipped = _cap_block(blk, min(per_file, remaining))
            blocks.append(clipped)
            used_f += len(clipped)
            hydrated_ids.append(rel)

    return {
        "ancestors": ancestors,
        "abi_contracts": abi_contracts,
        "exterior_methods": exterior_methods,
        "shared_modules": shared_modules,
        "hydrated_ids": hydrated_ids,
        "summary_text": summary_text,
        "rendered_block": "\n\n".join(blocks),
    }


def extract_membrane_from_repo(
    repo_root: str | Path,
    focus_ids: Sequence[str] | None = None,
    *,
    task: str = "",
    max_files: int = 400,
    max_chars: int = 4200,
) -> dict[str, Any]:
    """Scan a local Python repository and build its zero-LLM pure-AST Membrane Map."""
    root = Path(repo_root).expanduser().resolve()
    py_rels: list[str] = []
    if root.is_dir():
        for p in sorted(root.rglob("*.py")):
            rel = p.relative_to(root).as_posix()
            top = rel.split("/", 1)[0]
            if (
                _is_test_path(rel)
                or top in _SKIP_TOP_DIRS
                or rel.startswith(".")
                or rel == "setup.py"
                or Path(rel).name == "conftest.py"
            ):
                continue
            py_rels.append(rel)
    py_rels.sort(key=lambda r: (1 if r.startswith("lab/") else 0, r))
    py_rels = py_rels[:max_files]

    sources: dict[str, str] = {}
    all_events: list[Any] = []
    for rel in py_rels:
        fp = root / rel
        if fp.is_file():
            src = fp.read_text(encoding="utf-8", errors="replace")
            sources[rel] = src
            all_events.extend(extract_file_skeleton(src, rel))

    chosen = [str(x).strip() for x in (focus_ids or ()) if str(x).strip()]
    if not chosen and all_events:
        q_terms = _query_terms(task)
        scored: list[tuple[int, str]] = []
        for ev in all_events:
            if ev.kind not in ("func", "function", "method", "class"):
                continue
            if ev.kind == "class" and (ev.end_line - ev.start_line) > 220:
                continue
            lines = sources[ev.path].splitlines()
            body = "\n".join(lines[ev.start_line - 1 : min(ev.end_line, ev.start_line + 80)])
            overlap = len(q_terms & _query_terms(ev.event_id + " " + body)) if q_terms else 1
            if overlap > 0:
                scored.append((overlap, ev.event_id))
        scored.sort(key=lambda x: (-x[0], x[1]))
        chosen = [eid for _, eid in scored[:10]]

    res = extract_membrane(sources, all_events, chosen, max_chars=max_chars)
    res["repo_root"] = str(root)
    res["scanned_files"] = len(sources)
    res["focus_ids"] = chosen
    return res


def recommend_scope(
    task: str,
    *,
    membrane: Mapping[str, Any] | None = None,
    touched_files: Sequence[str] = (),
    requested_scope: str = "auto",
) -> dict[str, Any]:
    """Deterministic `<1 ms` Valence-0 scope classifier (`surgical` vs `wide`).

    `surgical`: narrow single-seam fix — freeze ∂M, error messages, and shared helpers.
    `wide`: systemic cross-membrane sweep — allowed to reshape E_M seams / registries across files.
    """
    req = str(requested_scope or "auto").strip().lower()
    if req not in SCOPE_CHOICES:
        raise ValueError(f"Unsupported scope {requested_scope!r}; choose one of {SCOPE_CHOICES}")
    if req in ("surgical", "wide"):
        return {
            "requested": req,
            "scope": req,
            "overridden": True,
            "signals": [f"explicit:{req}"],
            "reason": f"Explicitly requested --scope {req}.",
        }

    text = str(task or "")
    wide_signals: list[str] = []
    surgical_signals: list[str] = []

    for name, pat in _WIDE_TASK_PATTERNS:
        if pat.search(text):
            wide_signals.append(f"wide:{name}")
    for name, pat in _SURGICAL_TASK_PATTERNS:
        if pat.search(text):
            surgical_signals.append(f"surgical:{name}")

    clean_touched = sorted({str(f).strip() for f in touched_files if str(f).strip()})
    if len(clean_touched) >= 3:
        wide_signals.append(f"wide:touched_files={len(clean_touched)}")
    elif len(clean_touched) == 1:
        surgical_signals.append("surgical:single_file")

    if isinstance(membrane, Mapping):
        ancs = membrane.get("ancestors") or ()
        distinct_subs = {a.get("sub") for a in ancs if isinstance(a, Mapping) and a.get("sub")}
        if len(distinct_subs) >= 2 and not any("error_or_grammar_contract" in s for s in surgical_signals):
            wide_signals.append(f"wide:sibling_subclasses={len(distinct_subs)}")

    # Fail-closed toward `surgical` unless wide signals clearly dominate!
    if wide_signals and (len(wide_signals) > len(surgical_signals) or any("deprecation_or_migration" in s or "cross_module_refactor" in s for s in wide_signals)):
        chosen = "wide"
        reason = f"Auto-selected wide scope ({', '.join(wide_signals)})."
    else:
        chosen = "surgical"
        sigs = surgical_signals or ["default:fail_closed_surgical"]
        reason = f"Auto-selected surgical scope ({', '.join(sigs)})."

    return {
        "requested": "auto",
        "scope": chosen,
        "overridden": False,
        "signals": [*wide_signals, *surgical_signals],
        "reason": reason,
    }
