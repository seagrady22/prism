"""Multi-Key Prism Transposition: Process/Contract Key & Ledger/Ops Key.

Applies Prism's same 12-pole signal-separation architecture outside Code ASTs:
- **Process / Contract Key (`extract_process_skeleton`)**: parses rule-dense Markdown
  (`AGENTS.md`, `SKILL.md`, `CLAUDE.md`, `docs/codebase/agreement.md`, legal/vendor
  contracts) into addressable ``rule.<slug>`` invariants (`MUST`/`NEVER`/`SHALL`,
  seat/section scope, exact CLI tools/gates) while deferring narrative incident scars
  and recitals to exact line-span ``prism_hydrate``.
- **Ledger / Ops Key (`extract_ledger_skeleton`)**: parses structured JSONL/NDJSON,
  JSON record arrays, and plain-text double-entry ``.ledger``/``.beancount`` files
  into conservation totals + high-crest anomaly events (imbalances, duplicates,
  statistical outliers, missing required fields, error statuses) while collapsing
  cleanly balanced routine rows (the neutral fiber) into 1-line conservation buckets.

100% pure Python stdlib. Respects Blue-Team confinement & deny-list (never bypasses
`.csv`/`.xlsx`/`.db`/`.pdf` peek gates).
"""
from __future__ import annotations

import collections
from dataclasses import replace
import json
import math
from pathlib import Path
import re
from typing import Any, Sequence

from prism.skeleton import (
    SkeletonEvent,
    _render_head,
    _terms,
    estimate_tokens,
)

__all__ = [
    "LEDGER_SUFFIXES",
    "is_process_or_contract_doc",
    "extract_process_skeleton",
    "extract_ledger_skeleton",
]

LEDGER_SUFFIXES: frozenset[str] = frozenset({".jsonl", ".ndjson", ".json", ".ledger", ".beancount"})

_FENCE_RX = re.compile(r"^\s{0,3}(?:```|~~~)")
_MD_HEADING_RX = re.compile(r"^(#{1,3})\s+(.+?)\s*$")
_BOLD_RULE_RX = re.compile(r"^(?:[-*]\s+|\d+\.\s+)?\*\*([^*]{3,140}?)\*\*[:.\s—–-]*(.*)$")
_CLAUSE_HDR_RX = re.compile(
    r"^(?:(?:Section|Article|Clause)\s+\d+(?:\.\d+)*[:.\s—–-]+|\d+\.\d+(?:\.\d+)*\s+)(.+)$",
    re.IGNORECASE,
)
_IMPERATIVE_RX = re.compile(
    r"\b(never|always|must|shall|only|refuse|before|first|wait|sign off|push|check|read|stop|do not|don't|prohibited|required|warrants|indemnif|liable|not exceed|escalat|terminat)\b",
    re.IGNORECASE,
)
_HARD_GATE_RX = re.compile(
    r"\b(never|must|shall|sign off|delete|prod|pii|secret|refuse|security|indemnif|liable|terminate|breach|forbid|prohibit)\b",
    re.IGNORECASE,
)
_NARRATIVE_START_RX = re.compile(
    r"^(?:On 202\d|The night|That day|An hour later|What settled|In 202\d|Yesterday|Last week|For example)\b",
    re.IGNORECASE,
)
_CONTRACT_HINT_RX = re.compile(
    r"\b(shall|indemnif|warrants|hereby|termination|payment terms|escalation|subcontractor|liquidated damages|force majeure)\b",
    re.IGNORECASE,
)
_BACKTICK_CMD_RX = re.compile(r"`([^`\n]{2,64})`")

