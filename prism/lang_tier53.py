"""Skeleton extractors for Tier-53 universal OSS languages (stdlib only):
SPICE Circuit Netlist (`.sp`, `.cir`), SELinux Type Enforcement (`.te`),
ACPI / ARM ASL (`.asl`), CFEngine Policy (`.cf`), and Groff / Troff Man Pages (`.man`, `.roff`).

Expands Prism v10.0 to **251 universal languages** (100% Python stdlib, zero external deps).

Every extractor enforces the strict Prism `SkeletonEvent` contract:
  - 1-based inclusive `(start_line, end_line)`, strictly ordered & disjoint (`next.start_line > prev.end_line`)
  - Leading comments / docstrings attached to their declaration
  - Non-empty clipped `signature`
  - Container declarations emit a header span (`start..line before first member`) with
    `container_end_line` on the container's closing line so nested members remain disjoint.
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier9 import _mask_c_like_lines
from prism.lang_tier12 import _find_open_brace_or_semi, _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_spice_skeleton",
    "extract_selinux_te_skeleton",
    "extract_asl_skeleton",
    "extract_cfengine_skeleton",
    "extract_roff_skeleton",
]


def _fallback_doc_event(
    lines: Sequence[str], path: str, band: str, unique, kind: str = "doc"
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    for ln in lines:
        s = ln.strip()
        if s:
            return (_mk(lines, path, 0, n - 1, kind, unique("file_doc", 1), band, _sig_from_line(s)),)
    return ()


def _attach_prefix_doc(lines: Sequence[str], idx: int, floor: int, prefixes: tuple[str, ...]) -> int:
    cur = idx
    k = idx - 1
    in_blk = False
    while k >= floor:
        s = lines[k].strip()
        if in_blk:
            cur = k
            if "/*" in s:
                in_blk = False
            k -= 1
            continue
        if not s:
            k -= 1
            continue
        if any(s.startswith(p) for p in prefixes):
            cur = k
            k -= 1
            continue
        if s.endswith("*/"):
            cur = k
            if "/*" not in s:
                in_blk = True
            k -= 1
            continue
        break
    return cur


# =============================================================================
# 1. SPICE Circuit Netlist (.sp, .cir)
# =============================================================================

_SPICE_INC_RX = re.compile(r"^\s*\.(?:include|inc|lib|option|options|global|temp|title)\b", re.I)
_SPICE_SUBCKT_RX = re.compile(r"^\s*\.subckt\s+([A-Za-z0-9_.$:-]+)", re.I)
_SPICE_ENDS_RX = re.compile(r"^\s*\.ends\b", re.I)
_SPICE_MODEL_RX = re.compile(r"^\s*\.(model|param|func|control|tran|ac|dc|op|meas|measure|probe|print|plot|ic|nodeset|alter|end)\b\s*([A-Za-z0-9_.$:-]*)?", re.I)


def extract_spice_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """SPICE (`.sp`, `.cir`): `.include`/`.lib`/`.options`, `.subckt ... .ends`, `.model`, `.param`, `.control ... .endc`, simulation cards."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    def _cont_end(start: int) -> int:
        k = start + 1
        while k < n and lines[k].lstrip().startswith("+"):
            k += 1
        return k - 1

    while i < n:
        raw = lines[i]
        s = raw.strip()
        if not s or s.startswith("*") or s.startswith(";"):
            i += 1
            continue

        if _SPICE_INC_RX.match(s):
            st = _attach_prefix_doc(lines, i, floor, ("*", ";"))
            en = _cont_end(i)
            j = en + 1
            while j < n:
                js = lines[j].strip()
                if not js or js.startswith("*") or js.startswith(";"):
                    j += 1
                    continue
                if _SPICE_INC_RX.match(js):
                    en = _cont_end(j)
                    j = en + 1
                    continue
                break
            events.append(_mk(lines, path, st, en, "imports", unique("spice_includes", st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = floor
            continue

        msub = _SPICE_SUBCKT_RX.match(s)
        if msub:
            st = _attach_prefix_doc(lines, i, floor, ("*", ";"))
            depth = 1
            k = i + 1
            while k < n:
                ks = lines[k].strip()
                if _SPICE_SUBCKT_RX.match(ks):
                    depth += 1
                elif _SPICE_ENDS_RX.match(ks):
                    depth -= 1
                    if depth <= 0:
                        break
                k += 1
            en = min(k, n - 1)
            events.append(_mk(lines, path, st, en, "class", unique(msub.group(1), st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        mm = _SPICE_MODEL_RX.match(s)
        if mm:
            kw = mm.group(1).lower()
            arg = (mm.group(2) or "").strip()
            st = _attach_prefix_doc(lines, i, floor, ("*", ";"))
            if kw == "control":
                k = i + 1
                while k < n and not re.match(r"^\s*\.endc\b", lines[k], re.I):
                    k += 1
                en = min(k, n - 1)
                events.append(_mk(lines, path, st, en, "func", unique(f"control_L{i+1}", st + 1), b, _sig_from_line(raw)))
            elif kw == "end":
                en = i
                events.append(_mk(lines, path, st, en, "const", unique("end", st + 1), b, _sig_from_line(raw)))
            else:
                en = _cont_end(i)
                nm = f"{kw}:{arg}" if arg else f"{kw}_L{i+1}"
                kind = "type" if kw == "model" else ("func" if kw in ("func", "tran", "ac", "dc", "op") else "const")
                events.append(_mk(lines, path, st, en, kind, unique(nm, st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        # Top-level SPICE circuit component cards (R/C/L/V/I/B/E/F/G/H/M/Q/D/J/K/X/T/U/W...)
        if i > 0 and re.match(r"^[A-Za-z][A-Za-z0-9_.:-]*\s+\S+", s):
            st = _attach_prefix_doc(lines, i, floor, ("*", ";"))
            en = _cont_end(i)
            j = en + 1
            while j < n:
                js = lines[j].strip()
                if not js or js.startswith("*") or js.startswith(";"):
                    j += 1
                    continue
                if js.startswith("."):
                    break
                if re.match(r"^[A-Za-z][A-Za-z0-9_.:-]*\s+\S+", js):
                    en = _cont_end(j)
                    j = en + 1
                    continue
                break
            events.append(_mk(lines, path, st, en, "func", unique(f"netlist_L{i+1}", st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 2. SELinux Type Enforcement (.te)
# =============================================================================

_TE_MOD_RX = re.compile(r"^\s*(policy_module|module|require|optional_policy|tunable_policy|gen_tunable|gen_bool|define)\s*\(")
_TE_TYPE_RX = re.compile(r"^\s*(type|typealias|typeattribute|attribute|attribute_role|role|bool|class|sid)\s+([A-Za-z_][A-Za-z0-9_$-]*)")
_TE_RULE_RX = re.compile(r"^\s*(allow|dontaudit|auditallow|neverallow|type_transition|type_member|type_change|role_transition|range_transition|constrain|mlsconstrain|permissive)\s+([A-Za-z_{][A-Za-z0-9_.*{}-]*)")
_TE_MACRO_RX = re.compile(r"^\s*([a-z][a-z0-9_]*)\s*\(")


def extract_selinux_te_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """SELinux Policy (`.te`): `policy_module`/`require`, `type`/`attribute`/`role`, `allow`/`neverallow` rule groups, macro blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    def _strip_hash(ln: str) -> str:
        idx = ln.find("#")
        return ln[:idx] if idx >= 0 else ln

    def _paren_or_semi_end(start: int) -> int:
        pd = 0
        seen_p = False
        for k in range(start, n):
            code = _strip_hash(lines[k])
            for ch in code:
                if ch == "(":
                    pd += 1
                    seen_p = True
                elif ch == ")":
                    pd = max(0, pd - 1)
                    if seen_p and pd == 0:
                        return k
                elif ch == ";" and not seen_p:
                    return k
        return n - 1

    while i < n:
        code = _strip_hash(lines[i]).strip()
        if not code:
            i += 1
            continue

        # 1. policy_module / optional_policy / tunable_policy / require
        mm = _TE_MOD_RX.match(code)
        if mm:
            kw = mm.group(1)
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = _paren_or_semi_end(i)
            kind = "imports" if kw in ("policy_module", "module", "require") else "func"
            events.append(_mk(lines, path, st, en, kind, unique(f"{kw}_L{i+1}", st + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        # 2. Coalesce consecutive type / attribute / role declarations
        mt = _TE_TYPE_RX.match(code)
        if mt:
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = _paren_or_semi_end(i)
            j = en + 1
            while j < n:
                jc = _strip_hash(lines[j]).strip()
                if not jc:
                    j += 1
                    continue
                if _TE_TYPE_RX.match(jc):
                    en = _paren_or_semi_end(j)
                    j = en + 1
                    continue
                break
            events.append(_mk(lines, path, st, en, "type", unique(f"{mt.group(1)}:{mt.group(2)}", st + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        # 3. Coalesce consecutive allow/neverallow/type_transition rules for the same source domain
        mr = _TE_RULE_RX.match(code)
        if mr:
            kw, dom = mr.group(1), mr.group(2).strip("{}")
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = _paren_or_semi_end(i)
            j = en + 1
            while j < n:
                jc = _strip_hash(lines[j]).strip()
                if not jc:
                    j += 1
                    continue
                jr = _TE_RULE_RX.match(jc)
                if jr and jr.group(2).strip("{}") == dom:
                    en = _paren_or_semi_end(j)
                    j = en + 1
                    continue
                break
            events.append(_mk(lines, path, st, en, "func", unique(f"{kw}:{dom}", st + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        # 4. Macro call blocks (refpolicy interfaces)
        mc = _TE_MACRO_RX.match(code)
        if mc:
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = _paren_or_semi_end(i)
            j = en + 1
            while j < n:
                jc = _strip_hash(lines[j]).strip()
                if not jc:
                    j += 1
                    continue
                if _TE_MACRO_RX.match(jc) and not _TE_MOD_RX.match(jc):
                    en = _paren_or_semi_end(j)
                    j = en + 1
                    continue
                break
            events.append(_mk(lines, path, st, en, "func", unique(mc.group(1), st + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 3. ACPI / ARM ASL (.asl)
# =============================================================================

_ASL_INC_RX = re.compile(r"^\s*(?:Include|External|#\s*include|#\s*define)\b")
_ASL_CONT_RX = re.compile(r"^\s*(DefinitionBlock|Scope|Device|Processor|ThermalZone|PowerResource)\s*\(")
_ASL_ITEM_RX = re.compile(
    r"^\s*(Method|Name|OperationRegion|Field|BankField|IndexField|Mutex|Event|Buffer|Package|ResourceTemplate|Function)\s*\("
)
_ASL_ARM_FN_RX = re.compile(
    r"^(?:(?:pure|readonly)\s+)?(?:(?:bits\s*\([^)]*\)|boolean|integer|real|string|enumeration|record|array)\s+)*([A-Za-z_][A-Za-z0-9_.]*)\s*\([^)]*\)\s*$"
)


def extract_asl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """ACPI & ARM ASL (`.asl`): `DefinitionBlock`/`Scope`/`Device` containers, `Method`/`Name`/`OperationRegion`/`Field`, and ARM ASL functions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_c_like_lines(lines)
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    def _extract_label(raw_ln: str, kw: str, ln_no: int) -> str:
        for m in re.finditer(r'"([A-Za-z0-9_.-]+)"|\(\s*([A-Za-z0-9_\\^.-]+)', raw_ln):
            lbl = (m.group(1) or m.group(2) or "").strip()
            if lbl:
                return f"{kw}:{lbl[:36]}"
        return f"{kw}_L{ln_no}"

    def _scan_acpi_scope(lo: int, hi: int, parent: str) -> None:
        nonlocal floor
        k = lo
        while k < hi:
            raw = lines[k]
            ms = masked[k].strip()
            if not ms:
                k += 1
                continue
            if _ASL_INC_RX.match(raw):
                st = _attach_prefix_doc(lines, k, floor, ("//",))
                j = k + 1
                while j < hi and (not masked[j].strip() or _ASL_INC_RX.match(lines[j])):
                    j += 1
                en = j - 1
                while en > k and not lines[en].strip():
                    en -= 1
                nm = f"{parent}.includes" if parent else "includes"
                events.append(_mk(lines, path, st, en, "imports", unique(nm, st + 1), b, _sig_from_line(raw)))
                floor = en + 1
                k = floor
                continue
            mc = _ASL_CONT_RX.match(ms)
            if mc:
                kw = mc.group(1)
                ol, cl, has_b = _find_open_brace_or_semi(masked, k, hi)
                if has_b and ol >= k and cl > ol:
                    st = _attach_prefix_doc(lines, k, floor, ("//",))
                    lbl = _extract_label(raw, kw, k + 1)
                    cname = unique(f"{parent}.{lbl}" if parent else lbl, st + 1)
                    # Emit container header up to opening brace, then recurse inside!
                    events.append(_mk(lines, path, st, ol, "class", cname, b, _sig_from_line(raw), container_end_line=cl + 1))
                    floor = ol + 1
                    _scan_acpi_scope(ol + 1, cl, cname)
                    floor = max(floor, cl + 1)
                    k = max(k + 1, cl + 1)
                    continue
            mi = _ASL_ITEM_RX.match(ms)
            if mi:
                kw = mi.group(1)
                st = _attach_prefix_doc(lines, k, floor, ("//",))
                # First balance the header's `(...)` argument list
                pd = 0
                seen_p = False
                hdr_end = k
                for m_i in range(k, hi):
                    for ch in masked[m_i]:
                        if ch == "(":
                            pd += 1
                            seen_p = True
                        elif ch == ")":
                            pd = max(0, pd - 1)
                            if seen_p and pd == 0:
                                hdr_end = m_i
                                break
                    if seen_p and pd == 0:
                        break
                # Check if `{` immediately follows the header (same line or next non-blank line)
                brace_l = -1
                if "{" in masked[hdr_end]:
                    brace_l = hdr_end
                else:
                    nxt = hdr_end + 1
                    while nxt < hi and not masked[nxt].strip():
                        nxt += 1
                    if nxt < hi and masked[nxt].lstrip().startswith("{"):
                        brace_l = nxt
                if brace_l >= 0:
                    _, cl, _ = _find_open_brace_or_semi(masked, brace_l, hi)
                    en = max(hdr_end, cl)
                else:
                    en = hdr_end
                lbl = _extract_label(raw, kw, k + 1)
                nm = f"{parent}.{lbl}" if parent else lbl
                kind = "func" if kw in ("Method", "Function") else "const"
                events.append(_mk(lines, path, st, en, kind, unique(nm, st + 1), b, _sig_from_line(raw)))
                floor = en + 1
                k = max(k + 1, floor)
                continue
            k += 1

    _scan_acpi_scope(0, n, "")

    if not events:
        # Fallback for ARM ASL (indentation-based spec files without ACPI braces)
        anchors: list[tuple[int, str]] = []
        for idx, ln in enumerate(lines):
            if not ln.strip() or ln[0] in (" ", "\t") or ln.startswith("//"):
                continue
            if _ASL_ARM_FN_RX.match(masked[idx]) or re.match(r"^(?:enumeration|record|type|constant|array|__instruction|__decode)\b", masked[idx]):
                nm = re.split(r"[\s(:=]+", ln.strip())[0]
                m2 = _ASL_ARM_FN_RX.match(masked[idx])
                anchors.append((idx, m2.group(1) if m2 else nm))
        a_floor = 0
        for ai, (a_idx, nm) in enumerate(anchors):
            st = _attach_prefix_doc(lines, a_idx, a_floor, ("//",))
            nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
            en = max(a_idx, _attach_prefix_doc(lines, nxt, a_idx + 1, ("//",)) - 1) if nxt < n else n - 1
            while en > a_idx and not lines[en].strip():
                en -= 1
            events.append(_mk(lines, path, st, en, "func", unique(nm, st + 1), b, _sig_from_line(lines[a_idx])))
            a_floor = en + 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 4. CFEngine Policy (.cf)
# =============================================================================

_CF_TOP_RX = re.compile(r"^\s*(bundle|body|promise)\s+([A-Za-z_][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_:]*)")


def extract_cfengine_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """CFEngine Policy (`.cf`): `bundle <type> <name> { ... }` and `body <type> <name> { ... }`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)

    # Mask `#` comments and `"..."` strings for brace matching
    masked: list[str] = []
    for ln in lines:
        buf: list[str] = []
        j = 0
        m = len(ln)
        in_s = False
        while j < m:
            ch = ln[j]
            if in_s:
                if ch == "\\" and j + 1 < m:
                    buf.append("  ")
                    j += 2
                    continue
                if ch == '"':
                    in_s = False
                buf.append(" ")
                j += 1
                continue
            if ch == "#":
                break
            if ch == '"':
                in_s = True
                buf.append(" ")
                j += 1
                continue
            buf.append(ch)
            j += 1
        masked.append("".join(buf))

    events: list[SkeletonEvent] = []
    floor = 0
    i = 0
    while i < n:
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue
        mt = _CF_TOP_RX.match(ms)
        if mt:
            kw, sub, nm = mt.group(1), mt.group(2), mt.group(3)
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            ol, cl, has_b = _find_open_brace_or_semi(masked, i, n)
            en = cl if has_b and ol >= i else i
            kind = "class" if kw == "bundle" else "func"
            events.append(_mk(lines, path, st, en, kind, unique(f"{sub}:{nm}", st + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = max(i + 1, floor)
            continue
        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 5. Groff / Troff Man Pages (.man, .roff)
# =============================================================================

_ROFF_HDR_RX = re.compile(r"^\.(TH|SH|SS|Dd|Dt|Sh|Ss|NH|de|de1|am)\b\s*(.*)")


def extract_roff_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Groff / Troff (`.man`, `.roff`): `.TH`/`.SH`/`.SS` (`man`), `.Dt`/`.Sh`/`.Ss` (`mdoc`), and `.de ... ..` macros."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)

    events: list[SkeletonEvent] = []
    heads: list[tuple[int, str, str]] = []
    i = 0
    while i < n:
        ln = lines[i]
        mh = _ROFF_HDR_RX.match(ln)
        if mh:
            kw = mh.group(1)
            arg = mh.group(2).strip().strip('"')
            if kw in ("de", "de1", "am"):
                # Macro definition terminated by `..`
                nm = (arg.split()[0] if arg else f"macro_L{i+1}")
                k = i + 1
                while k < n and lines[k].strip() != "..":
                    k += 1
                en = min(k, n - 1)
                heads.append((i, f"macro:{en}", nm))
                i = en + 1
                continue
            title = re.sub(r"[^A-Za-z0-9_ .-]+", "", arg)[:44].strip() or f"{kw}_L{i+1}"
            heads.append((i, "section", title))
        i += 1

    if not heads:
        return _fallback_doc_event(lines, path, b, unique)

    if heads[0][0] > 0:
        pre_st = next((k for k in range(0, heads[0][0]) if lines[k].strip()), -1)
        if pre_st >= 0:
            en = heads[0][0] - 1
            while en > pre_st and not lines[en].strip():
                en -= 1
            events.append(_mk(lines, path, pre_st, en, "imports", unique("preamble", pre_st + 1), b, _sig_from_line(lines[pre_st])))

    floor = heads[0][0]
    for hi, (h_idx, kind_tag, title) in enumerate(heads):
        if h_idx < floor:
            continue
        if kind_tag.startswith("macro:"):
            en = int(kind_tag.split(":")[1])
            events.append(_mk(lines, path, h_idx, en, "func", unique(title, h_idx + 1), b, _sig_from_line(lines[h_idx])))
            floor = en + 1
        else:
            nxt = heads[hi + 1][0] if hi + 1 < len(heads) else n
            en = max(h_idx, nxt - 1)
            while en > h_idx and not lines[en].strip():
                en -= 1
            events.append(_mk(lines, path, h_idx, en, "section", unique(title, h_idx + 1), b, _sig_from_line(lines[h_idx])))
            floor = en + 1

    return tuple(events)
