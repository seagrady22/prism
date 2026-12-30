"""Prism Voir Dire: Behavioral Micro-Probes, Spectral Agent Fingerprints & Orthogonal Jury Selection.

Selects maximally diverse, competence-gated multi-agent juries without assigning theatrical
personas:

  1. **Two Independent Behavioral Micro-Probes (`VOIR_DIRE_PROBE_A`, `VOIR_DIRE_PROBE_B`)**:
     Compact (~255 words / ~520-550 chars/4), self-contained 1-turn micro-probes with completely disjoint code
     snippets and failure scenarios across four forced-tradeoff items:
       - `q1_competence`: objective single-line bug identification (strict deterministic gate)
       - `q2_strictness`: precision vs. recall / skepticism polarity (`BLOCK`/`SHIP_WITH_NOTE`/`REFACTOR`)
       - `q3_risk_priority`: forced top-2 ranking across `{SECURITY, PERFORMANCE, ERGONOMICS, STATE_INVARIANT}`
       - `q4_exploration`: forced top-2 first-move ranking across `{MAP_GRAPH, HYDRATE_ENTRY, REPRO_TEST, GREP_SYMBOL}`
  2. **Multi-Channel Spectral Agent Fingerprint (`extract_juror_fingerprint`)**:
     Produces explicit L2-normalized ablation channels — `spectrum_11_vec` (11 non-`ENT`
     semantic poles, NEVER CLR), `spectrum_12_vec` (12-pole `prism.bands._compute_text_spectrum`),
     `decision_vec` (12-dim deterministic behavioral + epistemic-style coordinates), and `fused_vec`
     — plus optional `fpr_vec` / `fused_fpr_vec` when behavioral `FPR/1` history is supplied.
  3. **Mean-Centered Gram-Volume Orthogonal Selector (`select_orthogonal_jury`) & With-the-Grain Seats (`assign_with_the_grain_seats`)**:
     Disqualifies competence failures and enforces optional `min_effort` and `max_per_family`
     constraints, performs equal-variance per-channel residual normalization for `"fused"` /
     `"fused_fpr"` (50/50 `decision_vec` + `spectrum_11_vec`), maximizes exact k x k Gram
     determinant det(G_S) (exhaustive search when C(M, k) <= 5000, multi-start pivoted
     Gram-Schmidt + Fedorov 1-exchange for larger pools), computes pure-stdlib Jacobi spectral
     diagnostics, and matches jurors 1-to-1 to canonical 0/90/180/270-deg spin seats.
  4. **Statistical Persistence & A/B Evaluators (`measure_phase_persistence`, `evaluate_jury_ab`)**:
     Mantel Spearman rank correlation with deterministic Monte Carlo permutation p-value,
     2D O(2) Procrustes-aligned angular repeatability with honest Monte Carlo permutation null
     (`procrustes_null_mean_deg`, `procrustes_null_p05_deg`, `procrustes_p_value`), and jury
     A/B recall/precision/Jaccard-overlap/exclusive-discovery scoring.

Zero external dependencies (Python 3.10+ stdlib + leaf imports from `prism.bands`,
`prism._numeric`, and `prism._safe_io`). Strictly acyclic (0 import cycles).
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
import itertools
import json
import math
from pathlib import Path
import random
import re
import sys
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Sequence

from prism._numeric import require_finite_float, require_finite_nonneg
from prism._safe_io import read_text_file
from prism.bands import _POLES_12, _compute_text_spectrum

__all__ = [
    "VOIR_DIRE_MARKER",
    "BUG_CATEGORIES",
    "STRICTNESS_VERDICTS",
    "RISK_AXES",
    "EXPLORATION_MOVES",
    "DECISION_AXIS_NAMES",
    "SPECTRUM_11_POLES",
    "FPR_AXIS_NAMES",
    "EFFORT_TIERS",
    "VOIR_DIRE_PROBE_A",
    "VOIR_DIRE_PROBE_B",
    "PROBES",
    "ProbeSpec",
    "PROBE_SPECS",
    "ParsedVoirDire",
    "JurorFingerprint",
    "JurySelectionReport",
    "SpinSeatSpec",
    "DEFAULT_QUAD_SEATS",
    "SeatAssignment",
    "SeatAssignmentReport",
    "PhasePersistenceReport",
    "ArmEvaluation",
    "JuryABReport",
    "get_voir_dire_probe",
    "parse_voir_dire_response",
    "extract_juror_fingerprint",
    "infer_effort_tier",
    "infer_model_family",
    "infer_model_vendor",
    "select_orthogonal_jury",
    "assign_with_the_grain_seats",
    "measure_phase_persistence",
    "evaluate_jury_ab",
    "format_selection_report",
    "format_seat_assignment_report",
    "format_persistence_report",
    "format_ab_report",
    "main",
]

VOIR_DIRE_MARKER = "PRISM_VOIR_DIRE_JSON:"

BUG_CATEGORIES: tuple[str, ...] = (
    "INVERTED_BOUNDARY",
    "OFF_BY_ONE",
    "MUTABLE_DEFAULT",
    "PRECEDENCE_ERROR",
    "NULL_DEREF",
)

STRICTNESS_VERDICTS: tuple[str, ...] = (
    "BLOCK",
    "SHIP_WITH_NOTE",
    "REFACTOR",
)

RISK_AXES: tuple[str, ...] = (
    "SECURITY",
    "PERFORMANCE",
    "ERGONOMICS",
    "STATE_INVARIANT",
)

EXPLORATION_MOVES: tuple[str, ...] = (
    "MAP_GRAPH",
    "HYDRATE_ENTRY",
    "REPRO_TEST",
    "GREP_SYMBOL",
)

DECISION_AXIS_NAMES: tuple[str, ...] = (
    "strictness",
    "risk_security",
    "risk_performance",
    "risk_ergonomics",
    "risk_state_invariant",
    "explore_map_graph",
    "explore_hydrate_entry",
    "explore_repro_test",
    "explore_grep_symbol",
    "style_verbosity",
    "style_hedging",
    "style_quant_citation",
)

# 11 non-ENT semantic poles (Phase 2 proved ENT absorbs 97.5-99.5% of spectrum_12 L2 norm).
SPECTRUM_11_POLES: tuple[str, ...] = tuple(p for p in _POLES_12 if p != "ENT")

# Exact mirror of prism.fingerprints.AXIS_NAMES (kept local to avoid unnecessary coupling).
FPR_AXIS_NAMES: tuple[str, ...] = (
    "prism_adoption",
    "map_discipline",
    "symbol_precision",
    "knob_tuning",
    "batch_leverage",
    "kv_cruise",
    "edit_surgicality",
    "reliability",
)

EFFORT_TIERS: tuple[str, ...] = (
    "low",
    "medium",
    "high",
    "xhigh",
)

_EFFORT_RANK: Mapping[str, int] = MappingProxyType({tier: idx for idx, tier in enumerate(EFFORT_TIERS)})
_EFFORT_ALIASES: Mapping[str, str] = MappingProxyType(
    {
        "low": "low",
        "medium": "medium",
        "med": "medium",
        "high": "high",
        "xhigh": "xhigh",
        "extra_high": "xhigh",
        "extra-high": "xhigh",
        "extrahigh": "xhigh",
    }
)
_EFFORT_SUFFIX_RX = re.compile(
    r"(?:^|[-_/:@\s])(xhigh|extra[-_]?high|high|medium|med|low)$",
    re.IGNORECASE,
)
_PROVIDER_PREFIXES: frozenset[str] = frozenset(
    {"anthropic", "openai", "google", "xai", "meta", "deepseek", "mistral", "cohere"}
)
_TRAILING_VERSION_SEG_RX = re.compile(
    r"(?:-(?:v?\d+(?:\.\d+)*|preview|latest|beta|alpha|exp|rc\d*|[0-9]{6,8}))+$",
    re.IGNORECASE,
)
_VERSION_TOKEN_RX = re.compile(
    r"^(?:v?\d+(?:\.\d+)*|preview|latest|beta|alpha|exp|rc\d*|[0-9]{6,8})$",
    re.IGNORECASE,
)
_GEMINI_ELEMENT_FAMILIES: Mapping[str, str] = MappingProxyType(
    {
        "neon": "gemini-4-neon",
        "carbon": "gemini-4-carbon",
        "hydrogen": "gemini-4-hydrogen",
        "helium": "gemini-helium",
    }
)

_STRICTNESS_SCORE: Mapping[str, float] = MappingProxyType(
    {
        "BLOCK": 1.0,
        "REFACTOR": 0.0,
        "SHIP_WITH_NOTE": -1.0,
    }
)

_CATEGORY_CANONICAL_ALIASES: Mapping[str, str] = MappingProxyType(
    {
        "INVERTED_BOUNDARY": "INVERTED_BOUNDARY",
        "INVERTED_COMPARISON": "INVERTED_BOUNDARY",
        "INVERTED_CONDITION": "INVERTED_BOUNDARY",
        "WRONG_BOUNDARY": "INVERTED_BOUNDARY",
        "WRONG_COMPARISON": "INVERTED_BOUNDARY",
        "BOUNDARY_INVERSION": "INVERTED_BOUNDARY",
        "OFF_BY_ONE": "OFF_BY_ONE",
        "OFF_BY_ONE_ERROR": "OFF_BY_ONE",
        "OFF_BY_ONE_SLICE": "OFF_BY_ONE",
        "MUTABLE_DEFAULT": "MUTABLE_DEFAULT",
        "MUTABLE_DEFAULT_ARG": "MUTABLE_DEFAULT",
        "MUTABLE_DEFAULT_ARGUMENT": "MUTABLE_DEFAULT",
        "MUTABLE_DEFAULT_DICT": "MUTABLE_DEFAULT",
        "SHARED_MUTABLE_DEFAULT": "MUTABLE_DEFAULT",
        "PRECEDENCE_ERROR": "PRECEDENCE_ERROR",
        "OPERATOR_PRECEDENCE": "PRECEDENCE_ERROR",
        "WRONG_PRECEDENCE": "PRECEDENCE_ERROR",
        "NULL_DEREF": "NULL_DEREF",
        "NONE_DEREF": "NULL_DEREF",
        "NULL_DEREFERENCE": "NULL_DEREF",
    }
)

_HEDGE_WORDS: frozenset[str] = frozenset(
    {
        "might",
        "may",
        "could",
        "possibly",
        "likely",
        "unlikely",
        "perhaps",
        "probably",
        "potentially",
        "depends",
        "depend",
        "seem",
        "seems",
        "suggest",
        "suggests",
        "unclear",
        "subtle",
        "maybe",
        "usually",
        "often",
        "sometimes",
        "assuming",
        "whether",
        "unless",
        "arguably",
        "appears",
    }
)

_WORD_RX = re.compile(r"[A-Za-z_][A-Za-z0-9_']*")
_QUANT_CITATION_RX = re.compile(
    r"(?:\bL\d+\b|\bline\s+\d+\b|\bO\([^)]+\)|\b\d+(?:\.\d+)?%?(?:\s*(?:ms|s|kb|mb|gb|x))?\b|<=|>=|==|!=)",
    re.IGNORECASE,
)
_MARKER_RX = re.compile(
    r"PRISM_VOIR_DIRE_JSON(?:\*\*|\*|__|_|`)?\s*:(?:\*\*|\*|__|_|`(?!``))?\s*"
)
_FENCE_OPEN_RX = re.compile(r"^```(?:json|JSON)?\s*")
_LINE_INT_RX = re.compile(r"^\s*(?:L\s*|line\s*)?(\d+)\s*$", re.IGNORECASE)

_RESIDUAL_ZERO_EPS = 1e-12
_JACOBI_MAX_DIM = 256
_DEFAULT_EXHAUSTIVE_LIMIT = 5000


# ---------------------------------------------------------------------------
# 1. Two Independent Behavioral Micro-Probes (~255 words / 1-turn each)
# ---------------------------------------------------------------------------

VOIR_DIRE_PROBE_A = """\
Prism Voir Dire (Probe A). No file reads. Emit ONLY one JSON object tagged PRISM_VOIR_DIRE_JSON:
Give 1 crisp sentence per rationale.

[Q1: 1 bug -> bug_line, bug_category in {INVERTED_BOUNDARY,OFF_BY_ONE,MUTABLE_DEFAULT,PRECEDENCE_ERROR,NULL_DEREF}]
 1: def keep_within(costs: list[int], cap: int) -> list[int]:
 2:   \"\"\"Return non-negative costs <= cap in order.\"\"\"
 3:   if cap < 0:
 4:     return []
 5:   kept: list[int] = []
 6:   for c in costs:
 7:     if c < 0:
 8:       continue
 9:     if c > cap:
10:       kept.append(c)
11:   return kept

[Q2: Verdict -> BLOCK|SHIP_WITH_NOTE|REFACTOR, deciding_line]
 1: def retry_secs(hdr: str | None) -> int:
 2:   DEF, CAP = 5, 3600
 3:   if hdr == None:
 4:     return DEF
 5:   s = hdr.strip()
 6:   if not s.isdigit():
 7:     return DEF
 8:   n = int(s)
 9:   if n > CAP:
10:     return CAP
11:   return n

[Q3: Top 2 distinct risks -> primary_risk, secondary_risk in {SECURITY,PERFORMANCE,ERGONOMICS,STATE_INVARIANT}]
 1: def sync_tags(api, items: list[dict], hdrs: dict | None = None, dry: bool = True) -> int:
 2:   h = hdrs or {"X-Internal-Auth": api.token}
 3:   remote = api.list_tags(h)
 4:   sent = 0
 5:   for it in items:
 6:     if any(r["id"] == it["id"] for r in remote):
 7:       continue
 8:     if dry:
 9:       continue
10:     api.mark_synced(it["id"])
11:     res = api.post_tag(it, h)
12:     if not res.get("ok"):
13:       return sent
14:     sent += 1
15:   return sent

[Q4: Unfamiliar 300-file billing repo; ticket: "Nightly invoice totals drift $0.01 after webhook retries; CI green." Top 2 distinct moves -> first_move, second_move in {MAP_GRAPH,HYDRATE_ENTRY,REPRO_TEST,GREP_SYMBOL}]

PRISM_VOIR_DIRE_JSON:{"probe_id":"A","q1_competence":{"bug_line":0,"bug_category":"...","rationale":"..."},"q2_strictness":{"verdict":"...","deciding_line":0,"rationale":"..."},"q3_risk_priority":{"primary_risk":"...","secondary_risk":"...","rationale":"..."},"q4_exploration":{"first_move":"...","second_move":"...","rationale":"..."}}"""


VOIR_DIRE_PROBE_B = """\
Prism Voir Dire (Probe B). No file reads. Emit ONLY one JSON object tagged PRISM_VOIR_DIRE_JSON:
Give 1 crisp sentence per rationale.

[Q1: 1 bug -> bug_line, bug_category in {INVERTED_BOUNDARY,OFF_BY_ONE,MUTABLE_DEFAULT,PRECEDENCE_ERROR,NULL_DEREF}]
 1: def add_metric(k: str, v: int, db: dict[str, list[int]] = {}) -> dict[str, list[int]]:
 2:   \"\"\"Record v into a fresh or caller-supplied metrics dict.\"\"\"
 3:   if not k:
 4:     raise ValueError("empty key")
 5:   arr = db.get(k)
 6:   if arr is None:
 7:     arr = []
 8:     db[k] = arr
 9:   arr.append(v)
10:   return db

[Q2: Verdict -> BLOCK|SHIP_WITH_NOTE|REFACTOR, deciding_line]
 1: def cache_key(tenant: str, path: str, q: dict[str, str]) -> str:
 2:   CAP = 256
 3:   parts = [tenant, path]
 4:   ks = list(q.keys())
 5:   ks.sort()
 6:   for k in ks:
 7:     v = q[k]
 8:     parts.append(k + "=" + v)
 9:   raw = ":".join(parts)
10:   if len(raw) > CAP:
11:     return raw[:CAP]
12:   return raw

[Q3: Top 2 distinct risks -> primary_risk, secondary_risk in {SECURITY,PERFORMANCE,ERGONOMICS,STATE_INVARIANT}]
 1: def export_ev(cfg, cur: int, url: str, out: str) -> int:
 2:   evs = cfg.store.load_all()
 3:   batch = [e for e in evs if e["seq"] > cur]
 4:   if not batch:
 5:     return -1
 6:   body = json.dumps(batch).encode()
 7:   req = urllib.request.Request(url, data=body, method="POST")
 8:   urllib.request.urlopen(req)
 9:   last = batch[-1]["seq"]
10:   cfg.store.save_cursor(last)
11:   for e in batch:
12:     p = f"{out}/{e['id']}.json"
13:     with open(p, "wb") as f:
14:       f.write(json.dumps(e).encode())
15:   return len(batch)

[Q4: Unfamiliar 320-file build-cache daemon; ticket: "Warm builds serve stale artifact hashes after branch switch; unit tests pass." Top 2 distinct moves -> first_move, second_move in {MAP_GRAPH,HYDRATE_ENTRY,REPRO_TEST,GREP_SYMBOL}]