_ANOMALY_STATUSES: frozenset[str] = frozenset(
    {
        "error",
        "err",
        "fail",
        "failed",
        "failure",
        "fault",
        "unmatched",
        "disputed",
        "duplicate",
        "dup",
        "overdue",
        "blocked",
        "drift",
        "unbilled",
        "exception",
        "rejected",
        "open_issue",
        "warning",
        "warn",
        "mismatch",
        "missing",
    }
)
_AMOUNT_KEYS: tuple[str, ...] = ("amount", "total", "cost", "net", "value", "hours", "qty", "delta", "price", "balance")
_VENDOR_KEYS: tuple[str, ...] = ("vendor", "payee", "supplier", "customer", "account", "entity", "party")
_INVOICE_KEYS: tuple[str, ...] = ("invoice_no", "invoice", "invoice_id", "bill_no", "ticket_no", "ticket_id", "ref", "doc_no")
_DATE_KEYS: tuple[str, ...] = ("date", "posted_date", "invoice_date", "ts", "day")
_JOB_KEYS: tuple[str, ...] = ("job", "job_no", "project", "cost_code", "unit", "truck")
_STATUS_KEYS: tuple[str, ...] = ("status", "state", "verdict", "flag", "result")

_LEDGER_TXN_RX = re.compile(r"^(\d{4}[-/]\d{2}[-/]\d{2})(?:\s+([*!]))?\s+(.+?)\s*$")
_LEDGER_POSTING_SPLIT_RX = re.compile(r"[ \t]{2,}|\t")
_LEDGER_AMT_RX = re.compile(r"^([+-]?\s*\$?\s*[+-]?[\d,]+(?:\.\d+)?)(?:$|\s)")


def _slugify(text: str, max_len: int = 44) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (slug[:max_len].rstrip("-") or "item")


def _unique_eid(base: str, seen: dict[str, int]) -> str:
    n = seen.get(base, 0) + 1
    seen[base] = n
    return base if n == 1 else f"{base}-{n}"


def _build_custom_event(
    *,
    path: str,
    eid: str,
    kind: str,
    band: str,
    start_line: int,
    end_line: int,
    signature: str,
    body_text: str,
    total_lines: int,
    novelty_crest: float,
    extra_terms: str = "",
) -> SkeletonEvent:
    ev = SkeletonEvent(
        event_id=eid,
        path=path,
        start_line=start_line,
        end_line=end_line,
        kind=kind,
        band=band,
        signature=signature,
        raw_tokens=estimate_tokens(body_text),
        stub_tokens=0,
        addr_tokens=0,
        novelty_crest=round(max(0.0, min(1.0, novelty_crest)), 3),
        section_progress=round((start_line - 1) / max(1, total_lines), 3),
        body_terms=frozenset(_terms(body_text + " " + signature + " " + extra_terms)),
    )
    return replace(
        ev,
        stub_tokens=estimate_tokens(_render_head(ev, "stub")),
        addr_tokens=estimate_tokens(_render_head(ev, "addr")),
        full_tokens=estimate_tokens(f"\n{_render_head(ev, 'full')}\n{body_text}"),
    )


# ---------------------------------------------------------------------------
# Key 1: Process / Contract Key (Rules, Clauses, Seats, Gates; Scars Deferred)
# ---------------------------------------------------------------------------


def _scan_process_rules(lines: Sequence[str]) -> list[dict[str, Any]]:
    """Scan Markdown lines outside code fences for bold rules and numbered contract clauses."""
    items: list[dict[str, Any]] = []
    in_fence = False
    cur_sec = "TOP"
    i = 0
    n = len(lines)

    while i < n:
        ln = lines[i]
        if _FENCE_RX.match(ln):
            in_fence = not in_fence
            i += 1
            continue
        if in_fence:
            i += 1
            continue

        hm = _MD_HEADING_RX.match(ln)
        if hm:
            cur_sec = hm.group(2).strip()
            items.append(
                {
                    "type": "heading",
                    "sec": cur_sec,
                    "title": cur_sec,
                    "start": i + 1,
                    "end": i + 1,
                    "body": ln,
                }
            )
            i += 1
            continue

        bm = _BOLD_RULE_RX.match(ln)
        cm = None if bm else _CLAUSE_HDR_RX.match(ln)
        if bm or cm:
            start = i + 1
            if bm:
                title = bm.group(1).strip().rstrip(".:—–-")
                first_rest = bm.group(2).strip()
            else:
                assert cm is not None
                title = ln.strip().rstrip(".:")
                first_rest = ""

            para_lines = [ln]
            body_parts = [first_rest] if first_rest else []
            i += 1
            while i < n:
                nxt = lines[i]
                if not nxt.strip():
                    break
                if _FENCE_RX.match(nxt) or _MD_HEADING_RX.match(nxt) or _BOLD_RULE_RX.match(nxt) or _CLAUSE_HDR_RX.match(nxt):
                    break
                para_lines.append(nxt)
                body_parts.append(nxt.strip())
                i += 1

            body_joined = " ".join(p for p in body_parts if p)
            # Numbered clauses require an actual contract/process obligation verb so plain lists aren't misparsed
            if cm and not _IMPERATIVE_RX.search(title + " " + body_joined):
                continue

            items.append(
                {
                    "type": "rule",
                    "sec": cur_sec,
                    "title": title,
                    "start": start,
                    "end": start + len(para_lines) - 1,
                    "raw_text": "\n".join(para_lines),
                    "body": body_joined,
                }
            )
            continue

        i += 1

    return items


