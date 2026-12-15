"""Prism Tier-179 zero-dependency skeleton extractors (#877-#881 -> 881 Universal Languages, Prism v22.6):
1. Arduino Sketch & Embedded C/Assembly Listings (.ino/.lst/.atstart/.mplab/.modules/.ethers/.networks/.gai, #877)
2. SideFX Houdini VEX & OGRE 3D / Gazebo Material/Particle Scripts (.vfl/.material/.particle/.script/.scn, #878)
3. FASTBuild / Premake / Xmake / EasyBuild HPC / Skylark Build DSLs (.bff/.fastbuild/.premake/.premake5/.xmake/.sharpmake/.genie/.easyconfig/.sky/.soong/.kati/.tilt/.earth, #879)
4. Gauge / Selenium IDE / Tavern / Venom / FitNesse QA & Test Specs (.cpt/.gauge/.side/.tavern/.venom/.fitnesse/.concordion/.k6/.insomnia/.postman, #880)
5. LaTeX Toolchain / BibTeX BBL / Pajek Graph / OpenFOAM Dicts (.latexmkrc/.chktexrc/.kilepr/.bbl/.glo/.gls/.ind/.bcf/.paj/.openfoam/.snappy, #881)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "ARDUINO_INO_EMBEDDED_SUFFIXES",
    "VEX_OGRE_MATERIAL_SUFFIXES",
    "FASTBUILD_EASYBUILD_SKY_SUFFIXES",
    "GAUGE_TAVERN_VENOM_QA_SUFFIXES",
    "LATEXMK_PAJEK_OPENFOAM_SUFFIXES",
    "extract_arduino_ino_embedded_skeleton",
    "extract_vex_ogre_material_skeleton",
    "extract_fastbuild_easybuild_sky_skeleton",
    "extract_gauge_tavern_venom_qa_skeleton",
    "extract_latexmk_pajek_openfoam_skeleton",
]

ARDUINO_INO_EMBEDDED_SUFFIXES: frozenset[str] = frozenset({
    ".ino", ".lst", ".atstart", ".mplab", ".modules", ".ethers", ".networks", ".gai",
})

VEX_OGRE_MATERIAL_SUFFIXES: frozenset[str] = frozenset({
    ".vfl", ".material", ".particle", ".script", ".scn",
})

FASTBUILD_EASYBUILD_SKY_SUFFIXES: frozenset[str] = frozenset({
    ".bff", ".fastbuild", ".premake", ".premake5", ".xmake", ".sharpmake",
    ".genie", ".easyconfig", ".sky", ".soong", ".kati", ".tilt", ".earth",
})

GAUGE_TAVERN_VENOM_QA_SUFFIXES: frozenset[str] = frozenset({
    ".cpt", ".gauge", ".side", ".tavern", ".venom", ".fitnesse",
    ".concordion", ".k6", ".insomnia", ".postman",
})

LATEXMK_PAJEK_OPENFOAM_SUFFIXES: frozenset[str] = frozenset({
    ".latexmkrc", ".chktexrc", ".kilepr", ".bbl", ".glo", ".gls",
    ".ind", ".bcf", ".paj", ".openfoam", ".snappy",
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
        if any(lines[k - 1].strip() for k in range(1, end_h + 1)):
            sig = next((lines[k - 1] for k in range(1, end_h + 1) if lines[k - 1].strip()), f"{pfx} header")
            evs.append(_make_ev(lines, path, "imports", _uniq(f"{pfx}:header"), 1, end_h, sig, band))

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
# 1. Arduino Sketch (.ino) & Embedded Listings (#877)
# ---------------------------------------------------------------------------
_LST_SEC_RX = re.compile(r"^(?:[0-9a-fA-F]{4,16}\s+<([^>]+)>:|([A-Za-z_.][A-Za-z0-9_.$]*)\s*:|Disassembly of section\s+(\S+):)")


def extract_arduino_ino_embedded_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ino"
    if ext == "ino":
        # Arduino sketches are C++ with setup()/loop() — delegate directly via core registry (zero cycles)!
        from prism.skeleton_types import get_core_extractor

        _cpp_fn = get_core_extractor("cpp")
        evs = _cpp_fn(source, path, band=band) if _cpp_fn is not None else ()
        if evs:
            return evs
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if ext == "lst":
            ml = _LST_SEC_RX.match(line)
            if ml:
                nm = ml.group(1) or ml.group(2) or ml.group(3)
                anchors.append((idx, "func", f"sym_{_slug(nm)}", line))
            continue
        if ext in {"atstart", "mplab"}:
            m = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_-]*)\s*:", line)
            if m and len(line) - len(line.lstrip()) <= 2:
                anchors.append((idx, "class", f"cfg_{_slug(m.group(1))}", line))
            continue
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 2. SideFX Houdini VEX (.vfl) & OGRE 3D / Gazebo Material/Particle (#878)
# ---------------------------------------------------------------------------
_VFL_DECL_RX = re.compile(
    r"^\s*(?:#(include|define)\s+(\S+)|"
    r"(?:export\s+)?(surface|displace|light|shadow|fog|chop|cop2|sop|cvex|pop|struct|function|void|int|float|vector|vector2|vector4|matrix|matrix2|matrix3|string|bsdf)\s+"
    r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(|\{))"
)
_OGRE_DECL_RX = re.compile(
    r"^\s*(abstract\s+|import\s+)?(material|technique|pass|texture_unit|vertex_program|fragment_program|geometry_program|compute_program|"
    r"particle_system|emitter|affector|compositor|overlay|template|element|font|hlms)\s+([^\s{]+)"
)


def extract_vex_ogre_material_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "vfl"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    in_cmt = False
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        if in_cmt:
            if "*/" in s:
                in_cmt = False
            continue
        if s.startswith("/*"):
            if "*/" not in s:
                in_cmt = True
            continue
        if s.startswith("//"):
            continue
        if ext == "vfl":
            mv = _VFL_DECL_RX.match(line)
            if mv:
                if mv.group(1):
                    kw, nm = mv.group(1), _slug(mv.group(2))
                    anchors.append((idx, "imports" if kw == "include" else "const", f"{kw}_{nm}", line))
                else:
                    kw, nm = mv.group(3), _slug(mv.group(4))
                    kind = "class" if kw == "struct" else "func"
                    anchors.append((idx, kind, f"{kw}_{nm}" if kw in {"surface", "displace", "sop", "cvex", "struct"} else nm, line))
            continue
        mo = _OGRE_DECL_RX.match(line)
        if mo:
            kw, nm = mo.group(2), _slug(mo.group(3).strip('"\''))
            kind = "imports" if (mo.group(1) and "import" in mo.group(1)) else ("func" if kw in {"pass", "emitter", "affector"} else "class")
            anchors.append((idx, kind, f"{kw}_{nm}", line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 3. FASTBuild / Premake / Xmake / EasyBuild / Skylark Build DSLs (#879)
# ---------------------------------------------------------------------------
_BFF_DECL_RX = re.compile(
    r"^\s*(?:#(include|import|define)\s+(\S+)|"
    r"(Compiler|Library|ObjectList|Executable|DLL|Test|Alias|Exec|Copy|CopyDir|Unity|CSAssembly|VCXProject|VSProjectExternal|XCodeProject|Settings|ForEach|function)\s*\(\s*['\"]?([^'\"\)\s]+))"
)
_PREMAKE_RX = re.compile(
    r"^\s*(workspace|solution|project|group|target|rule|option|task|package|function|local\s+function)\s*(?:\(\s*['\"]([^'\"]+)['\"]|([A-Za-z_][A-Za-z0-9_.:]*))"
)
_SKY_DEF_RX = re.compile(r"^\s*(load|def|class|target|FROM|RUN|SAVE|COPY|BUILD)\b\s*([A-Za-z_][A-Za-z0-9_.-]*)?")
_EASY_KEY_RX = re.compile(r"^([a-z][a-z0-9_]*)\s*=\s*")
_SOONG_MOD_RX = re.compile(r"^([a-z][a-z0-9_]*)\s*\{")


def extract_fastbuild_easybuild_sky_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "bff"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("//", "--", ";")):
            continue
        if ext in {"bff", "fastbuild"}:
            mb = _BFF_DECL_RX.match(line)
            if mb:
                if mb.group(1):
                    anchors.append((idx, "imports" if mb.group(1) in {"include", "import"} else "const", f"{mb.group(1)}_{_slug(mb.group(2))}", line))
                else:
                    kw, nm = mb.group(3), _slug(mb.group(4))
                    anchors.append((idx, "func" if kw in {"function", "Exec", "Test"} else "class", f"{kw}_{nm}", line))
            continue
        if ext in {"premake", "premake5", "xmake", "genie"}:
            if s.startswith("#"):
                continue
            mp = _PREMAKE_RX.match(line)
            if mp:
                kw = re.sub(r"\s+", "_", mp.group(1))
                nm = _slug(mp.group(2) or mp.group(3) or f"L{idx}")
                anchors.append((idx, "func" if "function" in kw or kw in {"rule", "task"} else "class", f"{kw}_{nm}", line))
            continue
        if ext == "easyconfig":
            if s.startswith("#"):
                continue
            me = _EASY_KEY_RX.match(line)
            if me and me.group(1) in {"easyblock", "name", "version", "homepage", "toolchain", "sources", "patches", "builddependencies", "dependencies", "exts_list", "configopts", "sanity_check_paths", "moduleclass"}:
                anchors.append((idx, "const", f"eb_{me.group(1)}", line))
            continue
        if ext == "soong":
            ms = _SOONG_MOD_RX.match(line)
            if ms:
                anchors.append((idx, "class", f"mod_{ms.group(1)}_L{idx}", line))
            continue
        if ext == "sharpmake":
            m = re.match(r"^\s*(?:public|private|protected|internal|static|override|virtual)?\s*(class|interface|struct|void|string|bool)\s+([A-Za-z_][A-Za-z0-9_]*)", line)
            if m:
                anchors.append((idx, "class" if m.group(1) in {"class", "interface", "struct"} else "func", _slug(m.group(2)), line))
            continue
        if s.startswith("#"):
            continue
        ms = _SKY_DEF_RX.match(line)
        if ms:
            kw = ms.group(1)
            nm = _slug(ms.group(2) or f"L{idx}")
            kind = "imports" if kw == "load" else ("class" if kw == "class" else "func")
            anchors.append((idx, kind, f"{kw.lower()}_{nm}", line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 4. Gauge / Selenium IDE / Tavern / Venom / FitNesse QA & Test Specs (#880)
# ---------------------------------------------------------------------------
_GAUGE_HEAD_RX = re.compile(r"^(#{1,3})\s+(.+)$")
_YAML_STAGE_RX = re.compile(r"^(?:-\s+)?(test_name|name|stages|testcases|steps|vars|includes|request|response)\s*:\s*(.*)$")
_JSON_KEY_RX = re.compile(r'^\s{0,6}"(tests|suites|urls|info|item|resources|requests|name|id)"\s*:\s*(.+)$')
_K6_FN_RX = re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(function|const|let)\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_gauge_tavern_venom_qa_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "cpt"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        if ext in {"cpt", "gauge"}:
            mh = _GAUGE_HEAD_RX.match(line)
            if mh:
                anchors.append((idx, "func", f"step_{_slug(mh.group(2))}", line))
            continue
        if ext in {"tavern", "venom"}:
            if s.startswith("#"):
                continue
            my = _YAML_STAGE_RX.match(s)
            if my and len(line) - len(line.lstrip()) <= 4:
                nm = f"{my.group(1)}_{_slug(my.group(2))}" if my.group(2).strip() else f"{my.group(1)}_L{idx}"
                anchors.append((idx, "func" if my.group(1) in {"test_name", "name"} else "class", nm, line))
            continue
        if ext in {"side", "insomnia", "postman"}:
            mj = _JSON_KEY_RX.match(line)
            if mj:
                val = mj.group(2).strip('",[{ ')
                nm = f"{mj.group(1)}_{_slug(val)}" if val else f"{mj.group(1)}_L{idx}"
                anchors.append((idx, "block", nm, line))
            continue
        if ext == "k6":
            if s.startswith("//"):
                continue
            mk = _K6_FN_RX.match(line)
            if mk:
                anchors.append((idx, "func" if mk.group(1) == "function" else "const", _slug(mk.group(2)), line))
            continue
        if ext == "fitnesse":
            if s.startswith("!|") or s.startswith("|") and len(line) - len(line.lstrip()) == 0 and "!" in s[:4]:
                anchors.append((idx, "block", f"table_{_slug(s[:32])}", line))
            elif s.startswith("!define"):
                anchors.append((idx, "const", f"def_{_slug(s[7:36])}", line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 5. LaTeX Toolchain / BibTeX BBL / Pajek Graph / OpenFOAM Dicts (#881)
# ---------------------------------------------------------------------------
_BBL_ENTRY_RX = re.compile(r"^\s*\\(bibitem|entry|begin|glossentry|newglossaryentry)\b(?:\[[^\]]*\])?\{([^}]*)\}")
_PAJ_SEC_RX = re.compile(r"^\*(Vertices|Arcs|Edges|Arcslist|Edgeslist|Matrix|Network|Partition|Vector)\b", re.IGNORECASE)
_FOAM_TOP_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_.-]*)\s*$")
_LATEXMK_RX = re.compile(r"^\s*(?:sub\s+([A-Za-z_][A-Za-z0-9_]*)|(\$[A-Za-z_][A-Za-z0-9_]*)\s*=|add_cus_dep\s*\()")
_INI_SEC_RX = re.compile(r"^\s*\[([^\]]+)\]")


def extract_latexmk_pajek_openfoam_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "bbl"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        if ext == "paj":
            mp = _PAJ_SEC_RX.match(s)
            if mp:
                anchors.append((idx, "class", f"paj_{mp.group(1).lower()}", line))
            continue
        if ext in {"bbl", "glo", "gls", "ind"}:
            if s.startswith("%"):
                continue
            mb = _BBL_ENTRY_RX.match(line)
            if mb:
                anchors.append((idx, "const", f"{mb.group(1)}_{_slug(mb.group(2))}", line))
            continue
        if ext == "bcf":
            m = re.match(r"^\s*<bcf:(controlfile|options|section|citekey|datamodel)\b", line)
            if m:
                anchors.append((idx, "class", f"bcf_{m.group(1)}_L{idx}", line))
            continue
        if ext == "kilepr":
            mi = _INI_SEC_RX.match(line)
            if mi:
                anchors.append((idx, "class", f"sec_{_slug(mi.group(1))}", line))
            continue
        if ext in {"latexmkrc", "chktexrc"}:
            if s.startswith("#"):
                continue
            ml = _LATEXMK_RX.match(line)
            if ml:
                nm = _slug(ml.group(1) or ml.group(2) or f"cus_dep_L{idx}")
                anchors.append((idx, "func" if ml.group(1) else "const", nm, line))
            continue
        if ext in {"openfoam", "snappy"}:
            if s.startswith(("//", "/*", "*")):
                continue
            mf = _FOAM_TOP_RX.match(line)
            if mf and idx < len(lines) and lines[idx].strip().startswith("{"):
                anchors.append((idx, "class", f"dict_{_slug(mf.group(1))}", line))
    return _emit_anchored(lines, path, ext, b, anchors)
