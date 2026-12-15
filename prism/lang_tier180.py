"""Prism Tier-180 zero-dependency skeleton extractors (#882-#886 -> 886 Universal Languages, Prism v22.7):
1. AviSynth / VapourSynth / DaVinci DCTL / REAPER JSFX Media Scripts (.avs/.avsi/.vpy/.dctl/.fuse/.jsfx-inc/.reaconfig/.reapreset/.rpl/.toc/.elrc/.mcc/.ism/.ismc, #882)
2. Inko / Fantom / Boo / Cobra / Nemerle / Gosu / Felix / Umka / Cyber / Beef (.inko/.fan/.fantom/.boo/.cobra/.nemerle/.gosu/.gsx/.felix/.umka/.cyber/.beef/.cxy/.frege/.bl, #883)
3. Wannier90 / PLUMED / CERN MAD-X / Ferret / Les Houches Physics DSLs (.win/.pw2wan/.plumed/.colvars/.madx/.elegant/.lte/.lhe/.slha/.hepmc/.ferret/.jnl/.fluka/.geant4/.warpx/.smilei, #884)
4. Scheme Dialects & Smart-Contract DSLs (.gerbil/.guile/.chez/.chicken/.gambit/.bigloo/.r5rs/.r6rs/.r7rs/.aes/.sophia/.aleo/.clarity/.cadence/.ligo/.religo/.michelson/.tealish/.marlowe/.plutus, #885)
5. Cloud / CI / DevOps Declarative Specs (.devfile/.kustomization/.buildspec/.appspec/.cloudbuild/.compose/.wrangler/.serverless/.kong/.apisix/.krakend/.boundary/.cfengine, #886)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "AVISYNTH_DCTL_JSFX_MEDIA_SUFFIXES",
    "INKO_FANTOM_UMKA_CYBER_SUFFIXES",
    "WANNIER_PLUMED_MADX_PHYSICS_SUFFIXES",
    "SCHEME_ALEO_SOPHIA_CONTRACT_SUFFIXES",
    "CLOUD_DEVFILE_CI_SPEC_SUFFIXES",
    "extract_avisynth_dctl_jsfx_media_skeleton",
    "extract_inko_fantom_umka_cyber_skeleton",
    "extract_wannier_plumed_madx_physics_skeleton",
    "extract_scheme_aleo_sophia_contract_skeleton",
    "extract_cloud_devfile_ci_spec_skeleton",
]

AVISYNTH_DCTL_JSFX_MEDIA_SUFFIXES: frozenset[str] = frozenset({
    ".avs", ".avsi", ".vpy", ".dctl", ".fuse", ".jsfx-inc",
    ".reaconfig", ".reapreset", ".rpl", ".toc", ".elrc", ".mcc", ".ism", ".ismc",
})

INKO_FANTOM_UMKA_CYBER_SUFFIXES: frozenset[str] = frozenset({
    ".inko", ".fan", ".fantom", ".boo", ".cobra", ".nemerle",
    ".gosu", ".gsx", ".felix", ".umka", ".cyber", ".beef", ".cxy", ".frege", ".bl",
})

WANNIER_PLUMED_MADX_PHYSICS_SUFFIXES: frozenset[str] = frozenset({
    ".win", ".pw2wan", ".plumed", ".colvars", ".madx", ".elegant", ".lte",
    ".lhe", ".slha", ".hepmc", ".ferret", ".jnl", ".fluka", ".geant4", ".warpx", ".smilei",
})

SCHEME_ALEO_SOPHIA_CONTRACT_SUFFIXES: frozenset[str] = frozenset({
    ".gerbil", ".guile", ".chez", ".chicken", ".gambit", ".bigloo", ".r5rs", ".r6rs", ".r7rs",
    ".aes", ".sophia", ".aleo", ".clarity", ".cadence", ".ligo", ".religo", ".michelson", ".tealish", ".marlowe", ".plutus",
})

CLOUD_DEVFILE_CI_SPEC_SUFFIXES: frozenset[str] = frozenset({
    ".devfile", ".kustomization", ".buildspec", ".appspec", ".cloudbuild", ".compose",
    ".wrangler", ".serverless", ".kong", ".apisix", ".krakend", ".boundary", ".cfengine",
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
# 1. AviSynth / VapourSynth / DaVinci DCTL / REAPER JSFX Media Scripts (#882)
# ---------------------------------------------------------------------------
_AVS_FN_RX = re.compile(r"^\s*(?:function\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(|(Import|LoadPlugin|LoadCPlugin)\s*\(\s*\"([^\"]+)\")", re.IGNORECASE)
_DCTL_FN_RX = re.compile(r"^\s*(?:__DEVICE__|__CONSTANT__|static\s+)?(?:inline\s+)?(?:float[234]?|int[234]?|void|bool|double|struct\s+\w+)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_JSFX_SEC_RX = re.compile(r"^\s*(?:@(init|slider|block|sample|gfx|serialize)\b|function\s+([A-Za-z_][A-Za-z0-9_.]*)\s*\(|import\s+(\S+))")
_FUSE_FN_RX = re.compile(r"^\s*(?:local\s+)?function\s+([A-Za-z_][A-Za-z0-9_.:]*)\s*\(|^\s*FuRegisterClass\s*\(\s*\"([^\"]+)\"")


def extract_avisynth_dctl_jsfx_media_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "avs"
    if ext == "vpy":
        from prism.skeleton_types import extract_python_skeleton
        evs = extract_python_skeleton(source, path, band=band)
        if evs:
            return evs
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        if ext in {"avs", "avsi"}:
            if s.startswith("#"):
                continue
            ma = _AVS_FN_RX.match(line)
            if ma:
                if ma.group(1):
                    anchors.append((idx, "func", _slug(ma.group(1)), line))
                else:
                    anchors.append((idx, "imports", f"{ma.group(2).lower()}_{_slug(ma.group(3))}", line))
            continue
        if ext == "dctl":
            if s.startswith("//"):
                continue
            if s.startswith("DEFINE_UI_PARAMS"):
                m = re.match(r"^\s*DEFINE_UI_PARAMS\s*\(\s*([A-Za-z_]\w*)", line)
                anchors.append((idx, "const", f"ui_{_slug(m.group(1) if m else f'L{idx}')}", line))
                continue
            md = _DCTL_FN_RX.match(line)
            if md:
                anchors.append((idx, "func", _slug(md.group(1)), line))
            continue
        if ext == "jsfx-inc":
            if s.startswith("//"):
                continue
            mj = _JSFX_SEC_RX.match(line)
            if mj:
                if mj.group(1):
                    anchors.append((idx, "block", f"at_{mj.group(1)}", line))
                elif mj.group(2):
                    anchors.append((idx, "func", _slug(mj.group(2)), line))
                else:
                    anchors.append((idx, "imports", f"imp_{_slug(mj.group(3))}", line))
            continue
        if ext == "fuse":
            if s.startswith("--"):
                continue
            mf = _FUSE_FN_RX.match(line)
            if mf:
                anchors.append((idx, "func" if mf.group(1) else "class", _slug(mf.group(1) or mf.group(2)), line))
            continue
        if ext in {"ism", "ismc"} and s.startswith("<"):
            mt = re.match(r"^\s*<(smil|head|body|switch|video|audio|textstream|SmoothStreamingMedia|StreamIndex)\b", line)
            if mt:
                anchors.append((idx, "class", f"tag_{mt.group(1)}_L{idx}", line))
            continue
        if ext in {"reaconfig", "reapreset", "rpl"} and s.startswith("<"):
            m = re.match(r"^\s*<([A-Za-z0-9_]+)(?:\s+([^\s>]+))?", line)
            if m:
                anchors.append((idx, "class", f"{_slug(m.group(1))}_{_slug(m.group(2) or f'L{idx}')}", line))
            continue
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 2. Inko / Fantom / Boo / Cobra / Nemerle / Gosu / Felix / Umka / Cyber (#883)
# ---------------------------------------------------------------------------
_INKO_RX = re.compile(
    r"^\s*(?:(?:pub|async|inline|static|mut|move|extern|private|protected|internal|abstract|final|virtual|override|sealed|const|builtin|global|local)\s+)*"
    r"(import|using|use|package|module|namespace|class|trait|enum|struct|mixin|interface|impl|type|fn|fun|func|def|proc|method|var|let)"
    r"(?:\s+(?:pub|async|mut|move|static|inline|extern|builtin|enum|extern))*"
    r"\s+([A-Za-z_][A-Za-z0-9_.:<>-]*)"
)


def extract_inko_fantom_umka_cyber_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "inko"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("#", "//", "--")):
            continue
        if ext == "bl" and "::" in s:
            m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*::\s*(fn|struct|enum|union)", s)
            if m:
                anchors.append((idx, "func" if m.group(2) == "fn" else "class", _slug(m.group(1)), line))
                continue
        m = _INKO_RX.match(line)
        if m:
            kw, nm = m.group(1), _slug(m.group(2))
            if kw in {"var", "let"} and len(line) - len(line.lstrip()) > 0:
                continue
            kind = "imports" if kw in {"import", "using", "use", "package"} else (
                "class" if kw in {"module", "namespace", "class", "trait", "enum", "struct", "mixin", "interface", "impl", "type"} else (
                    "const" if kw in {"var", "let"} else "func"
                )
            )
            anchors.append((idx, kind, f"{kw}_{nm}" if kind == "imports" else nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 3. Wannier90 / PLUMED / CERN MAD-X / Ferret / Les Houches Physics (#884)
# ---------------------------------------------------------------------------
_WIN_BEGIN_RX = re.compile(r"^\s*begin\s+([A-Za-z0-9_]+)", re.IGNORECASE)
_PLUMED_RX = re.compile(r"^([A-Za-z0-9_-]+)\s*:\s*([A-Z][A-Z0-9_]+)\b")
_MADX_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_.$]*)\s*:\s*(SEQUENCE|LINE|BEAM|QUADRUPOLE|SBEND|DRIFT|MARKER|MACRO)\b", re.IGNORECASE)
_SLHA_BLOCK_RX = re.compile(r"^\s*(BLOCK|DECAY)\s+([A-Za-z0-9_+-]+)", re.IGNORECASE)
_LHE_TAG_RX = re.compile(r"^\s*<(LesHouchesEvents|header|init|event|SLHA|initrwgt)\b")
_FERRET_DEF_RX = re.compile(r"^\s*(?:LET|DEFINE\s+\w+|USE|SET\s+DATA|GO)\s+([^\s!/]+)", re.IGNORECASE)


def extract_wannier_plumed_madx_physics_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "win"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("!", "#", "//")):
            continue
        if ext in {"win", "pw2wan"}:
            mw = _WIN_BEGIN_RX.match(line)
            if mw:
                anchors.append((idx, "class", f"block_{_slug(mw.group(1).lower())}", line))
                continue
            if ext == "pw2wan" and s.startswith("&"):
                anchors.append((idx, "class", f"nml_{_slug(s[1:])}", line))
            continue
        if ext in {"plumed", "colvars"}:
            mp = _PLUMED_RX.match(line)
            if mp:
                anchors.append((idx, "func", f"{_slug(mp.group(2).lower())}_{_slug(mp.group(1))}", line))
                continue
            if ext == "colvars" and re.match(r"^(colvar|harmonic|metadynamics|abf)\s*\{", s):
                anchors.append((idx, "class", f"cv_{s.split()[0]}_L{idx}", line))
            continue
        if ext in {"madx", "elegant", "lte"}:
            mm = _MADX_RX.match(line)
            if mm:
                anchors.append((idx, "class", f"{mm.group(2).lower()}_{_slug(mm.group(1))}", line))
                continue
            if ext == "elegant" and s.startswith("&"):
                anchors.append((idx, "class", f"cmd_{_slug(s[1:])}", line))
            continue
        if ext == "slha":
            ms = _SLHA_BLOCK_RX.match(line)
            if ms:
                anchors.append((idx, "class", f"{ms.group(1).lower()}_{_slug(ms.group(2))}", line))
            continue
        if ext == "lhe":
            ml = _LHE_TAG_RX.match(line)
            if ml:
                anchors.append((idx, "block", f"lhe_{ml.group(1)}_L{idx}", line))
            continue
        if ext in {"ferret", "jnl"}:
            mf = _FERRET_DEF_RX.match(line)
            if mf:
                anchors.append((idx, "func", f"ferret_{_slug(mf.group(1))}", line))
            continue
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 4. Scheme Dialects & Smart-Contract DSLs (Aleo / Sophia / Clarity / LIGO) (#885)
# ---------------------------------------------------------------------------
_SCHEME_DEF_RX = re.compile(
    r"^\s*\((define-syntax|define-record-type|define-struct|define-public|define-private|define-read-only|define-map|define-data-var|define-constant|define|defstruct|defclass|defmethod|defrule|def|library|module|import|export)\s+\(?([A-Za-z0-9_!?*+/<=>:-]+)"
)
_ALEO_SOPHIA_RX = re.compile(
    r"^\s*(?:(?:stateful|payable|public|private|access\([^)]*\))\s+)*"
    r"(program|import|include|contract|interface|namespace|library|record|struct|mapping|datatype|type|transition|function|finalize|closure|entrypoint|resource|event|fun|let)\s+"
    r"([A-Za-z_][A-Za-z0-9_.]*)"
)


def extract_scheme_aleo_sophia_contract_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "aleo"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    is_sexpr = ext in {"gerbil", "guile", "chez", "chicken", "gambit", "bigloo", "r5rs", "r6rs", "r7rs", "clarity"}
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        if is_sexpr:
            if s.startswith(";"):
                continue
            ms = _SCHEME_DEF_RX.match(line)
            if ms:
                kw, nm = ms.group(1), _slug(ms.group(2))
                kind = "imports" if kw in {"import", "export"} else ("class" if kw in {"library", "module", "defstruct", "defclass", "define-record-type", "define-struct"} else "func")
                anchors.append((idx, kind, f"{_slug(kw)}_{nm}", line))
            continue
        if s.startswith(("//", "#", "--")):
            continue
        ma = _ALEO_SOPHIA_RX.match(line)
        if ma:
            kw, nm = ma.group(1), _slug(ma.group(2))
            kind = "imports" if kw in {"import", "include"} else (
                "class" if kw in {"program", "contract", "interface", "namespace", "library", "record", "struct", "mapping", "datatype", "type", "resource", "event"} else "func"
            )
            anchors.append((idx, kind, f"{kw}_{nm}", line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 5. Cloud / CI / DevOps Declarative Specs (.devfile / .kustomization / etc.) (#886)
# ---------------------------------------------------------------------------
_YAML_TOP_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:")
_YAML_ITEM_RX = re.compile(r"^  (?:-\s+)?(?:name|id)\s*:\s*[\"']?([^\"'\r\n]+)")
_TOML_SEC_RX = re.compile(r"^\s*\[+([^\]]+)\]+")
_CF_BUNDLE_RX = re.compile(r"^\s*(bundle|body)\s+([A-Za-z_][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_]*)")
_HCL_BLK_RX = re.compile(r"^\s*(listener|controller|worker|kms|telemetry|resource|data)\s*(?:\"([^\"]+)\")?\s*\{")


def extract_cloud_devfile_ci_spec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "devfile"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if ext == "cfengine":
            mc = _CF_BUNDLE_RX.match(line)
            if mc:
                anchors.append((idx, "func" if mc.group(1) == "bundle" else "class", f"{mc.group(2)}_{_slug(mc.group(3))}", line))
            continue
        if ext == "boundary":
            mh = _HCL_BLK_RX.match(line)
            if mh:
                nm = f"{mh.group(1)}_{_slug(mh.group(2))}" if mh.group(2) else f"{mh.group(1)}_L{idx}"
                anchors.append((idx, "class", nm, line))
            continue
        if ext == "wrangler":
            mt = _TOML_SEC_RX.match(line)
            if mt:
                anchors.append((idx, "class", f"sec_{_slug(mt.group(1))}", line))
            continue
        my = _YAML_TOP_RX.match(line)
        if my:
            anchors.append((idx, "class", f"sec_{_slug(my.group(1))}", line))
            continue
        mi = _YAML_ITEM_RX.match(line)
        if mi:
            anchors.append((idx, "block", f"item_{_slug(mi.group(1))}", line))
    return _emit_anchored(lines, path, ext, b, anchors)
