"""3D + 4D Linker-Style Typed Governance Engine (pure Python stdlib)."""
from __future__ import annotations

import argparse, ast, fnmatch, hashlib, json, re
from collections import Counter
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping, Sequence

class Seat(Enum):
    BUILDER, CLAIM_OWNER, COORDINATOR = "BUILDER", "CLAIM_OWNER", "COORDINATOR"
    OWNER_INTERFACE, NON_CLAUDE, REVIEWER = "OWNER_INTERFACE", "NON_CLAUDE", "REVIEWER"

class Enforcement(Enum):
    JUDGMENT_SCAR, CLI_RECIPE = "JUDGMENT_SCAR", "CLI_RECIPE"
    MECHANICAL_HOOK, MECHANICAL_TEST = "MECHANICAL_HOOK", "MECHANICAL_TEST"

_MECHANICAL = frozenset({Enforcement.MECHANICAL_HOOK, Enforcement.MECHANICAL_TEST})

def _check(ok: bool, msg: str) -> None:
    if not ok: raise ValueError(msg)
def _req_str(val: Any, name: str) -> None:
    _check(isinstance(val, str) and bool(val.strip()), f"{name} must be a non-empty string")
def _req_int(val: Any, name: str, *, min_val: int = 0) -> None:
    _check(type(val) is int and val >= min_val, f"{name} must be an int >= {min_val}")
def estimate_tokens(text: str) -> int:
    """Estimated tokens of text (UTF-8 bytes / 4; 0 for empty string)."""
    return 0 if not text else max(1, round(len(text.encode("utf-8")) / 4.0))

@dataclass(frozen=True)
class Active:
    born_on: str; incident_scar: str
    def __post_init__(self) -> None:
        _req_str(self.born_on, "born_on"); _check(isinstance(self.incident_scar, str), "incident_scar must be a str")

@dataclass(frozen=True)
class GraduatedToMechanical:
    promoted_on: str; test_or_hook: str
    def __post_init__(self) -> None:
        _req_str(self.promoted_on, "promoted_on"); _check(isinstance(self.test_or_hook, str), "test_or_hook must be a str")

@dataclass(frozen=True)
class Superseded:
    retired_on: str; superseded_by: str; reason: str
    def __post_init__(self) -> None:
        _req_str(self.retired_on, "retired_on"); _req_str(self.superseded_by, "superseded_by"); _req_str(self.reason, "reason")

@dataclass(frozen=True)
class ModeGated:
    mode_key: str; active_values: tuple[str, ...]
    def __post_init__(self) -> None:
        _req_str(self.mode_key, "mode_key")
        _check(isinstance(self.active_values, tuple) and bool(self.active_values) and all(isinstance(v, str) and v.strip() for v in self.active_values), "active_values must be non-empty strings")

LifecycleState = Active | GraduatedToMechanical | Superseded | ModeGated
_LIFECYCLE_MAP: dict[str, type[Any]] = {
    "Active": Active, "GraduatedToMechanical": GraduatedToMechanical, "Superseded": Superseded, "ModeGated": ModeGated,
}
_LIFECYCLE_TYPES = tuple(_LIFECYCLE_MAP.values())

@dataclass(frozen=True)
class Refusal: reason: str

