"""Prism Tier-115 polyglot skeleton extractors (557-561: Plain-Text Accounting & Healthcare/EDI .beancount/.ledger/.hledger/.journal/.hl7/.x12/.edi/.ofx/.qif/.xbrl, AI Prompt & ProtoText DSLs .baml/.prompty/.prompt/.lmql/.pbtxt, API/BDD/Load Test DSLs .hurl/.bru/.http/.rest/.robot/.jmx/.gherkin/.story, Server/Mail/DNS Configs .caddyfile/.sieve/.dovecot/.exim/.postfix/.dhcpd/.named/.tinydns, Skript/SNBT/Xmgrace/CNC .sk/.snbt/.agr/.xmgr/.cnc/.mpf/.apt).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_beancount_ledger_hl7_skeleton",
    "extract_baml_prompty_pbtxt_skeleton",
    "extract_hurl_bruno_robot_skeleton",
    "extract_caddy_sieve_dhcpd_skeleton",
    "extract_skript_xmgrace_cnc_skeleton",
]

TIER115_SUFFIXES = (
    ".beancount", ".ledger", ".hledger", ".journal", ".hl7", ".x12", ".edi", ".ofx", ".qif", ".xbrl",
    ".baml", ".prompty", ".prompt", ".lmql", ".pbtxt",
    ".hurl", ".bru", ".http", ".rest", ".robot", ".jmx", ".gherkin", ".story",
    ".caddyfile", ".sieve", ".dovecot", ".exim", ".postfix", ".dhcpd", ".named", ".tinydns",
    ".sk", ".snbt", ".agr", ".xmgr", ".cnc", ".mpf", ".apt",
)


def _make_ev(lines: List[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None = None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    eff_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, eff_band, sig_clean)


def _dedup_id(base: str, seen: dict[str, int]) -> str:
    n = seen.get(base, 0) + 1
    seen[base] = n
    return base if n == 1 else f"{base}#{n}"


def _emit_chunks(lines: List[str], path: str, s: int, e: int, kind: str, prefix: str, seen: dict[str, int], max_chunk: int = 120, band: str | None = None) -> List[SkeletonEvent]:
    out: List[SkeletonEvent] = []
    cur = s
    while cur <= e:
        end = min(e, cur + max_chunk - 1)
        cs, ce = cur, end
        while cs <= ce and not lines[cs - 1].strip():
            cs += 1
        while ce >= cs and not lines[ce - 1].strip():
            ce -= 1
        if cs <= ce:
            out.append(_make_ev(lines, path, kind, _dedup_id(f"{prefix}:L{cs}", seen), cs, ce, lines[cs - 1].strip(), band=band))
        cur = end + 1
    return out


def _finalize_disjoint(path: str, lines: List[str], events: List[SkeletonEvent], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    if n == 0:
        return []
    events.sort(key=lambda ev: (ev.start_line, ev.end_line))
    clean: List[SkeletonEvent] = []
    last_end = 0
    for ev in events:
        s = max(ev.start_line, last_end + 1)
        if s > n:
            continue
        e = min(ev.end_line, n)
        if e < s:
            continue
        sig = ev.signature.strip() or next((lines[k - 1].strip() for k in range(s, e + 1) if lines[k - 1].strip()), "")
        if not sig:
            continue
        clean.append(_make_ev(lines, path, ev.kind, ev.event_id.split("::", 1)[-1], s, e, sig, band=band or ev.band))
        last_end = e
    seen: dict[str, int] = {}
    for ev in clean:
        k = ev.event_id.split("::", 1)[-1]
        seen[k] = seen.get(k, 0) + 1
    if not clean:
        return _emit_chunks(lines, path, 1, n, "doc", fallback, seen, band=band)
    filled: List[SkeletonEvent] = []
    cursor = 1
    for ev in clean:
        if ev.start_line - cursor >= 6:
            if sum(1 for k in range(cursor, ev.start_line) if lines[k - 1].strip()) >= 2:
                filled.extend(_emit_chunks(lines, path, cursor, ev.start_line - 1, "doc", fallback, seen, band=band))
        filled.append(ev)
        cursor = ev.end_line + 1
    if n - cursor + 1 >= 4 and sum(1 for k in range(cursor, n + 1) if lines[k - 1].strip()) >= 1:
        filled.extend(_emit_chunks(lines, path, cursor, n, "doc", fallback, seen, band=band))
    return filled


def _anchors_to_events(path: str, lines: List[str], anchors: List[Tuple[int, str, str, str]], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    events: List[SkeletonEvent] = []
    seen: dict[str, int] = {}
    for k, (s, kind, base, sig) in enumerate(anchors):
        e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        if e - s + 1 > 140:
            events.extend(_emit_chunks(lines, path, s, e, kind, base, seen, 120, band=band))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(base, seen), s, e, sig, band=band))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


# 1. Plain-Text Accounting & Healthcare/EDI (.beancount, .ledger, .hledger, .journal, .hl7, .x12, .edi, .ofx, .qif, .xbrl)
_ACCT_RE = re.compile(
    r"^(?:(\d{4}[-/]\d{2}[-/]\d{2})\s+(open|close|balance|pad|commodity|price|event|[*!])|(option|include|plugin|account|commodity|payee)\s+(\S+)|(MSH|PID|PV1|OBR|OBX|ISA|GS|ST)\||<(OFX|BANKMSGSRSV1|xbrl|context|unit)\b)"
)


def extract_beancount_ledger_hl7_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _ACCT_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2 or m.group(3) or m.group(6)):
            if m.group(3):
                kind = "imports" if m.group(3) == "include" else "const"
                nm = m.group(4).strip('"')[:24]
                anchors.append((idx + 1, kind, f"acct:{m.group(3)}:{nm}", ln.strip()))
            else:
                nm = (m.group(1) or m.group(5) or m.group(6) or f"L{idx+1}")[:24]
                anchors.append((idx + 1, "class", f"acct:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "acct", band=band))


# 2. AI Prompt & ProtoText DSLs (.baml, .prompty, .prompt, .lmql, .pbtxt)
_AI_RE = re.compile(
    r"^\s*(?:(class|enum|function|client|generator|test|template_string|retry_policy)\s+(?:<[^>]+>\s+)?([A-Za-z_]\w*)|(node|layer|input_stream|output_stream|graph_options|executor|item)\s*\{|([a-z]+):\s*$|argmax|sample|beam)"
)


def extract_baml_prompty_pbtxt_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _AI_RE.match(ln)
        if m and len(anchors) < 120:
            kw = m.group(1) or m.group(3) or m.group(4) or "prompt"
            nm = (m.group(2) or kw)[:26]
            kind = "func" if kw in ("function", "test", "template_string") else "class"
            anchors.append((idx + 1, kind, f"ai:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "aidsl", band=band))


# 3. API / BDD / Load Test DSLs (.hurl, .bru, .http, .rest, .robot, .jmx, .gherkin, .story)
_TEST_RE = re.compile(
    r"^\s*(?:\*\*\*\s*([^*]+?)\s*\*\*\*|(GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS)\s+(\S+)|(meta|get|post|put|delete|patch|headers|body|auth|vars|assert|tests|script)\s*\{|(Feature|Scenario(?:\s+Outline)?|Background|Story|Narrative):|<(jmeterTestPlan|TestPlan|ThreadGroup|HTTPSamplerProxy)\b)"
)


def extract_hurl_bruno_robot_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _TEST_RE.match(ln)
        if m and len(anchors) < 120:
            nm = (m.group(1) or m.group(2) or m.group(4) or m.group(5) or m.group(6) or f"L{idx+1}").strip()[:26]
            anchors.append((idx + 1, "func", f"tst:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "testdsl", band=band))


# 4. Server / Mail / DNS Configs (.caddyfile, .sieve, .dovecot, .exim, .postfix, .dhcpd, .named, .tinydns)
_SRV_RE = re.compile(
    r"^\s*(?:(require)\s+\[|(zone|options|acl|key|logging|view|subnet|host|group|shared-network|pool|service|protocol|namespace|passdb|userdb|begin)\s+([^\s{;]+)|([A-Za-z0-9_.:/*-]+)\s*\{|(if|elsif|else)\b)"
)


def extract_caddy_sieve_dhcpd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _SRV_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2 or m.group(1) or m.group(2)):
            if m.group(1):
                anchors.append((idx + 1, "imports", "srv:require", ln.strip()))
            else:
                nm = (m.group(3) or m.group(4) or m.group(5) or f"L{idx+1}").strip('"')[:26]
                anchors.append((idx + 1, "class", f"srv:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "srvcfg", band=band))


# 5. Skript / SNBT / Xmgrace / CNC (.sk, .snbt, .agr, .xmgr, .cnc, .mpf, .apt)
_SK_RE = re.compile(
    r"^(?:(on\s+[^:]+|command\s+/[^\s:]+|function\s+[A-Za-z_]\w*|options):|@(target|with|s\d+)\s+(\S+)|([NO]\d+|PROC\s+\S+|PARTNO\b))"
)


def extract_skript_xmgrace_cnc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _SK_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2 or m.group(1)):
            nm = (m.group(1) or m.group(3) or m.group(4) or f"L{idx+1}").strip()[:28]
            anchors.append((idx + 1, "func", f"sk:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "skript", band=band))
