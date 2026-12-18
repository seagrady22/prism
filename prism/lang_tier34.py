"""Skeleton extractors for Tier-34 universal OSS languages (stdlib only):
PlantUML (`.puml`, `.plantuml`), Unity ShaderLab (`.shader`, `.cginc`, `.compute`),
Logtalk (`.lgt`, `.logtalk`), Clean (`.icl`, `.dcl`), and Imba (`.imba`).

Expands Prism v8.1 to 156 universal languages (100% Python stdlib, zero external deps).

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

from prism.lang_script_sci import _attach_leading_comments
from prism.lang_tier9 import _mask_c_like_lines
from prism.lang_tier12 import _find_matching_brace, _find_open_brace_or_semi
from prism.lang_tier13 import _attach_c_doc_ml
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_plantuml_skeleton",
    "extract_shaderlab_skeleton",
    "extract_logtalk_skeleton",
    "extract_clean_skeleton",
    "extract_imba_skeleton",
]


# =============================================================================
# 1. PlantUML (.puml, .plantuml)
# =============================================================================

_PU_IMP_RX = re.compile(r"^\s*(?:@start\w+|!include\w*|!pragma|!theme|skinparam|hide|show|title|header|footer|left to right|top to bottom|scale)\b", re.I)
_PU_PROC_RX = re.compile(r"^\s*!(?:unquoted\s+)?(procedure|function)\s+\$?([A-Za-z_][A-Za-z0-9_]*)")
_PU_DEF_RX = re.compile(r"^\s*!(?:define|global\s+)?\$?([A-Za-z_][A-Za-z0-9_]*)\s*(?:=|\()")
_PU_BLK_RX = re.compile(
    r"^\s*(?:abstract\s+)?(class|interface|enum|struct|entity|annotation|package|namespace|"
    r"component|node|cloud|database|folder|frame|rectangle|state|partition|together|map|object|json)\s+"
    r"(?:\"([^\"]+)\"|([A-Za-z0-9_.$:-]+))"
)


def extract_plantuml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """PlantUML (`.puml`, `.plantuml`): `!include`/`@startuml`, `!procedure`/`!function`, `class`/`package`/`state` blocks, relations."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _attach_pu(idx: int, fl: int) -> int:
        st = _attach_leading_comments(lines, idx, fl, ("'",))
        while st > fl and lines[st - 1].strip().endswith("'/"):
            k = st - 1
            while k >= fl and "/'" not in lines[k]:
                k -= 1
            if k >= fl and lines[k].lstrip().startswith("/'"):
                st = k
                continue
            break
        return st

    while i < n:
        s = lines[i].strip()
        if not s or s.startswith("'") or s.lower().startswith("@end"):
            if s.startswith("/'"):
                while i < n and "'/" not in lines[i]:
                    i += 1
            i += 1; continue

        mp = _PU_PROC_RX.match(s)
        if mp:
            kw, nm = mp.group(1).lower(), mp.group(2)
            st = _attach_pu(i, floor)
            end_tag = f"!end{kw}"
            end_i = i + 1
            while end_i < n and not lines[end_i].strip().lower().startswith(end_tag):
                end_i += 1
            end_i = min(end_i, n - 1)
            events.append(_mk(lines, path, st, end_i, "func", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        if _PU_IMP_RX.match(s):
            st = _attach_pu(i, floor)
            end_i = i
            if "{" in s and "}" not in s:
                d = 0
                for k in range(i, n):
                    d += lines[k].count("{") - lines[k].count("}")
                    end_i = k
                    if d <= 0: break
            j = end_i + 1
            while j < n:
                js = lines[j].strip()
                if not js or js.startswith("'"):
                    j += 1; continue
                if _PU_IMP_RX.match(js) and "{" not in js:
                    end_i = j; j += 1; continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("directives", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        mb = _PU_BLK_RX.match(s)
        if mb and "{" in s:
            nm = mb.group(2) or mb.group(3)
            st = _attach_pu(i, floor)
            d = 0
            end_i = i
            for k in range(i, n):
                ks = lines[k].split("'", 1)[0]
                d += ks.count("{") - ks.count("}")
                end_i = k
                if d <= 0:
                    break
            events.append(_mk(lines, path, st, end_i, "class", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        # Group contiguous flat diagram relations/participants
        st = _attach_pu(i, floor)
        end_i = i
        j = i + 1
        while j < n:
            js = lines[j].strip()
            if not js or js.startswith("'"):
                j += 1; continue
            if js.lower().startswith("@end") or _PU_PROC_RX.match(js) or (_PU_BLK_RX.match(js) and "{" in js):
                break
            end_i = j; j += 1
        events.append(_mk(lines, path, st, end_i, "block", unique(f"diagram_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1; i = floor

    return tuple(events)


# =============================================================================
# 2. Unity ShaderLab (.shader, .cginc, .compute)
# =============================================================================

_SHL_TOP_RX = re.compile(r'^\s*(Shader|Properties|SubShader|Pass|Category|FallBack|CustomEditor)\b(?:\s*"([^"]+)")?')
_SHL_PRG_OPEN = re.compile(r"^\s*(CGPROGRAM|CGINCLUDE|HLSLPROGRAM|HLSLINCLUDE|GLSLPROGRAM|GLSLINCLUDE)\b")
_SHL_PRG_CLOSE = re.compile(r"^\s*(ENDCG|ENDHLSL|ENDGLSL)\b")


def extract_shaderlab_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Unity ShaderLab (`.shader`, `.cginc`, `.compute`): `Shader`/`Properties`/`SubShader`/`Pass` & embedded HLSL/CG programs."""
    from prism.lang_tier23 import extract_hlsl_skeleton

    suf = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
    if suf in (".cginc", ".compute"):
        return extract_hlsl_skeleton(source, path, band=band)

    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(lo: int, hi: int, pfx: str) -> None:
        floor = lo
        i = lo
        while i < hi:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}"):
                i += 1; continue

            mp = _SHL_PRG_OPEN.match(ms)
            if mp:
                kw = mp.group(1)
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i + 1
                while end_i < hi and not _SHL_PRG_CLOSE.match(masked[end_i].strip()):
                    end_i += 1
                end_i = min(end_i, hi - 1)
                inner = "\n".join(lines[i + 1 : end_i])
                hlsl_evs = extract_hlsl_skeleton(inner, path + ".hlsl", band=b) if inner.strip() else ()
                if hlsl_evs:
                    for idx, ev in enumerate(hlsl_evs):
                        s_ln = ev.start_line + i + 1
                        e_ln = ev.end_line + i + 1
                        if idx == 0: s_ln = min(s_ln, st + 1)
                        if idx == len(hlsl_evs) - 1: e_ln = max(e_ln, end_i + 1)
                        sym = ev.event_id.split("::", 1)[-1]
                        nm = f"{pfx}.{sym}" if pfx else sym
                        ce = (ev.container_end_line + i + 1) if ev.container_end_line else 0
                        events.append(_mk(lines, path, s_ln - 1, e_ln - 1, ev.kind, unique(nm, s_ln), b, ev.signature, container_end_line=ce))
                else:
                    nm = f"{pfx}.{kw}" if pfx else kw
                    events.append(_mk(lines, path, st, end_i, "block", unique(nm, i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1; i = floor; continue

            mt = _SHL_TOP_RX.match(lines[i])
            if mt and masked[i].strip().startswith(mt.group(1)):
                kw = mt.group(1)
                raw_nm = mt.group(2) or kw
                nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw_nm).strip("_") or kw
                full_nm = f"{pfx}.{nm}" if pfx else nm
                st = _attach_c_doc_ml(lines, i, floor)
                if kw in ("FallBack", "CustomEditor"):
                    events.append(_mk(lines, path, st, i, "const", unique(full_nm, i + 1), b, _sig_from_line(lines[i])))
                    floor = i + 1; i = floor; continue
                open_l, end_i = _find_matching_brace(masked, i, hi)
                if open_l >= 0:
                    if kw in ("Shader", "SubShader", "Pass", "Category"):
                        before = len(events)
                        _walk(open_l + 1, end_i, full_nm)
                        if len(events) > before:
                            hdr_end = max(open_l, events[before].start_line - 2)
                            hdr_end = min(hdr_end, end_i)
                            events.insert(before, _mk(lines, path, st, hdr_end, "class", unique(full_nm, i + 1), b, _sig_from_line(lines[i]), container_end_line=end_i + 1))
                        else:
                            events.append(_mk(lines, path, st, end_i, "class", unique(full_nm, i + 1), b, _sig_from_line(lines[i])))
                    else:
                        events.append(_mk(lines, path, st, end_i, "block", unique(full_nm, i + 1), b, _sig_from_line(lines[i])))
                    floor = end_i + 1; i = floor; continue
            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 3. Logtalk (.lgt, .logtalk — Object-Oriented Logic Programming)
# =============================================================================

_LGT_OPEN_RX = re.compile(r"^\s*:-\s*(object|protocol|category)\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)")
_LGT_CLOSE_RX = re.compile(r"^\s*:-\s*end_(object|protocol|category)\s*\.")
_LGT_DIR_RX = re.compile(r"^\s*:-\s*(info|uses|use_module|include|public|protected|private|dynamic|multifile|meta_predicate|op|mode|initialization)\s*\(")
_LGT_CLAUSE_RX = re.compile(r"^\s*([a-z][A-Za-z0-9_]*)\s*(?:\(|:-|-->|\.)")


def extract_logtalk_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Logtalk (`.lgt`, `.logtalk`): `:- object/protocol/category` containers, directives (`:- public/uses/info`), predicate clauses."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _attach_lgt(idx: int, fl: int) -> int:
        st = _attach_leading_comments(lines, idx, fl, ("%",))
        return _attach_c_doc_ml(lines, st, fl)

    def _find_term_end(start_i: int, hi: int) -> int:
        for j in range(start_i, hi):
            s = lines[j].split("%", 1)[0].rstrip()
            if s.endswith(".") and not s.endswith(".."):
                return j
        return min(start_i, hi - 1)

    def _walk(lo: int, hi: int, pfx: str) -> None:
        floor = lo
        i = lo
        while i < hi:
            s = lines[i].strip()
            if not s or s.startswith("%"):
                if s.startswith("/*"):
                    while i < hi and "*/" not in lines[i]:
                        i += 1
                i += 1; continue

            mo = _LGT_OPEN_RX.match(s)
            if mo:
                nm = mo.group(2)
                st = _attach_lgt(i, floor)
                hdr_end_term = _find_term_end(i, hi)
                end_i = hi - 1
                for k in range(hdr_end_term + 1, hi):
                    if _LGT_CLOSE_RX.match(lines[k]):
                        end_i = k
                        break
                before = len(events)
                _walk(hdr_end_term + 1, end_i, f"{nm}.")
                if len(events) > before:
                    h_end = max(hdr_end_term, events[before].start_line - 2)
                    events.insert(before, _mk(lines, path, st, h_end, "class", unique(nm, i + 1), band or "TYPES", _sig_from_line(lines[i]), container_end_line=end_i + 1))
                else:
                    events.append(_mk(lines, path, st, end_i, "class", unique(nm, i + 1), band or "TYPES", _sig_from_line(lines[i])))
                floor = end_i + 1; i = floor; continue

            md = _LGT_DIR_RX.match(s)
            if md:
                kw = md.group(1)
                st = _attach_lgt(i, floor)
                end_i = _find_term_end(i, hi)
                kind = "imports" if kw in ("uses", "use_module", "include") else "const"
                events.append(_mk(lines, path, st, end_i, kind, unique(f"{pfx}{kw}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1; i = floor; continue

            mc = _LGT_CLAUSE_RX.match(s)
            if mc:
                nm = mc.group(1)
                st = _attach_lgt(i, floor)
                end_i = _find_term_end(i, hi)
                # Group consecutive clauses of the same predicate head
                j = end_i + 1
                while j < hi:
                    js = lines[j].strip()
                    if not js or js.startswith("%"):
                        j += 1; continue
                    jm = _LGT_CLAUSE_RX.match(js)
                    if jm and jm.group(1) == nm:
                        end_i = _find_term_end(j, hi); j = end_i + 1; continue
                    break
                events.append(_mk(lines, path, st, end_i, "method" if pfx else "func", unique(f"{pfx}{nm}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1; i = floor; continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 4. Clean (.icl, .dcl — Pure Lazy Functional Language with Uniqueness Types)
# =============================================================================

_CLN_IMP_RX = re.compile(r"^(?:implementation\s+module|definition\s+module|system\s+module|module|import|from\s+\S+\s+import)\b")
_CLN_TYPE_RX = re.compile(r"^::\s*([A-Za-z_][A-Za-z0-9_']*)")
_CLN_CLS_RX = re.compile(r"^(class|instance|generic|derive)\s+([A-Za-z_][A-Za-z0-9_']*)")
_CLN_SIG_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_']*|\([^)]+\))\s*::")
_CLN_DEF_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_']*)\b.*(?:=|->)")


def extract_clean_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Clean (`.icl`, `.dcl`): `definition`/`implementation module`, `import`, `:: Type`, `class`/`instance`, typed functions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    n = len(lines)

    anchors: list[tuple[int, str, str]] = []
    seen_sig_for = ""
    for i in range(n):
        if not masked[i].strip() or lines[i][0].isspace():
            continue
        ms = masked[i].strip()
        if _CLN_IMP_RX.match(ms):
            anchors.append((i, "imports", "imports")); seen_sig_for = ""; continue
        mt = _CLN_TYPE_RX.match(ms)
        if mt:
            anchors.append((i, "type", mt.group(1))); seen_sig_for = ""; continue
        mc = _CLN_CLS_RX.match(ms)
        if mc:
            anchors.append((i, "class", mc.group(2))); seen_sig_for = ""; continue
        msig = _CLN_SIG_RX.match(ms)
        if msig:
            nm = re.sub(r"[^A-Za-z0-9_']+", "_", msig.group(1)).strip("_") or f"op_L{i + 1}"
            anchors.append((i, "func", nm)); seen_sig_for = nm; continue
        md = _CLN_DEF_RX.match(ms)
        if md:
            nm = md.group(1)
            if nm != seen_sig_for:
                anchors.append((i, "func", nm))
                seen_sig_for = nm

    events: list[SkeletonEvent] = []
    floor = 0
    idx = 0
    while idx < len(anchors):
        li, kind, nm = anchors[idx]
        st = _attach_c_doc_ml(lines, li, floor)
        if kind == "imports":
            last_idx = idx
            while last_idx + 1 < len(anchors) and anchors[last_idx + 1][1] == "imports":
                last_idx += 1
            nxt_li = anchors[last_idx + 1][0] if last_idx + 1 < len(anchors) else n
            end_i = _attach_c_doc_ml(lines, nxt_li, anchors[last_idx][0] + 1) - 1 if last_idx + 1 < len(anchors) else n - 1
            while end_i > anchors[last_idx][0] and not lines[end_i].strip():
                end_i -= 1
            events.append(_mk(lines, path, st, max(anchors[last_idx][0], end_i), "imports", unique("imports", li + 1), b, _sig_from_line(lines[li])))
            floor = max(anchors[last_idx][0], end_i) + 1
            idx = last_idx + 1
            continue
        nxt_li = anchors[idx + 1][0] if idx + 1 < len(anchors) else n
        end_i = _attach_c_doc_ml(lines, nxt_li, li + 1) - 1 if idx + 1 < len(anchors) else n - 1
        while end_i > li and not lines[end_i].strip():
            end_i -= 1
        events.append(_mk(lines, path, st, max(li, end_i), kind, unique(nm, li + 1), b, _sig_from_line(lines[li])))
        floor = max(li, end_i) + 1
        idx += 1

    # Fallback for non-Clean `.dcl` formats (SGML declarations `<!SGML ...>` and MCU register `.DCL` tables)
    if not events:
        dcl_anchors: list[tuple[int, str]] = []
        for i in range(n):
            raw = lines[i].strip()
            if not raw or raw.startswith((";", "--")):
                continue
            m_hash = re.match(r"^#([A-Za-z_][A-Za-z0-9_]*)\b", raw)
            if m_hash:
                dcl_anchors.append((i, m_hash.group(1)))
                continue
            m_sgml = re.match(r"^(?:<!(SGML)\b|(CHARSET|CAPACITY|SCOPE|SYNTAX|FEATURES|APPINFO|BASESET|DESCSET|SHUNCHAR|FUNCTION|NAMING|DELIM|NAMES|QUANTITY)\b)", raw)
            if m_sgml:
                dcl_anchors.append((i, m_sgml.group(1) or m_sgml.group(2)))
        if dcl_anchors:
            fl = 0
            for idx2, (li, nm) in enumerate(dcl_anchors):
                st = _attach_leading_comments(lines, li, fl, (";", "--"))
                nxt = dcl_anchors[idx2 + 1][0] if idx2 + 1 < len(dcl_anchors) else n
                end_i = nxt - 1
                while end_i > li and not lines[end_i].strip():
                    end_i -= 1
                events.append(_mk(lines, path, st, max(li, end_i), "block", unique(nm, li + 1), b, _sig_from_line(lines[li])))
                fl = max(li, end_i) + 1
        else:
            first_c = next((k for k in range(n) if lines[k].strip()), -1)
            if first_c >= 0:
                last_c = n - 1
                while last_c > first_c and not lines[last_c].strip():
                    last_c -= 1
                events.append(_mk(lines, path, first_c, last_c, "block", unique("dcl_body", first_c + 1), b, _sig_from_line(lines[first_c])))
    return tuple(events)


# =============================================================================
# 5. Imba (.imba — Full-Stack Compiled Web Language with Memoized DOM)
# =============================================================================

_IMB_IMP_RX = re.compile(r"^(?:import|export\s+\*|export\s+\{)\b")
_IMB_CTR_RX = re.compile(r"^(?:(?:export|default|global|extend)\s+)*(class|tag|struct)\s+([A-Za-z_][A-Za-z0-9_$-]*)")
_IMB_FN_RX = re.compile(r"^(?:(?:export|default|global|async|static)\s+)*(?:def|get|set)\s+([A-Za-z_][A-Za-z0-9_$-]*)")
_IMB_METH_RX = re.compile(r"^\s*(?:(?:async|static|private)\s+)*(?:def|get|set)\s+([A-Za-z_][A-Za-z0-9_$-]*)")
_IMB_CSS_RX = re.compile(r"^(?:global\s+)?css\b")
_IMB_VAR_RX = re.compile(r"^(?:export\s+)?(?:const|let|var|prop|attr)\s+([A-Za-z_][A-Za-z0-9_$-]*)")


def extract_imba_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Imba (`.imba`): `import`, `tag`/`class` containers with `def`/`get`/`set` methods, `css`, top-level `def` & `const`/`prop`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _ind_end(start_i: int, base_ind: int, hi: int) -> int:
        last = start_i
        for j in range(start_i + 1, hi):
            s = lines[j].strip()
            if not s:
                continue
            ind = len(lines[j]) - len(lines[j].lstrip(" \t"))
            if ind > base_ind:
                last = j; continue
            break
        return last

    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("#"):
            i += 1; continue
        if ln[0].isspace():
            i += 1; continue

        if _IMB_IMP_RX.match(s):
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _ind_end(i, 0, n)
            j = end_i + 1
            while j < n:
                js = lines[j].strip()
                if not js or js.startswith("#"):
                    j += 1; continue
                if not lines[j][0].isspace() and _IMB_IMP_RX.match(js):
                    end_i = _ind_end(j, 0, n); j = end_i + 1; continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1; i = floor; continue

        mc = _IMB_CTR_RX.match(s)
        if mc:
            nm = mc.group(2)
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _ind_end(i, 0, n)
            sym = unique(nm, i + 1)
            inner_inds = [len(lines[k]) - len(lines[k].lstrip(" \t")) for k in range(i + 1, end_i + 1) if lines[k].strip() and not lines[k].lstrip().startswith("#")]
            methods: list[SkeletonEvent] = []
            if inner_inds:
                m_ind = min(inner_inds)
                m_floor = i + 1
                k = i + 1
                while k <= end_i:
                    ks = lines[k].strip()
                    if not ks or ks.startswith("#"):
                        k += 1; continue
                    if (len(lines[k]) - len(lines[k].lstrip(" \t"))) == m_ind:
                        mm = _IMB_METH_RX.match(lines[k])
                        if mm:
                            mst = _attach_leading_comments(lines, k, m_floor, ("#",))
                            mend = _ind_end(k, m_ind, end_i + 1)
                            methods.append(_mk(lines, path, mst, mend, "method", unique(f"{sym}.{mm.group(1)}", k + 1), b, _sig_from_line(lines[k])))
                            m_floor = mend + 1; k = m_floor; continue
                    k += 1
            if methods:
                hdr_end = max(i, methods[0].start_line - 2)
                events.append(_mk(lines, path, st, hdr_end, "class", sym, band or "TYPES", _sig_from_line(ln), container_end_line=end_i + 1))
                events.extend(methods)
            else:
                events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(ln)))
            floor = end_i + 1; i = floor; continue

        mf = _IMB_FN_RX.match(s)
        if mf:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _ind_end(i, 0, n)
            events.append(_mk(lines, path, st, end_i, "func", unique(mf.group(1), i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1; i = floor; continue

        if _IMB_CSS_RX.match(s):
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _ind_end(i, 0, n)
            events.append(_mk(lines, path, st, end_i, "block", unique("css", i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1; i = floor; continue

        mv = _IMB_VAR_RX.match(s)
        if mv:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _ind_end(i, 0, n)
            kind = "block" if (end_i - st >= 25) else "const"
            events.append(_mk(lines, path, st, end_i, kind, unique(mv.group(1), i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1; i = floor; continue

        st = _attach_leading_comments(lines, i, floor, ("#",))
        end_i = _ind_end(i, 0, n)
        events.append(_mk(lines, path, st, end_i, "block", unique(f"expr_L{i + 1}", i + 1), b, _sig_from_line(ln)))
        floor = end_i + 1; i = floor

    return tuple(events)