@dataclass(frozen=True)
class Rule:
    id: str; title: str; directive: str; seats: tuple[Seat, ...]; enforcement: Enforcement
    lifecycle: LifecycleState; because: str; command: str | None = None
    paths: tuple[str, ...] = (); verified_by: tuple[str, ...] = (); story_ref: str | None = None
    triggers: int = 0; violations: int = 0

    def __post_init__(self) -> None:
        _req_str(self.id, "id"); _req_str(self.title, "title"); _req_str(self.directive, "directive")
        _check(isinstance(self.seats, tuple) and all(isinstance(s, Seat) for s in self.seats) and len(set(self.seats)) == len(self.seats), "invalid seats")
        _check(isinstance(self.enforcement, Enforcement) and isinstance(self.lifecycle, _LIFECYCLE_TYPES), "invalid enforcement/lifecycle")
        _check(isinstance(self.because, str) and (self.command is None or isinstance(self.command, str)) and (self.story_ref is None or isinstance(self.story_ref, str)), "invalid str fields")
        _check(isinstance(self.paths, tuple) and all(isinstance(p, str) and p.strip() for p in self.paths), "invalid paths")
        _check(isinstance(self.verified_by, tuple) and all(isinstance(v, str) and v.strip() for v in self.verified_by), "invalid verified_by")
        _req_int(self.triggers, "triggers", min_val=0); _req_int(self.violations, "violations", min_val=0)

    @property
    def address(self) -> str: return f"rule::{self.id}"

    def _to_dict(self) -> dict[str, Any]:
        lc = {"kind": type(self.lifecycle).__name__, **{k: (list(v) if isinstance(v, tuple) else v) for k, v in self.lifecycle.__dict__.items()}}
        return {
            "id": self.id, "title": self.title, "directive": self.directive, "seats": [s.value for s in self.seats],
            "enforcement": self.enforcement.value, "lifecycle": lc, "because": self.because, "command": self.command,
            "paths": list(self.paths), "verified_by": list(self.verified_by), "story_ref": self.story_ref,
            "triggers": self.triggers, "violations": self.violations,
        }

    def content_hash(self) -> str:
        raw = json.dumps(self._to_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

def validate_rule(rule: Rule) -> Refusal | None:
    """Enforce semantic governance invariants, returning Refusal on violation."""
    if not isinstance(rule, Rule): return Refusal("INVALID_RULE: expected Rule")
    if not rule.seats: return Refusal(f"MISSING_SEATS: {rule.id!r} must bind at least one Seat")
    if rule.enforcement is Enforcement.JUDGMENT_SCAR and not rule.because.strip():
        return Refusal(f"MISSING_SCAR: JUDGMENT_SCAR {rule.id!r} requires non-empty 'because' scar")
    if rule.enforcement is Enforcement.CLI_RECIPE and (rule.command is None or not rule.command.strip()):
        return Refusal(f"MISSING_COMMAND: CLI_RECIPE {rule.id!r} requires non-empty 'command'")
    is_grad = isinstance(rule.lifecycle, GraduatedToMechanical)
    if (rule.enforcement in _MECHANICAL or is_grad) and not (rule.verified_by or (is_grad and rule.lifecycle.test_or_hook.strip())):
        return Refusal(f"MISSING_VERIFIED_BY: mechanical rule {rule.id!r} requires verified_by or test_or_hook")
    return None

def _creates_supersession_cycle(nodes: Mapping[str, Rule], start: str) -> bool:
    cur: str | None = start
    seen: set[str] = set()
    while cur is not None and cur in nodes:
        if cur in seen: return True
        seen.add(cur)
        lc = nodes[cur].lifecycle
        cur = lc.superseded_by if isinstance(lc, Superseded) else None
    return False

@dataclass(frozen=True)
class GovernanceGraph:
    rules: Mapping[str, Rule] = field(default_factory=lambda: MappingProxyType({}))
    def __post_init__(self) -> None:
        copied = dict(self.rules)
        for k, v in copied.items():
            _check(isinstance(v, Rule) and v.id == k, f"rule map mismatch for {k!r}")
            if (err := validate_rule(v)) is not None: raise ValueError(err.reason)
        for k in copied: _check(not _creates_supersession_cycle(copied, k), f"SUPERSESSION_CYCLE: {k!r}")
        object.__setattr__(self, "rules", MappingProxyType(copied))

    def content_hash(self) -> str: return hashlib.sha256(to_json(self).encode("utf-8")).hexdigest()

Result = GovernanceGraph | Refusal
def _put(graph: GovernanceGraph, rule: Rule) -> GovernanceGraph: return GovernanceGraph({**graph.rules, rule.id: rule})

def add_rule(graph: GovernanceGraph, rule: Rule) -> Result:
    if (err := validate_rule(rule)) is not None: return err
    if rule.id in graph.rules: return Refusal(f"DUPLICATE_ID: {rule.id!r} already exists")
    nxt = {**graph.rules, rule.id: rule}
    return Refusal(f"SUPERSESSION_CYCLE: {rule.id!r} introduces a cycle") if _creates_supersession_cycle(nxt, rule.id) else GovernanceGraph(nxt)

def graduate_to_mechanical(
    graph: GovernanceGraph, rule_id: str, promoted_on: str, test_or_hook: str,
    enforcement: Enforcement = Enforcement.MECHANICAL_TEST,
) -> Result:
    if (rule := graph.rules.get(rule_id)) is None: return Refusal(f"UNKNOWN_RULE: {rule_id!r}")
    if isinstance(rule.lifecycle, Superseded): return Refusal(f"ILLEGAL_TRANSITION: cannot graduate Superseded rule {rule_id!r}")
    if enforcement not in _MECHANICAL: return Refusal(f"INVALID_ENFORCEMENT: expected MECHANICAL_HOOK or MECHANICAL_TEST, got {enforcement!r}")
    if not isinstance(promoted_on, str) or not promoted_on.strip(): return Refusal("INVALID_DATE: promoted_on must be non-empty")
    if not isinstance(test_or_hook, str) or not test_or_hook.strip(): return Refusal(f"MISSING_VERIFIED_BY: {rule_id!r} requires test_or_hook")
    ptr = test_or_hook.strip()
    verified = rule.verified_by if ptr in rule.verified_by else rule.verified_by + (ptr,)
    return _put(graph, replace(rule, enforcement=enforcement, lifecycle=GraduatedToMechanical(promoted_on.strip(), ptr), verified_by=verified))

def supersede_rule(graph: GovernanceGraph, rule_id: str, retired_on: str, superseded_by: str, reason: str) -> Result:
    if (rule := graph.rules.get(rule_id)) is None: return Refusal(f"UNKNOWN_RULE: {rule_id!r}")
    if isinstance(rule.lifecycle, Superseded): return Refusal(f"ILLEGAL_TRANSITION: {rule_id!r} is already Superseded")
    if not all(isinstance(x, str) and x.strip() for x in (retired_on, superseded_by, reason)):
        return Refusal("INVALID_SUPERSEDED: retired_on, superseded_by, and reason must be non-empty")
    target_id = superseded_by.strip()
    if target_id != rule_id and target_id not in graph.rules:
        return Refusal(f"UNKNOWN_SUPERSEDING_RULE: {target_id!r} does not exist in governance graph")
    nxt = {**graph.rules, rule_id: replace(rule, lifecycle=Superseded(retired_on.strip(), target_id, reason.strip()))}
    return Refusal(f"SUPERSESSION_CYCLE: {rule_id!r} -> {target_id!r} introduces a cycle") if _creates_supersession_cycle(nxt, rule_id) else GovernanceGraph(nxt)

def record_telemetry(graph: GovernanceGraph, rule_id: str, *, triggered: int = 0, violated: int = 0) -> Result:
    if (rule := graph.rules.get(rule_id)) is None: return Refusal(f"UNKNOWN_RULE: {rule_id!r}")
    if type(triggered) is not int or type(violated) is not int or triggered < 0 or violated < 0:
        return Refusal("INVALID_TELEMETRY: triggered and violated must be non-negative ints")
    return _put(graph, replace(rule, triggers=rule.triggers + triggered, violations=rule.violations + violated))

def promotion_candidates(graph: GovernanceGraph, *, min_violations: int = 2) -> tuple[Rule, ...]:
    """Flag active non-mechanical rules whose violations merit promotion to a test or hook."""
    cands = [r for r in graph.rules.values() if isinstance(r.lifecycle, (Active, ModeGated)) and r.enforcement not in _MECHANICAL and r.violations >= min_violations]
    return tuple(sorted(cands, key=lambda r: (-r.violations, -r.triggers, r.id)))

def deref(graph: GovernanceGraph, address_or_id: str) -> Rule | Refusal:
    """O(1) virtual-address lookup straight to the full Rule."""
    if not isinstance(address_or_id, str): return Refusal("UNKNOWN_RULE: expected str")
    key = address_or_id[6:] if address_or_id.startswith("rule::") else address_or_id
    return rule if (rule := graph.rules.get(key)) is not None else Refusal(f"UNKNOWN_RULE: {address_or_id!r}")

@dataclass(frozen=True)
class LinkedImage:
    seat: Seat; linked_rules: tuple[Rule, ...]; symtab: dict[str, str]; gc_eliminated: dict[str, str]
    prompt_text: str; raw_graph_tokens: int; linked_tokens: int; reduction_ratio: float

def _clip(text: str, limit: int = 120) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 3] + "..."