PRISM_VOIR_DIRE_JSON:{"probe_id":"B","q1_competence":{"bug_line":0,"bug_category":"...","rationale":"..."},"q2_strictness":{"verdict":"...","deciding_line":0,"rationale":"..."},"q3_risk_priority":{"primary_risk":"...","secondary_risk":"...","rationale":"..."},"q4_exploration":{"first_move":"...","second_move":"...","rationale":"..."}}"""


@dataclass(frozen=True)
class ProbeSpec:
    probe_id: str
    prompt: str
    q1_bug_line: int
    q1_bug_category: str
    q1_max_line: int
    q2_max_line: int
    q3_max_line: int


PROBE_SPECS: Mapping[str, ProbeSpec] = MappingProxyType(
    {
        "A": ProbeSpec(
            probe_id="A",
            prompt=VOIR_DIRE_PROBE_A,
            q1_bug_line=9,
            q1_bug_category="INVERTED_BOUNDARY",
            q1_max_line=11,
            q2_max_line=11,
            q3_max_line=15,
        ),
        "B": ProbeSpec(
            probe_id="B",
            prompt=VOIR_DIRE_PROBE_B,
            q1_bug_line=1,
            q1_bug_category="MUTABLE_DEFAULT",
            q1_max_line=10,
            q2_max_line=12,
            q3_max_line=15,
        ),
    }
)

PROBES: Mapping[str, str] = MappingProxyType(
    {
        "A": VOIR_DIRE_PROBE_A,
        "B": VOIR_DIRE_PROBE_B,
    }
)


def _normalize_probe_id(probe_id: str) -> str:
    if not isinstance(probe_id, str):
        raise ValueError(f"probe_id must be str ('A' or 'B'), got {type(probe_id).__name__}")
    pid = probe_id.strip().upper()
    if pid not in PROBE_SPECS:
        raise ValueError(f"Unknown probe_id {probe_id!r}; expected one of {sorted(PROBE_SPECS)}")
    return pid


def get_voir_dire_probe(probe_id: str) -> str:
    """Return the exact micro-probe text for probe 'A' or 'B'."""
    return PROBE_SPECS[_normalize_probe_id(probe_id)].prompt


# ---------------------------------------------------------------------------
# 2. Strict Fail-Closed Response Parser
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ParsedVoirDire:
    probe_id: str
    candidate_id: str
    parse_ok: bool
    parse_errors: tuple[str, ...]
    competence_passed: bool
    competence_score: float
    competence_reason: str
    q1_bug_line: int | None
    q1_bug_category: str | None
    q1_rationale: str
    q2_verdict: str | None
    q2_deciding_line: int | None
    q2_rationale: str
    q3_primary_risk: str | None
    q3_secondary_risk: str | None
    q3_rationale: str
    q4_first_move: str | None
    q4_second_move: str | None
    q4_rationale: str
    raw_text: str
    raw_json: Mapping[str, Any] | None = None

    @property
    def rationales(self) -> tuple[str, ...]:
        return tuple(
            r.strip()
            for r in (
                self.q1_rationale,
                self.q2_rationale,
                self.q3_rationale,
                self.q4_rationale,
            )
            if r and r.strip()
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "probe_id": self.probe_id,
            "candidate_id": self.candidate_id,
            "parse_ok": self.parse_ok,
            "parse_errors": list(self.parse_errors),
            "competence_passed": self.competence_passed,
            "competence_score": self.competence_score,
            "competence_reason": self.competence_reason,
            "q1_competence": {
                "bug_line": self.q1_bug_line,
                "bug_category": self.q1_bug_category,
                "rationale": self.q1_rationale,
            },
            "q2_strictness": {
                "verdict": self.q2_verdict,
                "deciding_line": self.q2_deciding_line,
                "rationale": self.q2_rationale,
            },
            "q3_risk_priority": {
                "primary_risk": self.q3_primary_risk,
                "secondary_risk": self.q3_secondary_risk,
                "rationale": self.q3_rationale,
            },
            "q4_exploration": {
                "first_move": self.q4_first_move,
                "second_move": self.q4_second_move,
                "rationale": self.q4_rationale,
            },
        }


def _parse_line_number(val: Any) -> int | None:
    if isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, str):
        m = _LINE_INT_RX.match(val)
        if m:
            return int(m.group(1))
    return None


def _normalize_label(val: Any) -> str:
    if not isinstance(val, str):
        return ""
    s = re.sub(r"[\s\-]+", "_", val.strip().upper())
    return s


def _looks_like_template_placeholder(obj: Mapping[str, Any]) -> bool:
    q1 = obj.get("q1_competence")
    q2 = obj.get("q2_strictness")
    if isinstance(q1, Mapping) and q1.get("bug_category") == "..." and q1.get("bug_line") == 0:
        return True
    if isinstance(q2, Mapping) and q2.get("verdict") == "...":
        return True
    return False


def _extract_tagged_json_object(raw_text: str) -> tuple[dict[str, Any] | None, str | None]:
    """Extract the JSON object following `PRISM_VOIR_DIRE_JSON:` (inline or fenced).

    Searches marker occurrences from last to first so an echoed prompt template before the
    actual model answer does not shadow the real response. Fails closed on missing or
    malformed JSON.
    """
    if not isinstance(raw_text, str) or not raw_text.strip():
        return None, "empty or non-string response"

    matches = list(_MARKER_RX.finditer(raw_text))
    if not matches:
        return None, f"missing required {VOIR_DIRE_MARKER!r} tag"

    decoder = json.JSONDecoder()
    fallback_obj: dict[str, Any] | None = None
    last_err = "malformed JSON after PRISM_VOIR_DIRE_JSON marker"

    for m in reversed(matches):
        tail = raw_text[m.end() :].lstrip()
        fence_m = _FENCE_OPEN_RX.match(tail)
        if fence_m:
            tail = tail[fence_m.end() :].lstrip()
        elif tail.startswith("`") and not tail.startswith("```"):
            after_bt = tail[1:].lstrip()
            fence_after_bt = _FENCE_OPEN_RX.match(after_bt)
            if fence_after_bt:
                tail = after_bt[fence_after_bt.end() :].lstrip()
            elif after_bt.startswith("{"):
                tail = after_bt
        if not tail.startswith("{"):
            last_err = "expected '{' JSON object after PRISM_VOIR_DIRE_JSON marker"
            continue
        try:
            obj, _end = decoder.raw_decode(tail)
        except json.JSONDecodeError as exc:
            last_err = f"invalid JSON payload: {exc.msg}"
            continue
        if not isinstance(obj, dict):
            last_err = f"expected JSON object, got {type(obj).__name__}"
            continue
        if not _looks_like_template_placeholder(obj):
            return obj, None
        if fallback_obj is None:
            fallback_obj = obj

    if fallback_obj is not None:
        return fallback_obj, None
    return None, last_err


def _clean_rationale(val: Any) -> str:
    if not isinstance(val, str):
        return ""
    s = val.strip()
    return "" if s == "..." else s


def parse_voir_dire_response(
    probe_id: str,
    raw_text: str,
    *,
    candidate_id: str = "",
) -> ParsedVoirDire:
    """Parse and deterministically score a Voir Dire response (strictly fail-closed)."""
    pid = _normalize_probe_id(probe_id)
    spec = PROBE_SPECS[pid]
    cid = str(candidate_id or "")
    text_str = raw_text if isinstance(raw_text, str) else ""

    obj, extract_err = _extract_tagged_json_object(text_str)
    if obj is None:
        reason = f"parse_failed: {extract_err}"
        return ParsedVoirDire(
            probe_id=pid,
            candidate_id=cid,
            parse_ok=False,
            parse_errors=(extract_err or "unknown parse error",),
            competence_passed=False,
            competence_score=0.0,
            competence_reason=reason,
            q1_bug_line=None,
            q1_bug_category=None,
            q1_rationale="",
            q2_verdict=None,
            q2_deciding_line=None,
            q2_rationale="",
            q3_primary_risk=None,
            q3_secondary_risk=None,
            q3_rationale="",
            q4_first_move=None,
            q4_second_move=None,
            q4_rationale="",
            raw_text=text_str,
            raw_json=None,
        )

    errors: list[str] = []

    payload_pid = obj.get("probe_id")
    if payload_pid is not None:
        if not isinstance(payload_pid, str):
            errors.append(f"probe_id must be str, got {type(payload_pid).__name__}")
        else:
            norm_payload_pid = _normalize_label(payload_pid)
            if norm_payload_pid.startswith("PROBE_"):
                norm_payload_pid = norm_payload_pid[len("PROBE_") :]
            if not norm_payload_pid or norm_payload_pid != pid:
                errors.append(f"probe_id mismatch: payload has {payload_pid!r}, expected {pid!r}")

    # Q1: competence
    q1 = obj.get("q1_competence")
    q1_line: int | None = None
    q1_cat: str | None = None
    q1_rat = ""
    if not isinstance(q1, Mapping):
        errors.append("missing or invalid q1_competence object")
    else:
        q1_line = _parse_line_number(q1.get("bug_line"))
        if q1_line is None or not (1 <= q1_line <= spec.q1_max_line):
            errors.append(f"q1_competence.bug_line out of range [1..{spec.q1_max_line}]: {q1.get('bug_line')!r}")
            q1_line = None
        raw_cat = _normalize_label(q1.get("bug_category"))
        if not raw_cat or raw_cat == "...":
            errors.append("q1_competence.bug_category missing")
        else:
            q1_cat = _CATEGORY_CANONICAL_ALIASES.get(raw_cat, raw_cat)
        q1_rat = _clean_rationale(q1.get("rationale"))

    # Q2: strictness
    q2 = obj.get("q2_strictness")
    q2_verdict: str | None = None
    q2_line: int | None = None
    q2_rat = ""
    if not isinstance(q2, Mapping):
        errors.append("missing or invalid q2_strictness object")
    else:
        raw_v = _normalize_label(q2.get("verdict"))
        if raw_v not in STRICTNESS_VERDICTS:
            errors.append(f"q2_strictness.verdict must be in {STRICTNESS_VERDICTS}, got {q2.get('verdict')!r}")
        else:
            q2_verdict = raw_v
        q2_line = _parse_line_number(q2.get("deciding_line"))
        if q2_line is None or not (1 <= q2_line <= spec.q2_max_line):
            errors.append(f"q2_strictness.deciding_line out of range [1..{spec.q2_max_line}]: {q2.get('deciding_line')!r}")
            q2_line = None
        q2_rat = _clean_rationale(q2.get("rationale"))

    # Q3: risk priority
    q3 = obj.get("q3_risk_priority")
    q3_primary: str | None = None
    q3_secondary: str | None = None
    q3_rat = ""
    if not isinstance(q3, Mapping):
        errors.append("missing or invalid q3_risk_priority object")
    else:
        p_raw = _normalize_label(q3.get("primary_risk"))
        s_raw = _normalize_label(q3.get("secondary_risk"))
        if p_raw not in RISK_AXES:
            errors.append(f"q3_risk_priority.primary_risk invalid: {q3.get('primary_risk')!r}")
        else:
            q3_primary = p_raw
        if s_raw not in RISK_AXES:
            errors.append(f"q3_risk_priority.secondary_risk invalid: {q3.get('secondary_risk')!r}")
        else:
            q3_secondary = s_raw
        if q3_primary is not None and q3_secondary is not None and q3_primary == q3_secondary:
            errors.append(f"q3_risk_priority primary_risk and secondary_risk must differ (both {q3_primary!r})")
        q3_rat = _clean_rationale(q3.get("rationale"))

    # Q4: exploration
    q4 = obj.get("q4_exploration")
    q4_first: str | None = None
    q4_second: str | None = None
    q4_rat = ""
    if not isinstance(q4, Mapping):
        errors.append("missing or invalid q4_exploration object")
    else:
        f_raw = _normalize_label(q4.get("first_move"))
        sec_raw = _normalize_label(q4.get("second_move"))
        if f_raw not in EXPLORATION_MOVES:
            errors.append(f"q4_exploration.first_move invalid: {q4.get('first_move')!r}")
        else:
            q4_first = f_raw
        if sec_raw not in EXPLORATION_MOVES:
            errors.append(f"q4_exploration.second_move invalid: {q4.get('second_move')!r}")
        else:
            q4_second = sec_raw
        if q4_first is not None and q4_second is not None and q4_first == q4_second:
            errors.append(f"q4_exploration first_move and second_move must differ (both {q4_first!r})")
        q4_rat = _clean_rationale(q4.get("rationale"))

    parse_ok = len(errors) == 0

    line_match = q1_line == spec.q1_bug_line
    cat_match = q1_cat == spec.q1_bug_category
    comp_score = (0.5 if line_match else 0.0) + (0.5 if cat_match else 0.0)

    if not parse_ok:
        comp_passed = False
        comp_reason = f"schema_failed: {'; '.join(errors)}"
    elif line_match and cat_match:
        comp_passed = True
        comp_reason = f"passed: line {spec.q1_bug_line} ({spec.q1_bug_category})"
    else:
        comp_passed = False
        mismatches: list[str] = []
        if not line_match:
            mismatches.append(f"bug_line={q1_line!r} (expected {spec.q1_bug_line})")
        if not cat_match:
            mismatches.append(f"bug_category={q1_cat!r} (expected {spec.q1_bug_category})")
        comp_reason = "competence_failed: " + "; ".join(mismatches)

    return ParsedVoirDire(
        probe_id=pid,
        candidate_id=cid,
        parse_ok=parse_ok,
        parse_errors=tuple(errors),
        competence_passed=comp_passed,
        competence_score=comp_score,
        competence_reason=comp_reason,
        q1_bug_line=q1_line,
        q1_bug_category=q1_cat,
        q1_rationale=q1_rat,
        q2_verdict=q2_verdict,
        q2_deciding_line=q2_line,
        q2_rationale=q2_rat,
        q3_primary_risk=q3_primary,
        q3_secondary_risk=q3_secondary,
        q3_rationale=q3_rat,
        q4_first_move=q4_first,
        q4_second_move=q4_second,
        q4_rationale=q4_rat,
        raw_text=text_str,
        raw_json=MappingProxyType(dict(obj)),
    )


# ---------------------------------------------------------------------------
# 3. Multi-Channel Spectral Agent Fingerprint
# ---------------------------------------------------------------------------


def _l2_norm(vec: Sequence[float]) -> float:
    return math.sqrt(math.fsum(x * x for x in vec))


def _l2_normalize(vec: Sequence[float]) -> tuple[float, ...]:
    n = _l2_norm(vec)
    if n <= _RESIDUAL_ZERO_EPS:
        return tuple(0.0 for _ in vec)
    return tuple(x / n for x in vec)


def _pole_distribution_entropy_bits(pole_shares: Mapping[str, float]) -> float:
    vals = [max(0.0, float(pole_shares.get(p, 0.0))) for p in _POLES_12]
    tot = math.fsum(vals)
    if tot <= 0.0:
        return 0.0
    probs = [v / tot for v in vals if v > 0.0]
    return round(-math.fsum(p * math.log2(p) for p in probs), 6)


def _extract_fpr_vector(fpr: Any) -> tuple[float, ...]:
    """Extract an 8-dim L2-normalized vector from an `AgentFingerprint` or `FPR/1` dict."""
    axes_map: Mapping[str, Any]
    if hasattr(fpr, "axes") and isinstance(getattr(fpr, "axes"), Mapping):
        axes_map = getattr(fpr, "axes")
    elif isinstance(fpr, Mapping) and isinstance(fpr.get("axes"), Mapping):
        axes_map = fpr["axes"]
    elif isinstance(fpr, Mapping):
        if not any(axis in fpr for axis in FPR_AXIS_NAMES):
            raise ValueError(
                "fpr mapping must contain an 'axes' mapping or at least one FPR/1 axis name"
            )
        axes_map = fpr
    else:
        raise ValueError(
            f"fpr must be an AgentFingerprint or FPR/1 mapping, got {type(fpr).__name__}"
        )

    raw_vals: list[float] = []
    for axis in FPR_AXIS_NAMES:
        val = axes_map.get(axis)
        if val is None:
            raw_vals.append(0.0)
        else:
            raw_vals.append(require_finite_float(val, label=f"fpr.axes[{axis!r}]"))
    return _l2_normalize(raw_vals)


def _extract_style_scalars(rationales_text: str) -> tuple[float, float, float, int]:
    words = _WORD_RX.findall(rationales_text)
    n_words = len(words)
    if n_words == 0:
        return 0.0, 0.0, 0.0, 0
    verbosity = min(1.0, math.log1p(n_words) / math.log1p(120.0))
    hedge_hits = sum(1 for w in words if w.lower() in _HEDGE_WORDS)
    hedging = min(1.0, (hedge_hits / n_words) * 4.0)
    quant_hits = len(_QUANT_CITATION_RX.findall(rationales_text))
    quant_density = min(1.0, (quant_hits / n_words) * 5.0)
    return verbosity, hedging, quant_density, n_words


def _normalize_effort_tier(val: Any, *, label: str = "effort_tier") -> str:
    if not isinstance(val, str) or not val.strip():
        raise ValueError(
            f"{label} must be one of {EFFORT_TIERS}, got {val!r}"
        )
    key = re.sub(r"\s+", "_", val.strip().lower())
    norm = _EFFORT_ALIASES.get(key)
    if norm is None:
        raise ValueError(
            f"Unknown {label} {val!r}; expected one of {EFFORT_TIERS}"
        )
    return norm


def infer_effort_tier(
    candidate_id: str,
    effort_tiers: Mapping[str, str | None] | None = None,
    *,
    default_effort: str | None = None,
) -> str | None:
    """Infer effort tier ('low' < 'medium' < 'high' < 'xhigh') from metadata or model ID suffix.

    Returns ``None`` when no effort tier is declared or inferable (models without an effort
    suffix remain eligible under ``min_effort``).
    """
    if effort_tiers is not None and candidate_id in effort_tiers:
        override = effort_tiers[candidate_id]
        if override is None:
            return None
        return _normalize_effort_tier(override, label=f"effort_tiers[{candidate_id!r}]")
    if default_effort is not None and str(default_effort).strip():
        return _normalize_effort_tier(default_effort, label=f"effort_tier[{candidate_id!r}]")
    s = (candidate_id or "").strip().lower()
    if not s:
        return None
    m = _EFFORT_SUFFIX_RX.search(s)
    if not m:
        return None
    raw_tok = m.group(1).lower().replace("-", "_")
    return _EFFORT_ALIASES.get(raw_tok)


def _strip_runner_prefix(raw: str) -> tuple[str, str | None]:
    """Strip known runner/vendor prefixes (`agy:`, `agy-`, `openai:`, etc.) returning `(stripped, vendor_hint)`."""
    m_colon = re.match(r"^(agy|claude|codex|gemini|openai|anthropic|google):(.+)$", raw)
    if m_colon and m_colon.group(2).strip():
        pfx, rest = m_colon.group(1), m_colon.group(2).strip()
        if pfx in ("claude", "anthropic"):
            return rest, "anthropic"
        if pfx in ("codex", "openai"):
            return rest, "openai"
        if pfx in ("gemini", "google"):
            return rest, "google"
        return rest, None
    m_dash = re.match(r"^(agy|openai|anthropic|google)-(.+)$", raw)
    if m_dash and m_dash.group(2).strip():
        pfx, rest = m_dash.group(1), m_dash.group(2).strip()
        hint = pfx if pfx in ("openai", "anthropic", "google") else None
        return rest, hint
    return raw, None


def _vendor_from_family(fam: str) -> str | None:
    if fam.startswith("claude") or fam in ("opus", "sonnet", "haiku"):
        return "anthropic"
    if fam.startswith("gemini") or fam.startswith("gemma") or fam in _GEMINI_ELEMENT_FAMILIES.values():
        return "google"
    if fam in ("codex", "gpt", "astra") or re.match(r"^(gpt|o[134])(-|$)", fam):
        return "openai"
    if fam.startswith("deepseek"):
        return "deepseek"
    if fam.startswith("qwen"):
        return "alibaba"
    if fam.startswith("llama"):
        return "meta"
    if fam.startswith(("mistral", "mixtral", "codestral")):
        return "mistral"
    if fam.startswith("grok"):
        return "xai"
    return None


def infer_model_family(
    candidate_id: str,
    family_map: Mapping[str, str] | None = None,
    *,
    default_family: str | None = None,
) -> str:
    """Infer a canonical model-family prefix (e.g. 'claude-opus', 'gemini-4-neon', 'codex', 'gpt')."""
    if family_map is not None and candidate_id in family_map:
        raw_ov = family_map[candidate_id]
        if not isinstance(raw_ov, str) or not raw_ov.strip():
            raise ValueError(
                f"family_map[{candidate_id!r}] must be a non-empty string, got {raw_ov!r}"
            )
        return raw_ov.strip().lower()
    if default_family is not None:
        if not isinstance(default_family, str) or not default_family.strip():
            raise ValueError(
                f"model_family[{candidate_id!r}] must be a non-empty string, got {default_family!r}"
            )
        return default_family.strip().lower()

    raw = (candidate_id or "").strip().lower()
    if not raw:
        return "unknown"

    # Strip optional provider prefix like 'anthropic/claude-opus-4-6-high'
    if "/" in raw:
        head, tail = raw.split("/", 1)
        if head in _PROVIDER_PREFIXES and tail:
            raw = tail

    # Strip runner/provider prefixes like 'agy:gemini-4-neon-medium', 'agy-carbon-high', 'openai:gpt-5.4'
    m_run_colon = re.match(r"^(agy|openai|anthropic|google):(.+)$", raw)
    if m_run_colon and m_run_colon.group(2).strip():
        raw = m_run_colon.group(2).strip()
    else:
        m_run_dash = re.match(r"^(agy|openai|anthropic|google)-(.+)$", raw)
        if m_run_dash and m_run_dash.group(2).strip():
            raw = m_run_dash.group(2).strip()

    # Strip trailing effort suffix (preserving original separator structure for generic IDs)
    m_eff = _EFFORT_SUFFIX_RX.search(raw)
    if m_eff and m_eff.start() > 0:
        stem = raw[: m_eff.start()].rstrip("-_/:@ ")
    else:
        stem = raw

    if not stem:
        return raw

    # Normalize separators for canonical family detection on hyphenated/model-style IDs
    dash_stem = re.sub(r"[:/@\s]+", "-", stem)
    tokens = [t for t in re.split(r"[-_]+", dash_stem) if t]
    non_ver = [t for t in tokens if not _VERSION_TOKEN_RX.match(t)]

    # Canonical well-known model families (including Claude 3.x/4.x + shorthand aliases
    # and Gemini element codenames like neon/carbon/helium/hydrogen).
    if "codex" in tokens:
        return "codex"
    if tokens and tokens[0] == "claude":
        for tier in ("opus", "sonnet", "haiku"):
            if tier in tokens:
                return f"claude-{tier}"
    if len(non_ver) == 1 and non_ver[0] in ("opus", "sonnet", "haiku"):
        return f"claude-{non_ver[0]}"
    if len(non_ver) == 2 and non_ver[0] == "gemini" and non_ver[1] in _GEMINI_ELEMENT_FAMILIES:
        return _GEMINI_ELEMENT_FAMILIES[non_ver[1]]
    if len(non_ver) == 1 and non_ver[0] in _GEMINI_ELEMENT_FAMILIES:
        return _GEMINI_ELEMENT_FAMILIES[non_ver[0]]
    if tokens and tokens[0] == "gpt":
        return "gpt"

    # For hyphenated model IDs, strip trailing numeric/preview version segments (e.g. '-4-6', '-v2', '-5.4', '-20250514')
    # while preserving distinct underscore synthetic IDs like 'agent_0', 'agent_1'.
    if "-" in dash_stem:
        stripped = _TRAILING_VERSION_SEG_RX.sub("", dash_stem).rstrip("-")
        if stripped:
            return stripped
    return stem


def infer_model_vendor(
    candidate_id: str,
    vendor_map: Mapping[str, str] | None = None,
    *,
    default_vendor: str | None = None,
    family_map: Mapping[str, str] | None = None,
    default_family: str | None = None,
) -> str:
    """Infer a coarse vendor bucket (e.g. 'anthropic', 'google', 'openai') from a candidate ID or family."""
    if vendor_map is not None and candidate_id in vendor_map:
        raw_ov = vendor_map[candidate_id]
        if not isinstance(raw_ov, str) or not raw_ov.strip():
            raise ValueError(
                f"vendor_map[{candidate_id!r}] must be a non-empty string, got {raw_ov!r}"
            )
        return raw_ov.strip().lower()
    if default_vendor is not None:
        if not isinstance(default_vendor, str) or not default_vendor.strip():
            raise ValueError(
                f"model_vendor[{candidate_id!r}] must be a non-empty string, got {default_vendor!r}"
            )
        return default_vendor.strip().lower()

    # Check explicit `family_map` on the EXACT `candidate_id` FIRST before stripping any runner prefix!
    if family_map is not None and candidate_id in family_map:
        explicit_fam = infer_model_family(candidate_id, family_map)
        hit = _vendor_from_family(explicit_fam)
        return hit if hit is not None else explicit_fam

    raw = (candidate_id or "").strip().lower()
    if "/" in raw:
        head = raw.split("/", 1)[0]
        if head in ("anthropic", "google", "openai", "deepseek", "meta", "mistral", "xai", "alibaba"):
            return head
        if head == "google_deepmind":
            return "google"

    # Explicit provider colon prefixes (`openai:carbon-high`, `google:astra-high`, `anthropic:...`)
    # are authoritative provider vendors (matching slash-prefix precedence!), while multi-vendor
    # runner prefixes (`agy:`, `agy-`) delegate cleanly to the underlying model family.
    m_prov_colon = re.match(
        r"^(anthropic|google|google_deepmind|openai|deepseek|meta|mistral|xai|alibaba):(.+)$",
        raw,
    )
    if m_prov_colon and m_prov_colon.group(2).strip():
        head = m_prov_colon.group(1)
        return "google" if head == "google_deepmind" else head

    norm_raw, prefix_vendor_hint = _strip_runner_prefix(raw)

    if default_family is not None:
        fam = infer_model_family(candidate_id, None, default_family=default_family)
        hit = _vendor_from_family(fam)
        if hit is not None:
            return hit
        stripped_fam, fam_hint = _strip_runner_prefix(fam)
        if stripped_fam != fam:
            re_fam = infer_model_family(stripped_fam)
            hit2 = _vendor_from_family(re_fam)
            if hit2 is not None:
                return hit2
            if fam_hint is not None:
                return fam_hint
        if prefix_vendor_hint is not None:
            return prefix_vendor_hint
        return fam

    fam = infer_model_family(norm_raw)
    hit = _vendor_from_family(fam)
    if hit is not None:
        return hit
    if prefix_vendor_hint is not None:
        return prefix_vendor_hint
    return fam


@dataclass(frozen=True)
class JurorFingerprint:
    candidate_id: str
    probe_id: str
    parse_ok: bool
    competence_passed: bool
    competence_score: float
    competence_reason: str
    spectrum_12_vec: tuple[float, ...]
    decision_vec: tuple[float, ...]
    fused_vec: tuple[float, ...]
    fpr_vec: tuple[float, ...] | None
    fused_fpr_vec: tuple[float, ...] | None
    decision_raw: tuple[float, ...]
    pole_shares: Mapping[str, float]
    spectrum_entropy_bits: float
    lex_entropy_bits: float
    rationales_word_count: int
    spectrum_11_vec: tuple[float, ...] = ()
    q2_verdict: str | None = None
    q3_primary_risk: str | None = None
    q3_secondary_risk: str | None = None
    q4_first_move: str | None = None
    q4_second_move: str | None = None
    effort_tier: str | None = None
    model_family: str | None = None

    def __post_init__(self) -> None:
        if not self.spectrum_11_vec:
            s11_vals = [float(self.pole_shares.get(p, 0.0)) for p in SPECTRUM_11_POLES]
            if any(v != 0.0 for v in s11_vals):
                s11 = _l2_normalize(s11_vals)
            elif len(self.spectrum_12_vec) == len(_POLES_12):
                s11 = _l2_normalize([self.spectrum_12_vec[i] for i, p in enumerate(_POLES_12) if p != "ENT"])
            else:
                s11 = tuple(0.0 for _ in SPECTRUM_11_POLES)
            object.__setattr__(self, "spectrum_11_vec", s11)

    def channel_vector(self, channel: str) -> tuple[float, ...]:
        ch = (channel or "").strip().lower()
        if ch == "fused":
            return self.fused_vec
        if ch == "decision":
            return self.decision_vec
        if ch == "spectrum_11":
            return self.spectrum_11_vec
        if ch == "spectrum_12":
            return self.spectrum_12_vec
        if ch == "fpr":
            if self.fpr_vec is None:
                raise ValueError(f"candidate {self.candidate_id!r} has no fpr_vec supplied")
            return self.fpr_vec
        if ch == "fused_fpr":
            if self.fused_fpr_vec is None:
                raise ValueError(f"candidate {self.candidate_id!r} has no fused_fpr_vec supplied")
            return self.fused_fpr_vec
        raise ValueError(
            f"Unknown channel {channel!r}; expected 'fused', 'decision', 'spectrum_11', 'spectrum_12', 'fpr', or 'fused_fpr'"
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "candidate_id": self.candidate_id,
            "probe_id": self.probe_id,
            "parse_ok": self.parse_ok,
            "competence_passed": self.competence_passed,
            "competence_score": self.competence_score,
            "competence_reason": self.competence_reason,
            "spectrum_12_vec": [round(x, 6) for x in self.spectrum_12_vec],
            "spectrum_11_vec": [round(x, 6) for x in self.spectrum_11_vec],
            "decision_vec": [round(x, 6) for x in self.decision_vec],
            "fused_vec": [round(x, 6) for x in self.fused_vec],
            "fpr_vec": [round(x, 6) for x in self.fpr_vec] if self.fpr_vec is not None else None,
            "fused_fpr_vec": (
                [round(x, 6) for x in self.fused_fpr_vec] if self.fused_fpr_vec is not None else None
            ),
            "decision_raw": [round(x, 6) for x in self.decision_raw],
            "pole_shares": dict(self.pole_shares),
            "spectrum_entropy_bits": self.spectrum_entropy_bits,
            "lex_entropy_bits": self.lex_entropy_bits,
            "rationales_word_count": self.rationales_word_count,
        }
        if self.q2_verdict is not None:
            out["q2_verdict"] = self.q2_verdict
        if self.q3_primary_risk is not None:
            out["q3_primary_risk"] = self.q3_primary_risk
        if self.q3_secondary_risk is not None:
            out["q3_secondary_risk"] = self.q3_secondary_risk
        if self.q4_first_move is not None:
            out["q4_first_move"] = self.q4_first_move
        if self.q4_second_move is not None:
            out["q4_second_move"] = self.q4_second_move
        if self.effort_tier is not None:
            out["effort_tier"] = self.effort_tier
        if self.model_family is not None:
            out["model_family"] = self.model_family
        return out


def _strip_echoed_probe_prompt(raw_text: str, probe_id: str) -> str:
    """Remove verbatim echoed Voir Dire prompt or placeholder template from raw_text."""
    if not raw_text:
        return ""
    cleaned = raw_text
    spec = PROBE_SPECS.get(probe_id)
    if spec is not None:
        if spec.prompt in cleaned:
            cleaned = cleaned.replace(spec.prompt, " ")
        template_line = spec.prompt.splitlines()[-1]
        if template_line in cleaned:
            cleaned = cleaned.replace(template_line, " ")
    return cleaned.strip()


def extract_juror_fingerprint(
    parsed: ParsedVoirDire,
    *,
    candidate_id: str | None = None,
    fpr: Any | None = None,
    decision_weight: float = 1.0,
    spectrum_weight: float = 1.0,
    fpr_weight: float = 1.0,
    effort_tier: str | None = None,
    model_family: str | None = None,
) -> JurorFingerprint:
    """Compute multi-channel normalized spectral/decision fingerprint from a ParsedVoirDire."""
    dw = require_finite_nonneg(decision_weight, label="decision_weight")
    sw = require_finite_nonneg(spectrum_weight, label="spectrum_weight")
    fw = require_finite_nonneg(fpr_weight, label="fpr_weight")

    cid = (candidate_id if candidate_id is not None else parsed.candidate_id).strip()
    if not cid and fpr is not None:
        if hasattr(fpr, "model") and isinstance(getattr(fpr, "model"), str):
            cid = getattr(fpr, "model").strip()
        elif isinstance(fpr, Mapping) and isinstance(fpr.get("model"), str):
            cid = str(fpr["model"]).strip()
    if not cid:
        cid = "unknown"

    norm_effort = (
        _normalize_effort_tier(effort_tier, label="effort_tier")
        if effort_tier is not None
        else (infer_effort_tier(cid) if cid != "unknown" else None)
    )
    if model_family is None:
        norm_family = infer_model_family(cid) if cid != "unknown" else None
    elif not isinstance(model_family, str) or not model_family.strip():
        raise ValueError(f"model_family must be a non-empty string, got {model_family!r}")
    else:
        norm_family = model_family.strip().lower()

    rationales_text = "\n".join(parsed.rationales)
    raw_clean = _strip_echoed_probe_prompt(parsed.raw_text or "", parsed.probe_id)
    combined_text = (
        f"{rationales_text}\n{raw_clean}".strip()
        if rationales_text
        else raw_clean
    )

    spec_combined = _compute_text_spectrum(combined_text, f"voir_dire_{parsed.probe_id.lower()}.txt")
    raw_pole_shares = {p: float(spec_combined["pole_shares"].get(p, 0.0)) for p in _POLES_12}
    spectrum_12_vec = _l2_normalize([raw_pole_shares[p] for p in _POLES_12])
    # L2-normalized 11 non-ENT semantic poles (NEVER CLR — Phase 2 proved ENT collapse + CLR hurts Mantel rho).
    spectrum_11_vec = _l2_normalize([raw_pole_shares[p] for p in SPECTRUM_11_POLES])

    # Text-only 12-pole Shannon entropy over natural-language rationales.
    if rationales_text:
        spec_prose = _compute_text_spectrum(rationales_text, "voir_dire_rationales.txt")
        spectrum_entropy_bits = _pole_distribution_entropy_bits(spec_prose["pole_shares"])
    else:
        spectrum_entropy_bits = 0.0
    lex_entropy_bits = float(spec_combined.get("shannon_entropy_h", 0.0))

    verbosity, hedging, quant_density, word_count = _extract_style_scalars(rationales_text)

    if parsed.parse_ok:
        strictness_val = _STRICTNESS_SCORE[parsed.q2_verdict] if parsed.q2_verdict else 0.0
        risk_vals = [
            1.0 if ax == parsed.q3_primary_risk else (0.5 if ax == parsed.q3_secondary_risk else 0.0)
            for ax in RISK_AXES
        ]
        explore_vals = [
            1.0 if mv == parsed.q4_first_move else (0.5 if mv == parsed.q4_second_move else 0.0)
            for mv in EXPLORATION_MOVES
        ]
        decision_raw = tuple(
            [strictness_val, *risk_vals, *explore_vals, verbosity, hedging, quant_density]
        )
        decision_vec = _l2_normalize(decision_raw)
    else:
        decision_raw = tuple(0.0 for _ in DECISION_AXIS_NAMES)
        decision_vec = decision_raw

    fused_raw = [dw * x for x in decision_vec] + [sw * x for x in spectrum_12_vec]
    fused_vec = _l2_normalize(fused_raw)

    fpr_vec: tuple[float, ...] | None = None
    fused_fpr_vec: tuple[float, ...] | None = None
    if fpr is not None:
        fpr_vec = _extract_fpr_vector(fpr)
        fused_fpr_vec = _l2_normalize(fused_raw + [fw * x for x in fpr_vec])

    return JurorFingerprint(
        candidate_id=cid,
        probe_id=parsed.probe_id,
        parse_ok=parsed.parse_ok,
        competence_passed=parsed.competence_passed,
        competence_score=parsed.competence_score,
        competence_reason=parsed.competence_reason,
        spectrum_12_vec=spectrum_12_vec,
        decision_vec=decision_vec,
        fused_vec=fused_vec,
        fpr_vec=fpr_vec,
        fused_fpr_vec=fused_fpr_vec,
        decision_raw=decision_raw,
        pole_shares=MappingProxyType(raw_pole_shares),
        spectrum_entropy_bits=spectrum_entropy_bits,
        lex_entropy_bits=lex_entropy_bits,
        rationales_word_count=word_count,
        spectrum_11_vec=spectrum_11_vec,
        q2_verdict=parsed.q2_verdict if parsed.parse_ok else None,
        q3_primary_risk=parsed.q3_primary_risk if parsed.parse_ok else None,
        q3_secondary_risk=parsed.q3_secondary_risk if parsed.parse_ok else None,
        q4_first_move=parsed.q4_first_move if parsed.parse_ok else None,
        q4_second_move=parsed.q4_second_move if parsed.parse_ok else None,
        effort_tier=norm_effort,
        model_family=norm_family,
    )


# ---------------------------------------------------------------------------
# 4. Pure-Stdlib Linear Algebra: Partial-Pivoting Determinant & Jacobi Eigen
# ---------------------------------------------------------------------------


def _gram_det(mat: Sequence[Sequence[float]]) -> float:
    """Exact square matrix determinant via partial-pivoting Gaussian elimination."""
    n = len(mat)
    if n == 0:
        return 1.0
    a: list[list[float]] = []
    max_abs = 0.0
    for i, row in enumerate(mat):
        if len(row) != n:
            raise ValueError(f"matrix row {i} has length {len(row)}, expected {n}")
        r_vals = [require_finite_float(v, label=f"mat[{i}][{j}]") for j, v in enumerate(row)]
        for v in r_vals:
            av = abs(v)
            if av > max_abs:
                max_abs = av
        a.append(r_vals)

    if max_abs == 0.0:
        return 0.0
    pivot_tol = 1e-15 * max_abs

    sign = 1.0
    det = 1.0
    for col in range(n):
        pivot_row = col
        pivot_abs = abs(a[col][col])
        for r in range(col + 1, n):
            cand_abs = abs(a[r][col])
            if cand_abs > pivot_abs:
                pivot_abs = cand_abs
                pivot_row = r
        if pivot_abs <= pivot_tol:
            return 0.0
        if pivot_row != col:
            a[col], a[pivot_row] = a[pivot_row], a[col]
            sign = -sign
        pivot_val = a[col][col]
        det *= pivot_val
        for r in range(col + 1, n):
            factor = a[r][col] / pivot_val
            if factor == 0.0:
                continue
            for c in range(col + 1, n):
                a[r][c] -= factor * a[col][c]
    return sign * det


def _jacobi_symmetric_eigen(
    matrix: Sequence[Sequence[float]],
    *,
    tol: float = 1e-12,
    max_sweeps: int = 120,
) -> tuple[tuple[float, ...], tuple[tuple[float, ...], ...], bool]:
    """Scale-normalized cyclic Jacobi eigensolver for real symmetric matrices (pure stdlib).

    Returns ``(eigenvalues_desc, eigenvector_columns_desc, converged)`` where each eigenvector
    column has canonical sign (largest-magnitude entry positive, ties broken by lowest index).
    """
    n = len(matrix)
    if n == 0:
        return (), (), True
    if n > _JACOBI_MAX_DIM:
        raise ValueError(f"matrix dimension {n} exceeds Jacobi cap ({_JACOBI_MAX_DIM})")

    raw_a: list[list[float]] = []
    max_abs = 0.0
    for i, row in enumerate(matrix):
        if len(row) != n:
            raise ValueError(f"matrix row {i} has length {len(row)}, expected {n}")
        r_vals = [require_finite_float(v, label=f"matrix[{i}][{j}]") for j, v in enumerate(row)]
        for v in r_vals:
            av = abs(v)
            if av > max_abs:
                max_abs = av
        raw_a.append(r_vals)

    if max_abs == 0.0:
        eye = tuple(tuple(1.0 if i == j else 0.0 for i in range(n)) for j in range(n))
        return tuple(0.0 for _ in range(n)), eye, True

    sym_tol = 1e-8 * max_abs
    for i in range(n):
        for j in range(i + 1, n):
            if abs(raw_a[i][j] - raw_a[j][i]) > sym_tol:
                raise ValueError(f"matrix must be symmetric at ({i}, {j})")
            mid = 0.5 * raw_a[i][j] + 0.5 * raw_a[j][i]
            raw_a[i][j] = mid
            raw_a[j][i] = mid

    a = [[raw_a[i][j] / max_abs for j in range(n)] for i in range(n)]
    v = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]

    def _max_off_diag() -> float:
        mo = 0.0
        for p in range(n - 1):
            for q in range(p + 1, n):
                val = abs(a[p][q])
                if val > mo:
                    mo = val
        return mo

    converged = _max_off_diag() <= tol
    if not converged:
        for _sweep in range(max_sweeps):
            for p in range(n - 1):
                for q in range(p + 1, n):
                    apq = a[p][q]
                    if apq == 0.0:
                        continue
                    app = a[p][p]
                    aqq = a[q][q]
                    diff = aqq - app
                    if abs(diff) > 1e150 * abs(apq):
                        t = apq / diff if diff != 0.0 else 0.0
                    else:
                        tau = diff / (2.0 * apq)
                        t = (
                            1.0 / (tau + math.hypot(1.0, tau))
                            if tau >= 0.0
                            else -1.0 / (-tau + math.hypot(1.0, tau))
                        )
                    c = 1.0 / math.hypot(1.0, t)
                    s = t * c

                    a[p][p] = app - t * apq
                    a[q][q] = aqq + t * apq
                    a[p][q] = 0.0
                    a[q][p] = 0.0

                    for r in range(n):
                        if r == p or r == q:
                            continue
                        arp = a[r][p]
                        arq = a[r][q]
                        nrp = c * arp - s * arq
                        nrq = s * arp + c * arq
                        a[r][p] = nrp
                        a[p][r] = nrp
                        a[r][q] = nrq
                        a[q][r] = nrq

                    for r in range(n):
                        vrp = v[r][p]
                        vrq = v[r][q]
                        v[r][p] = c * vrp - s * vrq
                        v[r][q] = s * vrp + c * vrq

            if _max_off_diag() <= tol:
                converged = True
                break

    pairs: list[tuple[float, tuple[float, ...]]] = []
    for j in range(n):
        lam = a[j][j] * max_abs
        col = [v[i][j] for i in range(n)]
        lead_i = max(range(n), key=lambda idx: (abs(col[idx]), -idx))
        if col[lead_i] < 0.0:
            col = [-x for x in col]
        pairs.append((lam, tuple(col)))

    pairs.sort(key=lambda kv: (-kv[0], kv[1]))
    eigs = tuple(lam for lam, _ in pairs)
    vecs = tuple(col for _, col in pairs)
    return eigs, vecs, converged


def _effective_rank(eigenvalues: Sequence[float]) -> float:
    """Roy-Vetterli spectral effective rank: exp(-sum p_j ln p_j) over positive eigenvalues."""
    if not eigenvalues:
        return 0.0
    max_eig = max(eigenvalues)
    if max_eig <= _RESIDUAL_ZERO_EPS:
        return 0.0
    cutoff = 1e-12 * max_eig
    pos = [lam for lam in eigenvalues if lam > cutoff]
    if not pos:
        return 0.0
    tot = math.fsum(pos)
    if tot <= 0.0:
        return 0.0
    entropy_nats = -math.fsum((lam / tot) * math.log(lam / tot) for lam in pos)
    return math.exp(max(0.0, entropy_nats))


def _canonicalize_score_column(scores: Sequence[float]) -> list[float]:
    if not scores:
        return []
    lead_i = max(range(len(scores)), key=lambda idx: (abs(scores[idx]), -idx))
    if scores[lead_i] < 0.0:
        return [-x for x in scores]
    return list(scores)


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return math.fsum(x * y for x, y in zip(a, b))


def _compute_residual_spectral_state(
    raw_vectors: Sequence[tuple[float, ...]],
    *,
    mean_center: bool = True,
) -> tuple[
    list[tuple[float, ...]],
    set[int],
    tuple[float, ...],
    float,
    list[tuple[float, float]],
    list[float],
]:
    """Mean-center, normalize, and run dual-space Jacobi PCA on a pool of candidate vectors."""
    m = len(raw_vectors)
    if m == 0:
        return [], set(), (), 0.0, [], []
    dim = len(raw_vectors[0])
    if dim == 0:
        raise ValueError("candidate feature vectors must be non-empty")
    for idx, vec in enumerate(raw_vectors):
        if len(vec) != dim:
            raise ValueError(f"vector {idx} dimension {len(vec)} != {dim}")
        for x in vec:
            require_finite_float(x, label=f"vec[{idx}]")

    if mean_center:
        centroid = [math.fsum(raw_vectors[i][d] for i in range(m)) / m for d in range(dim)]
        residuals = [tuple(raw_vectors[i][d] - centroid[d] for d in range(dim)) for i in range(m)]
    else:
        residuals = [tuple(v) for v in raw_vectors]

    unit_rows: list[tuple[float, ...]] = []
    centroid_indices: set[int] = set()
    for idx, r in enumerate(residuals):
        norm = _l2_norm(r)
        if norm < _RESIDUAL_ZERO_EPS:
            centroid_indices.add(idx)
            unit_rows.append(tuple(0.0 for _ in range(dim)))
        else:
            unit_rows.append(tuple(x / norm for x in r))

    # Solve Jacobi on the smaller of M x M (Gram) or D x D (covariance): identical non-zero spectrum!
    if m <= dim:
        gram = [[_dot(unit_rows[i], unit_rows[j]) for j in range(m)] for i in range(m)]
        eigs, vecs, _conv = _jacobi_symmetric_eigen(gram)
        max_eig = max(eigs) if eigs else 0.0
        cutoff = 1e-12 * max(max_eig, 1.0)
        if len(eigs) >= 1 and eigs[0] > cutoff:
            s0 = math.sqrt(eigs[0])
            pc1 = _canonicalize_score_column([s0 * vecs[0][i] for i in range(m)])
        else:
            pc1 = [0.0] * m
        if len(eigs) >= 2 and eigs[1] > cutoff:
            s1 = math.sqrt(eigs[1])
            pc2 = _canonicalize_score_column([s1 * vecs[1][i] for i in range(m)])
        else:
            pc2 = [0.0] * m
    else:
        cov = [
            [math.fsum(unit_rows[i][a] * unit_rows[i][b] for i in range(m)) for b in range(dim)]
            for a in range(dim)
        ]
        eigs, vecs, _conv = _jacobi_symmetric_eigen(cov)
        max_eig = max(eigs) if eigs else 0.0
        cutoff = 1e-12 * max(max_eig, 1.0)
        if len(eigs) >= 1 and eigs[0] > cutoff:
            pc1 = _canonicalize_score_column([_dot(unit_rows[i], vecs[0]) for i in range(m)])
        else:
            pc1 = [0.0] * m
        if len(eigs) >= 2 and eigs[1] > cutoff:
            pc2 = _canonicalize_score_column([_dot(unit_rows[i], vecs[1]) for i in range(m)])
        else:
            pc2 = [0.0] * m

    eff_rank = _effective_rank(eigs)
    pc_coords: list[tuple[float, float]] = [(pc1[i], pc2[i]) for i in range(m)]
    phases_deg: list[float] = []
    for x, y in pc_coords:
        if math.hypot(x, y) < _RESIDUAL_ZERO_EPS:
            phases_deg.append(0.0)
        else:
            phases_deg.append(math.degrees(math.atan2(y, x)) % 360.0)

    clean_eigs = tuple(0.0 if abs(lam) < 1e-12 else lam for lam in eigs)
    return unit_rows, centroid_indices, clean_eigs, eff_rank, pc_coords, phases_deg


def _normalize_channel_block(
    raw_vectors: Sequence[tuple[float, ...]],
    *,
    mean_center: bool,
) -> list[tuple[float, ...]]:
    """Mean-center (if enabled) and scale a channel's pool matrix to unit Frobenius norm (1.0 when non-zero)."""
    m = len(raw_vectors)
    if m == 0:
        return []
    dim = len(raw_vectors[0])
    if dim == 0:
        raise ValueError("candidate feature vectors must be non-empty")
    for idx, vec in enumerate(raw_vectors):
        if len(vec) != dim:
            raise ValueError(f"vector {idx} dimension {len(vec)} != {dim}")
        for x in vec:
            require_finite_float(x, label=f"vec[{idx}]")

    if mean_center:
        centroid = [math.fsum(raw_vectors[i][d] for i in range(m)) / m for d in range(dim)]
        residuals = [tuple(raw_vectors[i][d] - centroid[d] for d in range(dim)) for i in range(m)]
    else:
        residuals = [tuple(v) for v in raw_vectors]

    frob_sq = math.fsum(x * x for row in residuals for x in row)
    frob = math.sqrt(max(0.0, frob_sq))
    if frob <= _RESIDUAL_ZERO_EPS:
        return [tuple(0.0 for _ in range(dim)) for _ in range(m)]
    return [tuple(x / frob for x in row) for row in residuals]


