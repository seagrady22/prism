"""Prism Tier-132 polyglot skeleton extractors (642-646: REAPER JSFX/EEL2 Audio DSP & DecentSampler .jsfx/.eel/.eel2/.dspreset/.txprog/.reabank/.reascale/.sfz2, Mozilla XUL/XBL & wxWidgets XRC UI Specs .xul/.xbl/.xrc/.rc2/.wxl/.rxml, Robot-Framework Resource/Karate/BDD Test Specs .resource/.karate/.bdd/.specflow/.gatling/.locust, CI/CD Pipelines Buildkite/Drone/Woodpecker/Concourse/Earthly .buildkite/.circleci/.travis/.appveyor/.drone/.woodpecker/.concourse/.earthly, GPU Assembly & ML Graph Text IRs SPIR-V/PTXAS/ONNX-Text .spirv/.ptxas/.onnxtxt/.torchscript/.wgsl_ir/.mlmodel_spec).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_jsfx_eel2_dspreset_audio_skeleton",
    "extract_xul_xbl_xrc_ui_skeleton",
    "extract_robot_karate_bdd_test_skeleton",
    "extract_cicd_earthly_drone_pipeline_skeleton",
    "extract_spirv_ptxas_onnxtxt_ir_skeleton",
]

TIER132_SUFFIXES = (
    ".jsfx", ".eel", ".eel2", ".dspreset", ".txprog", ".reabank", ".reascale", ".sfz2",
    ".xul", ".xbl", ".xrc", ".rc2", ".wxl", ".rxml",
    ".resource", ".karate", ".bdd", ".specflow", ".gatling", ".locust",
    ".buildkite", ".circleci", ".travis", ".appveyor", ".drone", ".woodpecker", ".concourse", ".earthly",
    ".spirv", ".ptxas", ".onnxtxt", ".torchscript", ".wgsl_ir", ".mlmodel_spec",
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
    if not n:
        return []
    seen: dict[str, int] = {}
    if not events:
        return _emit_chunks(lines, path, 1, n, "module", fallback, seen, band=band)
    events.sort(key=lambda ev: (ev.start_line, ev.end_line))
    out: List[SkeletonEvent] = []
    prev_end = 0
    for ev in events:
        s = max(ev.start_line, prev_end + 1)
        e = min(ev.end_line, n)
        if s > e:
            continue
        if s > prev_end + 1:
            out.extend(_emit_chunks(lines, path, prev_end + 1, s - 1, "const", f"{fallback}_gap", seen))
        if s != ev.start_line or e != ev.end_line:
            ev = _make_ev(lines, path, ev.kind, ev.event_id, s, e, ev.signature)
        out.append(ev)
        prev_end = e
    if prev_end < n:
        out.extend(_emit_chunks(lines, path, prev_end + 1, n, "const", f"{fallback}_tail", seen))
    return out


def _clean_ident(raw: str, default: str = "item") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw.strip()).strip("_")
    return cleaned[:56] if cleaned else default


def _build_from_anchors(
    lines: List[str],
    path: str,
    anchors: List[Tuple[int, str, str, str]],
    fallback: str,
    max_chunk: int = 120,
    band: str | None = None,
) -> List[SkeletonEvent]:
    n = len(lines)
    if not anchors:
        return _finalize_disjoint(path, lines, [], fallback, band=band)
    seen: dict[str, int] = {}
    events: List[SkeletonEvent] = []
    for idx, (ln, kind, label, sig) in enumerate(anchors):
        end = (anchors[idx + 1][0] - 1) if idx + 1 < len(anchors) else n
        while end > ln and not lines[end - 1].strip():
            end -= 1
        if end - ln + 1 <= max_chunk:
            events.append(_make_ev(lines, path, kind, _dedup_id(label, seen), ln, end, sig, band=band))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(label, seen), ln, ln + max_chunk - 1, sig, band=band))
            events.extend(_emit_chunks(lines, path, ln + max_chunk, end, "const", f"{label}_cont", seen, max_chunk, band=band))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


# 642: REAPER JSFX / EEL2 Audio DSP & DecentSampler Presets (.jsfx/.eel/.eel2/.dspreset/.txprog/.reabank/.reascale/.sfz2)
_JSFX_RE = re.compile(
    r"^\s*(?:"
    r"@(init|slider|block|sample|gfx|serialize|midi)\b"
    r"|function\s+([A-Za-z_][A-Za-z0-9_.]*)\s*\("
    r"|(desc|slider\d+|in_pin|out_pin)\s*:\s*([^\n]+)"
    r"|<(?:DecentSampler|ui|tab|groups|group|effects|effect|midi|modulators)\b(?:[^>]*(?:name|type|id)=\"([^\"]+)\")?"
    r"|Bank\s+\d+\s+\d+\s+([^\n]+)"
    r")",
    re.IGNORECASE,
)


def extract_jsfx_eel2_dspreset_audio_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("//", "/*", "<!--", "#")):
            continue
        m = _JSFX_RE.match(ln)
        if m:
            if m.group(1):
                label, kind = f"jsfx:@{m.group(1).lower()}", "function"
            elif m.group(2):
                label, kind = f"eel:{_clean_ident(m.group(2))}", "function"
            elif m.group(3):
                if m.group(3).lower().startswith("slider") and anchors and idx - anchors[-1][0] < 3:
                    continue
                label, kind = f"jsfx:{_clean_ident(m.group(3))}", "const"
            elif m.group(5):
                label, kind = f"dsp:{_clean_ident(m.group(5))}", "class"
            elif m.group(6):
                label, kind = f"bank:{_clean_ident(m.group(6))}", "class"
            else:
                tag = st.lstrip("<").split()[0].rstrip(">/")
                label, kind = f"dsp:{_clean_ident(tag)}", "class"
            anchors.append((idx, kind, label, st))
    return tuple(_build_from_anchors(lines, path, anchors, "jsfx_dsp", band=band))


# 643: Mozilla XUL/XBL, wxWidgets XRC & WiX Localization (.xul/.xbl/.xrc/.rc2/.wxl/.rxml)
_XUL_XRC_RE = re.compile(
    r"^\s*(?:"
    r"<(?:window|dialog|overlay|binding|method|property|handler|constructor|destructor|object|resource|String|WixLocalization)\b[^>]*(?:id|name|Id)=\"([^\"]+)\""
    r"|<(?:window|dialog|overlay|bindings|implementation|content|handlers|resource)\b"
    r"|([A-Za-z_][A-Za-z0-9_]*)\s+(?:DIALOGEX?|MENU|STRINGTABLE|RCDATA|BITMAP|ICON)\b"
    r")"
)


def extract_xul_xbl_xrc_ui_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("<!--", "//", "/*")):
            continue
        m = _XUL_XRC_RE.match(ln)
        if m:
            if m.group(1):
                label, kind = f"ui:{_clean_ident(m.group(1))}", "class"
            elif m.group(2):
                label, kind = f"rc:{_clean_ident(m.group(2))}", "class"
            else:
                tag = st.lstrip("<").split()[0].rstrip(">/")
                label, kind = f"ui:{_clean_ident(tag)}", "class"
            anchors.append((idx, kind, label, st))
    return tuple(_build_from_anchors(lines, path, anchors, "xul_xrc", band=band))


# 644: Robot Framework Resource Libraries, Karate API & BDD Specs (.resource/.karate/.bdd/.specflow/.gatling/.locust)
_TEST_SPEC_RE = re.compile(
    r"^\s*(?:"
    r"\*{3}\s*(Settings|Variables|Keywords|Test Cases|Tasks|Comments)\s*\*{3}"
    r"|(?:Feature|Background|Scenario|Scenario Outline|Rule|Examples)\s*:\s*([^\n]+)"
    r"|(?:class|def)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r")"
)


def extract_robot_karate_bdd_test_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    in_keywords = False
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", "//")):
            continue
        m = _TEST_SPEC_RE.match(ln)
        if m:
            if m.group(1):
                sec = m.group(1)
                in_keywords = sec.lower() in ("keywords", "test cases", "tasks")
                anchors.append((idx, "class", f"rf:{_clean_ident(sec)}", st))
            elif m.group(2):
                anchors.append((idx, "function", f"bdd:{_clean_ident(m.group(2))}", st))
            else:
                kind = "class" if st.startswith("class ") else "function"
                anchors.append((idx, kind, f"tst:{_clean_ident(m.group(3) or f'L{idx}')}", st))
        elif in_keywords and not ln[0].isspace() and not st.startswith("["):
            anchors.append((idx, "function", f"kw:{_clean_ident(st)}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "test_spec", band=band))


# 645: CI/CD Pipelines Buildkite/CircleCI/Drone/Woodpecker/Concourse/Earthly (.buildkite/.circleci/.travis/.appveyor/.drone/.woodpecker/.concourse/.earthly)
_CICD_RE = re.compile(
    r"^("
    r"[a-zA-Z_][a-zA-Z0-9_-]*:"
    r"|-\s*(?:label|name|id|key|trigger|command|step)\s*:\s*[\"']?([^\n\"'#]+)"
    r"|\s{2}([a-zA-Z_][a-zA-Z0-9_-]*):\s*$"
    r")"
)


def extract_cicd_earthly_drone_pipeline_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith("#"):
            continue
        m = _CICD_RE.match(ln)
        if m:
            if m.group(2):
                label, kind = f"step:{_clean_ident(m.group(2))}", "function"
            elif m.group(3):
                label, kind = f"job:{_clean_ident(m.group(3))}", "function"
            else:
                key = m.group(1).rstrip(":")
                label, kind = f"ci:{_clean_ident(key)}", "class"
            anchors.append((idx, kind, label, st))
    return tuple(_build_from_anchors(lines, path, anchors, "cicd_pipe", band=band))


# 646: GPU Assembly & ML Graph Text IRs (.spirv/.ptxas/.onnxtxt/.torchscript/.wgsl_ir/.mlmodel_spec)
_GPU_IR_RE = re.compile(
    r"^\s*(?:"
    r"(%[A-Za-z0-9_]+)\s*=\s*Op(Function|EntryPoint|TypeStruct|ExecutionMode|Capability)\b"
    r"|\.(?:visible\s+)?\.(?:entry|func)\s+(?:\([^)]*\)\s+)?([A-Za-z_$.][A-Za-z0-9_$.]*)"
    r"|(?:graph|def|function|node)\s+([A-Za-z0-9_.:-]+)\s*[\(\{]"
    r"|(?:ir_version|opset_import|producer_name|graph|initializer|input|output)\s*[:{]"
    r")"
)


def extract_spirv_ptxas_onnxtxt_ir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith((";", "//", "#", "/*")):
            continue
        m = _GPU_IR_RE.match(ln)
        if m:
            if m.group(1):
                label, kind = f"spv:{_clean_ident(m.group(1).lstrip('%'))}", "function"
            elif m.group(3):
                label, kind = f"ptx:{_clean_ident(m.group(3))}", "function"
            elif m.group(4):
                label, kind = f"ir:{_clean_ident(m.group(4))}", "function"
            else:
                kw = st.split(":")[0].split("{")[0].strip()
                label, kind = f"onnx:{_clean_ident(kw)}", "class"
            anchors.append((idx, kind, label, st))
    return tuple(_build_from_anchors(lines, path, anchors, "gpu_ir", band=band))
