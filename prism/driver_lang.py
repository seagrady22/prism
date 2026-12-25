"""Prism Driver Notation (`PDN/1`) — Auditable Action Language for Agents Driving Prism.

Prism is the vehicle (7 read-only MCP controls + knob deck); the LLM agent is the driver.
PDN encodes *what the driver chose* (control verb, explicit steering/knob modifiers,
overrides, and bypasses) alongside *how the vehicle responded* (outcome glyph + token
compression/latency telemetry) into a compact, deterministic, round-trip-parseable
language.

Maneuver grammar::

    <VERB>[<MODIFIERS>]-><OUTCOME>(<TELEMETRY>)

Examples::

    SKL[f3 +task b6000]->ok(7060>3752t 1.88x 12ms)
    HYD[f1 #ln !blind]->ok(1466t)
    HYD[f1 #evt]->ok(420t)
    SES[@start f4 +task]->ok(18400>2100t 8.76x)
    SES[@delta #hyd #cue]->hit(240t)
    PKT[f5 @mid_side +task b3000]->trunc(14200>2980t 4.77x)
    LOG[f1 @compiler #path b1500]->deny
    BIN[f1 k2 n3]->ok
    RD[f1 !bypass]->ok

Trip grammar::

    PDN/1[model=<id> vis=<level> | <M1> -> <M2>×3 -> <M3>]

Zero-dependency pure-stdlib leaf module (zero imports from other ``prism.*`` modules).
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import hashlib
import os
import re
from typing import Any, Mapping, Sequence

__all__ = [
    "PDN_VERSION",
    "PRISM_VERBS",
    "KNOB_VERBS",
    "HOST_VERBS",
    "ALL_VERBS",
    "OUTCOMES",
    "BRAKE_OUTCOMES",
    "VISIBILITY_LEVELS",
    "VERB_DESCRIPTIONS",
    "OUTCOME_DESCRIPTIONS",
    "IDIOM_DESCRIPTIONS",
    "DriverManeuver",
    "DriverTrip",
    "hash_target_paths",
    "normalize_tool_verb",
    "maneuver_from_tool_call",
    "maneuver_from_knob_event",
    "encode_maneuver",
    "parse_maneuver",
    "encode_trip",
    "parse_trip",
    "brake_survival_check",
    "detect_trip_idioms",
    "explain_maneuver",
]

PDN_VERSION = "PDN/1"

#: 7 Prism MCP vehicle controls.
PRISM_VERBS: tuple[str, ...] = ("SKL", "HYD", "SES", "SPC", "PKT", "LOG", "BIN")
#: Knob deck control (`lab.knobs`).
KNOB_VERBS: tuple[str, ...] = ("KNB",)
#: Off-Prism host controls (observed in full transcripts / replay streams).
HOST_VERBS: tuple[str, ...] = ("DSC", "RD", "GRP", "SH", "EDT", "WRT", "OTH")
ALL_VERBS: tuple[str, ...] = PRISM_VERBS + KNOB_VERBS + HOST_VERBS

#: Prism controls that establish a structural map before targeted hydration.
MAP_VERBS: frozenset[str] = frozenset({"SKL", "PKT", "SES", "SPC"})
#: Prism controls that act as read/inspection alternatives to raw Read/Grep.
PRISM_READ_VERBS: frozenset[str] = frozenset({"SKL", "HYD", "SES", "SPC", "PKT", "LOG", "BIN"})
HOST_READ_VERBS: frozenset[str] = frozenset({"RD", "GRP"})

OUTCOMES: tuple[str, ...] = (
    "ok",
    "pt",
    "hit",
    "trunc",
    "miss",
    "stale",
    "deny",
    "err",
    "unk",
)

#: Outcomes representing safety/guardrail stops or failures that compression must never silently erase.
BRAKE_OUTCOMES: frozenset[str] = frozenset({"deny", "err", "stale", "trunc", "miss"})

VISIBILITY_LEVELS: tuple[str, ...] = (
    "mcp_blackbox",
    "transcript_jsonl",
    "replay_stream",
    "knobs_ledger",
    "tag_team_summary",
    "replay_summary",
)

VERB_DESCRIPTIONS: Mapping[str, str] = {
    "SKL": "prism_skeleton — compress files into addressed token skeletons",
    "HYD": "prism_hydrate — lossless source pull by event_ids, lines, or constants",
    "SES": "prism_session — frozen-prefix KV-cache session (start|delta|status|close)",
    "SPC": "prism_spectrum — measure tokens, rework risk R, closure, or xray/llm audit",
    "PKT": "prism_packet — multi-file DSP task packet (skeleton|granular|mid_side|vocoder|ambisonic)",
    "LOG": "prism_log — compress pytest/compiler/diff/bash logs keeping errors",
    "BIN": "prism_binary — binary SSA DAG & register-masked motif X-Ray",
    "KNB": "lab.knobs — explicit EQ/ADSR/preset/cue telemetry move",
    "DSC": "tool discovery ritual (ToolSearch / deferred schema lookup)",
    "RD": "raw host file read (Read / read_file / view_file)",
    "GRP": "raw host search/glob (Grep / Glob / grep_search / find_by_name)",
    "SH": "shell / command execution (Bash / run_command / command_execution)",
    "EDT": "surgical file edit (Edit / edit_file / replace_file_content)",
    "WRT": "whole-file write (Write / write_file)",
    "OTH": "other host tool call",
}

OUTCOME_DESCRIPTIONS: Mapping[str, str] = {
    "ok": "succeeded normally",
    "pt": "raw passthrough (file too small or cost-based bypass)",
    "hit": "cache hit or intact frozen KV prefix",
    "trunc": "output truncated or events omitted to fit budget",
    "miss": "partial result with missing or ambiguous event_ids",
    "stale": "session detected on-disk file changes",
    "deny": "blocked by Blue-Team security gate / root confinement",
    "err": "tool error (missing file, bad args, or runtime failure)",
    "unk": "outcome unobserved in source log",
}

IDIOM_DESCRIPTIONS: Mapping[str, str] = {
    "MAP_THEN_HYDRATE": "Mapped structure with SKL/PKT/SES/SPC before hydrating with HYD",
    "BLIND_HYDRATE": "Hydrated directly with HYD without any prior Prism map (!blind)",
    "SYMBOL_PRECISION": "Addressed exact semantic symbols via event_ids (#evt / #hyd)",
    "LINE_SLICING": "Used HYD with raw line ranges (#ln) instead of symbol event_ids",
    "CONST_PULL": "Explicitly hydrated top-level constants (#const)",
    "KV_CRUISE": "Maintained frozen-prefix KV cache across turns with SES[@start -> @delta]",
    "DSP_GEAR_SHIFT": "Engaged advanced DSP controls (PKT mode, sidechain +sc, or EQ +eq)",
    "KNOB_TUNER": "Explicitly tuned optional vehicle parameters (budget, k, top_n, kind, etc.)",
    "DEFAULT_CRUISER": "Accepted bare vehicle defaults on a Prism control",
    "GUARD_OVERRIDE": "Engaged explicit safety/size override (!large or !full)",
    "DISCOVERY_RITUAL": "Ran ToolSearch (DSC) before invoking its first Prism control",
    "PRISM_BYPASS": "Used raw host Read/Grep instead of Prism (!bypass)",
    "BOUNDARY_PROBE": "Hit a Blue-Team security/root confinement denial (->deny)",
    "MULTI_FILE_BATCH": "Batched >=2 files into a single Prism call for shared-bus compression",
    "SURGICAL_EDITOR": "Preferred targeted Edit over whole-file Write",
    "WHOLE_FILE_WRITER": "Preferred whole-file Write over targeted Edit",
}

_DEFAULT_SKELETON_MAX_TOKENS = 4_000
_DEFAULT_PACKET_BUDGET = 4_000
_DEFAULT_LOG_MAX_TOKENS = 1_200
_DEFAULT_PASSTHROUGH_BELOW = 400
_DEFAULT_BINARY_K = 6
_DEFAULT_BINARY_TOP_N = 5

_TOOL_NAME_ALIASES: Mapping[str, str] = {
    "prism_skeleton": "SKL",
    "prism_hydrate": "HYD",
    "prism_session": "SES",
    "prism_spectrum": "SPC",
    "prism_packet": "PKT",
    "prism_log": "LOG",
    "prism_binary": "BIN",
    "knobs": "KNB",
    "toolsearch": "DSC",
    "tool_search": "DSC",
    "read": "RD",
    "read_file": "RD",
    "view_file": "RD",
    "view_file_outline": "RD",
    "view_code_item": "RD",
    "grep": "GRP",
    "glob": "GRP",
    "grep_search": "GRP",
    "find_by_name": "GRP",
    "list_dir": "GRP",
    "bash": "SH",
    "powershell": "SH",
    "run_command": "SH",
    "command_execution": "SH",
    "shell": "SH",
    "edit": "EDT",
    "edit_file": "EDT",
    "replace_file_content": "EDT",
    "multi_replace_file_content": "EDT",
    "file_change": "EDT",
    "apply_patch": "EDT",
    "write": "WRT",
    "write_file": "WRT",
    "write_to_file": "WRT",
}

_MOD_TOKEN_RE = re.compile(r"^[A-Za-z0-9_@#+!.:=-]+$")
_MANEUVER_RE = re.compile(
    r"^(?P<verb>[A-Z]{2,4})"
    r"(?:\[(?P<mods>[^\]]*)\])?"
    r"(?:->(?P<outcome>[a-z]{2,5}))?"
    r"(?:\((?P<tel>[^)]*)\))?$"
)
_TRIP_RE = re.compile(r"^PDN/1\[(?P<hdr>[^|\]]*)\|(?P<body>.*)\]$")
_TEL_FLOW_RE = re.compile(r"^(?P<raw>\d+)>(?P<out>\d+)t$")
_TEL_OUT_RE = re.compile(r"^(?P<out>\d+)t$")
_TEL_RATIO_RE = re.compile(r"^(?P<ratio>\d+(?:\.\d+)?)x$")
_TEL_MS_RE = re.compile(r"^(?P<ms>\d+)ms$")
_RLE_STEP_RE = re.compile(r"^(?P<expr>.+?)(?:[×x*](?P<count>\d+))$")


def _clean_mod_atom(val: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(val).strip().lower()).strip("_")
    return cleaned[:24] or "x"


def _extract_extensions(paths: Sequence[str]) -> tuple[str, ...]:
    exts: list[str] = []
    seen: set[str] = set()
    for p in paths:
        if not isinstance(p, str) or not p.strip():
            continue
        base = os.path.basename(p.strip().rstrip("/\\"))
        _, ext = os.path.splitext(base)
        ext_low = ext.lower() if ext else "<none>"
        if ext_low not in seen:
            seen.add(ext_low)
            exts.append(ext_low)
    return tuple(sorted(exts)[:8])


def hash_target_paths(paths: Sequence[str], *, limit: int = 16) -> tuple[str, ...]:
    """Compute privacy-preserving 8-hex SHA-256 target tags using normalized `parent/basename` tail.

    Matches both repo-relative MCP paths (`prism_pkg/registry.py`) and absolute host-tool paths
    (`/Users/.../wt/prism_pkg/registry.py`) into the exact same 3D file-contact identity without
    ever storing raw filenames or host directory prefixes.
    """
    out: list[str] = []
    seen: set[str] = set()
    for p in paths:
        if not isinstance(p, str) or not p.strip():
            continue
        parts = [seg for seg in p.strip().replace("\\", "/").split("/") if seg and seg != "."]
        if not parts:
            continue
        tail = "/".join(parts[-2:]) if len(parts) >= 2 else parts[0]
        h8 = hashlib.sha256(tail.encode("utf-8", errors="replace")).hexdigest()[:8]
        if h8 not in seen:
            seen.add(h8)
            out.append(h8)
            if len(out) >= limit:
                break
    return tuple(out)


_PRISM_SHORT_SUBNAMES: Mapping[str, str] = {
    "skeleton": "SKL",
    "hydrate": "HYD",
    "session": "SES",
    "spectrum": "SPC",
    "packet": "PKT",
    "log": "LOG",
    "binary": "BIN",
}


def normalize_tool_verb(tool_name: str) -> str:
    """Map any MCP/CLI/host tool name (Claude, Codex, Antigravity) to a canonical PDN verb."""
    raw = str(tool_name or "").strip()
    if not raw:
        return "OTH"
    # Strip MCP prefixes like `mcp__prism__prism_skeleton`, `mcp_prism_skeleton`, or `prism.prism_skeleton`
    low = raw.lower()
    if "__" in low:
        tail = low.rsplit("__", 1)[-1]
        if tail in _TOOL_NAME_ALIASES:
            return _TOOL_NAME_ALIASES[tail]
        if low.startswith("mcp__prism__") and tail in _PRISM_SHORT_SUBNAMES:
            return _PRISM_SHORT_SUBNAMES[tail]
    if low.startswith("mcp_prism_") and len(low) > len("mcp_prism_"):
        tail = low[len("mcp_prism_") :]
        if tail in _TOOL_NAME_ALIASES:
            return _TOOL_NAME_ALIASES[tail]
        if tail in _PRISM_SHORT_SUBNAMES:
            return _PRISM_SHORT_SUBNAMES[tail]
    if "." in low:
        tail = low.rsplit(".", 1)[-1]
        if tail in _TOOL_NAME_ALIASES:
            return _TOOL_NAME_ALIASES[tail]
        if low.startswith("prism.") and tail in _PRISM_SHORT_SUBNAMES:
            return _PRISM_SHORT_SUBNAMES[tail]
    if low in _TOOL_NAME_ALIASES:
        return _TOOL_NAME_ALIASES[low]
    up = raw.upper()
    if up in ALL_VERBS:
        return up
    return "OTH"


@dataclass(frozen=True)
class DriverManeuver:
    """One atomic driver choice + vehicle outcome in Prism Driver Notation (`PDN/1`)."""

    verb: str
    modifiers: tuple[str, ...] = ()
    outcome: str = "unk"
    raw_tokens: int | None = None
    out_tokens: int | None = None
    ratio: float | None = None
    elapsed_ms: int | None = None
    tool_name: str = ""
    tuned_knobs: tuple[str, ...] = ()
    file_count: int = 0
    extensions: tuple[str, ...] = ()
    path_hashes: tuple[str, ...] = ()
    error_code: str = ""
    ts: str = ""
    seq: int = 0

    def __post_init__(self) -> None:
        if self.verb not in ALL_VERBS:
            raise ValueError(f"Unknown PDN verb: {self.verb!r}")
        if self.outcome not in OUTCOMES:
            raise ValueError(f"Unknown PDN outcome: {self.outcome!r}")
        for m in self.modifiers:
            if not m or not _MOD_TOKEN_RE.match(m):
                raise ValueError(f"Invalid PDN modifier token: {m!r}")

    @property
    def is_prism(self) -> bool:
        return self.verb in PRISM_VERBS

    @property
    def is_tuned(self) -> bool:
        return bool(self.tuned_knobs)

    @property
    def is_error(self) -> bool:
        return self.outcome in ("deny", "err")

    @property
    def is_blind(self) -> bool:
        return "!blind" in self.modifiers

    @property
    def is_override(self) -> bool:
        return ("!large" in self.modifiers) or ("!full" in self.modifiers)

    @property
    def is_bypass(self) -> bool:
        return "!bypass" in self.modifiers

    @property
    def is_brake(self) -> bool:
        """True if this maneuver is an ambush stop, security denial, failure, or guardrail override."""
        return (self.outcome in BRAKE_OUTCOMES) or self.is_override or self.is_blind

    @property
    def brake_priority(self) -> int:
        """Severity priority for stop-brake pinning under tight trip budgets (3=deny, 2=err/stale/override, 1=blind/trunc/miss)."""
        if self.outcome == "deny":
            return 3
        if self.outcome in ("err", "stale") or self.is_override:
            return 2
        if self.is_blind or self.outcome in ("trunc", "miss"):
            return 1
        return 0

    def core_signature(self) -> str:
        """Render verb + modifiers + outcome (without per-call token/ms telemetry)."""
        mods = f"[{' '.join(self.modifiers)}]" if self.modifiers else ""
        return f"{self.verb}{mods}->{self.outcome}"

    def encode(self, *, include_telemetry: bool = True) -> str:
        """Render canonical PDN/1 string representation."""
        base = self.core_signature()
        if not include_telemetry:
            return base
        tel_parts: list[str] = []
        if self.raw_tokens is not None and self.out_tokens is not None:
            tel_parts.append(f"{self.raw_tokens}>{self.out_tokens}t")
        elif self.out_tokens is not None:
            tel_parts.append(f"{self.out_tokens}t")
        if self.ratio is not None:
            r_str = f"{self.ratio:.2f}".rstrip("0").rstrip(".")
            if "." not in r_str:
                r_str += ".0"
            tel_parts.append(f"{r_str}x")
        if self.elapsed_ms is not None:
            tel_parts.append(f"{self.elapsed_ms}ms")
        if tel_parts:
            return f"{base}({' '.join(tel_parts)})"
        return base

    def to_dict(self) -> dict[str, Any]:
        return {
            "verb": self.verb,
            "modifiers": list(self.modifiers),
            "outcome": self.outcome,
            "raw_tokens": self.raw_tokens,
            "out_tokens": self.out_tokens,
            "ratio": self.ratio,
            "elapsed_ms": self.elapsed_ms,
            "tool_name": self.tool_name,
            "tuned_knobs": list(self.tuned_knobs),
            "file_count": self.file_count,
            "extensions": list(self.extensions),
            "path_hashes": list(self.path_hashes),
            "error_code": self.error_code,
            "ts": self.ts,
            "seq": self.seq,
            "pdn": self.encode(),
        }


def encode_maneuver(maneuver: DriverManeuver, *, include_telemetry: bool = True) -> str:
    """Encode a `DriverManeuver` into canonical `PDN/1` syntax."""
    return maneuver.encode(include_telemetry=include_telemetry)


def _infer_tuned_knobs_from_mods(verb: str, mods: Sequence[str]) -> tuple[str, ...]:
    tuned: list[str] = []
    for m in mods:
        if m.startswith("b") and m[1:].isdigit():
            val = int(m[1:])
            if (
                (verb == "SKL" and val != _DEFAULT_SKELETON_MAX_TOKENS)
                or (verb == "PKT" and val != _DEFAULT_PACKET_BUDGET)
                or (verb == "LOG" and val != _DEFAULT_LOG_MAX_TOKENS)
                or verb not in ("SKL", "PKT", "LOG")
            ):
                tuned.append("budget")
            else:
                tuned.append("budget_explicit")
        elif m.startswith("k") and m[1:].isdigit():
            if int(m[1:]) != _DEFAULT_BINARY_K:
                tuned.append("k")
        elif m.startswith("n") and m[1:].isdigit():
            if int(m[1:]) != _DEFAULT_BINARY_TOP_N:
                tuned.append("top_n")
        elif m == "+sc":
            tuned.append("sidechain")
        elif m == "+eq":
            tuned.append("band_gains")
        elif m == "+pi":
            tuned.append("position_independent")
        elif m.startswith("+pt"):
            tuned.append("passthrough_below_tokens")
        elif m.startswith("+fk") and m[3:].isdigit():
            tuned.append("focus_top_k")
        elif m in ("#d2", "#cls", "#const", "#cue"):
            tuned.append(m[1:])
        elif m in ("!large", "!full"):
            tuned.append(m[1:])
        elif m.startswith("@"):
            mode = m[1:]
            if verb == "PKT" and mode != "skeleton":
                tuned.append(f"mode:{mode}")
            elif verb == "LOG" and mode != "auto":
                tuned.append(f"kind:{mode}")
            elif verb == "SPC" and mode in ("xray", "llm"):
                tuned.append(f"audit:{mode}")
    return tuple(dict.fromkeys(tuned))


def parse_maneuver(text: str) -> DriverManeuver:
    """Parse a canonical `PDN/1` maneuver string back into a `DriverManeuver`."""
    s = str(text or "").strip()
    m = _MANEUVER_RE.match(s)
    if not m:
        raise ValueError(f"Invalid PDN/1 maneuver syntax: {text!r}")
    verb = m.group("verb")
    raw_mods = (m.group("mods") or "").strip()
    mods = tuple(tok for tok in raw_mods.split() if tok) if raw_mods else ()
    outcome = m.group("outcome") or "unk"
    raw_tel = (m.group("tel") or "").strip()

    raw_tok: int | None = None
    out_tok: int | None = None
    ratio: float | None = None
    elapsed_ms: int | None = None

    if raw_tel:
        for part in raw_tel.split():
            mf = _TEL_FLOW_RE.match(part)
            if mf:
                raw_tok = int(mf.group("raw"))
                out_tok = int(mf.group("out"))
                continue
            mo = _TEL_OUT_RE.match(part)
            if mo:
                out_tok = int(mo.group("out"))
                continue
            mr = _TEL_RATIO_RE.match(part)
            if mr:
                ratio = float(mr.group("ratio"))
                continue
            mm = _TEL_MS_RE.match(part)
            if mm:
                elapsed_ms = int(mm.group("ms"))
                continue
            raise ValueError(f"Unrecognized PDN telemetry atom {part!r} in {text!r}")

    file_count = 0
    for mod in mods:
        if mod.startswith("f") and mod[1:].isdigit():
            file_count = int(mod[1:])
            break

    tuned = _infer_tuned_knobs_from_mods(verb, mods)
    return DriverManeuver(
        verb=verb,
        modifiers=mods,
        outcome=outcome,
        raw_tokens=raw_tok,
        out_tokens=out_tok,
        ratio=ratio,
        elapsed_ms=elapsed_ms,
        tuned_knobs=tuned,
        file_count=file_count,
    )


def _classify_outcome(
    verb: str,
    response: Mapping[str, Any] | None,
    *,
    is_error: bool = False,
    error_text: str = "",
) -> tuple[str, str]:
    """Return ``(outcome, error_code)`` from a tool response or exception text."""
    err_msg = error_text or ""
    if isinstance(response, Mapping) and response.get("ok") is False:
        is_error = True
        if not err_msg:
            err_msg = str(response.get("error") or "")

    low_err = err_msg.lower()
    if is_error:
        if (
            "access denied" in low_err
            or "deny-list" in low_err
            or "escapes allowed roots" in low_err
            or "securityerror" in low_err
            or "outside allowed" in low_err
        ):
            return "deny", "security_denied"
        if "file not found" in low_err or "no such file" in low_err or "does not exist" in low_err:
            return "err", "not_found"
        if "unknown tool" in low_err:
            return "err", "unknown_tool"
        if "exceeds" in low_err or "too large" in low_err:
            return "err", "limit_exceeded"
        return "err", "tool_error"

    if response is None:
        return "unk", ""

    if verb == "SES":
        if response.get("stale") or response.get("stale_files"):
            return "stale", ""
        if response.get("missing_ids"):
            return "miss", ""
        if response.get("op") == "delta" and response.get("prefix_intact") is True:
            return "hit", ""
        return "ok", ""

    if response.get("cache_hit") is True:
        return "hit", ""
    if response.get("mode") == "raw_passthrough" or response.get("raw_passthrough") is True:
        return "pt", ""
    if verb in ("SKL", "PKT") and response.get("raw_passthrough_files") and response.get("mode") == "mixed":
        return "pt", ""
    if response.get("truncated") is True or response.get("clipped") is True or int(response.get("omitted_events") or 0) > 0:
        return "trunc", ""
    if response.get("partial") is True or response.get("missing_ids") or response.get("ambiguous_ids"):
        return "miss", ""
    return "ok", ""


def _extract_response_telemetry(
    verb: str,
    response: Mapping[str, Any] | None,
) -> tuple[int | None, int | None, float | None]:
    """Extract ``(raw_tokens, out_tokens, compression_ratio)`` from any Prism tool payload."""
    if not isinstance(response, Mapping) or response.get("ok") is False:
        return None, None, None

    raw_tok: int | None = None
    out_tok: int | None = None
    ratio: float | None = None

    for k in ("raw_tokens", "raw_total_tokens", "total_raw_tokens"):
        v = response.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0:
            raw_tok = int(v)
            break

    out_keys = {
        "SKL": ("skeleton_tokens", "compressed_tokens", "rendered_tokens"),
        "PKT": ("packet_tokens", "compressed_tokens", "rendered_tokens"),
        "HYD": ("total_tokens", "hydrated_tokens"),
        "LOG": ("compressed_tokens", "output_tokens"),
        "SES": ("appended_delta_tokens", "cached_prefix_tokens", "total_prompt_tokens"),
        "SPC": ("skeleton_tokens", "compressed_tokens"),
        "BIN": ("instructions",),
    }.get(verb, ("compressed_tokens", "total_tokens", "output_tokens"))

    if verb != "BIN":
        for k in out_keys:
            v = response.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0:
                out_tok = int(v)
                break

    for k in ("compression_ratio", "skeleton_compression_ratio", "zlib_ratio"):
        v = response.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
            ratio = round(float(v), 2)
            break

    if ratio is None and raw_tok and out_tok and out_tok > 0:
        ratio = round(raw_tok / out_tok, 2)

    return raw_tok, out_tok, ratio


def maneuver_from_tool_call(
    tool_name: str,
    arguments: Mapping[str, Any] | None = None,
    response: Mapping[str, Any] | None = None,
    *,
    is_error: bool = False,
    error_text: str = "",
    elapsed_ms: int | None = None,
    prior_mapped: bool = False,
    prism_available: bool = True,
    ts: str = "",
    seq: int = 0,
) -> DriverManeuver:
    """Convert any tool invocation + response into a sanitized, auditable `DriverManeuver`."""
    args = dict(arguments) if isinstance(arguments, Mapping) else {}
    verb = normalize_tool_verb(tool_name)
    mods: list[str] = []
    tuned: list[str] = []
    paths: list[str] = []

    raw_paths = args.get("paths")
    if isinstance(raw_paths, (list, tuple)):
        paths = [str(p) for p in raw_paths if isinstance(p, str) and p.strip()]
    for single_key in ("path", "file_path", "Path", "TargetFile", "SearchPath", "DirectoryPath"):
        sv = args.get(single_key)
        if isinstance(sv, str) and sv.strip() and not paths:
            paths = [sv.strip()]
            break

    file_count = len(paths)
    extensions = _extract_extensions(paths)
    path_hashes = hash_target_paths(paths)

    if verb == "SKL":
        mods.append(f"f{file_count}")
        if isinstance(args.get("task"), str) and args["task"].strip():
            mods.append("+task")
        sc = args.get("sidechain_key_ids")
        if isinstance(sc, (list, tuple)) and len(sc) > 0:
            mods.append("+sc")
            tuned.append("sidechain")
        bg = args.get("band_gains")
        if isinstance(bg, Mapping) and len(bg) > 0:
            mods.append("+eq")
            tuned.append("band_gains")
        if "passthrough_below_tokens" in args and isinstance(args["passthrough_below_tokens"], int) and not isinstance(args["passthrough_below_tokens"], bool):
            pt_val = args["passthrough_below_tokens"]
            mods.append(f"+pt{pt_val}")
            if pt_val != _DEFAULT_PASSTHROUGH_BELOW:
                tuned.append("passthrough_below_tokens")
        if "focus_top_k" in args and isinstance(args["focus_top_k"], int) and not isinstance(args["focus_top_k"], bool):
            fk_val = args["focus_top_k"]
            mods.append(f"+fk{fk_val}")
            tuned.append("focus_top_k")
        if "max_tokens" in args and isinstance(args["max_tokens"], int) and not isinstance(args["max_tokens"], bool):
            mt = args["max_tokens"]
            mods.append(f"b{mt}")
            tuned.append("budget" if mt != _DEFAULT_SKELETON_MAX_TOKENS else "budget_explicit")

    elif verb == "HYD":
        mods.append(f"f{max(1, file_count) if paths else 0}")
        has_evt = isinstance(args.get("event_ids"), (list, tuple)) and len(args["event_ids"]) > 0
        has_ln = isinstance(args.get("lines"), (list, tuple)) and len(args["lines"]) > 0
        has_const = bool(args.get("include_constants"))
        if has_evt and has_ln:
            mods.append("#mix")
        elif has_evt:
            mods.append("#evt")
        elif has_ln:
            mods.append("#ln")
        if has_const:
            mods.append("#const")
            tuned.append("const")
        if bool(args.get("allow_large")):
            mods.append("!large")
            tuned.append("large")
        if not prior_mapped:
            mods.append("!blind")

    elif verb == "SES":
        op = _clean_mod_atom(str(args.get("op") or "start"))
        mods.append(f"@{op}")
        if file_count:
            mods.append(f"f{file_count}")
        if isinstance(args.get("task"), str) and args["task"].strip():
            mods.append("+task")
        if isinstance(args.get("hydrate_ids"), (list, tuple)) and len(args["hydrate_ids"]) > 0:
            mods.append("#hyd")
        if isinstance(args.get("focus_cue_ids"), (list, tuple)) and len(args["focus_cue_ids"]) > 0:
            mods.append("#cue")
            tuned.append("cue")
        if isinstance(args.get("note"), str) and args["note"].strip():
            mods.append("#note")
        if bool(args.get("include_full_prompt")):
            mods.append("!full")
            tuned.append("full")

    elif verb == "SPC":
        mods.append(f"f{file_count}")
        audit = args.get("audit")
        if isinstance(audit, str) and audit.strip():
            au = _clean_mod_atom(audit)
            mods.append(f"@{au}")
            tuned.append(f"audit:{au}")
        if args.get("depth") == 2:
            mods.append("#d2")
            tuned.append("d2")
        if bool(args.get("closure")):
            mods.append("#cls")
            tuned.append("cls")

    elif verb == "PKT":
        mods.append(f"f{file_count}")
        mode = _clean_mod_atom(str(args.get("mode") or "skeleton"))
        mods.append(f"@{mode}")
        if mode != "skeleton":
            tuned.append(f"mode:{mode}")
        if isinstance(args.get("task"), str) and args["task"].strip():
            mods.append("+task")
        sc = args.get("sidechain_key_ids")
        if isinstance(sc, (list, tuple)) and len(sc) > 0:
            mods.append("+sc")
            tuned.append("sidechain")
        if bool(args.get("position_independent")):
            mods.append("+pi")
            tuned.append("position_independent")
        if "passthrough_below_tokens" in args and isinstance(args["passthrough_below_tokens"], int) and not isinstance(args["passthrough_below_tokens"], bool):
            pt_val = args["passthrough_below_tokens"]
            mods.append(f"+pt{pt_val}")
            if pt_val != _DEFAULT_PASSTHROUGH_BELOW:
                tuned.append("passthrough_below_tokens")
        if "focus_top_k" in args and isinstance(args["focus_top_k"], int) and not isinstance(args["focus_top_k"], bool):
            fk_val = args["focus_top_k"]
            mods.append(f"+fk{fk_val}")
            tuned.append("focus_top_k")
        if "budget_tokens" in args and isinstance(args["budget_tokens"], int) and not isinstance(args["budget_tokens"], bool):
            bt = args["budget_tokens"]
            mods.append(f"b{bt}")
            tuned.append("budget" if bt != _DEFAULT_PACKET_BUDGET else "budget_explicit")

    elif verb == "LOG":
        has_path = bool(paths)
        mods.append(f"f{file_count}" if has_path else "f0")
        kind = _clean_mod_atom(str(args.get("kind") or "auto"))
        mods.append(f"@{kind}")
        if kind != "auto":
            tuned.append(f"kind:{kind}")
        mods.append("#path" if has_path else "#text")
        if "max_tokens" in args and isinstance(args["max_tokens"], int) and not isinstance(args["max_tokens"], bool):
            mt = args["max_tokens"]
            mods.append(f"b{mt}")
            tuned.append("budget" if mt != _DEFAULT_LOG_MAX_TOKENS else "budget_explicit")

    elif verb == "BIN":
        mods.append(f"f{max(1, file_count) if paths else 0}")
        if "k" in args and isinstance(args["k"], int) and not isinstance(args["k"], bool):
            kv = args["k"]
            mods.append(f"k{kv}")
            if kv != _DEFAULT_BINARY_K:
                tuned.append("k")
        if "top_n" in args and isinstance(args["top_n"], int) and not isinstance(args["top_n"], bool):
            nv = args["top_n"]
            mods.append(f"n{nv}")
            if nv != _DEFAULT_BINARY_TOP_N:
                tuned.append("top_n")

    elif verb == "RD":
        if file_count:
            mods.append(f"f{file_count}")
        if args.get("offset") is not None or args.get("limit") is not None or args.get("StartLine") is not None:
            mods.append("#ln")
        if prism_available and not prior_mapped:
            mods.append("!bypass")

    elif verb == "GRP":
        if file_count:
            mods.append(f"f{file_count}")

    elif verb in ("EDT", "WRT"):
        if file_count:
            mods.append(f"f{file_count}")

    outcome, err_code = _classify_outcome(verb, response, is_error=is_error, error_text=error_text)
    raw_tok, out_tok, ratio = _extract_response_telemetry(verb, response)

    return DriverManeuver(
        verb=verb,
        modifiers=tuple(mods),
        outcome=outcome,
        raw_tokens=raw_tok,
        out_tokens=out_tok,
        ratio=ratio,
        elapsed_ms=int(elapsed_ms) if elapsed_ms is not None else None,
        tool_name=str(tool_name or ""),
        tuned_knobs=tuple(dict.fromkeys(tuned)),
        file_count=file_count,
        extensions=extensions,
        path_hashes=path_hashes,
        error_code=err_code,
        ts=ts,
        seq=seq,
    )


def maneuver_from_knob_event(rec: Mapping[str, Any], *, seq: int = 0) -> DriverManeuver:
    """Convert one `lab/knobs.py` JSONL record into a canonical `DriverManeuver`."""
    knob = _clean_mod_atom(str(rec.get("knob") or "knob"))
    phase = _clean_mod_atom(str(rec.get("phase") or ""))
    tier = _clean_mod_atom(str(rec.get("tier") or ""))
    actor = _clean_mod_atom(str(rec.get("actor") or ""))
    mods = [f"@{knob}"]
    if phase:
        mods.append(f"#{phase}")
    if tier:
        mods.append(f"+{tier}")
    if actor and actor != "auto":
        mods.append(f"+{actor}")

    raw_tok = rec.get("raw_tokens")
    out_tok = rec.get("tokens_after")
    ratio = rec.get("compression_ratio")
    outcome = "ok"
    if knob == "outcome":
        target = str(rec.get("target") or "").lower()
        if target in ("error", "fail", "failed"):
            outcome = "err"
    elif rec.get("prefix_intact") is True and knob in ("hydrate", "eq", "phase"):
        outcome = "hit"

    tuned: tuple[str, ...] = ()
    if knob in ("eq", "risk_preset", "duck", "cue", "phase") and actor != "auto":
        tuned = (f"knob:{knob}",)

    ts_raw = rec.get("ts")
    ts_str = str(ts_raw) if ts_raw is not None else ""
    return DriverManeuver(
        verb="KNB",
        modifiers=tuple(mods),
        outcome=outcome,
        raw_tokens=int(raw_tok) if isinstance(raw_tok, (int, float)) and not isinstance(raw_tok, bool) and raw_tok >= 0 else None,
        out_tokens=int(out_tok) if isinstance(out_tok, (int, float)) and not isinstance(out_tok, bool) and out_tok >= 0 else None,
        ratio=round(float(ratio), 2) if isinstance(ratio, (int, float)) and not isinstance(ratio, bool) and ratio > 0 else None,
        tool_name=f"knobs.{knob}",
        tuned_knobs=tuned,
        ts=ts_str,
        seq=seq,
    )


@dataclass(frozen=True)
class DriverTrip:
    """One auditable session/run trajectory of a driver operating Prism."""

    trip_id: str
    model: str
    agent: str
    visibility: str
    source: str
    started_at: str = ""
    ended_at: str = ""
    maneuvers: tuple[DriverManeuver, ...] = ()
    summary_metrics: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.visibility not in VISIBILITY_LEVELS:
            raise ValueError(f"Unknown visibility level: {self.visibility!r}")

    @property
    def prism_maneuvers(self) -> tuple[DriverManeuver, ...]:
        return tuple(m for m in self.maneuvers if m.is_prism)

    def encode_trip(
        self,
        *,
        prism_only: bool = False,
        rle: bool = True,
        include_telemetry: bool = False,
        max_steps: int = 64,
        preserve_brakes: bool = True,
    ) -> str:
        return encode_trip(
            self,
            prism_only=prism_only,
            rle=rle,
            include_telemetry=include_telemetry,
            max_steps=max_steps,
            preserve_brakes=preserve_brakes,
        )

    def detect_idioms(self) -> dict[str, int]:
        return detect_trip_idioms(self.maneuvers)

    def to_dict(self) -> dict[str, Any]:
        return {
            "trip_id": self.trip_id,
            "model": self.model,
            "agent": self.agent,
            "visibility": self.visibility,
            "source": self.source,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "maneuver_count": len(self.maneuvers),
            "prism_maneuver_count": len(self.prism_maneuvers),
            "pdn_trip": self.encode_trip(prism_only=False, rle=True),
            "pdn_prism_trip": self.encode_trip(prism_only=True, rle=True),
            "idioms": self.detect_idioms(),
            "summary_metrics": dict(self.summary_metrics),
        }


def encode_trip(
    trip: DriverTrip,
    *,
    prism_only: bool = False,
    rle: bool = True,
    include_telemetry: bool = False,
    max_steps: int = 64,
    preserve_brakes: bool = True,
) -> str:
    """Encode a `DriverTrip` as a compact `PDN/1[model=... vis=... | ...]` sentence.

    When `preserve_brakes=True` (default — Anti-"Moderna Trap" guard), truncating a long
    trip to `max_steps` auto-pins any middle ambush-stop / brake maneuvers (`->deny`, `->err`,
    `->stale`, `->trunc`, `->miss`, `!large`, `!full`, `!blind`) in chronological order so
    compression never silently deletes emergency brakes from the audit record.
    """
    seq = [m for m in trip.maneuvers if (not prism_only or m.is_prism)]
    model_tok = re.sub(r"[^A-Za-z0-9_.:-]+", "_", trip.model.strip() or "unknown")
    hdr = f"model={model_tok} vis={trip.visibility}"
    if not seq:
        return f"{PDN_VERSION}[{hdr} | EMPTY]"

    # Pair each rendered token with its brake metadata so middle-truncation preserves brakes
    step_items: list[tuple[str, bool, int]] = []
    if rle:
        i = 0
        while i < len(seq):
            cur_s = seq[i].encode(include_telemetry=include_telemetry)
            cur_b = seq[i].is_brake
            cur_p = seq[i].brake_priority
            run = 1
            while i + run < len(seq) and seq[i + run].encode(include_telemetry=include_telemetry) == cur_s:
                run += 1
            step_items.append((f"{cur_s}×{run}" if run > 1 else cur_s, cur_b, cur_p))
            i += run
    else:
        for m in seq:
            step_items.append((m.encode(include_telemetry=include_telemetry), m.is_brake, m.brake_priority))

    if max_steps > 0 and len(step_items) > max_steps:
        head = max(1, max_steps // 2)
        tail = max(1, max_steps - head - 1)
        tail_start = len(step_items) - tail
        mid_brakes = [idx for idx in range(head, tail_start) if step_items[idx][1]]

        if preserve_brakes and mid_brakes:
            brake_cap = max(8, max_steps // 2)
            if len(mid_brakes) > brake_cap:
                # Prioritize highest-severity brakes (deny > err/stale/override > blind/trunc/miss)
                ranked = sorted(mid_brakes, key=lambda idx: (-step_items[idx][2], idx))
                mid_brakes = sorted(ranked[:brake_cap])

            out_tokens: list[str] = [it[0] for it in step_items[:head]]
            cursor = head
            for bi in mid_brakes:
                if bi > cursor:
                    out_tokens.append(f"...+{bi - cursor}...")
                out_tokens.append(step_items[bi][0])
                cursor = bi + 1
            if tail_start > cursor:
                out_tokens.append(f"...+{tail_start - cursor}...")
            out_tokens.extend(it[0] for it in step_items[tail_start:])
        else:
            omitted = tail_start - head
            out_tokens = (
                [it[0] for it in step_items[:head]]
                + [f"...+{omitted}..."]
                + [it[0] for it in step_items[tail_start:]]
            )
    else:
        out_tokens = [it[0] for it in step_items]

    return f"{PDN_VERSION}[{hdr} | {' -> '.join(out_tokens)}]"


def brake_survival_check(
    trip: DriverTrip,
    encoded_trip: str,
    *,
    prism_only: bool = False,
) -> dict[str, Any]:
    """Verify what fraction of raw ambush-stop/brake maneuvers survived trip compression."""
    raw_seq = [m for m in trip.maneuvers if (not prism_only or m.is_prism)]
    raw_brakes = Counter(m.core_signature() for m in raw_seq if m.is_brake)
    parsed = parse_trip(encoded_trip)
    kept_brakes = Counter(m.core_signature() for m in parsed["maneuvers"] if m.is_brake)

    total_raw = sum(raw_brakes.values())
    survived = sum(min(cnt, kept_brakes.get(sig, 0)) for sig, cnt in raw_brakes.items())
    dropped = sorted(sig for sig, cnt in raw_brakes.items() if kept_brakes.get(sig, 0) < cnt)
    pct = 100.0 if total_raw == 0 else round(100.0 * survived / total_raw, 1)
    return {
        "ok": (survived == total_raw),
        "raw_brakes": total_raw,
        "survived_brakes": survived,
        "survival_pct": pct,
        "dropped_brakes": dropped,
    }


def parse_trip(text: str) -> dict[str, Any]:
    """Parse a `PDN/1[... | ...]` trip sentence back into metadata and `DriverManeuver`s."""
    s = str(text or "").strip()
    m = _TRIP_RE.match(s)
    if not m:
        raise ValueError(f"Invalid PDN/1 trip syntax: {text!r}")

    meta: dict[str, str] = {}
    for kv in m.group("hdr").strip().split():
        if "=" in kv:
            k, v = kv.split("=", 1)
            meta[k.strip()] = v.strip()

    body = m.group("body").strip()
    maneuvers: list[DriverManeuver] = []
    truncated = False
    if body and body != "EMPTY":
        # Split on step arrows ` -> ` (not intra-maneuver `->outcome`!)
        for raw_step in body.split(" -> "):
            step = raw_step.strip()
            if not step:
                continue
            if step.startswith("...+") and step.endswith("..."):
                truncated = True
                continue
            count = 1
            rm = _RLE_STEP_RE.match(step)
            if rm:
                step_expr = rm.group("expr").strip()
                count = max(1, int(rm.group("count")))
            else:
                step_expr = step
            parsed = parse_maneuver(step_expr)
            for _ in range(count):
                maneuvers.append(parsed)

    return {
        "version": PDN_VERSION,
        "meta": meta,
        "maneuvers": tuple(maneuvers),
        "truncated": truncated,
    }


def detect_trip_idioms(maneuvers: Sequence[DriverManeuver]) -> dict[str, int]:
    """Detect canonical behavioral driving idioms across an ordered maneuver sequence."""
    counts: Counter[str] = Counter()
    seen_map = False
    seen_prism = False
    seen_dsc_before_prism = False
    ses_started = False
    edt_n = 0
    wrt_n = 0

    for mv in maneuvers:
        if mv.verb == "DSC" and not seen_prism:
            seen_dsc_before_prism = True
        if mv.is_prism:
            if not seen_prism and seen_dsc_before_prism:
                counts["DISCOVERY_RITUAL"] += 1
            seen_prism = True
            if mv.is_tuned:
                counts["KNOB_TUNER"] += 1
            else:
                counts["DEFAULT_CRUISER"] += 1
            if mv.file_count >= 2:
                counts["MULTI_FILE_BATCH"] += 1
            if mv.outcome == "deny":
                counts["BOUNDARY_PROBE"] += 1
            if mv.is_override:
                counts["GUARD_OVERRIDE"] += 1

        if mv.verb in MAP_VERBS:
            seen_map = True

        if mv.verb == "HYD":
            if mv.is_blind or not seen_map:
                counts["BLIND_HYDRATE"] += 1
            else:
                counts["MAP_THEN_HYDRATE"] += 1
            if "#evt" in mv.modifiers or "#mix" in mv.modifiers:
                counts["SYMBOL_PRECISION"] += 1
            if "#ln" in mv.modifiers or "#mix" in mv.modifiers:
                counts["LINE_SLICING"] += 1
            if "#const" in mv.modifiers:
                counts["CONST_PULL"] += 1

        elif mv.verb == "SES":
            if "@start" in mv.modifiers:
                ses_started = True
            elif "@delta" in mv.modifiers and ses_started:
                counts["KV_CRUISE"] += 1
            if "#hyd" in mv.modifiers:
                counts["SYMBOL_PRECISION"] += 1

        elif mv.verb == "PKT":
            if any(mod.startswith("@") and mod != "@skeleton" for mod in mv.modifiers) or "+sc" in mv.modifiers:
                counts["DSP_GEAR_SHIFT"] += 1

        elif mv.verb == "SKL":
            if "+sc" in mv.modifiers or "+eq" in mv.modifiers:
                counts["DSP_GEAR_SHIFT"] += 1

        elif mv.verb == "RD":
            if mv.is_bypass:
                counts["PRISM_BYPASS"] += 1

        elif mv.verb == "EDT":
            edt_n += 1
        elif mv.verb == "WRT":
            wrt_n += 1

    if edt_n + wrt_n >= 2:
        if edt_n > wrt_n:
            counts["SURGICAL_EDITOR"] += 1
        elif wrt_n > edt_n:
            counts["WHOLE_FILE_WRITER"] += 1

    return dict(sorted(counts.items()))


def explain_maneuver(expr: str | DriverManeuver) -> str:
    """Produce a concise, auditable English gloss of any `PDN/1` maneuver."""
    mv = expr if isinstance(expr, DriverManeuver) else parse_maneuver(expr)
    parts: list[str] = [f"{mv.verb} ({VERB_DESCRIPTIONS.get(mv.verb, mv.verb)})"]
    mod_notes: list[str] = []
    for mod in mv.modifiers:
        if mod.startswith("f") and mod[1:].isdigit():
            n = int(mod[1:])
            mod_notes.append("inline text" if n == 0 else f"{n} file{'s' if n != 1 else ''}")
        elif mod.startswith("@"):
            mod_notes.append(f"mode={mod[1:]}")
        elif mod == "#evt":
            mod_notes.append("symbol event_ids")
        elif mod == "#ln":
            mod_notes.append("raw line ranges")
        elif mod == "#mix":
            mod_notes.append("mixed event_ids + line ranges")
        elif mod == "#const":
            mod_notes.append("include_constants")
        elif mod == "#hyd":
            mod_notes.append("session hydrate_ids")
        elif mod == "#cue":
            mod_notes.append("focus_cue_ids")
        elif mod == "#note":
            mod_notes.append("delta note")
        elif mod == "#d2":
            mod_notes.append("depth=2")
        elif mod == "#cls":
            mod_notes.append("closure=True")
        elif mod == "#path":
            mod_notes.append("log file path")
        elif mod == "#text":
            mod_notes.append("inline log text")
        elif mod == "+task":
            mod_notes.append("task-grounded")
        elif mod == "+sc":
            mod_notes.append("sidechain-focused")
        elif mod == "+eq":
            mod_notes.append("custom 12-band EQ")
        elif mod == "+pi":
            mod_notes.append("position-independent")
        elif mod.startswith("+pt"):
            mod_notes.append(f"passthrough_below={mod[3:]}")
        elif mod.startswith("b") and mod[1:].isdigit():
            mod_notes.append(f"budget={mod[1:]}t")
        elif mod.startswith("k") and mod[1:].isdigit():
            mod_notes.append(f"motif_k={mod[1:]}")
        elif mod.startswith("n") and mod[1:].isdigit():
            mod_notes.append(f"top_n={mod[1:]}")
        elif mod == "!large":
            mod_notes.append("OVERRIDE allow_large")
        elif mod == "!full":
            mod_notes.append("OVERRIDE include_full_prompt")
        elif mod == "!blind":
            mod_notes.append("BLIND (no prior Prism map)")
        elif mod == "!bypass":
            mod_notes.append("BYPASS (raw read without Prism map)")
        else:
            mod_notes.append(mod)
    if mod_notes:
        parts.append("choices=[" + ", ".join(mod_notes) + "]")
    parts.append(f"outcome={mv.outcome} ({OUTCOME_DESCRIPTIONS.get(mv.outcome, mv.outcome)})")
    tel: list[str] = []
    if mv.raw_tokens is not None and mv.out_tokens is not None:
        tel.append(f"{mv.raw_tokens:,}->{mv.out_tokens:,} tok")
    elif mv.out_tokens is not None:
        tel.append(f"{mv.out_tokens:,} tok")
    if mv.ratio is not None:
        tel.append(f"{mv.ratio:.2f}x")
    if mv.elapsed_ms is not None:
        tel.append(f"{mv.elapsed_ms}ms")
    if tel:
        parts.append("telemetry=(" + ", ".join(tel) + ")")
    return " | ".join(parts)