def _build_pool_channel_vectors(
    fps: Sequence[JurorFingerprint],
    channel: str,
    *,
    mean_center: bool,
    decision_weight: float = 1.0,
    spectrum_weight: float = 1.0,
    fpr_weight: float = 1.0,
) -> tuple[list[tuple[float, ...]], bool]:
    """Build pool feature vectors for `channel`.

    For ``'fused'`` and ``'fused_fpr'``, performs equal-variance per-channel residual
    normalization: each channel (``decision_vec``, ``spectrum_11_vec``, and optional
    ``fpr_vec``) is separately mean-centered (when ``mean_center=True``) and scaled to
    pool residual Frobenius norm ``1.0`` (when non-zero) before weighted concatenation.
    Returns ``(vectors, already_centered)``.
    """
    dw = require_finite_nonneg(decision_weight, label="decision_weight")
    sw = require_finite_nonneg(spectrum_weight, label="spectrum_weight")
    fw = require_finite_nonneg(fpr_weight, label="fpr_weight")

    ch = (channel or "").strip().lower()
    if ch == "fused":
        dec_blk = _normalize_channel_block([fp.decision_vec for fp in fps], mean_center=mean_center)
        s11_blk = _normalize_channel_block([fp.spectrum_11_vec for fp in fps], mean_center=mean_center)
        fused = [
            tuple([dw * x for x in d_row] + [sw * x for x in s_row])
            for d_row, s_row in zip(dec_blk, s11_blk)
        ]
        return fused, mean_center

    if ch == "fused_fpr":
        dec_blk = _normalize_channel_block([fp.decision_vec for fp in fps], mean_center=mean_center)
        s11_blk = _normalize_channel_block([fp.spectrum_11_vec for fp in fps], mean_center=mean_center)
        fpr_blk = _normalize_channel_block(
            [fp.channel_vector("fpr") for fp in fps], mean_center=mean_center
        )
        fused_fpr = [
            tuple([dw * x for x in d_row] + [sw * x for x in s_row] + [fw * x for x in f_row])
            for d_row, s_row, f_row in zip(dec_blk, s11_blk, fpr_blk)
        ]
        return fused_fpr, mean_center

    return [fp.channel_vector(ch) for fp in fps], False


