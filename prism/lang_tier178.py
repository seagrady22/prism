"""Prism Tier-178 zero-dependency skeleton extractors (#872-#876 -> 876 Universal Languages, Prism v22.5):
1. Kaitai Struct Binary Spec (.ksy/.kaitai) & Google TextProto (.txtpb/.prototext/.proto3/.flatbuffers/.hive/.piglatin/.pql/.splunk, #872)
2. Swift Module Interface (.swiftinterface) / PowerShell .pssc / GNOME .dconf / NSIS (.swiftinterface/.pssc/.dconf/.nsis/.pol/.mobileprovision/.appimage, #873)
3. Soot JVM IR (.jimple/.shimple/.grimp/.baf) / Rust .thir / Stratego-SDF2 (.jimple/.shimple/.grimp/.baf/.thir/.stratego/.sdf2, #874)
4. Kakoune Script (.kak) / RPM Spec / Shell RC & Pkg Specs (.kak/.rpmspec/.cshrc/.tcshrc/.kshrc/.spacemacs/.formula/.cask/.scoop/.choco/.drv, #875)
5. CPLEX OPL / Xpress Mosel / Broadcom NPL / Sieve-Test & Telecom DSLs (.opl/.mosel/.modelica/.scilab/.octave/.npl/.svtest/.dmarc/.dkim/.sip/.rtsp/.diameter/.yang-patch, #876)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "KAITAI_TXTPB_SCHEMA_SUFFIXES",
    "SWIFTIFACE_DCONF_PSSC_SUFFIXES",
    "SOOT_JIMPLE_STRATEGO_SUFFIXES",
    "KAKOUNE_RPMSPEC_SHELLRC_SUFFIXES",
    "OPL_MOSEL_NPL_TELECOM_SUFFIXES",
    "extract_kaitai_txtpb_schema_skeleton",
    "extract_swiftiface_dconf_pssc_skeleton",
    "extract_soot_jimple_stratego_skeleton",
    "extract_kakoune_rpmspec_shellrc_skeleton",
    "extract_opl_mosel_npl_telecom_skeleton",
]

KAITAI_TXTPB_SCHEMA_SUFFIXES: frozenset[str] = frozenset({
    ".ksy", ".kaitai", ".txtpb", ".prototext", ".proto3", ".flatbuffers",
    ".hive", ".piglatin", ".pql", ".splunk",
})

SWIFTIFACE_DCONF_PSSC_SUFFIXES: frozenset[str] = frozenset({
    ".swiftinterface", ".pssc", ".dconf", ".nsis", ".pol", ".mobileprovision", ".appimage",
})

SOOT_JIMPLE_STRATEGO_SUFFIXES: frozenset[str] = frozenset({
    ".jimple", ".shimple", ".grimp", ".baf", ".thir", ".stratego", ".sdf2",
})

KAKOUNE_RPMSPEC_SHELLRC_SUFFIXES: frozenset[str] = frozenset({
    ".kak", ".rpmspec", ".cshrc", ".tcshrc", ".kshrc", ".spacemacs",
    ".formula", ".cask", ".scoop", ".choco", ".drv",
})

OPL_MOSEL_NPL_TELECOM_SUFFIXES: frozenset[str] = frozenset({
    ".opl", ".mosel", ".modelica", ".scilab", ".octave", ".npl",
    ".svtest", ".dmarc", ".dkim", ".sip", ".rtsp", ".diameter", ".yang-patch",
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
# 1. Kaitai Struct (.ksy) & Google TextProto (.txtpb) & Data Query DSLs (#872)
# ---------------------------------------------------------------------------
_KSY_TOP_RX = re.compile(r"^(meta|doc|doc-ref|params|seq|types|instances|enums)\s*:")
_KSY_SUB_RX = re.compile(r"^  ([A-Za-z_][A-Za-z0-9_-]*)\s*:")
_TXTPB_MSG_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_.]*)\s*(?::\s*)?[\{<]")
_PROTO_DECL_RX = re.compile(r"^\s*(syntax|package|import|message|enum|service|rpc|table|struct|union|namespace)\s+([A-Za-z0-9_.\"/]+)")
_HIVE_STMT_RX = re.compile(r"^\s*(CREATE|ALTER|DROP|INSERT|WITH|SELECT|DEFINE|REGISTER|SET)\b\s*(.*)", re.IGNORECASE)


def extract_kaitai_txtpb_schema_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ksy"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    if ext in {"ksy", "kaitai"}:
        sec = ""
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            mt = _KSY_TOP_RX.match(line)
            if mt:
                sec = mt.group(1)
                anchors.append((idx, "imports" if sec == "meta" else "class", f"sec_{sec}", line))
                continue
            if sec in {"types", "instances", "enums"}:
                ms = _KSY_SUB_RX.match(line)
                if ms:
                    kind = "func" if sec == "instances" else "class"
                    anchors.append((idx, kind, f"{sec[:-1]}_{_slug(ms.group(1))}", line))
        return _emit_anchored(lines, path, ext, b, anchors)

    if ext in {"txtpb", "prototext"}:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            mm = _TXTPB_MSG_RX.match(line)
            if mm:
                anchors.append((idx, "class", f"msg_{_slug(mm.group(1))}", line))
        return _emit_anchored(lines, path, ext, b, anchors)

    if ext in {"proto3", "flatbuffers"}:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//"):
                continue
            mp = _PROTO_DECL_RX.match(line)
            if mp:
                kw = mp.group(1)
                kind = "imports" if kw in {"syntax", "package", "import", "namespace"} else ("func" if kw == "rpc" else "class")
                anchors.append((idx, kind, f"{kw}_{_slug(mp.group(2))}", line))
        return _emit_anchored(lines, path, ext, b, anchors)

    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("--", "#", "//")):
            continue
        mh = _HIVE_STMT_RX.match(line)
        if mh:
            kw = mh.group(1).lower()
            rest = _slug(mh.group(2)[:36], f"L{idx}")
            anchors.append((idx, "func" if kw in {"select", "insert", "with"} else "class", f"{kw}_{rest}", line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 2. Swift Module Interface / PowerShell .pssc / GNOME .dconf / NSIS (#873)
# ---------------------------------------------------------------------------
_SWIFACE_RX = re.compile(
    r"^\s*(?:@[A-Za-z_][\w.]*(?:\([^)]*\))?\s+)*"
    r"(?:(?:public|open|internal|private|fileprivate|final|indirect|nonisolated|static|class|override|mutating|convenience|required|optional|distributed)\s+)*"
    r"(import|struct|class|enum|protocol|actor|extension|func|init|typealias|associatedtype)\b(?:\s+([A-Za-z_][A-Za-z0-9_.]*))?"
)
_INI_SEC_RX = re.compile(r"^\s*\[([^\]]+)\]")
_NSIS_RX = re.compile(r"^\s*(Section|SectionGroup|Function|Macro|!macro|Page|UninstPage|!include)\b(?:\s+[\"']?([^\"'\r\n]+)[\"']?)?", re.IGNORECASE)
_PSSC_KEY_RX = re.compile(r"^\s*([A-Za-z][A-Za-z0-9_]*)\s*=\s*")


def extract_swiftiface_dconf_pssc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "swiftinterface"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        if ext == "swiftinterface":
            if s.startswith("//"):
                continue
            ms = _SWIFACE_RX.match(line)
            if ms:
                kw = ms.group(1)
                nm = _slug(ms.group(2) or kw)
                kind = "imports" if kw == "import" else ("func" if kw in {"func", "init"} else "class")
                anchors.append((idx, kind, f"{kw}_{nm}", line))
            continue
        if ext in {"dconf", "pol"}:
            if s.startswith("#"):
                continue
            mi = _INI_SEC_RX.match(line)
            if mi:
                anchors.append((idx, "class", f"sec_{_slug(mi.group(1))}", line))
            continue
        if ext == "nsis":
            if s.startswith((";", "#")):
                continue
            mn = _NSIS_RX.match(line)
            if mn:
                kw = mn.group(1).lower().lstrip("!")
                nm = _slug(mn.group(2) or f"L{idx}")
                kind = "imports" if kw == "include" else ("func" if kw in {"function", "macro"} else "class")
                anchors.append((idx, kind, f"{kw}_{nm}", line))
            continue
        if ext == "pssc":
            if s.startswith("#"):
                continue
            mp = _PSSC_KEY_RX.match(line)
            if mp and len(line) - len(line.lstrip()) <= 4:
                anchors.append((idx, "const", f"cfg_{_slug(mp.group(1))}", line))
            continue
        if s.startswith("<key>"):
            m = re.match(r"^\s*<key>([^<]+)</key>", line)
            if m:
                anchors.append((idx, "const", f"key_{_slug(m.group(1))}", line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 3. Soot JVM IR (.jimple/.shimple/.grimp/.baf) / Rust .thir / Stratego (#874)
# ---------------------------------------------------------------------------
_JIMPLE_CLS_RX = re.compile(
    r"^\s*(?:(?:public|private|protected|abstract|final|static|strictfp|enum|annotation)\s+)*(class|interface)\s+([A-Za-z0-9_.$]+)"
)
_JIMPLE_METH_RX = re.compile(
    r"^\s+(?:(?:public|private|protected|static|final|abstract|synchronized|native|transient)\s+)*"
    r"[A-Za-z0-9_.$<>\[\]]+\s+([A-Za-z_<>$][A-Za-z0-9_<>$]*)\s*\([^)]*\)"
)
_STRATEGO_SEC_RX = re.compile(r"^\s*(module|imports|signature|constructors|sorts|overlays|rules|strategies|lexical syntax|context-free syntax|exports)\b(?:\s+([A-Za-z0-9_./-]+))?")
_STRATEGO_RULE_RX = re.compile(r"^  ([A-Za-z][A-Za-z0-9_-]*)(?:\([^)]*\))?\s*(?::|=)")


def extract_soot_jimple_stratego_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "jimple"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("//", "/*", "*")):
            continue
        if ext in {"jimple", "shimple", "grimp", "baf"}:
            mc = _JIMPLE_CLS_RX.match(line)
            if mc:
                anchors.append((idx, "class", f"{mc.group(1)}_{_slug(mc.group(2))}", line))
                continue
            mm = _JIMPLE_METH_RX.match(line)
            if mm and not s.endswith(";"):
                anchors.append((idx, "method", _slug(mm.group(1)), line))
            continue
        if ext in {"stratego", "sdf2"}:
            ms = _STRATEGO_SEC_RX.match(line)
            if ms:
                kw = re.sub(r"\s+", "_", ms.group(1))
                nm = f"{kw}_{_slug(ms.group(2))}" if ms.group(2) else kw
                anchors.append((idx, "imports" if kw in {"module", "imports"} else "class", nm, line))
                continue
            mr = _STRATEGO_RULE_RX.match(line)
            if mr:
                anchors.append((idx, "func", f"rule_{_slug(mr.group(1))}", line))
            continue
        if ext == "thir":
            if re.match(r"^\s*(?:fn|impl|struct|enum|const|static|body)\b", line):
                m = re.match(r"^\s*([a-z]+)\s+([A-Za-z0-9_:<>.]+)", line)
                nm = f"{m.group(1)}_{_slug(m.group(2))}" if m else f"thir_L{idx}"
                anchors.append((idx, "func", nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 4. Kakoune Script (.kak) / RPM Spec / Shell RC & Pkg Specs (#875)
# ---------------------------------------------------------------------------
_KAK_DECL_RX = re.compile(
    r"^\s*(provide-module|require-module|define-command|def|hook|declare-option|decl|add-highlighter|set-face|face|map|alias)\b\s*(.*)"
)
_KAK_OPT_NAME_RX = re.compile(r"(?:-[a-z-]+(?:\s+\S+)?\s+)*([A-Za-z0-9_:/-]+)")
_RPM_SEC_RX = re.compile(r"^%(description|prep|build|install|check|clean|files|changelog|package|pre|post|preun|postun)\b(?:\s+(.*))?")
_SHELL_FN_RX = re.compile(r"^\s*(?:function\s+)?([A-Za-z_][A-Za-z0-9_-]*)\s*\(\)\s*\{|^\s*alias\s+([A-Za-z0-9_.-]+)")
_RB_CLASS_RX = re.compile(r"^\s*(class|def|cask|formula)\s+[\"':]?([A-Za-z0-9_:-]+)")


def extract_kakoune_rpmspec_shellrc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "kak"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if ext == "kak":
            mk = _KAK_DECL_RX.match(line)
            if mk:
                kw, rest = mk.group(1), mk.group(2).strip()
                toks = [t for t in rest.split() if not t.startswith("-")]
                nm = _slug(toks[0] if toks else f"L{idx}")
                kind = "imports" if kw == "require-module" else ("class" if kw == "provide-module" else ("func" if kw in {"define-command", "def", "hook"} else "const"))
                anchors.append((idx, kind, f"{_slug(kw)}_{nm}", line))
            continue
        if ext == "rpmspec":
            mr = _RPM_SEC_RX.match(line)
            if mr:
                sec = mr.group(1)
                sub = _slug(mr.group(2) or "", "")
                nm = f"{sec}_{sub}" if sub else sec
                anchors.append((idx, "func" if sec in {"prep", "build", "install", "check"} else "class", nm, line))
            continue
        if ext in {"cshrc", "tcshrc", "kshrc"}:
            ms = _SHELL_FN_RX.match(line)
            if ms:
                anchors.append((idx, "func", _slug(ms.group(1) or ms.group(2)), line))
            continue
        if ext in {"formula", "cask"}:
            mr = _RB_CLASS_RX.match(line)
            if mr:
                anchors.append((idx, "func" if mr.group(1) == "def" else "class", f"{mr.group(1)}_{_slug(mr.group(2))}", line))
            continue
        if ext == "spacemacs":
            m = re.match(r"^\s*\(defun\s+([A-Za-z0-9_/*+-]+)", line)
            if m:
                anchors.append((idx, "func", _slug(m.group(1)), line))
            continue
        mj = re.match(r'^\s{0,4}"([A-Za-z0-9_.-]+)"\s*:', line)
        if mj:
            anchors.append((idx, "const", f"key_{_slug(mj.group(1))}", line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 5. CPLEX OPL / Xpress Mosel / Broadcom NPL / Sieve-Test & Telecom (#876)
# ---------------------------------------------------------------------------
_OPL_DECL_RX = re.compile(r"^\s*(tuple|dvar|dexpr|minimize|maximize|subject to|execute|main|include)\b(?:\s+([A-Za-z_][A-Za-z0-9_]*))?")
_MOSEL_DECL_RX = re.compile(r"^\s*(model|uses|parameters|declarations|procedure|function|public\s+procedure|public\s+function)\s+[\"']?([A-Za-z_][A-Za-z0-9_.-]*)")
_NPL_DECL_RX = re.compile(r"^\s*(struct|logical_table|special_function|function|parser_node|bus|packet_header|program)\s+([A-Za-z_][A-Za-z0-9_]*)")
_SVTEST_RX = re.compile(r'^\s*(require|test|test_set|test_result_execute|test_config_set)\b(?:\s+"([^"]+)")?')
_OCT_FN_RX = re.compile(r"^\s*(?:function|model|package|classdef)\s+(?:(?:\[[^\]]*\]|[A-Za-z_]\w*)\s*=\s*)?([A-Za-z_][A-Za-z0-9_]*)")


def extract_opl_mosel_npl_telecom_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "opl"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("//", "#", "!")):
            continue
        if ext == "opl":
            mo = _OPL_DECL_RX.match(line)
            if mo:
                kw = re.sub(r"\s+", "_", mo.group(1))
                nm = f"{kw}_{_slug(mo.group(2))}" if mo.group(2) else f"{kw}_L{idx}"
                kind = "imports" if kw == "include" else ("func" if kw in {"minimize", "maximize", "execute", "main"} else "class")
                anchors.append((idx, kind, nm, line))
            continue
        if ext == "mosel":
            mm = _MOSEL_DECL_RX.match(line)
            if mm:
                kw = re.sub(r"\s+", "_", mm.group(1))
                kind = "imports" if kw == "uses" else ("func" if "procedure" in kw or "function" in kw else "class")
                anchors.append((idx, kind, f"{kw}_{_slug(mm.group(2))}", line))
            continue
        if ext == "npl":
            mn = _NPL_DECL_RX.match(line)
            if mn:
                kw = mn.group(1)
                anchors.append((idx, "func" if "function" in kw or kw == "parser_node" else "class", f"{kw}_{_slug(mn.group(2))}", line))
            continue
        if ext == "svtest":
            ms = _SVTEST_RX.match(line)
            if ms:
                kw = ms.group(1)
                nm = f"{kw}_{_slug(ms.group(2))}" if ms.group(2) else f"{kw}_L{idx}"
                anchors.append((idx, "imports" if kw == "require" else "func", nm, line))
            continue
        if ext in {"modelica", "scilab", "octave"}:
            if s.startswith("%"):
                continue
            mf = _OCT_FN_RX.match(line)
            if mf:
                anchors.append((idx, "func", _slug(mf.group(1)), line))
            continue
        if re.match(r"^(?:INVITE|REGISTER|OPTIONS|DESCRIBE|PLAY|SIP/2\.0|RTSP/1\.0|v=DMARC1|v=DKIM1|application)\b", s):
            anchors.append((idx, "block", f"msg_{_slug(s.split()[0])}_L{idx}", line))
    return _emit_anchored(lines, path, ext, b, anchors)