def is_process_or_contract_doc(source: str, path: str) -> bool:
    """Return True if a Markdown document is rule/clause-dense enough for Process/Contract Key."""
    if Path(path).suffix.lower() not in (".md", ".markdown"):
        return False
    # Keep giant >40k-tok backlog/log monoliths on fast headings-only TOC mode
    if estimate_tokens(source) > 40_000:
        return False
    items = _scan_process_rules(source.splitlines())
    rule_count = sum(1 for it in items if it["type"] == "rule")
    return rule_count >= 5


def extract_process_skeleton(
    source: str,
    path: str,
    *,
    band: str | None = None,
) -> tuple[SkeletonEvent, ...]:
    """Extract Process/Contract Key skeleton: compact rule invariants + deferred scars."""
    lines = source.splitlines()
    total_lines = len(lines)
    items = _scan_process_rules(lines)
    if not items:
        return ()

    low_path = path.lower()
    if band:
        target_band = band
    elif any(k in low_path for k in ("agents.md", "claude.md", "skill.md", "agreement.md", "process", "playbook")):
        target_band = "PROCESS"
    elif any(k in low_path for k in ("contract", "clause", "msa", "sla", "terms", "subcontract")) or len(_CONTRACT_HINT_RX.findall(source[:8000])) >= 3:
        target_band = "CONTRACT"
    else:
        target_band = "PROCESS"

    events: list[SkeletonEvent] = []
    seen_eids: dict[str, int] = {}

    for it in items:
        if it["type"] == "heading":
            eid = _unique_eid(f"{path}#{_slugify(it['title'])}", seen_eids)
            sig = f"## {it['title'][:96]}"
            events.append(
                _build_custom_event(
                    path=path,
                    eid=eid,
                    kind="heading",
                    band=target_band,
                    start_line=it["start"],
                    end_line=it["end"],
                    signature=sig,
                    body_text=it["body"],
                    total_lines=total_lines,
                    novelty_crest=0.35,
                )
            )
            continue

        title = it["title"]
        body = it["body"]
        raw_text = it["raw_text"]
        sec = it["sec"]
        cmds = sorted(set(_BACKTICK_CMD_RX.findall(raw_text)))[:3]
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", body) if s.strip()]
        core_sents = [
            s for s in sents
            if _IMPERATIVE_RX.search(s) and not _NARRATIVE_START_RX.match(s)
        ]
        invariant = (core_sents[0] if core_sents else (sents[0] if sents else ""))[:110]

        sec_tag = f"[{sec[:28]}] " if sec and sec != "TOP" else ""
        cmd_tag = f" | tools=[{', '.join(cmds)}]" if cmds else ""
        inv_tag = f" :: {invariant}" if invariant else ""
        sig = f"{sec_tag}**{title[:72]}**{cmd_tag}{inv_tag}"

        is_hard = bool(_HARD_GATE_RX.search(title + " " + invariant))
        crest = 0.90 if is_hard else 0.55
        eid = _unique_eid(f"{path}::rule.{_slugify(title)}", seen_eids)
        events.append(
            _build_custom_event(
                path=path,
                eid=eid,
                kind="func",  # substantive unit: participates in task sidechain & seat ducking
                band=target_band,
                start_line=it["start"],
                end_line=it["end"],
                signature=sig,
                body_text=raw_text,
                total_lines=total_lines,
                novelty_crest=crest,
                extra_terms=sec,
            )
        )

    return tuple(events)