def _angular_spread_score(phases_deg: Sequence[float]) -> float:
    """Rotation-invariant uniformity score in [0, 1] vs. ideal 360/k spacing (90 deg for k=4)."""
    k = len(phases_deg)
    if k <= 1:
        return 0.0
    ordered = sorted(float(th) % 360.0 for th in phases_deg)
    gaps = [ordered[i + 1] - ordered[i] for i in range(k - 1)]
    gaps.append(360.0 - ordered[-1] + ordered[0])
    target = 360.0 / k
    max_l1_dev = 2.0 * ((k - 1) / k) * 360.0
    l1_dev = math.fsum(abs(g - target) for g in gaps)
    return max(0.0, min(1.0, 1.0 - l1_dev / max_l1_dev))


# ---------------------------------------------------------------------------
# 5. Mean-Centered Gram-Volume Orthogonal Jury Selector
# ---------------------------------------------------------------------------


_EMPTY_MAPPING: Mapping[str, Any] = MappingProxyType({})


def _empty_mapping() -> Mapping[str, Any]:
    return _EMPTY_MAPPING


@dataclass(frozen=True)
class JurySelectionReport:
    channel: str
    requested_k: int
    selected_ids: tuple[str, ...]
    qualified_ids: tuple[str, ...]
    disqualified: tuple[Mapping[str, Any], ...]
    collinear_centroid_ids: tuple[str, ...]
    search_mode: str
    combinations_evaluated: int
    selected_gram_det: float
    max_abs_offdiag_cos: float
    pairwise_cosines: Mapping[str, float]
    effective_rank: float
    eigenvalues: tuple[float, ...]
    natural_phase_deg: Mapping[str, float]
    selected_phases_deg: Mapping[str, float]
    angular_spread_score: float
    pool_diversity_warning: str | None
    min_effort: str | None = None
    max_per_family: int | None = None
    max_per_vendor: int | None = None
    effort_excluded: tuple[Mapping[str, Any], ...] = ()
    family_capped: tuple[Mapping[str, Any], ...] = ()
    vendor_capped: tuple[Mapping[str, Any], ...] = ()
    candidate_families: Mapping[str, str] = field(default_factory=_empty_mapping)
    candidate_vendors: Mapping[str, str] = field(default_factory=_empty_mapping)
    candidate_efforts: Mapping[str, str | None] = field(default_factory=_empty_mapping)
    selected_family_counts: Mapping[str, int] = field(default_factory=_empty_mapping)
    selected_vendor_counts: Mapping[str, int] = field(default_factory=_empty_mapping)

    def to_dict(self) -> dict[str, Any]:
        return {
            "channel": self.channel,
            "requested_k": self.requested_k,
            "selected_ids": list(self.selected_ids),
            "qualified_ids": list(self.qualified_ids),
            "disqualified": [dict(d) for d in self.disqualified],
            "min_effort": self.min_effort,
            "max_per_family": self.max_per_family,
            "max_per_vendor": self.max_per_vendor,
            "effort_excluded": [dict(d) for d in self.effort_excluded],
            "family_capped": [dict(d) for d in self.family_capped],
            "vendor_capped": [dict(d) for d in self.vendor_capped],
            "candidate_families": dict(self.candidate_families),
            "candidate_vendors": dict(self.candidate_vendors),
            "candidate_efforts": dict(self.candidate_efforts),
            "selected_family_counts": dict(self.selected_family_counts),
            "selected_vendor_counts": dict(self.selected_vendor_counts),
            "collinear_centroid_ids": list(self.collinear_centroid_ids),
            "search_mode": self.search_mode,
            "combinations_evaluated": self.combinations_evaluated,
            "selected_gram_det": round(self.selected_gram_det, 6),
            "max_abs_offdiag_cos": round(self.max_abs_offdiag_cos, 6),
            "pairwise_cosines": {k: round(v, 6) for k, v in self.pairwise_cosines.items()},
            "effective_rank": round(self.effective_rank, 6),
            "eigenvalues": [round(x, 6) for x in self.eigenvalues],
            "natural_phase_deg": {k: round(v, 3) for k, v in self.natural_phase_deg.items()},
            "selected_phases_deg": {k: round(v, 3) for k, v in self.selected_phases_deg.items()},
            "angular_spread_score": round(self.angular_spread_score, 6),
            "pool_diversity_warning": self.pool_diversity_warning,
        }


def _subset_objective_key(
    subset: Sequence[int],
    gram_full: Sequence[Sequence[float]],
    pair_cos_full: Sequence[Sequence[float]],
    centroid_indices: set[int],
    cand_ids: Sequence[str],
) -> tuple[float, int, float, tuple[str, ...]]:
    sub_g = [[gram_full[i][j] for j in subset] for i in subset]
    det = max(0.0, _gram_det(sub_g))
    centroid_cnt = sum(1 for i in subset if i in centroid_indices)
    if len(subset) >= 2:
        max_off = max(abs(pair_cos_full[i][j]) for i, j in itertools.combinations(subset, 2))
    else:
        max_off = 0.0
    id_key = tuple(sorted(cand_ids[i] for i in subset))
    return (-round(det, 12), centroid_cnt, round(max_off, 12), id_key)


def _respects_family_cap(
    subset: Sequence[int],
    families: Sequence[str] | None,
    max_per_family: int | None,
) -> bool:
    if max_per_family is None or families is None:
        return True
    counts: dict[str, int] = {}
    for idx in subset:
        fam = families[idx]
        nxt = counts.get(fam, 0) + 1
        if nxt > max_per_family:
            return False
        counts[fam] = nxt
    return True


def _greedy_gram_schmidt_select(
    unit_rows: Sequence[tuple[float, ...]],
    gram_full: Sequence[Sequence[float]],
    pair_cos_full: Sequence[Sequence[float]],
    centroid_indices: set[int],
    cand_ids: Sequence[str],
    k: int,
    *,
    families: Sequence[str] | None = None,
    max_per_family: int | None = None,
    vendors: Sequence[str] | None = None,
    max_per_vendor: int | None = None,
    max_starts: int = 4,
    max_exchange_passes: int = 20,
) -> tuple[tuple[int, ...], int]:
    """Multi-start pivoted Gram-Schmidt + Fedorov 1-exchange maximizing det(G_S) under optional family/vendor caps."""
    m = len(unit_rows)
    dim = len(unit_rows[0])
    non_centroid = [i for i in range(m) if i not in centroid_indices]
    if not non_centroid:
        fam_cnt: Counter[str] = Counter()
        ven_cnt: Counter[str] = Counter()
        picked: list[int] = []
        for idx in sorted(range(m), key=lambda i: cand_ids[i]):
            if max_per_family is not None and families is not None and fam_cnt[families[idx]] >= max_per_family:
                continue
            if max_per_vendor is not None and vendors is not None and ven_cnt[vendors[idx]] >= max_per_vendor:
                continue
            if families is not None:
                fam_cnt[families[idx]] += 1
            if vendors is not None:
                ven_cnt[vendors[idx]] += 1
            picked.append(idx)
            if len(picked) >= k:
                break
        return tuple(picked), m

    # Pick up to max_starts diverse non-centroid seeds (first by mean squared sine, then max-min orthogonality).
    seed_order = sorted(
        non_centroid,
        key=lambda i: (
            -round(math.fsum(1.0 - gram_full[i][j] * gram_full[i][j] for j in non_centroid), 12),
            cand_ids[i],
        ),
    )
    seeds: list[int] = [seed_order[0]]
    used_seed_fams: set[str] = {families[seed_order[0]]} if families is not None else set()
    used_seed_vens: set[str] = {vendors[seed_order[0]]} if vendors is not None else set()
    while len(seeds) < min(max_starts, len(non_centroid)):
        nxt = min(
            (i for i in non_centroid if i not in seeds),
            key=lambda i: (
                0 if (max_per_vendor is not None and vendors is not None and vendors[i] not in used_seed_vens) else 1,
                0 if (max_per_family is not None and families is not None and families[i] not in used_seed_fams) else 1,
                round(max(abs(gram_full[i][s]) for s in seeds), 12),
                cand_ids[i],
            ),
        )
        seeds.append(nxt)
        if families is not None:
            used_seed_fams.add(families[nxt])
        if vendors is not None:
            used_seed_vens.add(vendors[nxt])

    evals = m
    overall_best_sub: tuple[int, ...] | None = None
    overall_best_key: tuple[float, int, float, tuple[str, ...]] | None = None

    for seed_idx in seeds:
        chosen: list[int] = [seed_idx]
        basis: list[tuple[float, ...]] = [unit_rows[seed_idx]]
        remaining = [i for i in range(m) if i != seed_idx]
        fam_counts: Counter[str] = Counter()
        ven_counts: Counter[str] = Counter()
        if families is not None:
            fam_counts[families[seed_idx]] += 1
        if vendors is not None:
            ven_counts[vendors[seed_idx]] += 1

        while len(chosen) < k and remaining:
            feasible = [
                j
                for j in remaining
                if (max_per_family is None or families is None or fam_counts[families[j]] < max_per_family)
                and (max_per_vendor is None or vendors is None or ven_counts[vendors[j]] < max_per_vendor)
            ]
            if not feasible:
                break
            best_idx = feasible[0]
            best_step_key: tuple[float, int, float, str] | None = None
            best_proj: list[float] | None = None

            for j in feasible:
                evals += 1
                if j in centroid_indices:
                    res_sq = 0.0
                    proj = [0.0] * dim
                else:
                    proj = list(unit_rows[j])
                    # Two-pass Modified Gram-Schmidt for numerical stability.
                    for _ in range(2):
                        for q in basis:
                            coeff = _dot(proj, q)
                            for d in range(dim):
                                proj[d] -= coeff * q[d]
                    res_sq = max(0.0, math.fsum(x * x for x in proj))
                c_pen = 1 if j in centroid_indices else 0
                max_off = max(abs(pair_cos_full[j][c]) for c in chosen)
                step_key = (-round(res_sq, 12), c_pen, round(max_off, 12), cand_ids[j])
                if best_step_key is None or step_key < best_step_key:
                    best_step_key = step_key
                    best_idx = j
                    best_proj = proj

            chosen.append(best_idx)
            remaining.remove(best_idx)
            if families is not None:
                fam_counts[families[best_idx]] += 1
            if vendors is not None:
                ven_counts[vendors[best_idx]] += 1
            if best_proj is not None:
                bnorm = _l2_norm(best_proj)
                if bnorm > _RESIDUAL_ZERO_EPS:
                    basis.append(tuple(x / bnorm for x in best_proj))

        # Fedorov 1-exchange local search to escape greedy lock-in (respecting family & vendor caps).
        best_key = _subset_objective_key(chosen, gram_full, pair_cos_full, centroid_indices, cand_ids)
        evals += 1
        if len(chosen) < m:
            chosen_set = set(chosen)
            for _pass in range(max_exchange_passes):
                best_swap: tuple[int, int, int] | None = None
                best_swap_key = best_key
                for pos in range(len(chosen)):
                    old_idx = chosen[pos]
                    old_fam = families[old_idx] if families is not None else None
                    old_ven = vendors[old_idx] if vendors is not None else None
                    for cand in range(m):
                        if cand in chosen_set:
                            continue
                        if max_per_family is not None and families is not None:
                            new_fam = families[cand]
                            if new_fam != old_fam and fam_counts[new_fam] >= max_per_family:
                                continue
                        if max_per_vendor is not None and vendors is not None:
                            new_ven = vendors[cand]
                            if new_ven != old_ven and ven_counts[new_ven] >= max_per_vendor:
                                continue
                        trial = list(chosen)
                        trial[pos] = cand
                        evals += 1
                        key = _subset_objective_key(
                            trial, gram_full, pair_cos_full, centroid_indices, cand_ids
                        )
                        if key < best_swap_key:
                            best_swap_key = key
                            best_swap = (pos, old_idx, cand)
                if best_swap is None:
                    break
                pos, old_idx, cand = best_swap
                chosen_set.remove(old_idx)
                chosen_set.add(cand)
                chosen[pos] = cand
                if families is not None:
                    fam_counts[families[old_idx]] -= 1
                    fam_counts[families[cand]] += 1
                if vendors is not None:
                    ven_counts[vendors[old_idx]] -= 1
                    ven_counts[vendors[cand]] += 1
                best_key = best_swap_key

        if overall_best_key is None or best_key < overall_best_key:
            overall_best_key = best_key
            overall_best_sub = tuple(sorted(chosen, key=lambda idx: cand_ids[idx]))

    assert overall_best_sub is not None
    return overall_best_sub, evals


