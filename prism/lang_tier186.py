"""Prism Tier-186 zero-dependency skeleton extractors (#912-#916 -> 916 Universal Languages, Prism v23.3):
1. 1C:Enterprise & OneScript BSL (.bsl/.os, #912)
2. Wenyan Classical Chinese, Nadeshiko Japanese & Kumir Educational PLs (.wy/.wenyan/.nako3/.nako/.kum/.kumir, #913)
3. Cornell Calyx / FuTIL, LLHD & Bluespec Classic Hardware IRs (.futil/.calyx/.llhd/.bs/.bvi/.qdf, #914)
4. Hyperscript, Lasso, Kitten, NetLogo Source & MacPorts (._hs/.hyperscript/.lasso/.kitten/.nls/.portfile, #915)
5. Quantum ESPRESSO, ABINIT, GROMACS Topology DB & DFTB+ (.pwi/.pwo/.abi/.tdb/.atp/.n2t/.gen/.klist/.nnkp, #916)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "BSL_ONESCRIPT_SUFFIXES",
    "WENYAN_NADESHIKO_KUMIR_SUFFIXES",
    "CALYX_LLHD_BLUESPEC_SUFFIXES",
    "HYPERSCRIPT_LASSO_NETLOGO_SUFFIXES",
    "QE_ABINIT_GROMACS_DB_SUFFIXES",
    "extract_bsl_onescript_skeleton",
    "extract_wenyan_nadeshiko_kumir_skeleton",
    "extract_calyx_llhd_bluespec_skeleton",
    "extract_hyperscript_lasso_netlogo_skeleton",
    "extract_qe_abinit_gromacs_db_skeleton",
]

BSL_ONESCRIPT_SUFFIXES: frozenset[str] = frozenset({
    ".bsl", ".os",
})

WENYAN_NADESHIKO_KUMIR_SUFFIXES: frozenset[str] = frozenset({
    ".wy", ".wenyan", ".nako3", ".nako", ".kum", ".kumir",
})

CALYX_LLHD_BLUESPEC_SUFFIXES: frozenset[str] = frozenset({
    ".futil", ".calyx", ".llhd", ".bs", ".bvi", ".qdf",
})

HYPERSCRIPT_LASSO_NETLOGO_SUFFIXES: frozenset[str] = frozenset({
    "._hs", ".hyperscript", ".lasso", ".kitten", ".nls", ".portfile",
})

QE_ABINIT_GROMACS_DB_SUFFIXES: frozenset[str] = frozenset({
    ".pwi", ".pwo", ".abi", ".tdb", ".atp", ".n2t", ".gen", ".klist", ".nnkp",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, pfx: str, band: str | None, max_chunk: int = 160) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    evs: list[SkeletonEvent] = []
    cur, idx = 1, 1
    while cur <= n:
        end = min(n, cur + max_chunk - 1)
        sig = next((lines[k - 1] for k in range(cur, end + 1) if lines[k - 1].strip()), f"{pfx} part {idx}")
        evs.append(_make_ev(lines, path, "block", f"{pfx}:part_{idx}", cur, end, sig, band))
        cur, idx = end + 1, idx + 1
    return tuple(evs)


def _emit_anchored(
    lines: list[str],
    path: str,
    pfx: str,
    band: str | None,
    anchors: list[tuple[int, str, str, str]],
) -> tuple[SkeletonEvent, ...]:
    if not anchors:
        return _chunk_fallback(lines, path, pfx, band)
    n = len(lines)
    evs: list[SkeletonEvent] = []
    seen: dict[str, int] = {}

    def _uniq(base: str) -> str:
        c = seen.get(base, 0) + 1
        seen[base] = c
        return base if c == 1 else f"{base}_{c}"

    if anchors[0][0] > 1:
        end_h = anchors[0][0] - 1
        while end_h > 1 and not lines[end_h - 1].strip():
            end_h -= 1
        if any(lines[k - 1].strip() for k in range(1, end_h + 1)):
            sub, part = 1, 1
            while sub <= end_h:
                sub_e = min(end_h, sub + 240 - 1)
                sig = next((lines[k - 1] for k in range(sub, sub_e + 1) if lines[k - 1].strip()), f"{pfx} header")
                eid = _uniq(f"{pfx}:header" if part == 1 else f"{pfx}:header_p{part}")
                evs.append(_make_ev(lines, path, "imports" if part == 1 else "block", eid, sub, sub_e, sig, band))
                sub, part = sub_e + 1, part + 1

    for i, (start, kind, name, sig) in enumerate(anchors):
        end = (anchors[i + 1][0] - 1) if (i + 1 < len(anchors)) else n
        while end > start and not lines[end - 1].strip():
            end -= 1
        if end - start + 1 > 420:
            sub, part = start, 1
            while sub <= end:
                sub_e = min(end, sub + 240 - 1)
                eid = _uniq(f"{pfx}:{name}" if part == 1 else f"{pfx}:{name}_p{part}")
                ssig = sig if part == 1 else next((lines[k - 1] for k in range(sub, sub_e + 1) if lines[k - 1].strip()), sig)
                evs.append(_make_ev(lines, path, kind if part == 1 else "block", eid, sub, sub_e, ssig, band))
                sub, part = sub_e + 1, part + 1
        else:
            evs.append(_make_ev(lines, path, kind, _uniq(f"{pfx}:{name}"), start, end, sig, band))
    return tuple(evs)


# ---------------------------------------------------------------------------
# 1. 1C:Enterprise & OneScript BSL (.bsl/.os, #912)
# ---------------------------------------------------------------------------
_BSL_DECL_RX = re.compile(
    r"^\s*(?:(?:Асинх|Async)\s+)?"
    r"(Процедура|Функция|Procedure|Function)\s+([^\s(]+)",
    re.I,
)
_BSL_REG_RX = re.compile(r"^\s*#(Область|Region|Использовать|Use)\s+([^\s]+)", re.I)


def extract_bsl_onescript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "bsl"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    imp_seen = False
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("//"):
            continue
        mr = _BSL_REG_RX.match(line)
        if mr:
            kw = mr.group(1).lower()
            nm = _slug(mr.group(2), f"reg_{idx}")
            if kw in {"использовать", "use"}:
                if not imp_seen:
                    anchors.append((idx, "imports", "uses", line))
                    imp_seen = True
            else:
                anchors.append((idx, "class", f"region_{nm}", line))
            continue
        md = _BSL_DECL_RX.match(line)
        if md:
            nm = _slug(md.group(2), f"fn_L{idx}")
            anchors.append((idx, "func", nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 2. Wenyan Classical Chinese, Nadeshiko Japanese & Kumir Educational PLs (#913)
# ---------------------------------------------------------------------------
_WENYAN_RX = re.compile(r"^\s*(?:吾有一術|吾有一数|吾有一言|吾有一列|吾嘗觀「([^」]+)」之書|名之曰「([^」]+)」)")
_NAKO_RX = re.compile(r"^\s*(?:●([^\s(（:：]+)|！([^\s「『]+))")
_KUMIR_RX = re.compile(r"^\s*(?:(использовать)\s+([^\s]+)|(алг)\s+([^\n(]+))", re.I)


def extract_wenyan_nadeshiko_kumir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "wy"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    imp_seen = False
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("#", "//", "|")):
            continue
        if ext in {"wy", "wenyan"}:
            if _WENYAN_RX.match(line):
                anchors.append((idx, "func" if "術" in s else ("imports" if "觀" in s else "const"), f"decl_L{idx}", line))
        elif ext in {"nako3", "nako"}:
            mn = _NAKO_RX.match(line)
            if mn:
                if mn.group(2):
                    if not imp_seen:
                        anchors.append((idx, "imports", "imports", line))
                        imp_seen = True
                else:
                    anchors.append((idx, "func", f"fn_L{idx}", line))
        else:
            mk = _KUMIR_RX.match(line)
            if mk:
                if mk.group(1):
                    if not imp_seen:
                        anchors.append((idx, "imports", "imports", line))
                        imp_seen = True
                else:
                    anchors.append((idx, "func", f"alg_L{idx}", line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 3. Cornell Calyx / FuTIL, LLHD & Bluespec Classic Hardware IRs (#914)
# ---------------------------------------------------------------------------
_CALYX_RX = re.compile(
    r"^\s*(?:(import)\s+\"([^\"]+)\"|"
    r"(?:comb\s+|static\s+|extern\s+)*"
    r"(component|primitive|group|comb\s+group|static\s+group|cells|wires|control|entity|proc|func)\s+([@A-Za-z_][A-Za-z0-9_.-]*))"
)
_BS_CLASSIC_RX = re.compile(
    r"^(?:(package|import)\s+([A-Za-z0-9_.]+)|"
    r"(data|struct|interface|class|instance|type)\s+([A-Za-z_][A-Za-z0-9_']*)|"
    r"([a-z_][A-Za-z0-9_']*)\s*::)"
)


def extract_calyx_llhd_bluespec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "futil"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    imp_seen = False
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("//", "--", ";", "#")):
            continue
        if ext in {"bs", "bvi"}:
            mb = _BS_CLASSIC_RX.match(line)
            if mb:
                if mb.group(1):
                    if mb.group(1) == "import":
                        if not imp_seen:
                            anchors.append((idx, "imports", "imports", line))
                            imp_seen = True
                    else:
                        anchors.append((idx, "class", _slug(mb.group(2), f"pkg_{idx}"), line))
                elif mb.group(3):
                    anchors.append((idx, "class", _slug(mb.group(4), f"ty_{idx}"), line))
                elif mb.group(5):
                    anchors.append((idx, "func", _slug(mb.group(5), f"fn_{idx}"), line))
            continue
        mc = _CALYX_RX.match(line)
        if mc:
            if mc.group(1):
                if not imp_seen:
                    anchors.append((idx, "imports", "imports", line))
                    imp_seen = True
            else:
                kw, nm = mc.group(3), _slug(mc.group(4), f"ir_{idx}")
                kind = "class" if kw in {"component", "primitive", "entity"} else "func"
                anchors.append((idx, kind, nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 4. Hyperscript, Lasso, Kitten, NetLogo Source & MacPorts (#915)
# ---------------------------------------------------------------------------
_HYP_RX = re.compile(r"^\s*(behavior|def|init|on|worker|js)\s+([A-Za-z0-9_.$:@-]+)")
_LASSO_RX = re.compile(r"^\s*(?:define\s+([A-Za-z_][A-Za-z0-9_.:-]*)\s*=>\s*(type|trait|thread)|define\s+([A-Za-z_][A-Za-z0-9_.:-]*)\s*\()")
_KITTEN_RX = re.compile(r"^\s*(define|type|trait|instance|vocab|permission|synonym)\s+([^\s(:{]+)")
_NLS_RX = re.compile(r"^\s*(extensions|globals|breed|directed-link-breed|undirected-link-breed|to|to-report)\b\s*([^\s\[\]]*)")


def extract_hyperscript_lasso_netlogo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "_hs"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("--", "//", ";", "#")):
            continue
        if ext in {"_hs", "hyperscript"}:
            mh = _HYP_RX.match(line)
            if mh:
                kw, nm = mh.group(1), _slug(mh.group(2), f"{mh.group(1)}_{idx}")
                anchors.append((idx, "class" if kw in {"behavior", "worker"} else "func", nm, line))
        elif ext == "lasso":
            ml = _LASSO_RX.match(line)
            if ml:
                if ml.group(1):
                    anchors.append((idx, "class", _slug(ml.group(1), f"ty_{idx}"), line))
                else:
                    anchors.append((idx, "func", _slug(ml.group(3), f"fn_{idx}"), line))
        elif ext == "kitten":
            mk = _KITTEN_RX.match(line)
            if mk:
                kw, nm = mk.group(1), _slug(mk.group(2), f"{mk.group(1)}_{idx}")
                anchors.append((idx, "class" if kw in {"type", "trait", "instance", "vocab"} else "func", nm, line))
        elif ext == "nls":
            mn = _NLS_RX.match(line)
            if mn:
                kw, nm = mn.group(1), _slug(mn.group(2) or kw, f"{kw}_{idx}")
                anchors.append((idx, "func" if kw in {"to", "to-report"} else "const", nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 5. Quantum ESPRESSO, ABINIT, GROMACS Topology DB & DFTB+ (#916)
# ---------------------------------------------------------------------------
_QE_SEC_RX = re.compile(
    r"^\s*(?:&([A-Z0-9_]+)|"
    r"(ATOMIC_SPECIES|ATOMIC_POSITIONS|K_POINTS|CELL_PARAMETERS|OCCUPATIONS|CONSTRAINTS|ATOMIC_FORCES|HUBBARD)\b|"
    r"\[\s*([A-Za-z0-9_+-]+)\s*\])",
    re.I,
)


def extract_qe_abinit_gromacs_db_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "pwi"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("!", "#", ";")):
            continue
        m = _QE_SEC_RX.match(line)
        if m and len(anchors) < 120:
            nm = _slug(m.group(1) or m.group(2) or m.group(3), f"sec_{idx}")
            anchors.append((idx, "class" if m.group(1) or m.group(3) else "block", nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