# ---------------------------------------------------------------------------
# Key 2: Ledger / Ops Key (Conservation Totals + Anomalies; Balanced Fiber Ducked)
# ---------------------------------------------------------------------------


def _as_float(val: Any) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val) if math.isfinite(float(val)) else None
    if isinstance(val, str):
        s = val.strip().replace("$", "").replace(",", "")
        if not s:
            return None
        try:
            f = float(s)
            return f if math.isfinite(f) else None
        except ValueError:
            return None
    return None


def _pick_first_key(rec: dict[str, Any], candidates: Sequence[str]) -> tuple[str | None, Any]:
    low_map = {str(k).lower(): k for k in rec.keys()}
    for c in candidates:
        if c in low_map:
            orig_k = low_map[c]
            return orig_k, rec[orig_k]
    return None, None


def _parse_plain_ledger(lines: Sequence[str]) -> list[dict[str, Any]]:
    """Parse plain-text double-entry ``.ledger`` / ``.beancount`` transactions."""
    records: list[dict[str, Any]] = []
    i = 0
    n = len(lines)
    while i < n:
        ln = lines[i]
        m = _LEDGER_TXN_RX.match(ln)
        if not m:
            i += 1
            continue
        start = i + 1
        date_s, flag_s, payee = m.group(1), (m.group(2) or ""), m.group(3).strip()
        postings: list[tuple[str, float | None]] = []
        raw_chunk = [ln]
        i += 1
        while i < n and (lines[i].startswith((" ", "\t")) or not lines[i].strip()):
            if not lines[i].strip():
                break
            raw_chunk.append(lines[i])
            if lines[i].startswith(("  ", "\t")):
                body = lines[i].split(";", 1)[0].strip()
                if body and body[0] not in "$+-":
                    parts = _LEDGER_POSTING_SPLIT_RX.split(body, maxsplit=1)
                    acct = parts[0].strip()
                    amt: float | None = None
                    if len(parts) == 2:
                        am = _LEDGER_AMT_RX.match(parts[1].strip())
                        if am:
                            amt = _as_float(am.group(1))
                    if acct:
                        postings.append((acct, amt))
            i += 1

        explicit_amts = [a for _, a in postings if a is not None]
        has_elided = any(a is None for _, a in postings)
        gross = sum(a for a in explicit_amts if a > 0)
        net = 0.0 if (has_elided and len(postings) >= 2) else sum(explicit_amts)
        rec: dict[str, Any] = {
            "date": date_s,
            "payee": payee,
            "amount": round(gross, 2),
            "postings": len(postings),
            "imbalance": round(net, 4),
            "status": "flagged" if flag_s == "!" else "ok",
        }
        records.append(
            {
                "start": start,
                "end": start + len(raw_chunk) - 1,
                "raw": "\n".join(raw_chunk),
                "obj": rec,
            }
        )
    return records