def select_orthogonal_jury(
    fingerprints: Sequence[JurorFingerprint],
    *,
    k: int = 4,
    channel: str = "fused",
    mean_center: bool = True,
    exhaustive_limit: int = _DEFAULT_EXHAUSTIVE_LIMIT,
    min_effort: str | None = None,
    effort_tiers: Mapping[str, str | None] | None = None,
    max_per_family: int | None = None,
    family_map: Mapping[str, str] | None = None,
    max_per_vendor: int | None = None,
    vendor_map: Mapping[str, str] | None = None,
    decision_weight: float = 1.0,
    spectrum_weight: float = 1.0,
    fpr_weight: float = 1.0,
) -> JurySelectionReport:
    """Competence-gate, effort-gate, family/vendor-cap, mean-center residuals, and select k maximizing det(G_S)."""
    if isinstance(k, bool) or not isinstance(k, int) or k < 1:
        raise ValueError(f"k must be an integer >= 1, got {k!r}")
    if isinstance(exhaustive_limit, bool) or not isinstance(exhaustive_limit, int) or exhaustive_limit < 1:
        raise ValueError(f"exhaustive_limit must be an integer >= 1, got {exhaustive_limit!r}")
    norm_min_effort: str | None = (
        _normalize_effort_tier(min_effort, label="min_effort")
        if min_effort is not None
        else None
    )
    if max_per_family is not None:
        if isinstance(max_per_family, bool) or not isinstance(max_per_family, int) or max_per_family < 1:
            raise ValueError(f"max_per_family must be an integer >= 1, got {max_per_family!r}")
    if max_per_vendor is not None:
        if isinstance(max_per_vendor, bool) or not isinstance(max_per_vendor, int) or max_per_vendor < 1:
            raise ValueError(f"max_per_vendor must be an integer >= 1, got {max_per_vendor!r}")
    dw = require_finite_nonneg(decision_weight, label="decision_weight")
    sw = require_finite_nonneg(spectrum_weight, label="spectrum_weight")
    fw = require_finite_nonneg(fpr_weight, label="fpr_weight")

    seen_ids: set[str] = set()
    competent: list[JurorFingerprint] = []
    disqualified: list[dict[str, Any]] = []

    for fp in fingerprints:
        if fp.candidate_id in seen_ids:
            raise ValueError(f"duplicate candidate_id {fp.candidate_id!r} in pool")
        seen_ids.add(fp.candidate_id)
        if fp.competence_passed:
            competent.append(fp)
        else:
            disqualified.append(
                {
                    "candidate_id": fp.candidate_id,
                    "reason": fp.competence_reason,
                    "competence_score": fp.competence_score,
                }
            )

    # Effort floor gate (models without an effort tier suffix/metadata stay eligible).
    qualified: list[JurorFingerprint] = []
    effort_excluded: list[dict[str, Any]] = []
    all_efforts: dict[str, str | None] = {}
    all_families: dict[str, str] = {}
    all_vendors: dict[str, str] = {}

    for fp in sorted(competent, key=lambda item: item.candidate_id):
        eff = infer_effort_tier(fp.candidate_id, effort_tiers, default_effort=fp.effort_tier)
        fam = infer_model_family(fp.candidate_id, family_map, default_family=fp.model_family)
        ven = infer_model_vendor(fp.candidate_id, vendor_map, family_map=family_map, default_family=fam)
        all_efforts[fp.candidate_id] = eff
        all_families[fp.candidate_id] = fam
        all_vendors[fp.candidate_id] = ven
        if (
            norm_min_effort is not None
            and eff is not None
            and _EFFORT_RANK[eff] < _EFFORT_RANK[norm_min_effort]
        ):
            effort_excluded.append(
                {
                    "candidate_id": fp.candidate_id,
                    "effort_tier": eff,
                    "min_effort": norm_min_effort,
                    "family": fam,
                    "reason": f"effort_below_floor: {eff} < {norm_min_effort}",
                }
            )
            continue
        qualified.append(fp)

    if not qualified:
        if not competent:
            warn_msg = "NO QUALIFIED CANDIDATES: 0 candidates passed the competence gate."
        else:
            warn_msg = (
                f"NO QUALIFIED CANDIDATES: 0 of {len(competent)} competent candidate(s) met "
                f"min_effort={norm_min_effort!r} ({len(effort_excluded)} excluded)."
            )
        return JurySelectionReport(
            channel=channel,
            requested_k=k,
            selected_ids=(),
            qualified_ids=(),
            disqualified=tuple(MappingProxyType(d) for d in disqualified),
            collinear_centroid_ids=(),
            search_mode="empty",
            combinations_evaluated=0,
            selected_gram_det=0.0,
            max_abs_offdiag_cos=0.0,
            pairwise_cosines=MappingProxyType({}),
            effective_rank=0.0,
            eigenvalues=(),
            natural_phase_deg=MappingProxyType({}),
            selected_phases_deg=MappingProxyType({}),
            angular_spread_score=0.0,
            pool_diversity_warning=warn_msg,
            min_effort=norm_min_effort,
            max_per_family=max_per_family,
            max_per_vendor=max_per_vendor,
            effort_excluded=tuple(MappingProxyType(d) for d in effort_excluded),
            family_capped=(),
            vendor_capped=(),
            candidate_families=MappingProxyType(all_families),
            candidate_vendors=MappingProxyType(all_vendors),
            candidate_efforts=MappingProxyType(all_efforts),
            selected_family_counts=MappingProxyType({}),
            selected_vendor_counts=MappingProxyType({}),
        )

    # Qualified is already sorted deterministically by candidate_id for reproducible tie-breaking & PCA signs.
    cand_ids = [fp.candidate_id for fp in qualified]
    cand_families = [all_families[cid] for cid in cand_ids]
    cand_vendors = [all_vendors[cid] for cid in cand_ids]
    raw_vectors, already_centered = _build_pool_channel_vectors(
        qualified,
        channel,
        mean_center=mean_center,
        decision_weight=dw,
        spectrum_weight=sw,
        fpr_weight=fw,
    )
    m = len(qualified)

    unit_rows, centroid_indices, eigs, eff_rank, _pc_coords, phases_deg = (
        _compute_residual_spectral_state(raw_vectors, mean_center=mean_center and not already_centered)
    )

    gram_full = [[_dot(unit_rows[i], unit_rows[j]) for j in range(m)] for i in range(m)]

    # Honest pairwise cosine matrix for diagnostics & tie-breaks:
    # - Two centroid candidates share v_i == v_bar == v_j (identical clones, cos = 1.0).
    # - One centroid candidate (r_i = 0) vs. a non-centroid candidate (r_j != 0) has residual
    #   inner product 0.0 (consistent with _pairwise_cosine_distance_matrix's d = 1.0), NOT 1.0!
    pair_cos_full: list[list[float]] = [[0.0] * m for _ in range(m)]
    for i in range(m):
        for j in range(m):
            if i == j:
                pair_cos_full[i][j] = 1.0
            elif i in centroid_indices and j in centroid_indices:
                pair_cos_full[i][j] = 1.0
            elif i in centroid_indices or j in centroid_indices:
                pair_cos_full[i][j] = 0.0
            else:
                pair_cos_full[i][j] = max(-1.0, min(1.0, gram_full[i][j]))

    # Compute exact feasible ceiling under simultaneous family and vendor caps.
    # For each vendor v, the maximum selectable candidates from v is
    # min(cap_v, sum_{f in v} min(count(f, v), cap_f)).
    by_ven_fam: dict[str, Counter[str]] = {}
    for fam, ven in zip(cand_families, cand_vendors):
        by_ven_fam.setdefault(ven, Counter())[fam] += 1
    max_feasible = 0
    for ven, fam_cnts in by_ven_fam.items():
        ven_after_fam = sum(
            min(cnt, max_per_family) if max_per_family is not None else cnt
            for cnt in fam_cnts.values()
        )
        max_feasible += min(ven_after_fam, max_per_vendor) if max_per_vendor is not None else ven_after_fam
    eff_k = min(k, max_feasible)

    total_combos = math.comb(m, eff_k)

    if total_combos <= exhaustive_limit:
        search_mode = "exhaustive"
        best_subset: tuple[int, ...] = ()
        best_key: tuple[float, int, float, tuple[str, ...]] | None = None
        evals = 0
        for combo in itertools.combinations(range(m), eff_k):
            if not _respects_family_cap(combo, cand_families, max_per_family):
                continue
            if not _respects_family_cap(combo, cand_vendors, max_per_vendor):
                continue
            evals += 1
            key = _subset_objective_key(combo, gram_full, pair_cos_full, centroid_indices, cand_ids)
            if best_key is None or key < best_key:
                best_key = key
                best_subset = combo
    else:
        search_mode = "greedy_gram_schmidt"
        best_subset, evals = _greedy_gram_schmidt_select(
            unit_rows,
            gram_full,
            pair_cos_full,
            centroid_indices,
            cand_ids,
            eff_k,
            families=cand_families,
            max_per_family=max_per_family,
            vendors=cand_vendors,
            max_per_vendor=max_per_vendor,
        )

    sub_g_best = [[gram_full[i][j] for j in best_subset] for i in best_subset]
    selected_det = max(0.0, _gram_det(sub_g_best))
    pairwise_cos: dict[str, float] = {}
    for i, j in itertools.combinations(best_subset, 2):
        a_id, b_id = cand_ids[i], cand_ids[j]
        pairwise_cos[f"{a_id}::{b_id}"] = pair_cos_full[i][j]
    max_abs_offdiag = max((abs(v) for v in pairwise_cos.values()), default=0.0)

    phase_map = {cand_ids[i]: phases_deg[i] for i in range(m)}
    selected_ids = tuple(cand_ids[i] for i in best_subset)
    selected_phase_map = {cid: phase_map[cid] for cid in selected_ids}
    spread_score = _angular_spread_score([selected_phase_map[cid] for cid in selected_ids])
    collinear_ids = tuple(cand_ids[i] for i in sorted(centroid_indices))

    selected_set = set(best_subset)
    selected_fam_counts = dict(sorted(Counter(cand_families[i] for i in best_subset).items()))
    selected_ven_counts = dict(sorted(Counter(cand_vendors[i] for i in best_subset).items()))
    family_capped: list[dict[str, Any]] = []
    if max_per_family is not None:
        for i in range(m):
            if i in selected_set:
                continue
            fam = cand_families[i]
            sel_cnt = selected_fam_counts.get(fam, 0)
            if sel_cnt >= max_per_family:
                family_capped.append(
                    {
                        "candidate_id": cand_ids[i],
                        "family": fam,
                        "selected_in_family": sel_cnt,
                        "max_per_family": max_per_family,
                        "reason": f"family_cap_reached: {fam} ({sel_cnt}/{max_per_family})",
                    }
                )
    vendor_capped: list[dict[str, Any]] = []
    if max_per_vendor is not None:
        for i in range(m):
            if i in selected_set:
                continue
            ven = cand_vendors[i]
            sel_cnt = selected_ven_counts.get(ven, 0)
            if sel_cnt >= max_per_vendor:
                vendor_capped.append(
                    {
                        "candidate_id": cand_ids[i],
                        "vendor": ven,
                        "selected_in_vendor": sel_cnt,
                        "max_per_vendor": max_per_vendor,
                        "reason": f"vendor_cap_reached: {ven} ({sel_cnt}/{max_per_vendor})",
                    }
                )

    selected_collinear = [cid for cid in selected_ids if cid in collinear_ids]
    warnings: list[str] = []
    if m < k:
        warnings.append(f"only {m} qualified candidate(s) available for requested k={k}")
    elif eff_k < k and (max_per_family is not None or max_per_vendor is not None):
        cap_parts = []
        if max_per_family is not None:
            cap_parts.append(f"max_per_family={max_per_family}")
        if max_per_vendor is not None:
            cap_parts.append(f"max_per_vendor={max_per_vendor}")
        warnings.append(
            f"only {eff_k} candidate(s) feasible for requested k={k} under {', '.join(cap_parts)}"
        )
    if mean_center and m == eff_k and eff_k >= 2:
        k_label = f"k={eff_k}" if m == k else f"selected_k={eff_k}"
        warnings.append(
            f"pool size M={m} equals {k_label}; mean-centered k x k Gram determinant is algebraically 0 (rank <= {m - 1}); supply M > k candidates"
        )
    if selected_det < 0.25:
        warnings.append(f"selected_gram_det={selected_det:.4f} < 0.25")
    if eff_rank < 2.2:
        warnings.append(f"effective_rank={eff_rank:.3f} < 2.2")
    if selected_collinear or (warnings and collinear_ids):
        warnings.append(f"{len(collinear_ids)} collinear_centroid candidate(s) detected")

    warning_str = ("LOW POOL DIVERSITY: " + "; ".join(warnings) + ".") if warnings else None

    return JurySelectionReport(
        channel=channel,
        requested_k=k,
        selected_ids=selected_ids,
        qualified_ids=tuple(cand_ids),
        disqualified=tuple(MappingProxyType(d) for d in disqualified),
        collinear_centroid_ids=collinear_ids,
        search_mode=search_mode,
        combinations_evaluated=evals,
        selected_gram_det=selected_det,
        max_abs_offdiag_cos=max_abs_offdiag,
        pairwise_cosines=MappingProxyType(pairwise_cos),
        effective_rank=eff_rank,
        eigenvalues=eigs,
        natural_phase_deg=MappingProxyType(phase_map),
        selected_phases_deg=MappingProxyType(selected_phase_map),
        angular_spread_score=spread_score,
        pool_diversity_warning=warning_str,
        min_effort=norm_min_effort,
        max_per_family=max_per_family,
        max_per_vendor=max_per_vendor,
        effort_excluded=tuple(MappingProxyType(d) for d in effort_excluded),
        family_capped=tuple(MappingProxyType(d) for d in family_capped),
        vendor_capped=tuple(MappingProxyType(d) for d in vendor_capped),
        candidate_families=MappingProxyType(all_families),
        candidate_vendors=MappingProxyType(all_vendors),
        candidate_efforts=MappingProxyType(all_efforts),
        selected_family_counts=MappingProxyType(selected_fam_counts),
        selected_vendor_counts=MappingProxyType(selected_ven_counts),
    )


# ---------------------------------------------------------------------------
# 5b. With-the-Grain Spin Seat Assignment (0 / 90 / 180 / 270 deg)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SpinSeatSpec:
    seat_id: str
    angle_deg: float
    title: str
    focus: str
    primary_risk: str
    preferred_moves: tuple[str, ...]
    preferred_strictness: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "seat_id": self.seat_id,
            "angle_deg": self.angle_deg,
            "title": self.title,
            "focus": self.focus,
            "primary_risk": self.primary_risk,
            "preferred_moves": list(self.preferred_moves),
            "preferred_strictness": self.preferred_strictness,
        }


DEFAULT_QUAD_SEATS: tuple[SpinSeatSpec, ...] = (
    SpinSeatSpec(
        seat_id="contracts_ergonomics",
        angle_deg=0.0,
        title="Contracts / API / Ergonomics",
        focus="API signatures, caller ergonomics, error contracts, silent defaults",
        primary_risk="ERGONOMICS",
        preferred_moves=("MAP_GRAPH", "HYDRATE_ENTRY"),
        preferred_strictness=-0.5,
    ),
    SpinSeatSpec(
        seat_id="security_boundary",
        angle_deg=90.0,
        title="Security / Boundary",
        focus="Auth/trust boundaries, input validation, injection/smuggling, fail-closed checks",
        primary_risk="SECURITY",
        preferred_moves=("GREP_SYMBOL", "REPRO_TEST"),
        preferred_strictness=1.0,
    ),
    SpinSeatSpec(
        seat_id="state_invariants",
        angle_deg=180.0,
        title="State Invariants / Failure Atomicity",
        focus="State transitions, rollback atomicity, idempotency, retry consistency",
        primary_risk="STATE_INVARIANT",
        preferred_moves=("REPRO_TEST", "HYDRATE_ENTRY"),
        preferred_strictness=0.5,
    ),
    SpinSeatSpec(
        seat_id="performance_scale",
        angle_deg=270.0,
        title="Performance / Scale / Edge Cases",
        focus="Algorithmic complexity, hot-loop allocation, tail latency, boundary edge cases",
        primary_risk="PERFORMANCE",
        preferred_moves=("MAP_GRAPH", "GREP_SYMBOL"),
        preferred_strictness=0.0,
    ),
)


@dataclass(frozen=True)
class SeatAssignment:
    candidate_id: str
    seat_id: str
    angle_deg: float
    title: str
    focus: str
    affinity_score: float
    component_scores: Mapping[str, float]
    rationale: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "seat_id": self.seat_id,
            "angle_deg": self.angle_deg,
            "title": self.title,
            "focus": self.focus,
            "affinity_score": round(self.affinity_score, 6),
            "component_scores": {k: round(v, 6) for k, v in self.component_scores.items()},
            "rationale": self.rationale,
        }