def _path_matches(path: str, pattern: str) -> bool:
    p, pat = path.replace("\\", "/").lstrip("./"), pattern.replace("\\", "/").lstrip("./")
    return fnmatch.fnmatchcase(p, pat) or ("**/" in pat and fnmatch.fnmatchcase(p, pat.replace("**/", "")))

def _render_raw_rule(r: Rule) -> str:
    return "\n".join(x for x in (
        f"## {r.address} {r.title} [{r.enforcement.value}]", r.directive,
        f"Because: {r.because}" if r.because else "", f"Command: {r.command}" if r.command else "",
        ("Verified by: " + ", ".join(r.verified_by)) if r.verified_by else "", f"Story: {r.story_ref}" if r.story_ref else "",
    ) if x)

def _symtab_line(r: Rule) -> str:
    title = " ".join(r.title.split())
    if r.enforcement is Enforcement.CLI_RECIPE and r.command:
        return f"[CLI] {title}: `{r.command}` — {_clip(r.directive, 65)}"
    if r.enforcement in _MECHANICAL:
        ptr = r.verified_by[0] if r.verified_by else (r.lifecycle.test_or_hook if isinstance(r.lifecycle, GraduatedToMechanical) else "")
        return f"[MECH] {title} ({ptr})"
    d_clip, b_clip = _clip(r.directive, 72), _clip(r.because, 64)
    if b_clip.lower().startswith(d_clip[:20].lower()) or d_clip.lower().startswith(b_clip[:20].lower()):
        return f"[SCAR] {title} — {b_clip if len(b_clip) > len(d_clip) else d_clip}"
    return f"[SCAR] {title} — {d_clip} | why: {b_clip}"