def _parse_json_records(source: str, suffix: str) -> list[dict[str, Any]]:
    """Parse JSONL/NDJSON or JSON record arrays with exact 1-indexed line spans."""
    lines = source.splitlines()
    records: list[dict[str, Any]] = []

    if suffix in (".jsonl", ".ndjson"):
        for idx, ln in enumerate(lines, start=1):
            stripped = ln.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError:
                records.append(
                    {
                        "start": idx,
                        "end": idx,
                        "raw": ln,
                        "obj": {"status": "error", "error": "invalid_json"},
                    }
                )
                continue
            if isinstance(obj, dict):
                records.append({"start": idx, "end": idx, "raw": ln, "obj": obj})
        return records

    # Regular `.json`: accept top-level list of dicts or wrapper dict with rows/entries/items/invoices/transactions
    try:
        parsed = json.loads(source)
    except json.JSONDecodeError:
        return []

    rows_list: list[Any] | None = None
    if isinstance(parsed, list):
        rows_list = parsed
    elif isinstance(parsed, dict):
        for key in ("rows", "entries", "items", "transactions", "invoices", "records", "lines", "bills"):
            if isinstance(parsed.get(key), list):
                rows_list = parsed[key]
                break
    if not rows_list or not all(isinstance(r, dict) for r in rows_list):
        return []

    # Locate exact 1-indexed line spans for each top-level object inside the list
    obj_spans: list[tuple[int, int]] = []
    in_str = False
    esc = False
    brace_depth = 0
    bracket_depth = 0
    target_brace_depth = 1 if isinstance(parsed, list) else 2
    cur_start: int | None = None

    for lineno, ln in enumerate(lines, start=1):
        for ch in ln:
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "[":
                bracket_depth += 1
            elif ch == "]":
                bracket_depth = max(0, bracket_depth - 1)
            elif ch == "{":
                brace_depth += 1
                if brace_depth == target_brace_depth and bracket_depth >= 1 and cur_start is None:
                    cur_start = lineno
            elif ch == "}":
                if brace_depth == target_brace_depth and cur_start is not None:
                    obj_spans.append((cur_start, lineno))
                    cur_start = None
                brace_depth = max(0, brace_depth - 1)

    for idx, obj in enumerate(rows_list):
        if idx < len(obj_spans):
            s_ln, e_ln = obj_spans[idx]
        else:
            s_ln, e_ln = 1, max(1, len(lines))
        raw = "\n".join(lines[s_ln - 1 : e_ln])
        records.append({"start": s_ln, "end": e_ln, "raw": raw, "obj": obj})
    return records