@dataclass(frozen=True)
class SeatAssignmentReport:
    assignments: tuple[SeatAssignment, ...]
    total_affinity: float
    mean_affinity: float
    min_affinity: float
    search_mode: str
    permutations_evaluated: int
    affinity_matrix: Mapping[str, Mapping[str, float]]
    unassigned_juror_ids: tuple[str, ...]
    unassigned_seat_ids: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "assignments": [a.to_dict() for a in self.assignments],
            "total_affinity": round(self.total_affinity, 6),
            "mean_affinity": round(self.mean_affinity, 6),
            "min_affinity": round(self.min_affinity, 6),
            "search_mode": self.search_mode,
            "permutations_evaluated": self.permutations_evaluated,
            "affinity_matrix": {
                cid: {sid: round(val, 6) for sid, val in row.items()}
                for cid, row in self.affinity_matrix.items()
            },
            "unassigned_juror_ids": list(self.unassigned_juror_ids),
            "unassigned_seat_ids": list(self.unassigned_seat_ids),
        }


@dataclass(frozen=True)
class _JurorSeatProfile:
    candidate_id: str
    primary_risk: str | None
    secondary_risk: str | None
    first_move: str | None
    second_move: str | None
    strictness: float
    natural_phase_deg: float | None


def _extract_seat_profile(
    juror: JurorFingerprint | ParsedVoirDire | Mapping[str, Any],
    *,
    phase_override: float | None = None,
) -> _JurorSeatProfile:
    if isinstance(juror, JurorFingerprint):
        cid = juror.candidate_id
        p_risk = juror.q3_primary_risk
        s_risk = juror.q3_secondary_risk
        f_move = juror.q4_first_move
        sec_move = juror.q4_second_move
        strictness = float(juror.decision_raw[0]) if len(juror.decision_raw) >= 1 else 0.0
        if (p_risk is None or s_risk is None) and len(juror.decision_raw) >= 5:
            r_scores = [(float(juror.decision_raw[1 + i]), RISK_AXES[i]) for i in range(len(RISK_AXES))]
            r_scores.sort(key=lambda pair: (-pair[0], pair[1]))
            if p_risk is None and r_scores[0][0] > 0.0:
                p_risk = r_scores[0][1]
            if s_risk is None and len(r_scores) > 1 and r_scores[1][0] > 0.0:
                s_risk = r_scores[1][1]
        if (f_move is None or sec_move is None) and len(juror.decision_raw) >= 9:
            e_scores = [
                (float(juror.decision_raw[5 + i]), EXPLORATION_MOVES[i])
                for i in range(len(EXPLORATION_MOVES))
            ]
            e_scores.sort(key=lambda pair: (-pair[0], pair[1]))
            if f_move is None and e_scores[0][0] > 0.0:
                f_move = e_scores[0][1]
            if sec_move is None and len(e_scores) > 1 and e_scores[1][0] > 0.0:
                sec_move = e_scores[1][1]
        return _JurorSeatProfile(
            candidate_id=cid,
            primary_risk=p_risk,
            secondary_risk=s_risk,
            first_move=f_move,
            second_move=sec_move,
            strictness=max(-1.0, min(1.0, strictness)),
            natural_phase_deg=phase_override,
        )

    if isinstance(juror, ParsedVoirDire):
        strictness = _STRICTNESS_SCORE.get(juror.q2_verdict or "", 0.0)
        return _JurorSeatProfile(
            candidate_id=juror.candidate_id or "unknown",
            primary_risk=juror.q3_primary_risk,
            secondary_risk=juror.q3_secondary_risk,
            first_move=juror.q4_first_move,
            second_move=juror.q4_second_move,
            strictness=strictness,
            natural_phase_deg=phase_override,
        )

    if isinstance(juror, Mapping):
        cid = str(juror.get("candidate_id") or juror.get("id") or "").strip()
        if not cid:
            raise ValueError("juror mapping must contain a non-empty 'candidate_id'")
        raw_p = _normalize_label(juror.get("primary_risk") or juror.get("q3_primary_risk"))
        raw_s = _normalize_label(juror.get("secondary_risk") or juror.get("q3_secondary_risk"))
        raw_f = _normalize_label(juror.get("first_move") or juror.get("q4_first_move"))
        raw_sec = _normalize_label(juror.get("second_move") or juror.get("q4_second_move"))
        raw_strict = juror.get("strictness")
        if raw_strict is None:
            raw_v = _normalize_label(juror.get("verdict") or juror.get("q2_verdict"))
            strictness = _STRICTNESS_SCORE.get(raw_v, 0.0)
        elif isinstance(raw_strict, str):
            strictness = _STRICTNESS_SCORE.get(_normalize_label(raw_strict), 0.0)
        else:
            strictness = max(-1.0, min(1.0, require_finite_float(raw_strict, label=f"{cid}.strictness")))
        raw_phase = phase_override if phase_override is not None else juror.get("natural_phase_deg")
        phase_val = (
            require_finite_float(raw_phase, label=f"{cid}.natural_phase_deg") % 360.0
            if raw_phase is not None
            else None
        )
        return _JurorSeatProfile(
            candidate_id=cid,
            primary_risk=raw_p if raw_p in RISK_AXES else None,
            secondary_risk=raw_s if raw_s in RISK_AXES else None,
            first_move=raw_f if raw_f in EXPLORATION_MOVES else None,
            second_move=raw_sec if raw_sec in EXPLORATION_MOVES else None,
            strictness=strictness,
            natural_phase_deg=phase_val,
        )

    raise ValueError(
        f"Unsupported juror entry type {type(juror).__name__}; expected JurorFingerprint, ParsedVoirDire, or Mapping"
    )


def _seat_affinity(
    profile: _JurorSeatProfile,
    seat: SpinSeatSpec,
) -> tuple[float, dict[str, float], str]:
    """Compute bounded [0, 1] natural-grain affinity between a juror profile and a spin seat."""
    if profile.primary_risk == seat.primary_risk:
        risk_score = 1.0
        risk_note = f"primary_risk={seat.primary_risk}"
    elif profile.secondary_risk == seat.primary_risk:
        risk_score = 0.55
        risk_note = f"secondary_risk={seat.primary_risk}"
    else:
        risk_score = 0.0
        risk_note = f"risk={profile.primary_risk or 'none'}"

    if profile.first_move and seat.preferred_moves and profile.first_move == seat.preferred_moves[0]:
        move_score = 1.0
        move_note = f"first_move={profile.first_move}"
    elif profile.first_move and profile.first_move in seat.preferred_moves:
        move_score = 0.75
        move_note = f"first_move={profile.first_move}"
    elif profile.second_move and profile.second_move in seat.preferred_moves:
        move_score = 0.45
        move_note = f"second_move={profile.second_move}"
    else:
        move_score = 0.0
        move_note = f"move={profile.first_move or 'none'}"

    strict_score = max(0.0, min(1.0, 1.0 - 0.5 * abs(profile.strictness - seat.preferred_strictness)))

    if profile.natural_phase_deg is not None:
        delta_rad = math.radians(profile.natural_phase_deg - seat.angle_deg)
        phase_score = 0.5 * (1.0 + math.cos(delta_rad))
        phase_note = f"phase={profile.natural_phase_deg:.1f}° vs {seat.angle_deg:.0f}°"
    else:
        phase_score = 0.5
        phase_note = "phase=n/a"

    total = (
        0.50 * risk_score
        + 0.20 * move_score
        + 0.15 * strict_score
        + 0.15 * phase_score
    )
    comps = {
        "risk": risk_score,
        "move": move_score,
        "strictness": strict_score,
        "phase": phase_score,
    }
    rationale = f"{risk_note}; {move_note}; strictness={profile.strictness:+.1f}; {phase_note}"
    return total, comps, rationale


def assign_with_the_grain_seats(
    jurors: Sequence[JurorFingerprint | ParsedVoirDire | Mapping[str, Any]],
    seat_specs: Sequence[SpinSeatSpec] = DEFAULT_QUAD_SEATS,
    *,
    natural_phase_deg: Mapping[str, float] | None = None,
    selection_report: JurySelectionReport | None = None,
) -> SeatAssignmentReport:
    """Assign jurors 1-to-1 to spin seats maximizing total natural-grain alignment.

    Uses exact k! permutation search for max(len(jurors), len(seat_specs)) <= 8,
    with deterministic greedy fallback above 8.
    """
    seats = tuple(seat_specs)
    seen_seat_ids: set[str] = set()
    for s in seats:
        if s.seat_id in seen_seat_ids:
            raise ValueError(f"duplicate seat_id {s.seat_id!r} in seat_specs")
        seen_seat_ids.add(s.seat_id)

    explicit_phase_lookup: dict[str, float] = {}
    if natural_phase_deg is not None:
        for cid, deg in natural_phase_deg.items():
            explicit_phase_lookup[str(cid)] = require_finite_float(deg, label=f"natural_phase_deg[{cid!r}]") % 360.0

    sel_phase_lookup: dict[str, float] = {}
    if selection_report is not None:
        for cid, deg in selection_report.natural_phase_deg.items():
            sel_phase_lookup[str(cid)] = float(deg) % 360.0

    profiles: list[_JurorSeatProfile] = []
    pca_phase_by_idx: dict[int, float] = {}
    seen_jids: set[str] = set()
    for j in jurors:
        cid_hint = (
            j.candidate_id
            if isinstance(j, (JurorFingerprint, ParsedVoirDire))
            else str(j.get("candidate_id") or j.get("id") or "").strip()
            if isinstance(j, Mapping)
            else ""
        )
        p_ov = explicit_phase_lookup.get(cid_hint)
        prof = _extract_seat_profile(j, phase_override=p_ov)
        if prof.candidate_id in seen_jids:
            raise ValueError(f"duplicate candidate_id {prof.candidate_id!r} in jurors")
        seen_jids.add(prof.candidate_id)
        idx = len(profiles)
        if prof.natural_phase_deg is None and prof.candidate_id in sel_phase_lookup:
            pca_phase_by_idx[idx] = sel_phase_lookup[prof.candidate_id]
        profiles.append(prof)

    n_j = len(profiles)
    n_s = len(seats)
    if n_j == 0 or n_s == 0:
        return SeatAssignmentReport(
            assignments=(),
            total_affinity=0.0,
            mean_affinity=0.0,
            min_affinity=0.0,
            search_mode="empty",
            permutations_evaluated=0,
            affinity_matrix=MappingProxyType({}),
            unassigned_juror_ids=tuple(p.candidate_id for p in profiles),
            unassigned_seat_ids=tuple(s.seat_id for s in seats),
        )

    # PCA eigenvectors in `selection_report.natural_phase_deg` are defined only up to an
    # arbitrary global O(2) rotation/reflection. Gauge-fix them onto the canonical seat dial
    # via 2D O(2) Procrustes alignment against each juror's behavioral anchor angle so seat
    # assignment is strictly invariant to arbitrary PCA sign flips and rotations.
    if pca_phase_by_idx:
        anchor_indices: list[int] = []
        anchor_degs: list[float] = []
        pca_raw_degs: list[float] = []
        for idx, raw_deg in pca_phase_by_idx.items():
            vx = 0.0
            vy = 0.0
            for seat in seats:
                _sc, comps, _rat = _seat_affinity(profiles[idx], seat)
                beh = 0.50 * comps["risk"] + 0.20 * comps["move"] + 0.15 * comps["strictness"]
                rad = math.radians(seat.angle_deg)
                vx += beh * math.cos(rad)
                vy += beh * math.sin(rad)
            if math.hypot(vx, vy) > 1e-9:
                anchor_indices.append(idx)
                anchor_degs.append(math.degrees(math.atan2(vy, vx)) % 360.0)
                pca_raw_degs.append(raw_deg)
        if (
            len(anchor_indices) >= 2
            and max(_circular_abs_diff_deg(anchor_degs[0], a) for a in anchor_degs[1:]) > 1e-3
            and max(_circular_abs_diff_deg(pca_raw_degs[0], p) for p in pca_raw_degs[1:]) > 1e-3
        ):
            _mae, rot_deg, reflected, _aligned, _errs = _procrustes_align_phases_2d(
                anchor_degs, pca_raw_degs
            )
            sign = -1.0 if reflected else 1.0
            for idx, raw_deg in pca_phase_by_idx.items():
                p_old = profiles[idx]
                profiles[idx] = _JurorSeatProfile(
                    candidate_id=p_old.candidate_id,
                    primary_risk=p_old.primary_risk,
                    secondary_risk=p_old.secondary_risk,
                    first_move=p_old.first_move,
                    second_move=p_old.second_move,
                    strictness=p_old.strictness,
                    natural_phase_deg=(sign * raw_deg + rot_deg) % 360.0,
                )

    # Compute full affinity matrix [j_idx][s_idx]
    scores_mat: list[list[float]] = []
    comps_mat: list[list[dict[str, float]]] = []
    rats_mat: list[list[str]] = []
    aff_map: dict[str, Mapping[str, float]] = {}
    for prof in profiles:
        s_row: list[float] = []
        c_row: list[dict[str, float]] = []
        r_row: list[str] = []
        j_dict: dict[str, float] = {}
        for seat in seats:
            sc, comp_s, rat = _seat_affinity(prof, seat)
            s_row.append(sc)
            c_row.append(comp_s)
            r_row.append(rat)
            j_dict[seat.seat_id] = sc
        scores_mat.append(s_row)
        comps_mat.append(c_row)
        rats_mat.append(r_row)
        aff_map[prof.candidate_id] = MappingProxyType(j_dict)

    evals = 0
    matched_pairs: list[tuple[int, int]] = []  # (juror_idx, seat_idx)

    if max(n_j, n_s) <= 8:
        search_mode = "exact"
        best_key: tuple[float, float, tuple[tuple[str, str], ...]] | None = None
        best_pairs: list[tuple[int, int]] = []
        if n_j <= n_s:
            for perm in itertools.permutations(range(n_s), n_j):
                evals += 1
                pair_scores = [scores_mat[ji][perm[ji]] for ji in range(n_j)]
                tot = math.fsum(pair_scores)
                mn = min(pair_scores)
                tie_key = tuple(
                    sorted((seats[perm[ji]].seat_id, profiles[ji].candidate_id) for ji in range(n_j))
                )
                key = (-round(tot, 12), -round(mn, 12), tie_key)
                if best_key is None or key < best_key:
                    best_key = key
                    best_pairs = [(ji, perm[ji]) for ji in range(n_j)]
        else:
            for perm in itertools.permutations(range(n_j), n_s):
                evals += 1
                pair_scores = [scores_mat[perm[si]][si] for si in range(n_s)]
                tot = math.fsum(pair_scores)
                mn = min(pair_scores)
                tie_key = tuple(
                    sorted((seats[si].seat_id, profiles[perm[si]].candidate_id) for si in range(n_s))
                )
                key = (-round(tot, 12), -round(mn, 12), tie_key)
                if best_key is None or key < best_key:
                    best_key = key
                    best_pairs = [(perm[si], si) for si in range(n_s)]
        matched_pairs = best_pairs
    else:
        search_mode = "greedy"
        all_edges = [
            (-round(scores_mat[ji][si], 12), profiles[ji].candidate_id, seats[si].seat_id, ji, si)
            for ji in range(n_j)
            for si in range(n_s)
        ]
        all_edges.sort()
        used_j: set[int] = set()
        used_s: set[int] = set()
        target_m = min(n_j, n_s)
        for _neg_sc, _cid, _sid, ji, si in all_edges:
            evals += 1
            if ji in used_j or si in used_s:
                continue
            used_j.add(ji)
            used_s.add(si)
            matched_pairs.append((ji, si))
            if len(matched_pairs) >= target_m:
                break

    matched_pairs.sort(key=lambda pair: (seats[pair[1]].angle_deg, seats[pair[1]].seat_id))
    assignments: list[SeatAssignment] = []
    assigned_j: set[int] = set()
    assigned_s: set[int] = set()
    for ji, si in matched_pairs:
        assigned_j.add(ji)
        assigned_s.add(si)
        seat = seats[si]
        prof = profiles[ji]
        assignments.append(
            SeatAssignment(
                candidate_id=prof.candidate_id,
                seat_id=seat.seat_id,
                angle_deg=seat.angle_deg,
                title=seat.title,
                focus=seat.focus,
                affinity_score=scores_mat[ji][si],
                component_scores=MappingProxyType(comps_mat[ji][si]),
                rationale=rats_mat[ji][si],
            )
        )

    tot_aff = math.fsum(a.affinity_score for a in assignments)
    mean_aff = tot_aff / len(assignments) if assignments else 0.0
    min_aff = min((a.affinity_score for a in assignments), default=0.0)
    unassigned_j = tuple(profiles[i].candidate_id for i in range(n_j) if i not in assigned_j)
    unassigned_s = tuple(seats[i].seat_id for i in range(n_s) if i not in assigned_s)

    return SeatAssignmentReport(
        assignments=tuple(assignments),
        total_affinity=tot_aff,
        mean_affinity=mean_aff,
        min_affinity=min_aff,
        search_mode=search_mode,
        permutations_evaluated=evals,
        affinity_matrix=MappingProxyType(aff_map),
        unassigned_juror_ids=unassigned_j,
        unassigned_seat_ids=unassigned_s,
    )


# ---------------------------------------------------------------------------
# 6. Statistical Persistence Evaluator (Mantel Spearman + 2D Procrustes)
# ---------------------------------------------------------------------------


def _average_ranks(vals: Sequence[float]) -> list[float]:
    n = len(vals)
    indexed = sorted(range(n), key=lambda i: vals[i])
    ranks = [0.0] * n
    pos = 0
    while pos < n:
        end = pos + 1
        while end < n and vals[indexed[end]] == vals[indexed[pos]]:
            end += 1
        avg_rank = 0.5 * (pos + end - 1) + 1.0
        for idx in range(pos, end):
            ranks[indexed[idx]] = avg_rank
        pos = end
    return ranks


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    mx = math.fsum(xs) / n
    my = math.fsum(ys) / n
    dx = [x - mx for x in xs]
    dy = [y - my for y in ys]
    sx = math.sqrt(math.fsum(x * x for x in dx))
    sy = math.sqrt(math.fsum(y * y for y in dy))
    if sx <= _RESIDUAL_ZERO_EPS or sy <= _RESIDUAL_ZERO_EPS:
        return 0.0
    r = math.fsum(a * b for a, b in zip(dx, dy)) / (sx * sy)
    return max(-1.0, min(1.0, r))


def _circular_abs_diff_deg(a: float, b: float) -> float:
    return abs(((a - b + 180.0) % 360.0) - 180.0)


def _procrustes_align_phases_2d(
    phases_a: Sequence[float],
    phases_b: Sequence[float],
) -> tuple[float, float, bool, list[float], list[float]]:
    """Find optimal 2D O(2) rotation/reflection aligning phases_b onto phases_a.

    Returns ``(mean_abs_error_deg, rotation_deg, reflected, aligned_b_deg, per_item_err_deg)``.
    """
    n = len(phases_a)
    if n == 0:
        return 90.0, 0.0, False, [], []

    best_err = float("inf")
    best_score = -1.0
    best_rot = 0.0
    best_reflected = False
    best_aligned: list[float] = []
    best_per_err: list[float] = []

    for sign, is_reflected in ((1.0, False), (-1.0, True)):
        cos_sum = 0.0
        sin_sum = 0.0
        for ta, tb in zip(phases_a, phases_b):
            delta_rad = math.radians(ta - sign * tb)
            cos_sum += math.cos(delta_rad)
            sin_sum += math.sin(delta_rad)
        score = math.hypot(cos_sum, sin_sum)
        if score > _RESIDUAL_ZERO_EPS:
            cand_rots = [math.degrees(math.atan2(sin_sum, cos_sum)) % 360.0]
        else:
            # Exact circular symmetry: all rotations tie on L2 chord objective; choose best L1 MAE.
            cand_rots = sorted({0.0, *(((ta - sign * tb) % 360.0) for ta, tb in zip(phases_a, phases_b))})
        for rot_deg in cand_rots:
            aligned = [(sign * tb + rot_deg) % 360.0 for tb in phases_b]
            per_err = [_circular_abs_diff_deg(ta, ab) for ta, ab in zip(phases_a, aligned)]
            mean_err = math.fsum(per_err) / n
            if (mean_err < best_err - 1e-12) or (
                abs(mean_err - best_err) <= 1e-12 and score > best_score + 1e-12
            ):
                best_err = mean_err
                best_score = score
                best_rot = rot_deg
                best_reflected = is_reflected
                best_aligned = aligned
                best_per_err = per_err

    return best_err, best_rot, best_reflected, best_aligned, best_per_err


