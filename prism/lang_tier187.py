"""Prism Tier-187 zero-dependency skeleton extractors (#917-#921 -> 921 Universal Languages, Prism v23.4):
1. Nmap NSE, OpenVAS/Nessus NASL & Cobalt Strike Aggressor Scripts (.nse/.nasl/.cna/.malleable, #917)
2. Miller Data DSL, Oils Shell, Xonsh, Nawk & Vifm/VisiData (.mlr/.miller/.osh/.xonsh/.nawk/.vifm/.vd/.vdj, #918)
3. Drools DSL/DSLR, MVEL/SpEL/OGNL/JEXL & Flora-2/CLIPS Rule Engines (.dsl/.dslr/.rf/.mvel/.spel/.ognl/.jexl/.flr/.flora/.clips, #919)
4. SparkSQL/Impala/Fauna FQL Queries & SDL-PR/Avionics Airspace Specs (.sparksql/.impala/.fql/.sumo/.trix/.pr/.sua/.notam/.a653/.a429/.afdx, #920)
5. Music Chord/Sheet DSLs & Open-Source Synth Patch Text (.nwctxt/.onsong/.opensong/.jcrd/.bmw/.helm/.surge/.drumkit/.hydrogen, #921)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "NMAP_NSE_NASL_CNA_SUFFIXES",
    "MILLER_OILS_XONSH_SUFFIXES",
    "DROOLS_MVEL_FLORA_RULES_SUFFIXES",
    "SPARKSQL_FQL_SDLPR_SUFFIXES",
    "MUSIC_SYNTH_PATCH_DSL_SUFFIXES",
    "extract_nmap_nse_nasl_cna_skeleton",
    "extract_miller_oils_xonsh_skeleton",
    "extract_drools_mvel_flora_rules_skeleton",
    "extract_sparksql_fql_sdlpr_skeleton",
    "extract_music_synth_patch_dsl_skeleton",
]

NMAP_NSE_NASL_CNA_SUFFIXES: frozenset[str] = frozenset({
    ".nse", ".nasl", ".cna", ".malleable",
})

MILLER_OILS_XONSH_SUFFIXES: frozenset[str] = frozenset({
    ".mlr", ".miller", ".osh", ".xonsh", ".nawk", ".vifm", ".vd", ".vdj",
})

DROOLS_MVEL_FLORA_RULES_SUFFIXES: frozenset[str] = frozenset({
    ".dsl", ".dslr", ".rf", ".mvel", ".spel", ".ognl", ".jexl", ".flr", ".flora", ".clips",
})

SPARKSQL_FQL_SDLPR_SUFFIXES: frozenset[str] = frozenset({
    ".sparksql", ".impala", ".fql", ".sumo", ".trix", ".pr", ".sua", ".notam", ".a653", ".a429", ".afdx",
})

MUSIC_SYNTH_PATCH_DSL_SUFFIXES: frozenset[str] = frozenset({
    ".nwctxt", ".onsong", ".opensong", ".jcrd", ".bmw", ".helm", ".surge", ".drumkit", ".hydrogen",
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
# 1. Nmap NSE, OpenVAS/Nessus NASL & Cobalt Strike Aggressor Scripts (#917)
# ---------------------------------------------------------------------------
_NSE_RX = re.compile(
    r"^\s*(?:local\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*require\s*\(|"
    r"(?:local\s+)?function\s+([A-Za-z0-9_.:]+)\s*\(|"
    r"(description|author|license|categories|portrule|hostrule|prerule|postrule|action)\s*=)"
)
_NASL_RX = re.compile(r"^\s*(?:(include)\s*\(\s*[\"']([^\"']+)[\"']|(function)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(|if\s*\(\s*description\s*\))")
_CNA_RX = re.compile(
    r"^\s*(?:(include)\s*\(|(sub|alias|command|on|popup|menu|item|ssh_alias|ssh_command|beacon_command_register|http-get|http-post|http-stager|https-certificate|stage|process-inject|post-ex|dns-beacon)\s+([A-Za-z0-9_\"'.:-]+))"
)


def extract_nmap_nse_nasl_cna_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "nse"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    imp_seen = False
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("--", "#")):
            continue
        if ext == "nse":
            m = _NSE_RX.match(line)
            if m:
                if m.group(1):
                    if not imp_seen:
                        anchors.append((idx, "imports", "requires", line))
                        imp_seen = True
                elif m.group(2):
                    anchors.append((idx, "func", _slug(m.group(2), f"fn_{idx}"), line))
                else:
                    kw = m.group(3)
                    anchors.append((idx, "func" if kw in {"portrule", "hostrule", "prerule", "postrule", "action"} else "const", kw, line))
        elif ext == "nasl":
            m = _NASL_RX.match(line)
            if m:
                if m.group(1):
                    if not imp_seen:
                        anchors.append((idx, "imports", "includes", line))
                        imp_seen = True
                elif m.group(3):
                    anchors.append((idx, "func", _slug(m.group(4), f"fn_{idx}"), line))
                else:
                    anchors.append((idx, "class", "description", line))
        else:
            m = _CNA_RX.match(line)
            if m:
                if m.group(1):
                    if not imp_seen:
                        anchors.append((idx, "imports", "includes", line))
                        imp_seen = True
                else:
                    kw, nm = m.group(2), _slug(m.group(3), f"{m.group(2)}_{idx}")
                    anchors.append((idx, "func" if kw in {"sub", "alias", "command", "on", "ssh_alias", "ssh_command"} else "class", f"{kw}_{nm}", line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 2. Miller Data DSL, Oils Shell, Xonsh, Nawk & Vifm/VisiData (#918)
# ---------------------------------------------------------------------------
_MLR_RX = re.compile(r"^\s*(?:(func|subr)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(|(begin|end)\s*\{)")
_OSH_RX = re.compile(r"^\s*(?:(source|use)\s+([^\s;]+)|(proc|func|function)\s+([A-Za-z_][A-Za-z0-9_-]*)|([A-Za-z_][A-Za-z0-9_-]*)\s*\(\)\s*\{)")
_XONSH_RX = re.compile(r"^\s*(?:(import|from)\s+([A-Za-z0-9_.]+)|(class|def|async\s+def)\s+([A-Za-z_][A-Za-z0-9_]*))")
_VIFM_RX = re.compile(r"^\s*(command!|filextype|filetype|fileviewer|nnoremap|vnoremap|set)\s+([^\s]+)")


def extract_miller_oils_xonsh_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "mlr"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    imp_seen = False
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("#", '"')):
            continue
        if ext in {"mlr", "miller", "nawk"}:
            m = _MLR_RX.match(line)
            if m:
                if m.group(1):
                    anchors.append((idx, "func", _slug(m.group(2), f"fn_{idx}"), line))
                else:
                    anchors.append((idx, "block", f"{m.group(3)}_L{idx}", line))
        elif ext == "xonsh":
            m = _XONSH_RX.match(line)
            if m:
                if m.group(1):
                    if not imp_seen:
                        anchors.append((idx, "imports", "imports", line))
                        imp_seen = True
                else:
                    anchors.append((idx, "class" if m.group(3) == "class" else "func", _slug(m.group(4), f"fn_{idx}"), line))
        elif ext == "vifm":
            m = _VIFM_RX.match(line)
            if m and len(anchors) < 100:
                anchors.append((idx, "func" if m.group(1) == "command!" else "const", _slug(f"{m.group(1)}_{m.group(2)}", f"cfg_{idx}"), line))
        else:
            m = _OSH_RX.match(line)
            if m:
                if m.group(1):
                    if not imp_seen:
                        anchors.append((idx, "imports", "imports", line))
                        imp_seen = True
                else:
                    nm = _slug(m.group(4) or m.group(5), f"fn_{idx}")
                    anchors.append((idx, "func", nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 3. Drools DSL/DSLR, MVEL/SpEL/OGNL/JEXL & Flora-2/CLIPS Rule Engines (#919)
# ---------------------------------------------------------------------------
_DROOLS_RX = re.compile(
    r"^\s*(?:(package|import|expander)\s+([^\s;]+)|"
    r"(rule|query|function|declare|global)\s+[\"']?([^\"'\n{]+)|"
    r"\[(when|then|condition|consequence|keyword)\]([^=]+)=|"
    r"def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(|"
    r"\(\s*(defrule|deffunction|deftemplate|defclass|deffacts|defmodule)\s+([^\s)]+))"
)


def extract_drools_mvel_flora_rules_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "dsl"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    imp_seen = False
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("//", "#", ";", "/*")):
            continue
        m = _DROOLS_RX.match(line)
        if m:
            if m.group(1):
                if m.group(1) in {"import", "expander"}:
                    if not imp_seen:
                        anchors.append((idx, "imports", "imports", line))
                        imp_seen = True
                else:
                    anchors.append((idx, "class", _slug(m.group(2), f"pkg_{idx}"), line))
            elif m.group(3):
                kw, nm = m.group(3), _slug(m.group(4), f"{m.group(3)}_{idx}")
                anchors.append((idx, "class" if kw == "declare" else "func", nm, line))
            elif m.group(5):
                if len(anchors) < 120:
                    anchors.append((idx, "func", _slug(f"{m.group(5)}_{m.group(6)}", f"dsl_{idx}"), line))
            elif m.group(7):
                anchors.append((idx, "func", _slug(m.group(7), f"fn_{idx}"), line))
            elif m.group(8):
                anchors.append((idx, "class" if m.group(8) in {"deftemplate", "defclass", "defmodule"} else "func", _slug(m.group(9), f"clp_{idx}"), line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 4. SparkSQL/Impala/Fauna FQL Queries & SDL-PR/Avionics Airspace Specs (#920)
# ---------------------------------------------------------------------------
_SQL_FQL_RX = re.compile(
    r"^\s*(?:CREATE\s+(?:OR\s+REPLACE\s+)?(?:TEMPORARY\s+)?(?:TABLE|VIEW|FUNCTION|DATABASE|SCHEMA|COLLECTION|INDEX)\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z0-9_.\"`]+)|"
    r"(?:SELECT|WITH|INSERT|MERGE|UPDATE|DELETE|ALTER)\b|"
    r"(?:SYSTEM|BLOCK|PROCESS|PROCEDURE|PACKAGE|SERVICE|STATE)\s+([A-Za-z_][A-Za-z0-9_]*)|"
    r"(?:TITLE|TYPE|CLASS|TOPS|BASE|POINT)=([^\n]+))",
    re.I,
)


def extract_sparksql_fql_sdlpr_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "sparksql"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("--", "#", "//", "/*")):
            continue
        m = _SQL_FQL_RX.match(line)
        if m and len(anchors) < 120:
            if m.group(1):
                anchors.append((idx, "class", _slug(m.group(1), f"ddl_{idx}"), line))
            elif m.group(2):
                anchors.append((idx, "class", _slug(m.group(2), f"sdl_{idx}"), line))
            elif m.group(3):
                if s.upper().startswith("TITLE="):
                    anchors.append((idx, "class", _slug(m.group(3), f"air_{idx}"), line))
            else:
                anchors.append((idx, "func", f"stmt_L{idx}", line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 5. Music Chord/Sheet DSLs & Open-Source Synth Patch Text (#921)
# ---------------------------------------------------------------------------
_MUSIC_PATCH_RX = re.compile(
    r"^\s*(?:\|(AddStaff|StaffProperties|SongInfo|Clef|TimeSig|Key)\||"
    r"\[([A-Za-z0-9_ -]+)\]|"
    r"<(song|title|author|lyrics|drumkit_info|instrumentList|instrument|patch|meta)\b([^>]*)|"
    r"([A-Za-z0-9_ ]+):\s*$)"
)


def extract_music_synth_patch_dsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "nwctxt"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("#", ";")):
            continue
        m = _MUSIC_PATCH_RX.match(line)
        if m and len(anchors) < 120:
            nm = _slug(m.group(1) or m.group(2) or m.group(3) or m.group(5) or f"sec_{idx}", f"sec_{idx}")
            anchors.append((idx, "class" if m.group(1) or m.group(3) else "block", nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)
