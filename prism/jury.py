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
     Produces three explicit L2-normalized ablation channels — `spectrum_12_vec` (12-pole
     `prism.bands._compute_text_spectrum`), `decision_vec` (12-dim deterministic behavioral +
     epistemic-style coordinates), and `fused_vec` (24-dim weighted concatenation) — plus
     optional `fpr_vec` / `fused_fpr_vec` when behavioral `FPR/1` history is supplied.
  3. **Mean-Centered Gram-Volume Orthogonal Selector (`select_orthogonal_jury`)**:
     Disqualifies competence failures first, mean-centers residuals across the qualified pool,
     maximizes exact k x k Gram determinant det(G_S) (exhaustive search when C(M, k) <= 5000,
     pivoted Gram-Schmidt fallback for larger pools), and computes pure-stdlib Jacobi spectral
     diagnostics (`effective_rank`, `natural_phase_deg`, `angular_spread_score`, and honest
     `pool_diversity_warning`).
  4. **Statistical Persistence & A/B Evaluators (`measure_phase_persistence`, `evaluate_jury_ab`)**:
     Mantel Spearman rank correlation with deterministic Monte Carlo permutation p-value,
     2D O(2) Procrustes-aligned angular repeatability vs. 90-degree random baseline, and jury
     A/B recall/precision/Jaccard-overlap/exclusive-discovery scoring.

Zero external dependencies (Python 3.10+ stdlib + leaf imports from `prism.bands`,
`prism._numeric`, and `prism._safe_io`). Strictly acyclic (0 import cycles).
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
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
    "FPR_AXIS_NAMES",
    "VOIR_DIRE_PROBE_A",
    "VOIR_DIRE_PROBE_B",
    "PROBES",
    "ProbeSpec",
    "PROBE_SPECS",
    "ParsedVoirDire",
    "JurorFingerprint",
    "JurySelectionReport",
    "PhasePersistenceReport",
    "ArmEvaluation",
    "JuryABReport",
    "get_voir_dire_probe",
    "parse_voir_dire_response",
    "extract_juror_fingerprint",
    "select_orthogonal_jury",
    "measure_phase_persistence",
    "evaluate_jury_ab",
    "format_selection_report",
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
 1: def redeem(db, uid: str, code: str) -> dict:
 2:   rows = db.q(f"SELECT * FROM coupons WHERE code='{code}'")
 3:   if not rows:
 4:     return {"ok": False}
 5:   cp = rows[0]
 6:   if not cp["active"]:
 7:     return {"ok": False}
 8:   orders = db.q("SELECT * FROM orders")
 9:   used = [o for o in orders if o["u"] == uid and o["c"] == code]