def link_seat(
    graph: GovernanceGraph, seat: Seat, *, paths: Sequence[str] = (),
    active_modes: Mapping[str, str] | None = None, include_mechanical: bool = False,
) -> LinkedImage:
    """Link-time GC (--gc-sections) compiling a minimal Turn-1 seat image."""
    _check(isinstance(seat, Seat), "seat must be a Seat")
    modes, all_rules = active_modes or {}, sorted(graph.rules.values(), key=lambda r: r.id)
    raw_tokens = estimate_tokens("\n\n".join(_render_raw_rule(r) for r in all_rules))
    linked, symtab, gc_eliminated = [], {}, {}
    for r in all_rules:
        lc = r.lifecycle
        if isinstance(lc, Superseded): gc_eliminated[r.id] = f"superseded_by:{lc.superseded_by}"
        elif isinstance(lc, ModeGated) and modes.get(lc.mode_key) not in lc.active_values:
            gc_eliminated[r.id] = f"mode_inactive:{lc.mode_key}={modes.get(lc.mode_key)!r}"
        elif not include_mechanical and (isinstance(lc, GraduatedToMechanical) or r.enforcement in _MECHANICAL):
            ptr = (lc.test_or_hook.strip() if isinstance(lc, GraduatedToMechanical) and lc.test_or_hook.strip() else r.verified_by[0])
            gc_eliminated[r.id] = f"mechanical_gc:{ptr}"
        elif seat not in r.seats: gc_eliminated[r.id] = f"seat_mismatch:{seat.value.lower()}"
        elif paths and r.paths and not any(_path_matches(p, pat) for p in paths for pat in r.paths):
            gc_eliminated[r.id] = "path_mismatch"
        else:
            linked.append(r); symtab[r.address] = _symtab_line(r)
    prompt_text = "" if not linked else "\n".join([f"# Linked Governance [{seat.value}] ({len(linked)} active, {len(gc_eliminated)} GC'd)", *(f"{r.address} | {symtab[r.address]}" for r in linked)])
    linked_tokens = estimate_tokens(prompt_text)
    reduction = 0.0 if raw_tokens == 0 else round((raw_tokens - linked_tokens) / raw_tokens, 4)
    return LinkedImage(seat, tuple(linked), symtab, gc_eliminated, prompt_text, raw_tokens, linked_tokens, reduction)

