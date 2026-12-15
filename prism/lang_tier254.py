"""Prism Tier-254 zero-dependency skeleton extractors (#1252-#1256 -> 1,256 Universal Languages, Prism v30.1 · 24,700 OSS REPOS):
1. BEAM Functional Languages: Caramel, Alpaca, Hamler, Efene & Purserl (.caramel/.alpaca/.hamler/.efene/.purserl, #1252)
2. Genomics BLAST XML, Bionano BNX/SMAP & PDBML/mmCIF (.blastxml/.bnx/.smap/.pdbml/.mcif/.amos, #1253)
3. Parallel VTK Rectilinear Grid, Hatanaka RINEX GNSS & MDL SD (.pvtr/.crx/.sd/.rgf, #1254)
4. Polyglot Linter & Tooling RC Configs (.jshintrc/.jscsrc/.htmlhintrc/.bowerrc/.valgrindrc/.splintrc/.reek/.solargraph, #1255)
5. Forth-83, Parrot/MoarVM, Valgrind DRD & Emacs Projectile (.f83/.parrot/.moarvm/.drd/.projectile/.dir-locals, #1256)
"""
from __future__ import annotations

import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton import SkeletonEvent, infer_se_band

__all__ = [
    "BEAM_CARAMEL_HAMLER_SUFFIXES",
    "BLASTXML_BNX_PDBML_SUFFIXES",
    "PVTR_CRX_MDL_SD_SUFFIXES",
    "POLYGLOT_LINTER_RC_SUFFIXES",
    "FORTH83_PARROT_PROJECTILE_SUFFIXES",
    "extract_beam_caramel_hamler_skeleton",
    "extract_blastxml_bnx_pdbml_skeleton",
    "extract_pvtr_crx_mdl_sd_skeleton",
    "extract_polyglot_linter_rc_skeleton",
    "extract_forth83_parrot_projectile_skeleton",
]

BEAM_CARAMEL_HAMLER_SUFFIXES: frozenset[str] = frozenset({
    ".caramel", ".alpaca", ".hamler", ".efene", ".purserl",
})

BLASTXML_BNX_PDBML_SUFFIXES: frozenset[str] = frozenset({
    ".blastxml", ".bnx", ".smap", ".pdbml", ".mcif", ".amos",
})

PVTR_CRX_MDL_SD_SUFFIXES: frozenset[str] = frozenset({
    ".pvtr", ".crx", ".sd", ".rgf",
})

POLYGLOT_LINTER_RC_SUFFIXES: frozenset[str] = frozenset({
    ".jshintrc", ".jscsrc", ".htmlhintrc", ".bowerrc", ".valgrindrc", ".splintrc", ".reek", ".solargraph",
})