def extract_ledger_skeleton(
    source: str,
    path: str,
    *,
    band: str | None = None,
) -> tuple[SkeletonEvent, ...]:
    """Extract Ledger/Ops Key skeleton: conservation header + full anomalies + ducked balanced runs."""
    suf = Path(path).suffix.lower()
    if suf not in LEDGER_SUFFIXES:
        return ()

    lines = source.splitlines()
    total_lines = len(lines)
    if suf in (".ledger", ".beancount"):
        records = _parse_plain_ledger(lines)
    else:
        records = _parse_json_records(source, suf)

    if not records:
        return ()

    target_band = band or "DOMAIN"
    n_rec = len(records)

    # Pass 1: Conservation totals, field frequency, duplicate keys, primary amount distribution
    field_presence: collections.Counter[str] = collections.Counter()
    key_counts: collections.Counter[tuple[str, str]] = collections.Counter()
    composite_counts: collections.Counter[tuple[str, str, str, float]] = collections.Counter()
    primary_amounts: list[float] = []
    primary_key_name: str | None = None
    total_debit = 0.0
    total_credit = 0.0
    has_debit_credit = False
    net_imbalance_sum = 0.0

    rec_meta: list[dict[str, Any]] = []
    for rec in records:
        obj: dict[str, Any] = rec["obj"]
        for k, v in obj.items():
            if v is not None and v != "":
                field_presence[k] += 1

        amt_k, amt_raw = _pick_first_key(obj, _AMOUNT_KEYS)
        amt = _as_float(amt_raw)
        if amt is not None:
            if primary_key_name is None:
                primary_key_name = amt_k
            primary_amounts.append(amt)

        _, deb_raw = _pick_first_key(obj, ("debit", "debits", "dr"))
        _, crd_raw = _pick_first_key(obj, ("credit", "credits", "cr"))
        deb, crd = _as_float(deb_raw), _as_float(crd_raw)
        if deb is not None or crd is not None:
            has_debit_credit = True
            total_debit += deb or 0.0
            total_credit += crd or 0.0

        imb = _as_float(obj.get("imbalance"))
        if imb is not None and abs(imb) > 0.005:
            net_imbalance_sum += imb

        _, vend = _pick_first_key(obj, _VENDOR_KEYS)
        _, inv = _pick_first_key(obj, _INVOICE_KEYS)
        _, dt = _pick_first_key(obj, _DATE_KEYS)
        _, job = _pick_first_key(obj, _JOB_KEYS)

        dup_key: tuple[str, str] | None = None
        if vend and inv:
            dup_key = (str(vend).strip().lower(), str(inv).strip().lower())
            key_counts[dup_key] += 1

        comp_key: tuple[str, str, str, float] | None = None
        # Only fall back to composite (date, job, vendor, amount) dup check when rows lack an explicit invoice/ticket ID
        if not inv and dt and job and amt is not None and amt != 0.0:
            comp_key = (str(dt).strip(), str(job).strip().lower(), str(vend or "").strip().lower(), round(amt, 2))
            composite_counts[comp_key] += 1

        rec_meta.append(
            {
                "amt": amt,
                "deb": deb,
                "crd": crd,
                "imb": imb,
                "dup_key": dup_key,
                "comp_key": comp_key,
                "vend": vend,
                "inv": inv,
                "dt": dt,
                "job": job,
            }
        )

    # Required fields: non-null in >= 80% of rows (when >= 5 rows)
    required_fields = (
        {k for k, cnt in field_presence.items() if cnt >= 0.80 * n_rec}
        if n_rec >= 5
        else set()
    )

    # Outlier stats (pure stdlib mean & stdev)
    mean_amt = sum(primary_amounts) / len(primary_amounts) if primary_amounts else 0.0
    var_amt = (
        sum((x - mean_amt) ** 2 for x in primary_amounts) / len(primary_amounts)
        if len(primary_amounts) >= 8
        else 0.0
    )
    std_amt = math.sqrt(var_amt)
    mostly_positive = (
        len(primary_amounts) >= 5
        and sum(1 for x in primary_amounts if x >= 0) >= 0.80 * len(primary_amounts)
    )

    # Pass 2: Classify every row into ANOMALY (Signal) vs BALANCED (Neutral Fiber)
    classified: list[tuple[dict[str, Any], dict[str, Any], list[str]]] = []
    anomaly_count = 0
    for rec, meta in zip(records, rec_meta):
        obj = rec["obj"]
        reasons: list[str] = []

        # 1. Double-entry imbalance
        if meta["imb"] is not None and abs(meta["imb"]) > 0.005:
            reasons.append(f"UNBALANCED(diff={meta['imb']:+.2f})")
        elif meta["deb"] is not None and meta["crd"] is not None and abs(meta["deb"] - meta["crd"]) > 0.005:
            diff = meta["deb"] - meta["crd"]
            net_imbalance_sum += diff
            reasons.append(f"UNBALANCED(dr-cr={diff:+.2f})")

        # 2. Duplicate invoice / composite posting
        if meta["dup_key"] is not None and key_counts[meta["dup_key"]] >= 2:
            reasons.append(f"DUPLICATE(x{key_counts[meta['dup_key']]})")
        elif meta["comp_key"] is not None and composite_counts[meta["comp_key"]] >= 2:
            reasons.append(f"DUP_POSTING(x{composite_counts[meta['comp_key']]})")

        # 3. Explicit anomaly status / error field
        _, st_val = _pick_first_key(obj, _STATUS_KEYS)
        if st_val is not None and str(st_val).strip().lower() in _ANOMALY_STATUSES:
            reasons.append(f"STATUS={st_val}")
        elif obj.get("error"):
            reasons.append("ERROR_FIELD")

        # 4. Statistical outlier or negative reversal
        amt = meta["amt"]
        if amt is not None:
            if std_amt > 0.0 and abs(amt - mean_amt) >= 2.5 * std_amt:
                z = (amt - mean_amt) / std_amt
                reasons.append(f"OUTLIER(z={z:+.1f},val={amt:,.2f})")
            elif mostly_positive and amt < 0.0:
                reasons.append(f"NEGATIVE({amt:,.2f})")

        # 5. Missing required fields
        missing = sorted(k for k in required_fields if obj.get(k) is None or obj.get(k) == "")
        if missing:
            reasons.append(f"MISSING({','.join(missing[:3])})")

        if reasons:
            anomaly_count += 1
        classified.append((rec, meta, reasons))

    balanced_count = n_rec - anomaly_count
    sum_primary = sum(primary_amounts)
    tot_parts = [f"rows={n_rec}", f"anomalies={anomaly_count}", f"balanced={balanced_count}"]
    if primary_key_name:
        tot_parts.append(f"sum({primary_key_name})={sum_primary:,.2f}")
    if has_debit_credit:
        tot_parts.append(f"debit={total_debit:,.2f}")
        tot_parts.append(f"credit={total_credit:,.2f}")
    if abs(net_imbalance_sum) > 0.005:
        tot_parts.append(f"NET_IMBALANCE={net_imbalance_sum:+,.2f}")

    events: list[SkeletonEvent] = []
    # Event 0: Conservation Summary Header (const -> renders as crisp 1-line stub!)
    summary_sig = "# LEDGER CONSERVATION: " + " | ".join(tot_parts)
    events.append(
        _build_custom_event(
            path=path,
            eid=f"{path}::ledger.summary",
            kind="const",
            band=target_band,
            start_line=1,
            end_line=1,
            signature=summary_sig,
            body_text=lines[0] if lines else "",
            total_lines=total_lines,
            novelty_crest=0.95,
            extra_terms="ledger conservation totals balance summary",
        )
    )

    # Group contiguous balanced runs into 1-line conservation buckets; emit every anomaly individually!
    run_recs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    seen_eids: dict[str, int] = {}

    def _flush_balanced_run() -> None:
        nonlocal run_recs
        if not run_recs:
            return
        s_ln = run_recs[0][0]["start"]
        e_ln = run_recs[-1][0]["end"]
        cnt = len(run_recs)
        run_sum = sum(m["amt"] for _, m in run_recs if m["amt"] is not None)
        sum_s = f", sum={run_sum:,.2f}" if primary_key_name else ""
        sig = f"[BALANCED] {cnt} routine rows (L{s_ln}-L{e_ln}{sum_s}) — hydrate for raw entries"
        raw_span = "\n".join(lines[s_ln - 1 : e_ln])
        eid = _unique_eid(f"{path}::balanced.L{s_ln}_L{e_ln}", seen_eids)
        events.append(
            _build_custom_event(
                path=path,
                eid=eid,
                kind="const",  # neutral fiber: stays [stub]/[addr], never dumps full!
                band=target_band,
                start_line=s_ln,
                end_line=e_ln,
                signature=sig,
                body_text=raw_span,
                total_lines=total_lines,
                novelty_crest=0.05,
                extra_terms="balanced routine",
            )
        )
        run_recs = []

    for rec, meta, reasons in classified:
        if not reasons:
            run_recs.append((rec, meta))
            continue
        _flush_balanced_run()
        s_ln, e_ln = rec["start"], rec["end"]
        preview_bits = []
        if meta["dt"]:
            preview_bits.append(str(meta["dt"]))
        if meta["vend"]:
            preview_bits.append(str(meta["vend"])[:28])
        if meta["inv"]:
            preview_bits.append(f"#{meta['inv']}")
        if meta["amt"] is not None:
            preview_bits.append(f"{meta['amt']:,.2f}")
        preview = " · ".join(preview_bits) if preview_bits else rec["raw"].strip()[:80]
        tag = ",".join(reasons[:3])
        tag_slug = "_".join(r.split("(", 1)[0].split("=", 1)[0] for r in reasons[:2])
        sig = f"[ANOMALY: {tag}] {preview}"
        eid = _unique_eid(f"{path}::anomaly.{tag_slug}.L{s_ln}", seen_eids)
        events.append(
            _build_custom_event(
                path=path,
                eid=eid,
                kind="func",  # high-crest signal: kept [full] under DOMAIN band!
                band=target_band,
                start_line=s_ln,
                end_line=e_ln,
                signature=sig,
                body_text=rec["raw"],
                total_lines=total_lines,
                novelty_crest=0.98,
                extra_terms=" ".join(reasons) + " anomaly outlier duplicate unbalanced",
            )
        )

    _flush_balanced_run()
    return tuple(events)
