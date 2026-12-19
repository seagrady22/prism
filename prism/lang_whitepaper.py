"""Prism Whitepaper / Research Paper Language Extractor (stdlib only).

Models technical white papers and academic specifications (`.tex`, `.latex`, `.bib`,
`.wp.txt`, and whitepaper `.md`) as a first-class formal language inside Prism's
12-band SE EQ chromatic field:

    Major / Minor SE Band    | Whitepaper Grammar Counterpart
    -------------------------|--------------------------------------------------------
    MODEL / TYPES            | Theorems, Lemmas, Equations / Definitions, Notation, Primitives
    CONTROLLER / CONTRACT    | Algorithms, Protocols, State Machines / Wire Specs, EIP/ERC, Invariants
    VIEW / INTERACTION       | Figures, Tables / Worked Examples, Walkthroughs, Use Cases
    INTEGRATION / UNIT       | Benchmarks, Evaluation / Formal Proofs, Security & Attack Models
    DOMAIN / ARCH            | Abstract, Problem, Economics, Game Theory / Architecture, Topology
    PROCESS / DEVOPS         | Limitations, Governance, Related Work / References, Appendix, BibTeX

Strict Prism `SkeletonEvent` contract preserved:
  - 1-based inclusive `(start_line, end_line)`, strictly ordered & disjoint
  - Non-empty clipped `signature`
  - Lossless hydration back to exact source lines
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

from prism._safe_io import read_text_file
from prism.bands import SE_BIN_KEYS
from prism.skeleton_types import (
    split_source_lines,
    SkeletonEvent,
    _clip,
    _make_event,
    estimate_tokens,
    get_core_extractor,
)

__all__ = [
    "WHITEPAPER_BAND_ROLES",
    "infer_whitepaper_band",
    "extract_whitepaper_skeleton",
    "extract_latex_skeleton",
    "extract_bibtex_skeleton",
    "analyze_whitepaper_corpus",
]

WHITEPAPER_BAND_ROLES: dict[str, str] = {
    "MODEL": "Formal Model, Theorems, Lemmas & Equations",
    "TYPES": "Definitions, Axioms, Notation & Cryptographic Primitives",
    "CONTROLLER": "Protocols, Algorithms & State Transition Functions",
    "CONTRACT": "Wire Specs, Standards (EIP/ERC), Interfaces & Invariants",
    "VIEW": "Figures, Diagrams & Data Tables",
    "INTERACTION": "Worked Examples, Flows & User/Inventory Interactions",
    "INTEGRATION": "Benchmarks, Simulations & Empirical Evaluation",
    "UNIT": "Formal Proofs, Security Analysis, Threat Models & Attacks",
    "DOMAIN": "Abstract, Motivation, Economics, Fees & Game Theory",
    "ARCH": "System Architecture, Layering & Network Topology",
    "PROCESS": "Related Work, Limitations, Governance & Future Work",
    "DEVOPS": "References, Bibliography, Appendices & Build Artifacts",
}

# ------------------------------------------------------------------ 12-band classifier

_BAND_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "DEVOPS",
        re.compile(
            r"\b(?:references|bibliography|acknowledg(?:e)?ments?|appendix|colophon|bibtex|changelog|license)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "PROCESS",
        re.compile(
            r"\b(?:related\s+work|prior\s+work|future\s+work|conclusion|concluding|discussion|limitations|"
            r"governance|roadmap|open\s+problems?|backwards?\s+compatibility|rationale|history)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "UNIT",
        re.compile(
            r"\b(?:proof|security|threat\s+model|adversar(?:y|ial)|attack|sybil|double[- ]spend|"
            r"front[- ]?run|mev|reentrancy|safety|liveness|fault\s+toleran|soundness|zero[- ]knowledge|"
            r"privacy|anonymity|formal\s+verif|audit|vulnerabilit)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "INTEGRATION",
        re.compile(
            r"\b(?:evaluation|benchmark|experiment|performance|throughput|latency|scalability|"
            r"measurement|empirical|simulation|implementation|gas\s+cost|overhead|results)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "CONTRACT",
        re.compile(
            r"\b(?:specification|interface|abi|wire\s+format|schema|standard|erc[- ]?\d+|eip[- ]?\d+|"
            r"invariant|compliance|json|rpc|signature|envelope|payload|ledger|csv|hook)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "CONTROLLER",
        re.compile(
            r"\b(?:algorithm|protocol|consensus|state\s+transition|execution|virtual\s+machine|evm|"
            r"mining|staking|validation|settlement|escrow|swap|routing|mempool|block\s+production|"
            r"lifecycle|workflow|state\s+machine|order\s+book|liquidity|oracle|auction|bft)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "TYPES",
        re.compile(
            r"\b(?:definition|preliminar|notation|primitive|axiom|data\s+structure|merkle|patricia|"
            r"utxo|account\s+model|token\s+model|cryptographic|hash\s+function|commitment|accumulator)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "MODEL",
        re.compile(
            r"\b(?:theorem|lemma|proposition|corollary|claim|conjecture|equation|mathematical|"
            r"formal\s+model|pricing|appraisal|bonding\s+curve|cfmm|amm|invariant\s+curve|probability|"
            r"incentive\s+compatibility|mechanism\s+design)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "VIEW",
        re.compile(r"\b(?:figure|table|diagram|chart|plot|visualization)\b", re.IGNORECASE),
    ),
    (
        "INTERACTION",
        re.compile(
            r"\b(?:example|walkthrough|use\s+case|scenario|application|user\s+experience|ux|wallet|"
            r"inventory|barter|trade\s+flow|no[- ]chat|creator|brand)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "ARCH",
        re.compile(
            r"\b(?:architecture|system\s+overview|overview|design|topology|network|layer|shard|"
            r"rollup|sidechain|bridge|modular|p2p|peer[- ]to[- ]peer|storage|consensus\s+layer)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "DOMAIN",
        re.compile(
            r"\b(?:abstract|introduction|motivation|background|problem|economics?|fee\s+market|"
            r"tokenomics?|monetary|inflation|gas|incentive|market|barter|thesis|summary)\b",
            re.IGNORECASE,
        ),
    ),
)

_ENV_BAND_MAP: dict[str, tuple[str, str]] = {
    "abstract": ("doc", "DOMAIN"),
    "theorem": ("class", "MODEL"),
    "lemma": ("func", "MODEL"),
    "proposition": ("func", "MODEL"),
    "corollary": ("func", "MODEL"),
    "claim": ("func", "MODEL"),
    "conjecture": ("func", "MODEL"),
    "invariant": ("const", "CONTRACT"),
    "axiom": ("const", "TYPES"),
    "definition": ("class", "TYPES"),
    "notation": ("const", "TYPES"),
    "proof": ("method", "UNIT"),
    "algorithm": ("func", "CONTROLLER"),
    "algorithmic": ("func", "CONTROLLER"),
    "protocol": ("func", "CONTROLLER"),
    "procedure": ("func", "CONTROLLER"),
    "equation": ("const", "MODEL"),
    "equation*": ("const", "MODEL"),
    "align": ("const", "MODEL"),
    "align*": ("const", "MODEL"),
    "gather": ("const", "MODEL"),
    "figure": ("block", "VIEW"),
    "figure*": ("block", "VIEW"),
    "table": ("block", "VIEW"),
    "table*": ("block", "VIEW"),
    "thebibliography": ("imports", "DEVOPS"),
}


def infer_whitepaper_band(kind_or_env: str, title: str, snippet: str = "") -> str:
    """Classify a whitepaper structural unit into one of Prism's 12 SE EQ bands."""
    env_key = kind_or_env.strip().lower()
    if env_key in _ENV_BAND_MAP:
        return _ENV_BAND_MAP[env_key][1]
    for band, rx in _BAND_RULES:
        if rx.search(title):
            return band
    if snippet:
        for band, rx in _BAND_RULES:
            if rx.search(snippet[:400]):
                return band
    return "DOMAIN"