FORTH83_PARROT_PROJECTILE_SUFFIXES: frozenset[str] = frozenset({
    ".f83", ".parrot", ".moarvm", ".drd", ".projectile", ".dir-locals",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(sig_clean)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, prefix: str, band: str | None, chunk: int = 120) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    out: list[SkeletonEvent] = []
    cur = 1
    while cur <= n:
        end = min(n, cur + chunk - 1)
        sig = next((lines[k - 1].strip() for k in range(cur, end + 1) if lines[k - 1].strip()), f"{prefix} L{cur}-{end}")
        out.append(_make_ev(lines, path, "block", f"{prefix}:chunk_L{cur}", cur, end, sig, band))
        cur = end + 1
    return tuple(out)


def _anchors_to_events(
    lines: list[str],
    path: str,
    prefix: str,
    anchors: list[tuple[int, str, str, str]],
    band: str | None,
    *,
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    if not anchors:
        return _chunk_fallback(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    seen: dict[str, int] = {}
    if anchors[0][0] > 1:
        hsig = next((lines[k - 1].strip() for k in range(1, anchors[0][0]) if lines[k - 1].strip()), f"{prefix} header")
        out.append(_make_ev(lines, path, "block", f"{prefix}:header", 1, anchors[0][0] - 1, hsig, band))
    for idx, (s, kind, name, sig) in enumerate(anchors):
        e = (anchors[idx + 1][0] - 1) if idx + 1 < len(anchors) else n
        if e < s:
            continue
        cur = s
        part = 1
        while cur <= e:
            seg_end = min(e, cur + max_span - 1)
            base_nm = name if part == 1 else f"{name}_p{part}"
            cnt = seen.get(base_nm, 0) + 1
            seen[base_nm] = cnt
            uniq = base_nm if cnt == 1 else f"{base_nm}_{cnt}"
            seg_sig = sig if part == 1 else f"{sig} (part {part})"
            out.append(_make_ev(lines, path, kind, f"{prefix}:{uniq}", cur, seg_end, seg_sig, band))
            cur = seg_end + 1
            part += 1
    return tuple(out)


def _append_anchor(
    anchors: list[tuple[int, str, str, str]],
    line_no: int,
    kind: str,
    name: str,
    sig: str,
    *,
    cap: int = 45,
) -> None:
    if anchors and anchors[-1][0] == line_no:
        return
    if len(anchors) >= cap and (line_no - anchors[-1][0]) < 120:
        return
    anchors.append((line_no, kind, name, sig))


_BEAM_RX = re.compile(
    r"^\s*(?:"
    r"(module|import|export|export_type|open)\s+([A-Za-z0-9_.,() -]{1,50})"
    r"|(type|data|newtype|class|instance|foreign)\s+([A-Za-z_][A-Za-z0-9_']*)"
    r"|(?:let\s+rec|let|val|fn|def|@public\s+fn)\s+([a-z_][A-Za-z0-9_']*)"
    r")",
)


def extract_beam_caramel_hamler_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("--", "//", "#", "(*")):
            continue
        m = _BEAM_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1)
            kind = "imports" if kw in {"import", "open"} else "class"
            nm = _slug(f"{kw}_{m.group(2)[:24]}", f"bm_{idx}")
        elif m.group(3):
            kind, nm = "class", _slug(f"{m.group(3)}_{m.group(4)}", f"ty_{idx}")
        else:
            kind, nm = "func", _slug(m.group(5), f"fn_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "bem", anchors, band)


_BLAST_RX = re.compile(
    r"^\s*(?:"
    r"<(BlastOutput|BlastOutput_iterations|Iteration|Hit|Hsp|PDBx:datablock|PDBx:entityCategory|PDBx:atom_siteCategory|PDBx:structCategory)\b([^>]{0,80})>"
    r"|(#\s*(?:BNX File Version|rh|0h|1h|QX|Run Data|h\s+SmapEntryID).*)"
    r"|(data_[A-Za-z0-9_.-]+|loop_|_[a-z][a-z0-9_]*\.[A-Za-z0-9_]+)"
    r"|(\{(?:RED|CTG|SCF|FRG|LIB|UNV|LAY))"
    r")",
    re.I,
)


def extract_blastxml_bnx_pdbml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st:
            continue
        m = _BLAST_RX.match(line)
        if not m:
            continue
        if m.group(1):
            tag = m.group(1)
            kind = "class" if tag in {"BlastOutput", "Iteration", "Hit", "PDBx:datablock"} else "section"
            nm = _slug(f"{tag}_{idx}", f"bl_{idx}")
        elif m.group(3):
            kind, nm = "const", _slug(f"hdr_{idx}", f"bnx_{idx}")
        elif m.group(4):
            tok = m.group(4)
            kind = "class" if tok.lower().startswith("data_") else "section"
            nm = _slug(tok[:36], f"cif_{idx}")
        else:
            kind, nm = "class", _slug(f"amos_{m.group(5).lstrip('{')}_{idx}", f"am_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "bio", anchors, band)


_PVTR_CRX_RX = re.compile(
    r"^\s*(?:"
    r"<(VTKFile|PRectilinearGrid|PPointData|PCellData|PCoordinates|PDataArray|Piece)\b([^>]{0,80})>"
    r"|.{58,62}(CRINEX VERS|RINEX VERSION|PGM / RUN BY|MARKER NAME|APPROX POSITION|SYS / # / OBS TYPES|TIME OF FIRST OBS|END OF HEADER)"
    r"|(M\s+END|\$\$\$\$|\$MDL|\$MOL|\$RFMT|>\s*<[A-Za-z0-9_.-]+>)"
    r")",
    re.I,
)


def extract_pvtr_crx_mdl_sd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st:
            continue
        m = _PVTR_CRX_RX.match(line)
        if not m:
            continue
        if m.group(1):
            tag = m.group(1)
            kind = "class" if tag in {"VTKFile", "PRectilinearGrid", "Piece"} else "section"
            nm = _slug(f"{tag}_{idx}", f"vt_{idx}")
        elif m.group(3):
            kind, nm = "const", _slug(m.group(3).lower(), f"crx_{idx}")
        else:
            kind, nm = "section", _slug(f"sd_{m.group(4)[:24]}_{idx}", f"sd_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "pvx", anchors, band)


_LINTER_RC_RX = re.compile(
    r"^\s*(?:"
    r"\"([A-Za-z0-9_.$:@/-]{1,48})\"\s*:\s*([^,\n]{0,60})"
    r"|(--[a-z0-9-]+(?:=[^\s]+)?|[+-][a-zA-Z0-9_-]{2,32})"
    r"|([a-zA-Z_][A-Za-z0-9_-]{1,36})\s*:\s*(.{0,60})"
    r")",
)


def extract_polyglot_linter_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("#", "//", "/*")):
            continue
        m = _LINTER_RC_RX.match(line)
        if not m:
            continue
        if m.group(1):
            k = m.group(1)
            kind = "section" if (m.group(2) or "").strip().startswith(("{", "[")) else "const"
            nm = _slug(k, f"rc_{idx}")
        elif m.group(3):
            kind, nm = "const", _slug(f"flag_{m.group(3)}", f"fl_{idx}")
        else:
            kind, nm = "section", _slug(m.group(4), f"cfg_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "lrc", anchors, band)


_F83_PROJ_RX = re.compile(
    r"^\s*(?:"
    r":\s+([^\s]{1,48})"
    r"|(VARIABLE|CONSTANT|2VARIABLE|2CONSTANT|CREATE|DEFER|VALUE|VOCABULARY|CODE|INCLUDE|NEED)\s+([^\s]{1,48})"
    r"|\.(sub|namespace|macro|local|param|const|HLL)\s+([A-Za-z0-9_.\"-]+)"
    r"|\(\s*(nil|[a-z][a-z0-9-]*-mode)\s*\."
    r"|([+-][A-Za-z0-9_./*-]{1,50})"
    r")",
    re.I,
)


def extract_forth83_parrot_projectile_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("\\ ", "# ", ";")):
            continue
        m = _F83_PROJ_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "func", _slug(m.group(1), f"w_{idx}")
        elif m.group(2):
            kw = m.group(2).upper()
            kind = "imports" if kw in {"INCLUDE", "NEED"} else "const"
            nm = _slug(f"{kw.lower()}_{m.group(3)}", f"f83_{idx}")
        elif m.group(4):
            kind = "func" if m.group(4).lower() in {"sub", "macro"} else "section"
            nm = _slug(f"{m.group(4).lower()}_{m.group(5)}", f"pir_{idx}")
        elif m.group(6):
            kind, nm = "section", _slug(f"mode_{m.group(6)}", f"el_{idx}")
        else:
            kind, nm = "const", _slug(f"proj_{m.group(7)}", f"pr_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "f83", anchors, band)