def to_json(graph: GovernanceGraph) -> str:
    return json.dumps({"schema_version": 1, "rules": [graph.rules[k]._to_dict() for k in sorted(graph.rules)]}, sort_keys=True, indent=2, ensure_ascii=True)

def _lifecycle_from_dict(raw: Any) -> LifecycleState:
    _check(isinstance(raw, dict) and raw.get("kind") in _LIFECYCLE_MAP, f"invalid LifecycleState: {raw!r}")
    kind = raw["kind"]
    kw = {k: (tuple(v) if kind == "ModeGated" and k == "active_values" and isinstance(v, list) else v) for k, v in raw.items() if k != "kind"}
    return _LIFECYCLE_MAP[kind](**kw)

def from_json(raw: str) -> GovernanceGraph:
    data = json.loads(raw)
    sv = data.get("schema_version") if isinstance(data, dict) else None
    _check(isinstance(data, dict) and type(sv) is int and sv == 1 and isinstance(data.get("rules"), list), "invalid JSON envelope")
    g = GovernanceGraph()
    for it in data["rules"]:
        try:
            _check(isinstance(it, dict) and isinstance(it["seats"], list) and isinstance(it["paths"], list) and isinstance(it["verified_by"], list), "invalid rule entry")
            rule = Rule(
                it["id"], it["title"], it["directive"], tuple(Seat(s) for s in it["seats"]), Enforcement(it["enforcement"]),
                _lifecycle_from_dict(it["lifecycle"]), it["because"], it.get("command"), tuple(it["paths"]),
                tuple(it["verified_by"]), it.get("story_ref"), it.get("triggers", 0), it.get("violations", 0),
            )
        except (KeyError, TypeError) as exc: raise ValueError(f"malformed rule JSON: {exc}") from exc
        if isinstance(res := add_rule(g, rule), Refusal): raise ValueError(res.reason)
        g = res
    return g

# ------------------------------------------------------------------ Read-Only GEX Importer & CLI
_DATE_RX = re.compile(r"\b(202\d-\d\d-\d\d)\b")
_CLI_RX = re.compile(r"`((?:py -3\.13 |python3? (?:-m )?|git |fly |\./|\.\\|bin/|grep )[^`\n]+)`")
_PART_SEATS: dict[int, tuple[Seat, ...]] = {
    1: (Seat.BUILDER, Seat.CLAIM_OWNER, Seat.COORDINATOR, Seat.OWNER_INTERFACE, Seat.NON_CLAUDE),
    2: (Seat.CLAIM_OWNER, Seat.COORDINATOR, Seat.OWNER_INTERFACE, Seat.NON_CLAUDE),
    3: (Seat.COORDINATOR, Seat.OWNER_INTERFACE, Seat.NON_CLAUDE, Seat.REVIEWER),
    4: (Seat.OWNER_INTERFACE, Seat.COORDINATOR, Seat.NON_CLAUDE),
    5: (Seat.NON_CLAUDE,),
}
_CLAUDE_SECTION_PATHS: dict[str, tuple[str, ...]] = {
    "The truck log workbooks": ("*tl*", "gex/xlsx/**", "weekly_tl_build.py"), "Code rules": ("gex/**", "api/**", "tests/**"),
    "Traps that fail silently": ("gex/**", "api/**", "tools/**"), "Handwritten tickets": ("*ticket*", "*lakeside*", "gex/**"),
}
_AREA_PATHS: dict[str, tuple[str, ...]] = {
    "tl": ("*tl*", "gex/xlsx/**"), "gps": ("*gps*", "*samsara*", "gex/gps/**"), "lt": ("*loadtraxx*", "*lt_*", "gex/**"),
    "db": ("api/db/**", "api/routers/**", "api/ingest/**"), "time": ("gex/tz/**", "api/**"), "tickets": ("*ticket*", "*lakeside*"),
    "trucks": ("gex/resolve/**", "*truck*"), "foundation": ("*foundation*", "gex/payroll/**"), "samsara": ("*samsara*", "gex/gps/**"),
    "node_modules": ("ui/**",), "fly": ("api/**", "deploy*"),
}

def _norm_key(text: str) -> str: return re.sub(r"\s+", " ", text).strip().rstrip(".:,").lower()