def _slugify(text: str, fallback: str = "section") -> str:
    cleaned = re.sub(r"\\[A-Za-z]+\*?\{([^}]*)\}", r"\1", text)
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", cleaned).strip("_").lower()
    return (cleaned[:48] or fallback)


def _unique_maker():
    seen: dict[str, int] = {}

    def _u(name: str, line_no: int) -> str:
        c = seen.get(name, 0)
        seen[name] = c + 1
        return name if c == 0 else f"{name}@{line_no}"

    return _u


def _first_content_line(lines: Sequence[str], start_idx: int, end_idx: int) -> str:
    for idx in range(start_idx, min(end_idx, len(lines))):
        s = lines[idx].strip()
        if not s or s.startswith("%") or s.startswith("--- PAGE"):
            continue
        return s
    return ""


# ------------------------------------------------------------------ 1. BibTeX (.bib)

_BIB_ENTRY_RX = re.compile(r"^\s*@([A-Za-z]+)\s*[\{\(]\s*([^,\s\}\)]+)\s*,?")


def extract_bibtex_skeleton(
    source: str,
    path: str,
    *,
    band: str | None = None,
) -> tuple[SkeletonEvent, ...]:
    """Extract BibTeX citation entries (`@article{key, ...}`)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    unique = _unique_maker()
    events: list[SkeletonEvent] = []
    n = len(lines)
    i = 0
    while i < n:
        m = _BIB_ENTRY_RX.match(lines[i])
        if not m:
            i += 1
            continue
        entry_type, cite_key = m.group(1).lower(), m.group(2)
        if entry_type in ("comment", "preamble", "string"):
            i += 1
            continue
        start = i + 1
        depth = 0
        j = i
        while j < n:
            for ch in lines[j]:
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
            if depth <= 0 and j >= i:
                break
            j += 1
        end = min(n, j + 1)
        title_line = ""
        for k in range(i, end):
            tm = re.search(r"\btitle\s*=\s*[\{\"](.+?)[\}\"]", lines[k], re.IGNORECASE)
            if tm:
                title_line = tm.group(1).strip()
                break
        sig = _clip(f"@{entry_type}{{{cite_key}}}: {title_line}" if title_line else lines[i].strip())
        events.append(
            _make_event(
                path,
                f"{path}::{unique(f'cite.{cite_key}', start)}",
                "imports",
                start,
                end,
                sig,
                lines,
                band or "DEVOPS",
            )
        )
        i = end
    return tuple(events)


# ------------------------------------------------------------------ 2. LaTeX (.tex, .latex)

_TEX_TITLE_RX = re.compile(r"^\s*\\title(?:\[[^\]]*\])?\{(.+)\}")
_TEX_SEC_RX = re.compile(r"^\s*\\(part|chapter|section|subsection|subsubsection|paragraph)\*?(?:\[[^\]]*\])?\{(.+?)\}\s*(?:%.*)?$")
_TEX_BEGIN_RX = re.compile(r"^\s*\\begin\{([A-Za-z*]+)\}(?:\[([^\]]*)\])?")
_TEX_LABEL_RX = re.compile(r"\\label\{([^}]+)\}")


def _strip_tex_braces(s: str) -> str:
    s = re.sub(r"\\(?:textbf|textit|emph|texttt|textsc|mathrm|mathbf)\{([^}]*)\}", r"\1", s)
    s = re.sub(r"\\[A-Za-z]+\*?", "", s)
    s = s.replace("{", "").replace("}", "")
    return re.sub(r"\s+", " ", s).strip()


def extract_latex_skeleton(
    source: str,
    path: str,
    *,
    band: str | None = None,
) -> tuple[SkeletonEvent, ...]:
    """Extract LaTeX whitepapers (`.tex`/`.latex`): title, sections, theorems, lemmas,
    definitions, algorithms, equations, proofs, figures, tables, and bibliography."""
    lines = split_source_lines(source)
    if not lines:
        return ()

    n = len(lines)
    unique = _unique_maker()

    # Pass 1: collect strictly non-overlapping anchor blocks (sections & formal environments)
    # Environments capture their full \begin{X}..\end{X} span; sections span until next anchor.
    anchors: list[tuple[int, int, str, str, str, str]] = []
    # tuple: (start_idx, explicit_end_idx_or_neg1, kind, sym_name, sig_title, ev_band)

    i = 0
    while i < n:
        raw = lines[i]
        stripped = raw.strip()
        if not stripped or stripped.startswith("%"):
            i += 1
            continue

        tm = _TEX_TITLE_RX.match(raw)
        if tm:
            title_txt = _strip_tex_braces(tm.group(1))
            anchors.append((i, i, "doc", "title", f"\\title{{{title_txt}}}", band or "DOMAIN"))
            i += 1
            continue

        sm = _TEX_SEC_RX.match(raw)
        if sm:
            level, sec_title = sm.group(1), _strip_tex_braces(sm.group(2))
            snippet = " ".join(lines[i + 1 : min(n, i + 6)])
            ev_band = band or infer_whitepaper_band(level, sec_title, snippet)
            anchors.append((i, -1, "heading", f"{level}.{_slugify(sec_title, level)}", f"\\{level}{{{sec_title}}}", ev_band))
            i += 1
            continue

        bm = _TEX_BEGIN_RX.match(raw)
        if bm:
            env = bm.group(1).lower()
            opt_title = _strip_tex_braces(bm.group(2) or "")
            if env in _ENV_BAND_MAP:
                end_rx = re.compile(rf"\\end\{{{re.escape(bm.group(1))}\}}")
                j = i
                if not end_rx.search(raw):
                    j = i + 1
                    while j < n and not end_rx.search(lines[j]):
                        j += 1
                end_idx = min(n - 1, j)
                label = ""
                for k in range(i, min(end_idx + 1, i + 5)):
                    lm = _TEX_LABEL_RX.search(lines[k])
                    if lm:
                        label = lm.group(1)
                        break
                kind, default_band = _ENV_BAND_MAP[env]
                ev_band = band or default_band
                first_body = _first_content_line(lines, i + 1, end_idx + 1)
                head_name = opt_title or label or _slugify(first_body, env)
                sig_body = opt_title or _strip_tex_braces(first_body)
                sig = f"{env}[{sig_body}]" if sig_body else f"\\begin{{{env}}}"
                anchors.append((i, end_idx, kind, f"{env}.{_slugify(head_name, env)}", sig, ev_band))
                i = end_idx + 1
                continue
        i += 1

    if not anchors:
        # Fallback single document entry for preamble-only or unstructured tex
        return (
            _make_event(
                path,
                f"{path}::document",
                "file",
                1,
                n,
                _clip(_first_content_line(lines, 0, n) or Path(path).name),
                lines,
                band or "DOMAIN",
            ),
        )

    events: list[SkeletonEvent] = []
    # Optional preamble imports block before first anchor
    if anchors[0][0] > 0:
        p_end = anchors[0][0]
        if any(lines[k].strip() and not lines[k].strip().startswith("%") for k in range(p_end)):
            events.append(
                _make_event(
                    path,
                    f"{path}::preamble",
                    "imports",
                    1,
                    p_end,
                    _clip(_first_content_line(lines, 0, p_end) or "% preamble"),
                    lines,
                    band or "DEVOPS",
                )
            )

    for idx_a, (start_i, explicit_end, kind, sym_name, sig_title, ev_band) in enumerate(anchors):
        next_start = anchors[idx_a + 1][0] if idx_a + 1 < len(anchors) else n
        if explicit_end >= 0:
            end_i = min(explicit_end, next_start - 1)
        else:
            end_i = next_start - 1
        if end_i < start_i:
            end_i = start_i
        # Trim trailing blank lines inside open-ended section spans
        while end_i > start_i and not lines[end_i].strip():
            end_i -= 1
        start_line = start_i + 1
        end_line = end_i + 1
        if events and start_line <= events[-1].end_line:
            continue
        first_body = _first_content_line(lines, start_i + 1, end_i + 1)
        full_sig = f"{sig_title} — {_strip_tex_braces(first_body)}" if (kind == "heading" and first_body) else sig_title
        events.append(
            _make_event(
                path,
                f"{path}::{unique(sym_name, start_line)}",
                kind,
                start_line,
                end_line,
                _clip(full_sig),
                lines,
                ev_band,
            )
        )
    return tuple(events)


# ------------------------------------------------------------------ 3. Whitepaper Text / PDF / Markdown (.wp.txt, .md)

_MD_HEAD_RX = re.compile(r"^(#{1,4})\s+(.+?)\s*#*\s*$")
_FENCE_RX = re.compile(r"^\s{0,3}(```|~~~)")
_PDF_NUM_HEAD_RX = re.compile(
    r"^(?:(?:Section|Appendix)\s+)?([0-9]{1,2}(?:\.[0-9]{1,2}){0,2}|[A-G])\.?\s+([A-Z][A-Za-z0-9 ,:/()'\"&\-]{2,88})$"
)
_PDF_NAMED_HEAD_RX = re.compile(
    r"^(Abstract|Introduction|Background|Motivation|Preliminaries|System\s+Model|Threat\s+Model|"
    r"Architecture|Protocol|Consensus|Security\s+Analysis|Evaluation|Benchmarks?|Performance|"
    r"Implementation|Related\s+Work|Limitations|Discussion|Future\s+Work|Conclusions?|References|"
    r"Bibliography|Acknowledgments?|Appendix(?:\s+[A-Z0-9:. ]*)?)\s*[:.]?$",
    re.IGNORECASE,
)
_FORMAL_STMT_RX = re.compile(
    r"^(Theorem|Lemma|Proposition|Corollary|Definition|Axiom|Invariant|Claim|Algorithm|Protocol|Attack|Proof)"
    r"(?:\s+([0-9]+(?:\.[0-9]+)*|[A-Z](?:\.[0-9]+)*))?"
    r"(?:\s*\(([^)]{1,60})\))?\s*[.:]\s*(.*)$"
)
_PAGE_SEP_RX = re.compile(r"^---\s*PAGE\s+\d+\s*---$")


def _looks_like_toc_or_sentence(title: str) -> bool:
    if "...." in title or ". . ." in title:
        return True
    if title.endswith(",") or title.endswith(";"):
        return True
    words = title.split()
    if len(words) > 12:
        return True
    # Reject bare dates/years like "2018 Bitcoin..."
    if words and re.fullmatch(r"\d{4}", words[0]):
        return True
    return False


def extract_whitepaper_skeleton(
    source: str,
    path: str,
    *,
    band: str | None = None,
) -> tuple[SkeletonEvent, ...]:
    """Universal whitepaper extractor for `.tex`, `.latex`, `.bib`, `.wp.txt`, and whitepaper `.md`."""
    suf = Path(path).suffix.lower()
    if suf in (".tex", ".latex"):
        return extract_latex_skeleton(source, path, band=band)
    if suf == ".bib":
        return extract_bibtex_skeleton(source, path, band=band)

    lines = split_source_lines(source)
    if not lines:
        return ()

    n = len(lines)
    unique = _unique_maker()
    in_fence = False
    is_md = suf in (".md", ".markdown")

    # Collect (line_idx, kind, sym_name, sig_title, ev_band)
    anchors: list[tuple[int, str, str, str, str]] = []

    for i, raw in enumerate(lines):
        if _FENCE_RX.match(raw):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        s = raw.strip()
        if not s or _PAGE_SEP_RX.match(s):
            continue

        # 1. Markdown headings
        if is_md:
            mm = _MD_HEAD_RX.match(s)
            if mm:
                hashes, title = mm.group(1), mm.group(2).strip()
                snippet = " ".join(lines[i + 1 : min(n, i + 6)])
                ev_band = band or infer_whitepaper_band("heading", title, snippet)
                anchors.append((i, "heading", f"sec.{_slugify(title, 'section')}", f"{hashes} {title}", ev_band))
                continue

        # 2. Formal statements (Theorem/Lemma/Definition/Algorithm/Protocol/Proof/Invariant/Attack)
        fm = _FORMAL_STMT_RX.match(s)
        if fm:
            stmt_type = fm.group(1).lower()
            stmt_num = (fm.group(2) or "").strip()
            stmt_paren = (fm.group(3) or "").strip()
            stmt_rest = (fm.group(4) or "").strip()
            # Filter false positives like "Protocol is designed..." without number/paren/colon
            if stmt_num or stmt_paren or s.startswith(f"{fm.group(1)}:") or s.startswith(f"{fm.group(1)}."):
                kind, default_band = _ENV_BAND_MAP.get(stmt_type, ("func", "MODEL"))
                if stmt_type == "attack":
                    kind, default_band = ("method", "UNIT")
                ev_band = band or default_band
                label = f"{stmt_type}_{stmt_num or _slugify(stmt_paren or stmt_rest, stmt_type)}"
                sig_head = f"{fm.group(1)} {stmt_num}".strip()
                if stmt_paren:
                    sig_head += f" ({stmt_paren})"
                if stmt_rest:
                    sig_head += f": {stmt_rest}"
                anchors.append((i, kind, label, sig_head, ev_band))
                continue

        if not is_md:
            # 3. Canonical standalone section names (Abstract, References, etc.)
            nm = _PDF_NAMED_HEAD_RX.match(s)
            if nm and len(s) <= 64:
                title = nm.group(1).strip()
                snippet = " ".join(lines[i + 1 : min(n, i + 6)])
                ev_band = band or infer_whitepaper_band("heading", title, snippet)
                anchors.append((i, "heading", f"sec.{_slugify(title)}", title, ev_band))
                continue

            # 4. Numbered PDF section headings (`1 Introduction`, `3.2 State Machine`)
            pm = _PDF_NUM_HEAD_RX.match(s)
            if pm:
                num_str, title = pm.group(1), pm.group(2).strip()
                # Require valid top-level number <= 25 or letter appendix, not TOC/sentence
                top_num = num_str.split(".")[0]
                valid_num = (top_num.isalpha() and len(top_num) == 1) or (top_num.isdigit() and 1 <= int(top_num) <= 25)
                if valid_num and not _looks_like_toc_or_sentence(title):
                    prev_blank_or_page = (i == 0) or (not lines[i - 1].strip()) or bool(_PAGE_SEP_RX.match(lines[i - 1].strip()))
                    # Avoid mid-paragraph wrapped lines starting with a small number
                    if prev_blank_or_page or "." in num_str or len(title.split()) <= 6:
                        snippet = " ".join(lines[i + 1 : min(n, i + 6)])
                        ev_band = band or infer_whitepaper_band("heading", title, snippet)
                        anchors.append((i, "heading", f"sec.{num_str}_{_slugify(title)}", f"{num_str} {title}", ev_band))
                        continue

    if not anchors:
        return (
            _make_event(
                path,
                f"{path}::document",
                "file",
                1,
                n,
                _clip(_first_content_line(lines, 0, n) or Path(path).name),
                lines,
                band or "DOMAIN",
            ),
        )

    events: list[SkeletonEvent] = []
    # Lead title/author header before first section/abstract
    if anchors[0][0] > 0:
        lead_end = anchors[0][0]
        first_txt = _first_content_line(lines, 0, lead_end)
        if first_txt:
            events.append(
                _make_event(
                    path,
                    f"{path}::header",
                    "doc",
                    1,
                    lead_end,
                    _clip(first_txt),
                    lines,
                    band or "DOMAIN",
                )
            )

    for idx_a, (start_i, kind, sym_name, sig_title, ev_band) in enumerate(anchors):
        next_start = anchors[idx_a + 1][0] if idx_a + 1 < len(anchors) else n
        end_i = max(start_i, next_start - 1)
        while end_i > start_i and not lines[end_i].strip():
            end_i -= 1
        start_line = start_i + 1
        end_line = end_i + 1
        if events and start_line <= events[-1].end_line:
            continue
        first_body = _first_content_line(lines, start_i + 1, end_i + 1)
        full_sig = f"{sig_title} — {first_body}" if (kind == "heading" and first_body) else sig_title
        events.append(
            _make_event(
                path,
                f"{path}::{unique(sym_name, start_line)}",
                kind,
                start_line,
                end_line,
                _clip(full_sig),
                lines,
                ev_band,
            )
        )
    return tuple(events)


# ------------------------------------------------------------------ 4. Corpus Grammar & Prime Analyzer

_CONCEPT_PRIMES: dict[str, re.Pattern[str]] = {
    "consensus_bft_pow_pos": re.compile(r"\b(?:proof[- ]of[- ]work|proof[- ]of[- ]stake|byzantine|nakamoto|bft|tendermint|hotstuff|pbft|finality)\b", re.I),
    "gas_fee_market": re.compile(r"\b(?:gas\s+price|gas\s+limit|base\s+fee|priority\s+fee|transaction\s+fee|fee\s+market|eip[- ]?1559)\b", re.I),
    "native_token_speculation": re.compile(r"\b(?:native\s+token|erc[- ]?20|staking\s+reward|block\s+reward|slashing|tokenomics|coin\s+supply|minting)\b", re.I),
    "turing_complete_vm": re.compile(r"\b(?:evm|turing[- ]complete|bytecode|opcode|solidity|virtual\s+machine|arbitrary\s+smart\s+contract)\b", re.I),
    "mev_frontrunning_attack": re.compile(r"\b(?:mev|front[- ]?run|sandwich\s+attack|reentrancy|flash\s+loan|miner\s+extractable|priority\s+gas\s+auction)\b", re.I),
    "cryptographic_primitives": re.compile(r"\b(?:sha[- ]?256|keccak|ed25519|ecdsa|merkle|zk[- ]?snark|zk[- ]?stark|bls|vrf|pedersen|hash\s+chain)\b", re.I),
    "oracle_external_price": re.compile(r"\b(?:oracle|price\s+feed|twap|medianizer|off[- ]chain\s+data|chainlink)\b", re.I),
    "nft_asset_representation": re.compile(r"\b(?:erc[- ]?721|erc[- ]?1155|non[- ]fungible|nft|token[- ]bound|provenance)\b", re.I),
    "escrow_atomic_swap": re.compile(r"\b(?:escrow|htlc|atomic\s+swap|hash\s+time[- ]?lock|collateral|receivable)\b", re.I),
    "no_chat_structured_mfd": re.compile(r"\b(?:missing\s+field\s+decline|no[- ]chat|required\s+field|condition\s+grade|photo_count|video_mp4)\b", re.I),
    "zero_pii_local_bookkeeping": re.compile(r"\b(?:zero[- ]pii|no\s+user\s+data|tax[- ]year\s+csv|barter\s+bookkeeping|fair\s+market\s+value)\b", re.I),
    "physical_retail_clearing_oracle": re.compile(r"\b(?:virtual\s+sku|compare_at_price|stockout\s+rate|clearing\s+price|physical\s+inventory|qr\s+code\s+tag)\b", re.I),
}

_CITATION_TARGETS: dict[str, re.Pattern[str]] = {
    "bitcoin": re.compile(r"\b(?:nakamoto|bitcoin)\b", re.I),
    "ethereum": re.compile(r"\b(?:buterin|ethereum|yellow\s+paper)\b", re.I),
    "pbft": re.compile(r"\b(?:castro|liskov|pbft)\b", re.I),
    "tendermint": re.compile(r"\b(?:tendermint|buchman|kwon)\b", re.I),
    "lightning": re.compile(r"\b(?:lightning\s+network|poon|dryja)\b", re.I),
    "zerocash": re.compile(r"\b(?:zerocash|zcash|ben[- ]sasson)\b", re.I),
    "uniswap": re.compile(r"\b(?:uniswap|constant\s+product)\b", re.I),
    "chainlink": re.compile(r"\b(?:chainlink|juels|nazarov)\b", re.I),
    "ipfs_filecoin": re.compile(r"\b(?:ipfs|filecoin|benet)\b", re.I),
    "hotstuff": re.compile(r"\b(?:hotstuff|yin\s+et\s+al)\b", re.I),
    "flashboys_mev": re.compile(r"\b(?:flash\s+boys|daian|mev)\b", re.I),
    "erc_standards": re.compile(r"\b(?:erc[- ]?20|erc[- ]?721|erc[- ]?1155|eip[- ]?1559|eip[- ]?712|erc[- ]?4337)\b", re.I),
}


def analyze_whitepaper_corpus(
    paths: Sequence[str | Path],
) -> dict[str, Any]:
    """Parse a corpus of whitepapers via Prism's Whitepaper Language and report:
      - per-paper & corpus-wide raw vs Prism skeleton compression ratios
      - 12-band SE EQ spectral distribution
      - recurring structural grammar primitives (`heading`, `theorem`/`class`, `algorithm`/`func`, `proof`/`method`, `const`, `imports`)
      - crypto concept prime prevalence & uncovered orthogonal gaps
      - cross-paper citation / lineage adjacency counts
    """
    per_paper: list[dict[str, Any]] = []
    band_raw_totals: Counter[str] = Counter()
    band_comp_totals: Counter[str] = Counter()
    kind_totals: Counter[str] = Counter()
    prime_doc_freq: Counter[str] = Counter()
    prime_hit_totals: Counter[str] = Counter()
    citation_in_degree: Counter[str] = Counter()
    total_raw_tok = 0
    total_comp_tok = 0
    total_events = 0

    for raw_p in paths:
        p = Path(raw_p)
        txt = read_text_file(p)
        evs = extract_whitepaper_skeleton(txt, str(p))
        compress_fn = get_core_extractor("compress")
        raw_tok = estimate_tokens(txt)
        if compress_fn is not None:
            comp = compress_fn(evs)
            comp_tok = comp.compressed_total_tokens
            per_band_raw = comp.per_band_raw
            per_band_comp = comp.per_band_compressed
        else:
            per_band_raw_c: Counter[str] = Counter()
            per_band_comp_c: Counter[str] = Counter()
            for ev in evs:
                per_band_raw_c[ev.band] += ev.raw_tokens
                per_band_comp_c[ev.band] += ev.stub_tokens
            comp_tok = sum(per_band_comp_c.values())
            per_band_raw = per_band_raw_c
            per_band_comp = per_band_comp_c
        ratio = round(raw_tok / max(1, comp_tok), 2)

        total_raw_tok += raw_tok
        total_comp_tok += comp_tok
        total_events += len(evs)

        for b, v in per_band_raw.items():
            band_raw_totals[b] += v
        for b, v in per_band_comp.items():
            band_comp_totals[b] += v
        for ev in evs:
            kind_totals[ev.kind] += 1

        paper_primes: list[str] = []
        for pname, rx in _CONCEPT_PRIMES.items():
            hits = len(rx.findall(txt))
            if hits > 0:
                prime_doc_freq[pname] += 1
                prime_hit_totals[pname] += hits
                paper_primes.append(pname)

        slug = p.name.replace(".wp.txt", "").replace(".tex", "").replace(".md", "")
        cites: list[str] = []
        for target, rx in _CITATION_TARGETS.items():
            if target not in slug.lower() and rx.search(txt):
                citation_in_degree[target] += 1
                cites.append(target)

        per_paper.append(
            {
                "paper": slug,
                "file": p.name,
                "events": len(evs),
                "raw_tokens": raw_tok,
                "compressed_tokens": comp_tok,
                "compression_ratio": ratio,
                "top_bands": sorted(per_band_raw.items(), key=lambda kv: -kv[1])[:3],
                "primes_count": len(paper_primes),
                "cites": cites,
            }
        )

    band_pct = {
        b: round(100.0 * band_raw_totals[b] / max(1, sum(band_raw_totals.values())), 2)
        for b in SE_BIN_KEYS
    }

    return {
        "papers_parsed": len(per_paper),
        "total_events": total_events,
        "total_raw_tokens": total_raw_tok,
        "total_compressed_tokens": total_comp_tok,
        "overall_compression_ratio": round(total_raw_tok / max(1, total_comp_tok), 2),
        "band_raw_tokens": {b: band_raw_totals[b] for b in SE_BIN_KEYS},
        "band_compressed_tokens": {b: band_comp_totals[b] for b in SE_BIN_KEYS},
        "band_share_pct": band_pct,
        "kind_counts": dict(kind_totals.most_common()),
        "concept_primes": {
            k: {
                "papers": prime_doc_freq[k],
                "pct_of_corpus": round(100.0 * prime_doc_freq[k] / max(1, len(per_paper)), 1),
                "total_mentions": prime_hit_totals[k],
            }
            for k in _CONCEPT_PRIMES
        },
        "citation_hubs": dict(citation_in_degree.most_common()),
        "per_paper": per_paper,
    }