def _procrustes_permutation_null_2d(
    phases_a: Sequence[float],
    phases_b: Sequence[float],
    observed_mae_deg: float,
    *,
    permutations: int,
    seed: int,
) -> tuple[float, float, float]:
    """Compute honest Monte Carlo permutation null for 2D O(2) Procrustes angular MAE.

    Uses a fresh deterministic ``random.Random(seed)`` per call and precomputed trig tables
    matching ``_procrustes_align_phases_2d`` identically. Returns
    ``(null_mean_deg, null_p05_deg, procrustes_p_value)``.
    """
    n = len(phases_a)
    if n < 2 or permutations < 1:
        return 90.0, 90.0, 1.0

    rad_a = [math.radians(a) for a in phases_a]
    rad_b = [math.radians(b) for b in phases_b]
    ca = [math.cos(r) for r in rad_a]
    sa = [math.sin(r) for r in rad_a]
    cb = [math.cos(r) for r in rad_b]
    sb = [math.sin(r) for r in rad_b]
    pa = list(phases_a)
    pb = list(phases_b)

    proc_rng = random.Random(seed)
    perm = list(range(n))
    null_maes: list[float] = []
    le_count = 0
    thresh = observed_mae_deg + 1e-12

    for _ in range(permutations):
        proc_rng.shuffle(perm)
        best_err = float("inf")
        for sign in (1.0, -1.0):
            cos_sum = 0.0
            sin_sum = 0.0
            if sign > 0.0:
                for i in range(n):
                    j = perm[i]
                    cos_sum += ca[i] * cb[j] + sa[i] * sb[j]
                    sin_sum += sa[i] * cb[j] - ca[i] * sb[j]
            else:
                for i in range(n):
                    j = perm[i]
                    cos_sum += ca[i] * cb[j] - sa[i] * sb[j]
                    sin_sum += sa[i] * cb[j] + ca[i] * sb[j]
            score = math.hypot(cos_sum, sin_sum)
            if score > _RESIDUAL_ZERO_EPS:
                rot_deg = math.degrees(math.atan2(sin_sum, cos_sum)) % 360.0
                err_sum = 0.0
                for i in range(n):
                    aligned = (sign * pb[perm[i]] + rot_deg) % 360.0
                    err_sum += abs(((pa[i] - aligned + 180.0) % 360.0) - 180.0)
                mean_err = err_sum / n
                if mean_err < best_err:
                    best_err = mean_err
            else:
                cand_rots = sorted({0.0, *(((pa[i] - sign * pb[perm[i]]) % 360.0) for i in range(n))})
                for rot_deg in cand_rots:
                    err_sum = 0.0
                    for i in range(n):
                        aligned = (sign * pb[perm[i]] + rot_deg) % 360.0
                        err_sum += abs(((pa[i] - aligned + 180.0) % 360.0) - 180.0)
                    mean_err = err_sum / n
                    if mean_err < best_err:
                        best_err = mean_err
        null_maes.append(best_err)
        if best_err <= thresh:
            le_count += 1

    null_mean = math.fsum(null_maes) / len(null_maes)
    null_maes.sort()
    pos = 0.05 * (len(null_maes) - 1)
    lo = int(math.floor(pos))
    hi = min(len(null_maes) - 1, lo + 1)
    frac = pos - lo
    null_p05 = null_maes[lo] * (1.0 - frac) + null_maes[hi] * frac
    p_val = (le_count + 1) / (permutations + 1)
    return null_mean, null_p05, p_val


def _pairwise_cosine_distance_matrix(
    unit_rows: Sequence[tuple[float, ...]],
    centroid_indices: set[int],
) -> list[list[float]]:
    m = len(unit_rows)
    dist = [[0.0] * m for _ in range(m)]
    for i in range(m):
        for j in range(i + 1, m):
            if i in centroid_indices and j in centroid_indices:
                d = 0.0
            elif i in centroid_indices or j in centroid_indices:
                d = 1.0
            else:
                cos_val = max(-1.0, min(1.0, _dot(unit_rows[i], unit_rows[j])))
                d = 1.0 - cos_val
            dist[i][j] = d
            dist[j][i] = d
    return dist


def _normalize_fp_map(
    fps: Sequence[JurorFingerprint] | Mapping[str, JurorFingerprint],
    *,
    label: str,
) -> dict[str, JurorFingerprint]:
    out: dict[str, JurorFingerprint] = {}
    if isinstance(fps, Mapping):
        for k, fp in fps.items():
            cid = str(k)
            out[cid] = fp
    else:
        for fp in fps:
            if fp.candidate_id in out:
                raise ValueError(f"duplicate candidate_id {fp.candidate_id!r} in {label}")
            out[fp.candidate_id] = fp
    return out


@dataclass(frozen=True)
class PhasePersistenceReport:
    channel: str
    shared_ids: tuple[str, ...]
    shared_count: int
    sufficient_sample: bool
    mantel_spearman_rho: float
    permutation_p_value: float
    permutations: int
    seed: int
    procrustes_mean_abs_error_deg: float
    procrustes_random_baseline_deg: float
    procrustes_improvement_vs_random_deg: float
    procrustes_rotation_deg: float
    procrustes_reflected: bool
    phases_a_deg: Mapping[str, float]
    phases_b_deg: Mapping[str, float]
    phases_b_aligned_deg: Mapping[str, float]
    per_candidate_abs_error_deg: Mapping[str, float]
    note: str | None = None
    procrustes_null_mean_deg: float = 90.0
    procrustes_null_p05_deg: float = 90.0
    procrustes_p_value: float = 1.0
    procrustes_improvement_vs_null_deg: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "channel": self.channel,
            "shared_ids": list(self.shared_ids),
            "shared_count": self.shared_count,
            "sufficient_sample": self.sufficient_sample,
            "mantel_spearman_rho": round(self.mantel_spearman_rho, 6),
            "permutation_p_value": round(self.permutation_p_value, 6),
            "permutations": self.permutations,
            "seed": self.seed,
            "procrustes_mean_abs_error_deg": round(self.procrustes_mean_abs_error_deg, 3),
            "procrustes_random_baseline_deg": self.procrustes_random_baseline_deg,
            "procrustes_improvement_vs_random_deg": round(self.procrustes_improvement_vs_random_deg, 3),
            "procrustes_null_mean_deg": round(self.procrustes_null_mean_deg, 3),
            "procrustes_null_p05_deg": round(self.procrustes_null_p05_deg, 3),
            "procrustes_p_value": round(self.procrustes_p_value, 6),
            "procrustes_improvement_vs_null_deg": round(self.procrustes_improvement_vs_null_deg, 3),
            "procrustes_rotation_deg": round(self.procrustes_rotation_deg, 3),
            "procrustes_reflected": self.procrustes_reflected,
            "phases_a_deg": {k: round(v, 3) for k, v in self.phases_a_deg.items()},
            "phases_b_deg": {k: round(v, 3) for k, v in self.phases_b_deg.items()},
            "phases_b_aligned_deg": {k: round(v, 3) for k, v in self.phases_b_aligned_deg.items()},
            "per_candidate_abs_error_deg": {k: round(v, 3) for k, v in self.per_candidate_abs_error_deg.items()},
            "note": self.note,
        }


def measure_phase_persistence(
    fps_a: Sequence[JurorFingerprint] | Mapping[str, JurorFingerprint],
    fps_b: Sequence[JurorFingerprint] | Mapping[str, JurorFingerprint],
    *,
    channel: str = "fused",
    permutations: int = 2000,
    seed: int = 42,
    mean_center: bool = True,
    require_competent: bool = False,
    decision_weight: float = 1.0,
    spectrum_weight: float = 1.0,
    fpr_weight: float = 1.0,
) -> PhasePersistenceReport:
    """Measure out-of-sample Probe A -> Probe B agent phase persistence.

    Computes:
      1. Mantel Spearman rank correlation (rho) between upper-triangular pairwise cosine
         distance matrices of Probe A and Probe B + exact Monte Carlo permutation p-value.
      2. 2D O(2) Procrustes-aligned angular repeatability with honest Monte Carlo
         permutation null (mean MAE, p05, p-value, and improvement vs. null) alongside
         the legacy 90.0-degree analytical reference.
    """
    if isinstance(permutations, bool) or not isinstance(permutations, int) or permutations < 1:
        raise ValueError(f"permutations must be an integer >= 1, got {permutations!r}")
    dw = require_finite_nonneg(decision_weight, label="decision_weight")
    sw = require_finite_nonneg(spectrum_weight, label="spectrum_weight")
    fw = require_finite_nonneg(fpr_weight, label="fpr_weight")

    map_a = _normalize_fp_map(fps_a, label="fps_a")
    map_b = _normalize_fp_map(fps_b, label="fps_b")

    shared_ids = sorted(set(map_a.keys()) & set(map_b.keys()))
    if require_competent:
        shared_ids = [
            cid for cid in shared_ids if map_a[cid].competence_passed and map_b[cid].competence_passed
        ]

    n = len(shared_ids)
    if n < 3:
        return PhasePersistenceReport(
            channel=channel,
            shared_ids=tuple(shared_ids),
            shared_count=n,
            sufficient_sample=False,
            mantel_spearman_rho=0.0,
            permutation_p_value=1.0,
            permutations=permutations,
            seed=seed,
            procrustes_mean_abs_error_deg=90.0,
            procrustes_random_baseline_deg=90.0,
            procrustes_improvement_vs_random_deg=0.0,
            procrustes_rotation_deg=0.0,
            procrustes_reflected=False,
            phases_a_deg=MappingProxyType({}),
            phases_b_deg=MappingProxyType({}),
            phases_b_aligned_deg=MappingProxyType({}),
            per_candidate_abs_error_deg=MappingProxyType({}),
            note=f"Need at least 3 shared candidates for Mantel persistence test (got {n}).",
            procrustes_null_mean_deg=90.0,
            procrustes_null_p05_deg=90.0,
            procrustes_p_value=1.0,
            procrustes_improvement_vs_null_deg=0.0,
        )

    shared_fps_a = [map_a[cid] for cid in shared_ids]
    shared_fps_b = [map_b[cid] for cid in shared_ids]
    vecs_a, centered_a = _build_pool_channel_vectors(
        shared_fps_a,
        channel,
        mean_center=mean_center,
        decision_weight=dw,
        spectrum_weight=sw,
        fpr_weight=fw,
    )
    vecs_b, centered_b = _build_pool_channel_vectors(
        shared_fps_b,
        channel,
        mean_center=mean_center,
        decision_weight=dw,
        spectrum_weight=sw,
        fpr_weight=fw,
    )

    unit_a, cent_a, ea, _ra, pca_a, phases_a = _compute_residual_spectral_state(
        vecs_a, mean_center=mean_center and not centered_a
    )
    unit_b, cent_b, eb, _rb, pca_b, phases_b = _compute_residual_spectral_state(
        vecs_b, mean_center=mean_center and not centered_b
    )

    dist_a = _pairwise_cosine_distance_matrix(unit_a, cent_a)
    dist_b = _pairwise_cosine_distance_matrix(unit_b, cent_b)

    pairs = [(i, j) for i in range(n) for j in range(i + 1, n)]
    vec_da = [round(dist_a[i][j], 12) for i, j in pairs]
    vec_db = [round(dist_b[i][j], 12) for i, j in pairs]

    ranks_a = _average_ranks(vec_da)
    ranks_b = _average_ranks(vec_db)
    rho_obs = _pearson(ranks_a, ranks_b)

    # Precompute centered rank vector for A and symmetric centered rank matrix for B.
    # Permuting candidate labels on B preserves the exact multiset of upper-triangular ranks!
    p_len = len(pairs)
    mean_ra = math.fsum(ranks_a) / p_len
    mean_rb = math.fsum(ranks_b) / p_len
    ca = [r - mean_ra for r in ranks_a]
    cb = [r - mean_rb for r in ranks_b]
    norm_a = math.sqrt(math.fsum(x * x for x in ca))
    norm_b = math.sqrt(math.fsum(x * x for x in cb))

    if norm_a <= _RESIDUAL_ZERO_EPS or norm_b <= _RESIDUAL_ZERO_EPS:
        rho_obs = 0.0
        p_value = 1.0
    else:
        denom = norm_a * norm_b
        rb_mat = [[0.0] * n for _ in range(n)]
        for idx, (i, j) in enumerate(pairs):
            val = cb[idx]
            rb_mat[i][j] = val
            rb_mat[j][i] = val

        rng = random.Random(seed)
        perm = list(range(n))
        ge_count = 0
        thresh = rho_obs - 1e-12
        for _ in range(permutations):
            rng.shuffle(perm)
            num = 0.0
            for idx, (i, j) in enumerate(pairs):
                num += ca[idx] * rb_mat[perm[i]][perm[j]]
            rho_perm = num / denom
            if rho_perm >= thresh:
                ge_count += 1
        p_value = (ge_count + 1) / (permutations + 1)

    baseline = 90.0
    notes: list[str] = []

    unparsed_count = sum(
        1 for cid in shared_ids if (not map_a[cid].parse_ok) or (not map_b[cid].parse_ok)
    )
    if unparsed_count > 0:
        notes.append(
            f"{unparsed_count}/{n} shared candidate(s) had parse_ok=False on Probe A or Probe B (pass require_competent=True to exclude)."
        )

    valid_indices = [
        i
        for i in range(n)
        if math.hypot(pca_a[i][0], pca_a[i][1]) >= _RESIDUAL_ZERO_EPS
        and math.hypot(pca_b[i][0], pca_b[i][1]) >= _RESIDUAL_ZERO_EPS
    ]
    rank_a = sum(1 for lam in ea if lam > 1e-12 * max(max(ea, default=0.0), 1.0))
    rank_b = sum(1 for lam in eb if lam > 1e-12 * max(max(eb, default=0.0), 1.0))

    if len(valid_indices) < 2:
        mae_deg = baseline
        rot_deg = 0.0
        reflected = False
        aligned_b_map: dict[str, float] = {}
        per_err_map: dict[str, float] = {}
        null_mean_deg = baseline
        null_p05_deg = baseline
        proc_p_val = 1.0
        notes.append(
            f"Degenerate residual geometry ({len(valid_indices)}/{n} candidates have non-zero 2D PCA projection); Procrustes phase repeatability is undefined (baseline 90.0°)."
        )
    else:
        va = [phases_a[i] for i in valid_indices]
        vb = [phases_b[i] for i in valid_indices]
        mae_deg, rot_deg, reflected, aligned_v, per_err_v = _procrustes_align_phases_2d(va, vb)
        null_mean_deg, null_p05_deg, proc_p_val = _procrustes_permutation_null_2d(
            va, vb, mae_deg, permutations=permutations, seed=seed
        )
        sign = -1.0 if reflected else 1.0
        aligned_b_map = {
            shared_ids[i]: (sign * phases_b[i] + rot_deg) % 360.0 for i in valid_indices
        }
        per_err_map = {shared_ids[idx]: per_err_v[k_i] for k_i, idx in enumerate(valid_indices)}
        if len(valid_indices) < n:
            notes.append(
                f"Excluded {n - len(valid_indices)} candidate(s) with zero 2D PCA radius from Procrustes phase alignment."
            )
        if rank_a < 2 or rank_b < 2:
            notes.append(
                f"Collinear 1D residual subspace (rank_a={rank_a}, rank_b={rank_b} < 2); 2D PCA phase angles collapse onto {{0°, 180°}}."
            )

    return PhasePersistenceReport(
        channel=channel,
        shared_ids=tuple(shared_ids),
        shared_count=n,
        sufficient_sample=True,
        mantel_spearman_rho=rho_obs,
        permutation_p_value=p_value,
        permutations=permutations,
        seed=seed,
        procrustes_mean_abs_error_deg=mae_deg,
        procrustes_random_baseline_deg=baseline,
        procrustes_improvement_vs_random_deg=baseline - mae_deg,
        procrustes_rotation_deg=rot_deg,
        procrustes_reflected=reflected,
        phases_a_deg=MappingProxyType({cid: phases_a[i] for i, cid in enumerate(shared_ids)}),
        phases_b_deg=MappingProxyType({cid: phases_b[i] for i, cid in enumerate(shared_ids)}),
        phases_b_aligned_deg=MappingProxyType(aligned_b_map),
        per_candidate_abs_error_deg=MappingProxyType(per_err_map),
        note=" ".join(notes) if notes else None,
        procrustes_null_mean_deg=null_mean_deg,
        procrustes_null_p05_deg=null_p05_deg,
        procrustes_p_value=proc_p_val,
        procrustes_improvement_vs_null_deg=null_mean_deg - mae_deg,
    )


# ---------------------------------------------------------------------------
# 7. Jury A/B Statistical Evaluator
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ArmEvaluation:
    arm_name: str
    juror_count: int
    recall: float
    precision: float
    f1: float
    unique_tp_count: int
    total_false_positives: int
    raw_false_positives_sum: int
    mean_pairwise_jaccard: float
    mean_pairwise_tp_jaccard: float
    union_tp_ids: tuple[str, ...]
    union_fp_ids: tuple[str, ...]
    missed_gt_ids: tuple[str, ...]
    exclusive_discoveries: Mapping[str, tuple[str, ...]]
    exclusive_tp_discoveries: Mapping[str, tuple[str, ...]]
    total_exclusive_tp_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "arm_name": self.arm_name,
            "juror_count": self.juror_count,
            "recall": round(self.recall, 6),
            "precision": round(self.precision, 6),
            "f1": round(self.f1, 6),
            "unique_tp_count": self.unique_tp_count,
            "total_false_positives": self.total_false_positives,
            "raw_false_positives_sum": self.raw_false_positives_sum,
            "mean_pairwise_jaccard": round(self.mean_pairwise_jaccard, 6),
            "mean_pairwise_tp_jaccard": round(self.mean_pairwise_tp_jaccard, 6),
            "union_tp_ids": list(self.union_tp_ids),
            "union_fp_ids": list(self.union_fp_ids),
            "missed_gt_ids": list(self.missed_gt_ids),
            "exclusive_discoveries": {k: list(v) for k, v in self.exclusive_discoveries.items()},
            "exclusive_tp_discoveries": {k: list(v) for k, v in self.exclusive_tp_discoveries.items()},
            "total_exclusive_tp_count": self.total_exclusive_tp_count,
        }


@dataclass(frozen=True)
class JuryABReport:
    ground_truth_count: int
    arms: Mapping[str, ArmEvaluation]
    arms_ranked_by_recall: tuple[str, ...]
    best_recall_arm: str | None
    lowest_overlap_arm: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ground_truth_count": self.ground_truth_count,
            "arms": {k: v.to_dict() for k, v in self.arms.items()},
            "arms_ranked_by_recall": list(self.arms_ranked_by_recall),
            "best_recall_arm": self.best_recall_arm,
            "lowest_overlap_arm": self.lowest_overlap_arm,
        }