def _slug(prefix: str, text: str, used: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:32].rstrip("-") or "rule"
    cand, idx = f"{prefix}::{base}", 2
    while cand in used: cand, idx = f"{prefix}::{base}-{idx}", idx + 1
    used.add(cand); return cand

def _parse_rule_registry_ast(path: Path) -> dict[str, tuple[tuple[str, ...], str]]:
    """AST-parse tests/rule_registry.py::RULES with zero execution of target repo code."""
    if not path.is_file(): return {}
    out: dict[str, tuple[tuple[str, ...], str]] = {}
    for node in ast.parse(path.read_text(encoding="utf-8", errors="replace")).body:
        name = node.target.id if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) else (
            node.targets[0].id if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) else None
        )
        if name != "RULES" or not isinstance(node.value, ast.Dict): continue
        for k, v in zip(node.value.keys, node.value.values):
            if not (isinstance(k, ast.Constant) and isinstance(k.value, str) and isinstance(v, ast.Call)): continue
            kw = {a.arg: a.value for a in v.keywords if a.arg}
            t_node, nt_node = kw.get("tests") or (v.args[0] if v.args else None), kw.get("no_test") or (v.args[1] if len(v.args) > 1 else None)
            tests = tuple(dict.fromkeys(e.value for e in t_node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str))) if isinstance(t_node, (ast.Tuple, ast.List)) else ()
            out[k.value] = (tests, nt_node.value.strip() if isinstance(nt_node, ast.Constant) and isinstance(nt_node.value, str) else "")
    return out

def _parse_agreement_stories(path: Path) -> tuple[dict[str, tuple[int, str, str]], set[str]]:
    if not path.is_file(): return {}, set()
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    heads = [(i + 1, ln[4:].strip()) for i, ln in enumerate(lines) if ln.startswith("### ")]
    stories: dict[str, tuple[int, str, str]] = {}
    for idx, (lineno, title) in enumerate(heads):
        end = heads[idx + 1][0] - 1 if idx + 1 < len(heads) else len(lines)
        body = " ".join(ln.strip() for ln in lines[lineno:end] if ln.strip() and not ln.startswith("## "))
        body_clean = re.sub(r"^\*\*[^*]+\*\*\s*", "", body).strip()
        m_date = _DATE_RX.search(body)
        stories[_norm_key(title)] = (lineno, m_date.group(1) if m_date else "2026-12-05", _clip(body_clean or body, 180))
    m_rep = re.search(r"\*\*What this replaces\.\*\*([^\n]+(?:\n[^\n#]+)*)", text)
    return stories, ({_norm_key(it) for it in re.findall(r"(?<!\*)\*([^*\n]{6,90})\*(?!\*)", m_rep.group(1))} if m_rep else set())

def _collect_md_bullets(text: str) -> list[tuple[str, int, str, str]]:
    out, sec, cur = [], "", None
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.startswith("#"):
            if cur: out.append(cur); cur = None
            sec = line.lstrip("#").strip()
        elif m := re.match(r"^\s*- \*\*(.+?)\*\*(.*)$", line):
            if cur: out.append(cur)
            cur = (sec, lineno, m.group(1).strip(), m.group(2).strip())
        elif cur and line.startswith("  ") and not re.match(r"^\s*- \*\*", line):
            cur = (cur[0], cur[1], cur[2], (cur[3] + " " + line.strip()).strip())
        elif cur and not line.strip():
            out.append(cur); cur = None
    if cur: out.append(cur)
    return out

