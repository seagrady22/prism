"""Skeleton extractors for Tier-85 universal OSS languages (stdlib only):
Microsoft Bond & Bebop Binary Schema IDLs (`.bond`, `.bebop`),
.NET CIL / MSIL Intermediate Assembly (`.il`),
AspectJ & Eclipse Xtend JVM Languages (`.aj`, `.xtend`),
Google CEL & Oso Polar Policy Languages (`.cel`, `.polar`),
and Minecraft Datapacks / Yarn Spinner / Twine Fiction DSLs (`.mcfunction`, `.yarn`, `.twee`).

Expands Prism v13.2 to 411 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_bond_bebop_skeleton",
    "extract_msil_cil_skeleton",
    "extract_aspectj_xtend_skeleton",
    "extract_cel_polar_skeleton",
    "extract_mcfunc_yarn_skeleton",
]


def _emit_chunked(
    events: list[SkeletonEvent],
    lines: Sequence[str],
    path: str,
    st: int,
    en: int,
    kind: str,
    base_lbl: str,
    band: str,
    sig: str,
    unique,
) -> None:
    if en - st + 1 <= 180:
        events.append(_mk(lines, path, st, en, kind, unique(base_lbl, st + 1), band, sig))
        return
    cur, part = st, 1
    while cur <= en:
        ce = min(en, cur + 139)
        csig = sig if part == 1 else _sig_from_line(lines[cur].strip() or base_lbl)
        events.append(_mk(lines, path, cur, ce, kind, unique(f"{base_lbl}_p{part}", cur + 1), band, csig))
        cur = ce + 1
        part += 1


def _fallback_doc_event(
    lines: Sequence[str], path: str, band: str, unique, kind: str = "doc"
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    events: list[SkeletonEvent] = []
    if n:
        sig = next((ln.strip() for ln in lines if ln.strip()), "")
        if sig:
            _emit_chunked(events, lines, path, 0, n - 1, kind, "file_doc", band, _sig_from_line(sig), unique)
    return tuple(events)


def _attach_prefix_doc(lines: Sequence[str], idx: int, floor: int, prefixes: tuple[str, ...]) -> int:
    st = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if not s:
            break
        if any(s.startswith(p) for p in prefixes):
            st = k
            k -= 1
            continue
        break
    return st


# =============================================================================
# 1. Microsoft Bond & Bebop Binary Schema IDLs (.bond, .bebop)
# =============================================================================

_BOND_IMP_RX = re.compile(r"^\s*(?:import|namespace|using)\s+\S")
_BOND_DECL_RX = re.compile(
    r"^\s*(?:readonly\s+)?(struct|message|union|enum|service|const|view)\s+([A-Za-z_][A-Za-z0-9_.]*)"
)


def extract_bond_bebop_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Bond & Bebop (`.bond`, `.bebop`): `import`/`namespace`/`using`, `struct`/`message`/`union`/`enum`/`service`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    brace = 0
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith(("//", "/*", "*", "[")):
            continue
        if brace == 0:
            if _BOND_IMP_RX.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "schema_imports", _sig_from_line(ln)))
            else:
                md = _BOND_DECL_RX.match(ln)
                if md:
                    kw, nm = md.group(1), md.group(2)[:28]
                    anchors.append((i, "const" if kw == "const" else "class", f"{kw}:{nm}", _sig_from_line(ln)))
        code = re.sub(r'"(?:\\.|[^"\\])*"', '""', s.split("//", 1)[0])
        brace = max(0, brace + code.count("{") - code.count("}"))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "schema_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("//", "/*", "*", "["))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("//", "/*", "*", "[")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 2. .NET CIL / MSIL Intermediate Assembly (.il)
# =============================================================================

_IL_IMP_RX = re.compile(r"^\s*\.(?:assembly|module|corflags|subsystem|imagebase|file\s+alignment|stackreserve|ver|publickeytoken|hash)\b")
_IL_DECL_RX = re.compile(r"^\s*\.(namespace|class|method|field|property|event|data)\b\s*(.*)")


def extract_msil_cil_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """.NET CIL / MSIL (`.il`): `.assembly`/`.module`, `.namespace`/`.class`, `.method`/`.field`/`.property`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith(("//", "/*", "*")):
            continue
        if _IL_IMP_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "il_assembly", _sig_from_line(ln)))
            continue
        md = _IL_DECL_RX.match(ln)
        if md:
            kw, rest = md.group(1), md.group(2)
            # Extract last meaningful identifier token before '(' or '{'
            head = rest.split("(", 1)[0].split("{", 1)[0].strip()
            toks = re.findall(r"[A-Za-z0-9_.'`<>:$]+", head)
            nm = (toks[-1] if toks else kw).strip("'")[:26]
            kind = "func" if kw == "method" else ("const" if kw in ("field", "data") else "class")
            anchors.append((i, kind, f"{kw}:{nm}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "il_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("//", "/*", "*"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("//", "/*", "*")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 3. AspectJ & Eclipse Xtend JVM Languages (.aj, .xtend)
# =============================================================================

_AJ_IMP_RX = re.compile(r"^\s*(?:package|import)\s+\S")
_AJ_TYPE_RX = re.compile(
    r"^\s*(?:(?:public|private|protected|privileged|abstract|final|static)\s+)*(aspect|class|interface|enum|annotation)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_AJ_ADV_RX = re.compile(
    r"^\s*(?:(?:public|private|protected|static|override|synchronized|dispatch|abstract)\s+)*(?:(pointcut|def)\s+(?:[^\s(]+?\s+)?([A-Za-z_][A-Za-z0-9_]*)|(before|after|around)\s*\()"
)


def extract_aspectj_xtend_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """AspectJ & Xtend (`.aj`, `.xtend`): `package`/`import`, `aspect`/`class`/`interface`, `pointcut`/`before`/`after`/`around`/`def`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith(("//", "/*", "*", "@")):
            continue
        if _AJ_IMP_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "jvm_imports", _sig_from_line(ln)))
            continue
        mt = _AJ_TYPE_RX.match(ln)
        if mt:
            anchors.append((i, "class", f"{mt.group(1)}:{mt.group(2)[:26]}", _sig_from_line(ln)))
            continue
        ma = _AJ_ADV_RX.match(ln)
        if ma:
            if ma.group(1):
                anchors.append((i, "func", f"{ma.group(1)}:{ma.group(2)[:26]}", _sig_from_line(ln)))
            else:
                anchors.append((i, "func", f"advice:{ma.group(3)}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "jvm_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("//", "/*", "*", "@"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("//", "/*", "*", "@")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 4. Google CEL & Oso Polar Policy Languages (.cel, .polar)
# =============================================================================

_POL_DECL_RX = re.compile(
    r"^\s*(?:(actor|resource|global|test)\s+([A-Za-z_][A-Za-z0-9_:]*)|([a-z_][A-Za-z0-9_]*)\s*\([^)]*\)\s*(?:if|;))"
)


def extract_cel_polar_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """CEL & Oso Polar (`.cel`, `.polar`): `actor`/`resource`/`global`/`test` blocks, Horn-clause policy rules, or CEL expressions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith(("#", "//")):
            continue
        mp = _POL_DECL_RX.match(ln)
        if mp:
            if mp.group(1):
                kw, nm = mp.group(1), mp.group(2)[:26]
                anchors.append((i, "func" if kw == "test" else "class", f"{kw}:{nm}", _sig_from_line(ln)))
            elif mp.group(3):
                anchors.append((i, "func", f"rule:{mp.group(3)[:26]}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique, kind="func")
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "policy_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#", "//"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#", "//")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 5. Minecraft Datapacks / Yarn Spinner / Twine Fiction (.mcfunction, .yarn, .twee)
# =============================================================================

_YARN_NODE_RX = re.compile(r"^\s*(?:title\s*:\s*(\S+)|::\s*([^\[{\n]+))")
_MC_SEC_RX = re.compile(r"^#\s*([^#\s].{2,60})")


def extract_mcfunc_yarn_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Minecraft `.mcfunction`, Yarn Spinner `.yarn`, and Twine `.twee` narrative/command scripts."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_mc = path.lower().endswith(".mcfunction")
    anchors: list[tuple[int, str, str, str]] = []
    if is_mc:
        last_sec_i = -1000
        for i, ln in enumerate(lines):
            if i == 0 or (not lines[i - 1].strip() and ln.strip()):
                mm = _MC_SEC_RX.match(ln.strip())
                if mm and i - last_sec_i >= 5:
                    nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", mm.group(1)).strip("_")[:26] or f"blk_{i+1}"
                    anchors.append((i, "func", f"mc:{nm}", _sig_from_line(ln)))
                    last_sec_i = i
    else:
        for i, ln in enumerate(lines):
            my = _YARN_NODE_RX.match(ln)
            if my:
                raw_nm = (my.group(1) or my.group(2)).strip()
                nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw_nm).strip("_")[:26] or f"node_{i+1}"
                anchors.append((i, "class", f"node:{nm}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique, kind="func")
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "script_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = max(floor, idx)
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = nxt - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)