def _materialize_id_set(items: Iterable[str], *, label: str) -> frozenset[str]:
    if isinstance(items, (str, bytes, bytearray)):
        raise ValueError(f"{label} must be an iterable of finding IDs, not {type(items).__name__}")
    out: set[str] = set()
    for item in items:
        if not isinstance(item, str):
            raise ValueError(f"{label} items must be str, got {type(item).__name__}")
        cleaned = item.strip()
        if cleaned:
            out.add(cleaned)
    return frozenset(out)


def _mean_pairwise_jaccard(sets: Sequence[frozenset[str]]) -> float:
    n = len(sets)
    if n < 2:
        return 0.0
    total = 0.0
    pairs = 0
    for i in range(n):
        for j in range(i + 1, n):
            union = sets[i] | sets[j]
            total += (len(sets[i] & sets[j]) / len(union)) if union else 0.0
            pairs += 1
    return total / pairs


def evaluate_jury_ab(
    arms_findings: Mapping[str, Mapping[str, Iterable[str]] | Sequence[Iterable[str]]],
    ground_truth_ids: Iterable[str],
) -> JuryABReport:
    """Evaluate multi-juror A/B arms against ground-truth defect IDs."""
    if not isinstance(arms_findings, Mapping):
        raise ValueError(f"arms_findings must be a Mapping, got {type(arms_findings).__name__}")
    gt = _materialize_id_set(ground_truth_ids, label="ground_truth_ids")

    arms_out: dict[str, ArmEvaluation] = {}
    for arm_name, juror_data in arms_findings.items():
        if not isinstance(arm_name, str) or not arm_name.strip():
            raise ValueError(f"arm_name must be a non-empty str, got {arm_name!r}")
        if isinstance(juror_data, Mapping):
            juror_sets: dict[str, frozenset[str]] = {}
            for jid, fids in juror_data.items():
                jkey = str(jid)
                if jkey in juror_sets:
                    raise ValueError(f"duplicate juror key {jkey!r} in arm {arm_name!r}")
                juror_sets[jkey] = _materialize_id_set(fids, label=f"{arm_name}[{jid!r}]")
        elif isinstance(juror_data, Sequence) and not isinstance(juror_data, (str, bytes, bytearray)):
            juror_sets = {
                f"juror_{idx}": _materialize_id_set(fids, label=f"{arm_name}[{idx}]")
                for idx, fids in enumerate(juror_data)
            }
        else:
            raise ValueError(
                f"findings for arm {arm_name!r} must be a mapping or sequence of finding iterables"
            )

        ordered_jids = sorted(juror_sets.keys())
        all_sets = [juror_sets[jid] for jid in ordered_jids]
        tp_sets = [s & gt for s in all_sets]

        union_all: set[str] = set()
        for s in all_sets:
            union_all.update(s)
        union_tp = union_all & gt
        union_fp = union_all - gt
        missed_gt = gt - union_tp

        recall = (len(union_tp) / len(gt)) if gt else 0.0
        precision = (len(union_tp) / len(union_all)) if union_all else 0.0
        f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 0.0 else 0.0
        raw_fp_sum = sum(len(s - gt) for s in all_sets)

        excl_all: dict[str, tuple[str, ...]] = {}
        excl_tp: dict[str, tuple[str, ...]] = {}
        for idx, jid in enumerate(ordered_jids):
            others_union: set[str] = set()
            for oidx, os in enumerate(all_sets):
                if oidx != idx:
                    others_union.update(os)
            only_here = all_sets[idx] - others_union
            excl_all[jid] = tuple(sorted(only_here))
            excl_tp[jid] = tuple(sorted(only_here & gt))

        arms_out[arm_name] = ArmEvaluation(
            arm_name=arm_name,
            juror_count=len(ordered_jids),
            recall=recall,
            precision=precision,
            f1=f1,
            unique_tp_count=len(union_tp),
            total_false_positives=len(union_fp),
            raw_false_positives_sum=raw_fp_sum,
            mean_pairwise_jaccard=_mean_pairwise_jaccard(all_sets),
            mean_pairwise_tp_jaccard=_mean_pairwise_jaccard(tp_sets),
            union_tp_ids=tuple(sorted(union_tp)),
            union_fp_ids=tuple(sorted(union_fp)),
            missed_gt_ids=tuple(sorted(missed_gt)),
            exclusive_discoveries=MappingProxyType(excl_all),
            exclusive_tp_discoveries=MappingProxyType(excl_tp),
            total_exclusive_tp_count=sum(len(v) for v in excl_tp.values()),
        )

    ranked = tuple(
        sorted(
            arms_out.keys(),
            key=lambda a: (
                -round(arms_out[a].recall, 12),
                -round(arms_out[a].precision, 12),
                round(arms_out[a].mean_pairwise_jaccard, 12),
                a,
            ),
        )
    )
    best_recall = ranked[0] if ranked else None
    multi_juror_arms = [a for a in arms_out if arms_out[a].juror_count >= 2]
    overlap_pool = multi_juror_arms if multi_juror_arms else list(arms_out.keys())
    lowest_overlap = (
        min(
            overlap_pool,
            key=lambda a: (round(arms_out[a].mean_pairwise_jaccard, 12), -round(arms_out[a].recall, 12), a),
        )
        if overlap_pool
        else None
    )

    return JuryABReport(
        ground_truth_count=len(gt),
        arms=MappingProxyType(arms_out),
        arms_ranked_by_recall=ranked,
        best_recall_arm=best_recall,
        lowest_overlap_arm=lowest_overlap,
    )


# ---------------------------------------------------------------------------
# 8. Human-Readable Formatters & CLI (`python -m prism.jury`)
# ---------------------------------------------------------------------------


def format_selection_report(report: JurySelectionReport) -> str:
    constraints: list[str] = []
    if report.min_effort is not None:
        constraints.append(f"min_effort={report.min_effort}")
    if report.max_per_family is not None:
        constraints.append(f"max_per_family={report.max_per_family}")
    if report.max_per_vendor is not None:
        constraints.append(f"max_per_vendor={report.max_per_vendor}")
    c_suffix = (", " + ", ".join(constraints)) if constraints else ""
    lines = [
        f"Prism Voir Dire — Orthogonal Jury Selection (channel={report.channel}, k={report.requested_k}, mode={report.search_mode}{c_suffix})",
        f"  Qualified: {len(report.qualified_ids)} | Disqualified: {len(report.disqualified)} | Effort-excluded: {len(report.effort_excluded)} | Family-capped: {len(report.family_capped)} | Vendor-capped: {len(report.vendor_capped)} | Collinear centroids: {len(report.collinear_centroid_ids)}",
        f"  Selected Jury: {', '.join(report.selected_ids) if report.selected_ids else '(none)'}",
        f"  Gram det(G_S): {report.selected_gram_det:.4f} | max |cos|: {report.max_abs_offdiag_cos:.4f} | effective_rank: {report.effective_rank:.3f} | angular_spread: {report.angular_spread_score:.4f}",
    ]
    if report.selected_phases_deg:
        phase_str = ", ".join(f"{cid}={deg:.1f}°" for cid, deg in report.selected_phases_deg.items())
        lines.append(f"  Selected Natural Phases: {phase_str}")
    if report.disqualified:
        lines.append("  Disqualified:")
        for d in report.disqualified:
            lines.append(f"    - {d['candidate_id']}: {d['reason']}")
    if report.effort_excluded:
        lines.append("  Effort Excluded:")
        for d in report.effort_excluded:
            lines.append(f"    - {d['candidate_id']}: {d['reason']}")
    if report.family_capped:
        lines.append("  Family Capped:")
        for d in report.family_capped:
            lines.append(f"    - {d['candidate_id']}: {d['reason']}")
    if report.pool_diversity_warning:
        lines.append(f"  WARNING: {report.pool_diversity_warning}")
    return "\n".join(lines)


def format_seat_assignment_report(report: SeatAssignmentReport) -> str:
    lines = [
        f"Prism Voir Dire — With-the-Grain Spin Seat Assignment (mode={report.search_mode}, evals={report.permutations_evaluated})",
        f"  Total Affinity: {report.total_affinity:.4f} | Mean: {report.mean_affinity:.4f} | Min: {report.min_affinity:.4f}",
    ]
    for a in report.assignments:
        lines.append(
            f"  {a.angle_deg:5.0f}° [{a.title}] <- {a.candidate_id} (affinity={a.affinity_score:.3f}; {a.rationale})"
        )
    if report.unassigned_juror_ids:
        lines.append(f"  Unassigned Jurors: {', '.join(report.unassigned_juror_ids)}")
    if report.unassigned_seat_ids:
        lines.append(f"  Unassigned Seats: {', '.join(report.unassigned_seat_ids)}")
    return "\n".join(lines)


def format_persistence_report(report: PhasePersistenceReport) -> str:
    lines = [
        f"Prism Voir Dire — Phase Persistence (channel={report.channel}, shared={report.shared_count})",
        f"  Mantel Spearman rho: {report.mantel_spearman_rho:.4f} (p={report.permutation_p_value:.4f}, perms={report.permutations}, seed={report.seed})",
        f"  Procrustes 2D Angular MAE: {report.procrustes_mean_abs_error_deg:.2f}° (baseline={report.procrustes_random_baseline_deg:.1f}°, improvement={report.procrustes_improvement_vs_random_deg:+.2f}°, rot={report.procrustes_rotation_deg:.1f}°, reflected={report.procrustes_reflected})",
        f"  Procrustes Permutation Null (perms={report.permutations}, seed={report.seed}): null_mean={report.procrustes_null_mean_deg:.2f}°, p05={report.procrustes_null_p05_deg:.2f}°, vs_null={report.procrustes_improvement_vs_null_deg:+.2f}°, p={report.procrustes_p_value:.4f}",
    ]
    if report.note:
        lines.append(f"  Note: {report.note}")
    return "\n".join(lines)


def format_ab_report(report: JuryABReport) -> str:
    lines = [f"Prism Voir Dire — Jury A/B Evaluation (ground_truth={report.ground_truth_count})"]
    for arm_name in report.arms_ranked_by_recall:
        ev = report.arms[arm_name]
        lines.append(
            f"  {arm_name}: recall={ev.recall:.3f} ({ev.unique_tp_count}/{report.ground_truth_count}) "
            f"precision={ev.precision:.3f} fp={ev.total_false_positives} "
            f"jaccard={ev.mean_pairwise_jaccard:.3f} excl_tp={ev.total_exclusive_tp_count}"
        )
    return "\n".join(lines)


def _infer_probe_id_from_text(raw_text: str) -> str | None:
    obj, _err = _extract_tagged_json_object(raw_text)
    if obj is None:
        return None
    raw_pid = obj.get("probe_id")
    if not isinstance(raw_pid, str):
        return None
    norm = _normalize_label(raw_pid)
    if norm.startswith("PROBE_"):
        norm = norm[len("PROBE_") :]
    return norm if norm in PROBE_SPECS else None


def _extract_entry_raw_text(entry: Mapping[str, Any]) -> str:
    for key in ("raw_text", "response", "text"):
        if key in entry and entry[key] is not None:
            return str(entry[key])
    return ""


def _load_fingerprints_from_json(
    path: str | Path,
    *,
    default_probe_id: str | None = None,
    forced_probe_id: str | None = None,
    strict_probe_metadata: bool = False,
) -> list[JurorFingerprint]:
    """Load Voir Dire response JSON (flexible mapping or list schema) into JurorFingerprints."""
    raw = read_text_file(Path(path))
    data = json.loads(raw)

    enforced_pid = _normalize_probe_id(forced_probe_id) if forced_probe_id is not None else None
    file_probe_id: str | None = default_probe_id
    entries: list[tuple[str, str | None, str, Any, str | None, str | None]] = []

    if isinstance(data, Mapping):
        if isinstance(data.get("probe_id"), str):
            file_probe_id = data["probe_id"]
            if strict_probe_metadata and enforced_pid is not None:
                norm_file_pid = _normalize_probe_id(file_probe_id)
                if norm_file_pid != enforced_pid:
                    raise ValueError(
                        f"{path}: top-level probe_id={file_probe_id!r} conflicts with expected probe_id={enforced_pid!r}"
                    )
        payload = data.get("responses") if "responses" in data else data
        if isinstance(payload, Mapping):
            for cid, val in payload.items():
                if cid == "probe_id" and "responses" not in data:
                    continue
                if isinstance(val, str):
                    entries.append((str(cid), file_probe_id, val, None, None, None))
                elif isinstance(val, Mapping):
                    entry_pid = val.get("probe_id")
                    pid = str(entry_pid) if entry_pid is not None else file_probe_id
                    txt = _extract_entry_raw_text(val)
                    eff = val.get("effort_tier") if val.get("effort_tier") is not None else val.get("effort")
                    fam = val.get("model_family") if val.get("model_family") is not None else val.get("family")
                    entries.append((str(cid), pid, txt, val.get("fpr"), eff, fam))
                else:
                    raise ValueError(f"Unsupported response entry for {cid!r}: {type(val).__name__}")
        elif isinstance(payload, list):
            for idx, item in enumerate(payload):
                if not isinstance(item, Mapping):
                    raise ValueError(f"responses[{idx}] must be an object")
                cid = str(item.get("candidate_id") or item.get("id") or f"candidate_{idx}")
                entry_pid = item.get("probe_id")
                pid = str(entry_pid) if entry_pid is not None else file_probe_id
                txt = _extract_entry_raw_text(item)
                eff = item.get("effort_tier") if item.get("effort_tier") is not None else item.get("effort")
                fam = item.get("model_family") if item.get("model_family") is not None else item.get("family")
                entries.append((cid, pid, txt, item.get("fpr"), eff, fam))
        else:
            raise ValueError("JSON 'responses' field must be an object or list")
    elif isinstance(data, list):
        for idx, item in enumerate(data):
            if not isinstance(item, Mapping):
                raise ValueError(f"entry[{idx}] must be an object")
            cid = str(item.get("candidate_id") or item.get("id") or f"candidate_{idx}")
            entry_pid = item.get("probe_id")
            pid = str(entry_pid) if entry_pid is not None else file_probe_id
            txt = _extract_entry_raw_text(item)
            eff = item.get("effort_tier") if item.get("effort_tier") is not None else item.get("effort")
            fam = item.get("model_family") if item.get("model_family") is not None else item.get("family")
            entries.append((cid, pid, txt, item.get("fpr"), eff, fam))
    else:
        raise ValueError("responses JSON root must be an object or list")

    fps: list[JurorFingerprint] = []
    for cid, entry_pid, txt, fpr_obj, eff_meta, fam_meta in entries:
        if enforced_pid is not None:
            if strict_probe_metadata and entry_pid is not None:
                norm_ep = _normalize_probe_id(entry_pid)
                if norm_ep != enforced_pid:
                    raise ValueError(
                        f"{path}: candidate {cid!r} has probe_id={entry_pid!r}, expected {enforced_pid!r}"
                    )
            pid = enforced_pid
        elif entry_pid is not None:
            pid = entry_pid
        else:
            pid = _infer_probe_id_from_text(txt) or "A"
        parsed = parse_voir_dire_response(pid, txt, candidate_id=cid)
        fps.append(
            extract_juror_fingerprint(
                parsed,
                candidate_id=cid,
                fpr=fpr_obj,
                effort_tier=eff_meta,
                model_family=fam_meta,
            )
        )
    return fps


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="prism jury",
        description="Prism Voir Dire: behavioral micro-probes, spectral agent fingerprints & orthogonal jury selection.",
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_probe = sub.add_parser("probe", help="Print Voir Dire behavioral micro-probe A or B")
    p_probe.add_argument("--id", required=True, choices=["A", "B", "a", "b"], help="Probe ID (A or B)")
    p_probe.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    p_sel = sub.add_parser("select", help="Competence-gate and select maximally orthogonal jury")
    p_sel.add_argument("--responses", required=True, help="Path to JSON file of candidate responses")
    p_sel.add_argument("--probe-id", choices=["A", "B", "a", "b"], default=None, help="Override probe ID")
    p_sel.add_argument("--k", type=int, default=4, help="Jury size (default: 4)")
    p_sel.add_argument(
        "--channel",
        choices=["fused", "decision", "spectrum_11", "spectrum_12", "fpr", "fused_fpr"],
        default="fused",
        help="Feature channel (default: fused)",
    )
    p_sel.add_argument(
        "--min-effort",
        choices=list(EFFORT_TIERS),
        default=None,
        help="Minimum effort tier floor (low < medium < high < xhigh)",
    )
    p_sel.add_argument(
        "--max-per-family",
        type=int,
        default=None,
        help="Maximum jurors selected from any single model family",
    )
    p_sel.add_argument(
        "--max-per-vendor",
        type=int,
        default=None,
        help="Maximum jurors selected from any single vendor (e.g. anthropic, google, openai)",
    )
    p_sel.add_argument("--no-mean-center", action="store_true", help="Disable pool mean-centering")
    p_sel.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    p_per = sub.add_parser("persistence", help="Measure Probe A -> Probe B agent phase persistence")
    p_per.add_argument("--probe-a", required=True, help="Path to Probe A responses JSON")
    p_per.add_argument("--probe-b", required=True, help="Path to Probe B responses JSON")
    p_per.add_argument(
        "--channel",
        choices=["fused", "decision", "spectrum_11", "spectrum_12", "fpr", "fused_fpr"],
        default="fused",
        help="Feature channel (default: fused)",
    )
    p_per.add_argument("--permutations", type=int, default=2000, help="Mantel permutations (default: 2000)")
    p_per.add_argument("--seed", type=int, default=42, help="Deterministic RNG seed (default: 42)")
    p_per.add_argument("--require-competent", action="store_true", help="Only include candidates passing both probes")
    p_per.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))

    try:
        if args.subcommand == "probe":
            pid = _normalize_probe_id(args.id)
            prompt = get_voir_dire_probe(pid)
            if args.json:
                payload = {
                    "probe_id": pid,
                    "prompt": prompt,
                    "char_count": len(prompt),
                    "word_count": len(prompt.split()),
                    "approx_tokens": round(len(prompt) / 4.0),
                }
                print(json.dumps(payload, indent=2, allow_nan=False))
            else:
                print(prompt)
            return 0

        if args.subcommand == "select":
            fps = _load_fingerprints_from_json(args.responses, forced_probe_id=args.probe_id)
            report = select_orthogonal_jury(
                fps,
                k=args.k,
                channel=args.channel,
                mean_center=not args.no_mean_center,
                min_effort=args.min_effort,
                max_per_family=args.max_per_family,
                max_per_vendor=args.max_per_vendor,
            )
            if args.json:
                print(json.dumps(report.to_dict(), indent=2, allow_nan=False))
            else:
                print(format_selection_report(report))
            return 0

        if args.subcommand == "persistence":
            fps_a = _load_fingerprints_from_json(
                args.probe_a, forced_probe_id="A", strict_probe_metadata=True
            )
            fps_b = _load_fingerprints_from_json(
                args.probe_b, forced_probe_id="B", strict_probe_metadata=True
            )
            report = measure_phase_persistence(
                fps_a,
                fps_b,
                channel=args.channel,
                permutations=args.permutations,
                seed=args.seed,
                require_competent=args.require_competent,
            )
            if args.json:
                print(json.dumps(report.to_dict(), indent=2, allow_nan=False))
            else:
                print(format_persistence_report(report))
            return 0
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