def import_gex_governance(repo_root: Path | str) -> GovernanceGraph:
    """Read-only importer parsing AGENTS.md, CLAUDE.md, agreement.md, and tests/rule_registry.py."""
    root = Path(repo_root)
    reg_raw = _parse_rule_registry_ast(root / "tests" / "rule_registry.py")
    reg_norm = {_norm_key(k): (k, tests, no_test) for k, (tests, no_test) in reg_raw.items()}
    stories, retired = _parse_agreement_stories(root / "docs" / "codebase" / "agreement.md")
    matched_reg, used_ids, g, order_id = set(), set(), GovernanceGraph(), "agents::seans-order-2026-12-08"

    def _add(rule: Rule) -> None:
        nonlocal g
        if isinstance(res := add_rule(g, rule), Refusal): raise ValueError(f"GEX importer refused {rule.id}: {res.reason}")
        g = res

    if (ap := root / "AGENTS.md").is_file():
        agents_text = ap.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"^\*\*(Sean's order of 2026-12-08[^*]+)\*\*", agents_text, re.M):
            title, story = " ".join(m.group(1).split()).rstrip("."), stories.get(_norm_key(m.group(1)))
            order_id = _slug("agents", "seans-order-2026-12-08", used_ids)
            scar = story[2] if story else "Standing owner order after 254.6M-token gate polling loop."
            _add(Rule(order_id, title, "No work without owner approval; pass branch to gate and stop (no polling loop).", tuple(Seat), Enforcement.JUDGMENT_SCAR, Active("2026-12-08", scar), scar, story_ref=f"docs/codebase/agreement.md#L{story[0]}" if story else "AGENTS.md"))
        for sec, lineno, lead, body in _collect_md_bullets(agents_text):
            if not (mp := re.match(r"^(\d+)\.", sec)) or int(mp.group(1)) not in _PART_SEATS: continue
            part = int(mp.group(1))
            seats = _PART_SEATS[part] + ((Seat.REVIEWER,) if part == 1 and any(w in (lead + " " + body).lower() for w in ("read-only", "peek.py", "prod_read.py", "report what actually", "say what you don't know")) else ())
            story, cmd_m = stories.get(_norm_key(lead)), _CLI_RX.search(f"{lead} {body.split('. ', 1)[0]}")
            born = story[1] if story else ((_DATE_RX.search(body) or [None, "2026-12-05"])[1])
            scar = (story[2] if story else "") or body or lead
            _add(Rule(_slug("agents", lead, used_ids), " ".join(lead.split()).rstrip(".:"), _clip(body or lead, 140), seats, Enforcement.CLI_RECIPE if cmd_m else Enforcement.JUDGMENT_SCAR, Active(born, _clip(scar, 160)), _clip(scar, 220), cmd_m.group(1) if cmd_m else None, story_ref=f"docs/codebase/agreement.md#L{story[0]}" if story else f"AGENTS.md#L{lineno}"))

    if (cp := root / "CLAUDE.md").is_file():
        claude_text = cp.read_text(encoding="utf-8", errors="replace")
        entries = _collect_md_bullets(claude_text)
        if (hw_ln := next((i + 1 for i, ln in enumerate(claude_text.splitlines()) if ln.strip() == "## Handwritten tickets"), None)):
            entries.append(("Handwritten tickets", hw_ln, "Handwritten tickets", "No OCR on handwritten Grady tickets; null below 50% confidence, never (?)."))
        for sec, lineno, lead, body in entries:
            norm = _norm_key(lead)
            hit = reg_norm.get(norm)
            tests, no_test = (hit[1], hit[2]) if hit else ((), "")
            if hit: matched_reg.add(hit[0])
            seats = (Seat.CLAIM_OWNER, Seat.COORDINATOR, Seat.OWNER_INTERFACE, Seat.NON_CLAUDE) if sec in ("Start here", "Where everything else lives, and how to use it") else (Seat.BUILDER, Seat.CLAIM_OWNER, Seat.COORDINATOR, Seat.NON_CLAUDE, Seat.REVIEWER)
            born = (_DATE_RX.search(body) or [None, "2026-10-30"])[1]
            if norm in retired:
                enf, lc, because, cmd = Enforcement.JUDGMENT_SCAR, Superseded("2026-12-11", order_id, "Retired under Sean's order of 2026-12-08"), body or lead, None
            elif tests and not no_test:
                enf, lc, because, cmd = Enforcement.MECHANICAL_TEST, GraduatedToMechanical(born, tests[0]), body or lead, None
            else:
                cmd_m = _CLI_RX.search(f"{lead} {body.split('. ', 1)[0]}")
                enf, because = (Enforcement.CLI_RECIPE if cmd_m else Enforcement.JUDGMENT_SCAR), (no_test or body or lead)
                lc, cmd = Active(born, _clip(because, 160)), (cmd_m.group(1) if cmd_m else None)
            _add(Rule(_slug("claude", lead, used_ids), " ".join(lead.split()).rstrip(".:"), _clip(body or lead, 140), seats, enf, lc, _clip(because, 240), cmd, _CLAUDE_SECTION_PATHS.get(sec, ()), tests, f"CLAUDE.md#L{lineno}"))

    for key, (tests, no_test) in reg_raw.items():
        if key in matched_reg: continue
        hay = (" ".join(tests) + " " + key).lower()
        area_paths = next((globs for tag, globs in _AREA_PATHS.items() if f"_{tag}" in hay or tag in key.lower()), ())
        enf, lc, because = (Enforcement.MECHANICAL_TEST, GraduatedToMechanical("2026-10-30", tests[0]), f"Held mechanically by {len(tests)} pytest node(s).") if (tests and not no_test) else (Enforcement.JUDGMENT_SCAR, Active("2026-10-30", _clip(no_test or key, 160)), no_test or key)
        _add(Rule(_slug("pitfall", key, used_ids), " ".join(key.split()).rstrip(".:"), key, (Seat.BUILDER, Seat.CLAIM_OWNER, Seat.NON_CLAUDE, Seat.REVIEWER), enf, lc, _clip(because, 240), paths=area_paths, verified_by=tests, story_ref="docs/codebase/pitfalls.md"))
    return g