10:   if len(used) >= cp["max"]:
11:     return {"ok": False}
12:   bal = db.get_bal(uid)
13:   db.set_bal(uid, bal + cp["amt"])
14:   db.add_use(uid, code)
15:   return {"ok": True, "a": cp["amt"]}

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

    def channel_vector(self, channel: str) -> tuple[float, ...]:
        ch = (channel or "").strip().lower()
        if ch == "fused":
            return self.fused_vec
        if ch == "decision":
            return self.decision_vec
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
            f"Unknown channel {channel!r}; expected 'fused', 'decision', 'spectrum_12', 'fpr', or 'fused_fpr'"
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "probe_id": self.probe_id,
            "parse_ok": self.parse_ok,
            "competence_passed": self.competence_passed,
            "competence_score": self.competence_score,
            "competence_reason": self.competence_reason,
            "spectrum_12_vec": [round(x, 6) for x in self.spectrum_12_vec],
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

    def to_dict(self) -> dict[str, Any]:
        return {
            "channel": self.channel,
            "requested_k": self.requested_k,
            "selected_ids": list(self.selected_ids),
            "qualified_ids": list(self.qualified_ids),
            "disqualified": [dict(d) for d in self.disqualified],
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


def _greedy_gram_schmidt_select(
    unit_rows: Sequence[tuple[float, ...]],
    gram_full: Sequence[Sequence[float]],
    pair_cos_full: Sequence[Sequence[float]],
    centroid_indices: set[int],
    cand_ids: Sequence[str],
    k: int,
    *,
    max_starts: int = 4,
    max_exchange_passes: int = 20,
) -> tuple[tuple[int, ...], int]:
    """Multi-start pivoted Gram-Schmidt + Fedorov 1-exchange maximizing det(G_S)."""
    m = len(unit_rows)
    dim = len(unit_rows[0])
    non_centroid = [i for i in range(m) if i not in centroid_indices]
    if not non_centroid:
        ordered = sorted(range(m), key=lambda i: cand_ids[i])[:k]
        return tuple(ordered), m

    # Pick up to max_starts diverse non-centroid seeds (first by mean squared sine, then max-min orthogonality).
    seed_order = sorted(
        non_centroid,
        key=lambda i: (
            -round(math.fsum(1.0 - gram_full[i][j] * gram_full[i][j] for j in non_centroid), 12),
            cand_ids[i],
        ),
    )
    seeds: list[int] = [seed_order[0]]
    while len(seeds) < min(max_starts, len(non_centroid)):
        nxt = min(
            (i for i in non_centroid if i not in seeds),
            key=lambda i: (round(max(abs(gram_full[i][s]) for s in seeds), 12), cand_ids[i]),
        )
        seeds.append(nxt)

    evals = m
    overall_best_sub: tuple[int, ...] | None = None
    overall_best_key: tuple[float, int, float, tuple[str, ...]] | None = None

    for seed_idx in seeds:
        chosen: list[int] = [seed_idx]
        basis: list[tuple[float, ...]] = [unit_rows[seed_idx]]
        remaining = [i for i in range(m) if i != seed_idx]

        while len(chosen) < k and remaining:
            best_idx = remaining[0]
            best_step_key: tuple[float, int, float, str] | None = None
            best_proj: list[float] | None = None

            for j in remaining:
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
            if best_proj is not None:
                bnorm = _l2_norm(best_proj)
                if bnorm > _RESIDUAL_ZERO_EPS:
                    basis.append(tuple(x / bnorm for x in best_proj))

        # Fedorov 1-exchange local search to escape greedy lock-in.
        best_key = _subset_objective_key(chosen, gram_full, pair_cos_full, centroid_indices, cand_ids)
        evals += 1
        if k < m:
            chosen_set = set(chosen)
            for _pass in range(max_exchange_passes):
                best_swap: tuple[int, int, int] | None = None
                best_swap_key = best_key
                for pos in range(len(chosen)):
                    old_idx = chosen[pos]
                    for cand in range(m):
                        if cand in chosen_set:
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
) -> JurySelectionReport:
    """Competence-gate candidates, mean-center residuals, and select k maximizing det(G_S)."""
    if isinstance(k, bool) or not isinstance(k, int) or k < 1:
        raise ValueError(f"k must be an integer >= 1, got {k!r}")
    if isinstance(exhaustive_limit, bool) or not isinstance(exhaustive_limit, int) or exhaustive_limit < 1:
        raise ValueError(f"exhaustive_limit must be an integer >= 1, got {exhaustive_limit!r}")

    seen_ids: set[str] = set()
    qualified: list[JurorFingerprint] = []
    disqualified: list[dict[str, Any]] = []

    for fp in fingerprints:
        if fp.candidate_id in seen_ids:
            raise ValueError(f"duplicate candidate_id {fp.candidate_id!r} in pool")
        seen_ids.add(fp.candidate_id)
        if fp.competence_passed:
            qualified.append(fp)
        else:
            disqualified.append(
                {
                    "candidate_id": fp.candidate_id,
                    "reason": fp.competence_reason,
                    "competence_score": fp.competence_score,
                }
            )

    if not qualified:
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
            pool_diversity_warning="NO QUALIFIED CANDIDATES: 0 candidates passed the competence gate.",
        )

    # Sort qualified deterministically by candidate_id for reproducible tie-breaking & PCA signs.
    qualified.sort(key=lambda fp: fp.candidate_id)
    cand_ids = [fp.candidate_id for fp in qualified]
    raw_vectors = [fp.channel_vector(channel) for fp in qualified]
    m = len(qualified)

    unit_rows, centroid_indices, eigs, eff_rank, _pc_coords, phases_deg = (
        _compute_residual_spectral_state(raw_vectors, mean_center=mean_center)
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

    eff_k = min(k, m)
    total_combos = math.comb(m, eff_k)

    if total_combos <= exhaustive_limit:
        search_mode = "exhaustive"
        best_subset: tuple[int, ...] = tuple(range(eff_k))
        best_key: tuple[float, int, float, tuple[str, ...]] | None = None
        evals = 0
        for combo in itertools.combinations(range(m), eff_k):
            evals += 1
            key = _subset_objective_key(combo, gram_full, pair_cos_full, centroid_indices, cand_ids)
            if best_key is None or key < best_key:
                best_key = key
                best_subset = combo
    else:
        search_mode = "greedy_gram_schmidt"
        best_subset, evals = _greedy_gram_schmidt_select(
            unit_rows, gram_full, pair_cos_full, centroid_indices, cand_ids, eff_k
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

    selected_collinear = [cid for cid in selected_ids if cid in collinear_ids]
    warnings: list[str] = []
    if m < k:
        warnings.append(f"only {m} qualified candidate(s) available for requested k={k}")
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
) -> PhasePersistenceReport:
    """Measure out-of-sample Probe A -> Probe B agent phase persistence.

    Computes:
      1. Mantel Spearman rank correlation (rho) between upper-triangular pairwise cosine
         distance matrices of Probe A and Probe B + exact Monte Carlo permutation p-value.
      2. 2D O(2) Procrustes-aligned angular repeatability (mean absolute circular error in
         degrees vs. 90.0-degree random baseline).
    """
    if isinstance(permutations, bool) or not isinstance(permutations, int) or permutations < 1:
        raise ValueError(f"permutations must be an integer >= 1, got {permutations!r}")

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
        )

    vecs_a = [map_a[cid].channel_vector(channel) for cid in shared_ids]
    vecs_b = [map_b[cid].channel_vector(channel) for cid in shared_ids]

    unit_a, cent_a, ea, _ra, pca_a, phases_a = _compute_residual_spectral_state(
        vecs_a, mean_center=mean_center
    )
    unit_b, cent_b, eb, _rb, pca_b, phases_b = _compute_residual_spectral_state(
        vecs_b, mean_center=mean_center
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
        notes.append(
            f"Degenerate residual geometry ({len(valid_indices)}/{n} candidates have non-zero 2D PCA projection); Procrustes phase repeatability is undefined (baseline 90.0°)."
        )
    else:
        va = [phases_a[i] for i in valid_indices]
        vb = [phases_b[i] for i in valid_indices]
        mae_deg, rot_deg, reflected, aligned_v, per_err_v = _procrustes_align_phases_2d(va, vb)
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
    lines = [
        f"Prism Voir Dire — Orthogonal Jury Selection (channel={report.channel}, k={report.requested_k}, mode={report.search_mode})",
        f"  Qualified: {len(report.qualified_ids)} | Disqualified: {len(report.disqualified)} | Collinear centroids: {len(report.collinear_centroid_ids)}",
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
    if report.pool_diversity_warning:
        lines.append(f"  WARNING: {report.pool_diversity_warning}")
    return "\n".join(lines)


def format_persistence_report(report: PhasePersistenceReport) -> str:
    lines = [
        f"Prism Voir Dire — Phase Persistence (channel={report.channel}, shared={report.shared_count})",
        f"  Mantel Spearman rho: {report.mantel_spearman_rho:.4f} (p={report.permutation_p_value:.4f}, perms={report.permutations}, seed={report.seed})",
        f"  Procrustes 2D Angular MAE: {report.procrustes_mean_abs_error_deg:.2f}° (baseline={report.procrustes_random_baseline_deg:.1f}°, improvement={report.procrustes_improvement_vs_random_deg:+.2f}°, rot={report.procrustes_rotation_deg:.1f}°, reflected={report.procrustes_reflected})",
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
    entries: list[tuple[str, str | None, str, Any]] = []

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
                    entries.append((str(cid), file_probe_id, val, None))
                elif isinstance(val, Mapping):
                    entry_pid = val.get("probe_id")
                    pid = str(entry_pid) if entry_pid is not None else file_probe_id
                    txt = _extract_entry_raw_text(val)
                    entries.append((str(cid), pid, txt, val.get("fpr")))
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
                entries.append((cid, pid, txt, item.get("fpr")))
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
            entries.append((cid, pid, txt, item.get("fpr")))
    else:
        raise ValueError("responses JSON root must be an object or list")

    fps: list[JurorFingerprint] = []
    for cid, entry_pid, txt, fpr_obj in entries:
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
        fps.append(extract_juror_fingerprint(parsed, candidate_id=cid, fpr=fpr_obj))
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
        choices=["fused", "decision", "spectrum_12", "fpr", "fused_fpr"],
        default="fused",
        help="Feature channel (default: fused)",
    )
    p_sel.add_argument("--no-mean-center", action="store_true", help="Disable pool mean-centering")
    p_sel.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    p_per = sub.add_parser("persistence", help="Measure Probe A -> Probe B agent phase persistence")
    p_per.add_argument("--probe-a", required=True, help="Path to Probe A responses JSON")
    p_per.add_argument("--probe-b", required=True, help="Path to Probe B responses JSON")
    p_per.add_argument(
        "--channel",
        choices=["fused", "decision", "spectrum_12", "fpr", "fused_fpr"],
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