def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Link GEX governance rules into a minimal Turn-1 seat image.")
    ap.add_argument("--gex-root", required=True); ap.add_argument("--seat", default="builder", choices=[s.value.lower() for s in Seat])
    ap.add_argument("--paths", default=""); ap.add_argument("--mode", action="append", default=[])
    ap.add_argument("--include-mechanical", action="store_true"); ap.add_argument("--deref", default=None); ap.add_argument("--json", action="store_true", dest="as_json")
    ns = ap.parse_args(argv)
    root, graph = Path(ns.gex_root), import_gex_governance(ns.gex_root)
    if ns.deref:
        res = deref(graph, ns.deref)
        print(json.dumps({"refusal": res.reason} if isinstance(res, Refusal) else res._to_dict(), indent=2, sort_keys=True))
        return 1 if isinstance(res, Refusal) else 0
    seat = Seat(ns.seat.upper())
    img = link_seat(graph, seat, paths=tuple(p.strip() for p in ns.paths.split(",") if p.strip()), active_modes=dict(x.split("=", 1) for x in ns.mode if "=" in x), include_mechanical=ns.include_mechanical)
    raw_docs = {n: estimate_tokens((root / n).read_text(encoding="utf-8", errors="replace")) for n in ("AGENTS.md", "CLAUDE.md", "docs/codebase/agreement.md") if (root / n).is_file()}
    ac_raw = raw_docs.get("AGENTS.md", 0) + raw_docs.get("CLAUDE.md", 0)
    gc_by = dict(sorted(Counter(r.split(":", 1)[0] for r in img.gc_eliminated.values()).items()))
    summary = {"seat": seat.value, "total_rules": len(graph.rules), "linked_rules": len(img.linked_rules), "gc_eliminated": len(img.gc_eliminated), "gc_by_reason": gc_by, "raw_graph_tokens": img.raw_graph_tokens, "linked_tokens": img.linked_tokens, "reduction_ratio": img.reduction_ratio, "raw_doc_tokens": raw_docs, "agents_plus_claude_tokens": ac_raw, "vs_agents_claude_reduction": round((ac_raw - img.linked_tokens) / ac_raw, 4) if ac_raw else 0.0, "graph_sha256": graph.content_hash()}
    if ns.as_json: print(json.dumps({**summary, "symtab": img.symtab}, indent=2, sort_keys=True))
    else:
        print(f"Seat: {seat.value} | rules: {len(img.linked_rules)}/{len(graph.rules)} linked ({len(img.gc_eliminated)} GC'd: {gc_by})")
        print(f"Graph tokens: {img.raw_graph_tokens:,} -> {img.linked_tokens:,} tok ({img.reduction_ratio * 100:.1f}% reduction)")
        if ac_raw: print(f"Raw AGENTS.md + CLAUDE.md: {ac_raw:,} tok -> {img.linked_tokens:,} tok ({summary['vs_agents_claude_reduction'] * 100:.1f}% reduction)")
        print("\n" + img.prompt_text)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
