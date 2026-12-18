"""Zero-dependency Bash, test-runner, compiler, and diff log compressor.

Compresses verbose stdout/stderr (pytest dot-progress, passing test lists,
ANSI escapes, carriage-return bars, repeated compiler warnings, and verbose
git diff context) by 10x-40x while losslessly preserving every failure,
assertion diff, compiler error, sanitizer stack frame, and final summary.

A log still over budget is clipped in the middle. The lines that say what failed
are kept first, and the clip marker counts any that did not fit.

Usable both via the `prism_log` MCP tool and directly as a shell pipe:

    pytest -q 2>&1 | python3 -m prism.log_filter --max-tokens 1200
"""
from __future__ import annotations

import argparse
import re
import sys
from typing import Any

from prism._safe_io import _utf8_output, _utf8_stdio, ends_quietly
from prism.skeleton import estimate_tokens

__all__ = ["compress_log", "detect_log_kind", "main"]

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_PYTEST_DOTS_RE = re.compile(r"^[\.sxfEXF]+\s*(?:\[\s*\d+%\])?\s*$")
_PYTEST_PASS_LINE_RE = re.compile(r"^\S+::\S+\s+(?:PASSED|SKIPPED|XFAIL)\b")
_PYTEST_SUMMARY_RE = re.compile(
    r"^\s*=*\s*\d+\s+(?:passed|failed|error|skipped|xfailed|xpassed|deselected)\b",
    re.IGNORECASE,
)
_COMPILER_ERR_RE = re.compile(
    r"(?::\d+:\d+:\s*(?:fatal\s+error|error|warning|note):|"
    r"\b(?:UndefinedBehaviorSanitizer|AddressSanitizer|ThreadSanitizer|LeakSanitizer)\b|"
    r"^\s*SUMMARY:\s+\w+Sanitizer|\bundefined reference to\b|\bld:\s+error\b)",
    re.IGNORECASE,
)
_FAILURE_SIGNAL_RE = re.compile(
    r"(?:^\s*(?:FAILED|ERROR|E\s{2,}|AssertionError|Traceback \(most recent call last\):|"
    r"FAIL\b|CROSS_LIB_UB_FAIL|MISMATCH|runtime error:|SUMMARY:|===+ FAILURES ===+|"
    r"===+ ERRORS ===+|===+ short test summary info ===+)|"
    r"\b(?:\w*Exception|\w*Error|Traceback|Segmentation fault|Abort trap)\b)",
    re.IGNORECASE,
)
# The same from other tools and shells: "✕" is Jest's, "[-]" Pester's, "Line |" PowerShell 7's, "+ CategoryInfo" that of 5.1
_BEGINS_WITH_FAILURE_RE = re.compile(
    r"^\s*(?:[✕✗✘×✖❌]|\[-\]|●(?! Console)|not ok\b|\d+\) \S|fatal:|panic:|CONFLICT \(|Stack ?Trace:|\+ CategoryInfo |Line \|$|--> \S+:\d|"
    r"(?:[A-Z]:)?[^\s:()]+\.\w+(?::\d+(?::\d+)?|\(\d+(?:,\d+)*\)):\s)",  # pay.go:4:9: undefined: hours
    re.IGNORECASE,
)
_SAYS_FAILURE_RE = re.compile(  # in small letters, and each begins with one, which makes this fast
    r"failed[.!]?$|panicked at|exit(?:ed with)? (?:code|status) [1-9]|"
    r"is not recognized as|is not a git command|command not found|no such file or|permission denied|access is denied|"
    r"(?:cannot|could not|unable to) (?:find|open|access|stat|read|write|create|remove|load|connect|resolve)\b"
)
# Warning diagnostics (not arbitrary filenames/tests containing the substring "warning")
_WARNING_DIAG_RE = re.compile(
    r"^\s*(?:\d+:\d+\s+)?warning(?:\[[^\]]+\]|\s+[A-Z]+\d+)?\s*:|"
    r"^\s*\d+:\d+\s+warning\b|"
    r"(?::|\))\s*(?:\w*warning|warning(?:\s+[A-Z]+\d+)?)\s*:|"
    r"\[warning\]|^\s*(?:::|! |CMake )warning\b|"  # Maven, GitHub Actions, CMake
    r"(?<![\w./\\'-])(?-i:WARNING)(?![\w./\\'-])",  # the level in a log line
    re.IGNORECASE,
)
# Tests that passed, whatever their names say, and what CMake reports as it looks around
_PASSED_RE = re.compile(r"^\s*(?:[✔✓√]|\[\+\]|ok\s+\S|Passed \w|--- PASS)|(?:\.\.\. ok| PASSED(?: +\[ *\d+%\])?|\b0 failed)$|^-- (?!Configuring incomplete)")
_HARD_FAILURE_OVERRIDE_RE = re.compile(
    r"^\s*(?:FAILED|ERROR|FATAL|fatal)(?::|[ \t]\S)|^(?=.*\b0 failed$).*?\b[1-9]\d*\s+errors?\b"  # but not "ok 3 - finds 1 error"
)
# Stands below what it is about, which says nothing that could be found by itself
_BELOW_ITS_MESSAGE_RE = re.compile(r"    \+ CategoryInfo |Line \|$| *--> \S+:\d")
# Belongs to the failure above it, however it is indented: a stack frame, a place, or source code behind a "|"
_FRAME_RE = re.compile(r"^\s*(?:at |from |in |File \"|-->|❯|#\d+ |[+|^~]|= |\d+ +\|)|\.\w+(?::\d+|:line \d+|\(\d+\))")
# The lines that say what failed, as opposed to the detail around them.
_FAILED_LINE_RE = re.compile(
    r"^(?:--- )?(?:FAILED|FAIL|ERROR|FATAL|fatal)(?::|[ \t]\S)|"  # pytest's summary, unittest, Go, git, "ERROR: ..."
    r"^(?:[^\s:]|:(?!:))+::\S+[ \t]+(?:FAILED|ERROR)\b|"  # pytest -v test result lines
    r"^[\s=]*(?:\d+ \w+, )*[1-9]\d* (?:failed|errors?)\b|"  # pytest's final count
    r":\d+(?::\d+)?:\s*(?:fatal\s+)?error:|"  # compilers
    r"(?:\)| ): (?:fatal )?error [A-Z]+\d+:|"  # Microsoft's
    r"^\s*(?:\[-\]|[✕✗✘×✖]|not ok|Failed) \S|\bpanicked at\b|"  # Pester, Jest, TAP, dotnet test, Rust
    r"\b[1-9]\d* (?:failed|failing|failures?)\b|\b(?:[Ff]ailed|failures|fail)(?:[:=] *| )[1-9]"  # the count, wherever it stands
)
_PRECOMMIT_PASS_RE = re.compile(r"^.+\.{4,}(?:Passed|Skipped|\(no files to check\)Skipped)\s*$")
_GIT_PROGRESS_RE = re.compile(r"^(?:Enumerating|Counting|Compressing|Writing|Unpacking|Resolving)\s+(?:objects|deltas):")
# SPL `run-job` wrapper: banner lines, child output prefixed with "  | ", then a receipt path.
_SPL_BANNER_PREFIX = "=== [SPL-HOST v2 |"
_SPL_CHILD_RE = re.compile(r"^  \|(?: |$)")
_SPL_RECEIPT_PREFIX = "  Receipt: "


def _strip_ansi_and_cr(text: str) -> str:
    """Strip ANSI escape codes and collapse carriage-return overwrite animations."""
    cleaned = _ANSI_RE.sub("", text).replace("\r\n", "\n")
    out_lines: list[str] = []
    for raw_line in cleaned.split("\n"):
        if "\r" in raw_line:
            parts = [p for p in raw_line.split("\r") if p]
            out_lines.append(parts[-1] if parts else "")
        else:
            out_lines.append(raw_line)
    return "\n".join(out_lines)


def _spl_child_views(lines: list[str]) -> list[str] | None:
    """Return per-line classification views for SPL `run-job` output, else None.

    SPL prefixes every line of the sandboxed child's output with "  | ", which
    defeats the line-start-anchored classifiers. The prefix is only treated as
    a wrapper when the SPL-HOST banner is present, so ordinary logs that happen
    to contain leading pipes are left alone. Views are used for classification
    only; the original lines are what gets emitted.
    """
    if not any(ln.startswith(_SPL_BANNER_PREFIX) for ln in lines):
        return None
    return [ln[4:] if _SPL_CHILD_RE.match(ln) else ln for ln in lines]


def _is_spl_envelope_line(ln: str) -> bool:
    """SPL gate banners and the receipt path are verdict/provenance lines: always keep."""
    return ln.startswith(_SPL_BANNER_PREFIX) or ln.startswith(_SPL_RECEIPT_PREFIX)


def detect_log_kind(text: str) -> str:
    """Heuristically classify stdout/stderr as pytest, compiler, diff, or bash."""
    sample = text[:12_000]
    spl_views = _spl_child_views(sample.splitlines())
    if (
        "short test summary info" in sample
        or "=== FAILURES ===" in sample
        or re.search(r"\d+\s+passed\b.*\bin\s+\d+\.\d+s", sample)
        or _PYTEST_DOTS_RE.search(sample)
        or (spl_views is not None and any(_PYTEST_SUMMARY_RE.match(v) or _PYTEST_DOTS_RE.match(v) for v in spl_views))
    ):
        return "pytest"
    if (
        re.search(r"diff --git a/\S+ b/\S+", sample)
        and re.search(r"^@@\s+-\d+", sample, re.M)
    ):
        return "diff"
    if _COMPILER_ERR_RE.search(sample) or re.search(r"\b(clang\+\+|g\+\+|emcc|rustc|gcc)\b", sample):
        return "compiler"
    return "bash"


def _collapse_repeats(lines: list[str]) -> list[str]:
    """Collapse consecutive or repeated identical diagnostic lines with `[xN]`."""
    out: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        ln = lines[i]
        j = i + 1
        while j < n and lines[j] == ln:
            j += 1
        run = j - i
        if run >= 3:
            out.append(f"{ln}  [x{run}]")
        else:
            out.extend(lines[i:j])
        i = j
    return out


def _begins(line: str) -> list[str]:
    return re.sub(r"\d+", "0", line).split()[:2]


def _is_passed_line(line: str) -> bool:
    return bool(_PASSED_RE.search(line) and not _HARD_FAILURE_OVERRIDE_RE.search(line))


def _message_above(lines: list[str], i: int) -> int:
    """Where an error begins that has "+ CategoryInfo", "Line |" or "--> file:1:2" at `i`: what it says stands above that."""

    def over_the_code(below: int) -> int:
        top = below
        while top > 0 and lines[top - 1].startswith("+ "):
            top -= 1
        return top - 1 if 0 < top < below else top  # and "At build.ps1:4 char:1", in the language of Windows

    if "+ CategoryInfo " not in lines[i]:
        return i - 1 if i > 0 and lines[i - 1].strip() else i
    top = over_the_code(i)
    while top > 0 and lines[top - 1].strip() and not lines[top - 1].startswith("+ "):
        top -= 1
        # A long message is broken at the width of the window, so each line of it but the last is long
        if " : " in lines[top] or top == 0 or len(lines[top - 1]) < 60:
            break
    return over_the_code(top)  # for a syntax error the code stands above the message


def _about_failures(lines: list[str]) -> dict[int, int]:
    """The numbers of the lines that report a failure, with 0, and of those that belong to one, with 1: the values, the file and line."""
    found: dict[int, int] = {}
    above: list[tuple[int, int]] = []  # what this line stands under: indentation and number, each deeper than the one before
    block = -1  # how far the failure is indented that the last lines belong to
    taken = 0  # how many of them there are
    for i, ln in enumerate(lines):
        if not ln.strip():
            continue
        indent = len(ln) - len(ln.lstrip())
        while above and above[-1][0] >= indent:
            above.pop()
        small = ln.lower()
        failure = bool(
            _FAILURE_SIGNAL_RE.search(ln) or _FAILED_LINE_RE.search(ln)
            or (not _WARNING_DIAG_RE.search(ln) and (_BEGINS_WITH_FAILURE_RE.match(ln) or _SAYS_FAILURE_RE.search(small)))
        ) and not _is_passed_line(ln)
        top = _message_above(lines, i) if failure and _BELOW_ITS_MESSAGE_RE.match(ln) else i
        if failure and not _WARNING_DIAG_RE.match(lines[top]):  # that is Rust's, which looks like Ruff's error otherwise
            found.update(dict.fromkeys(range(top, i + 1), 0))
            if above and i - above[-1][1] < 60:  # the heading, such as the file name above ESLint's "2:12  error"
                found.setdefault(above[-1][1], 1)
            block = indent
            taken = 0
        # What belongs to it comes next: up to four lines, unless two begin alike, as "Copying file 7 of 60" does, and then
        # those that are indented deeper or name a place
        elif block >= 0 and taken < 40 and not _is_passed_line(ln) and (
            indent > block or _FRAME_RE.search(ln) or (taken < 4 and _begins(ln) != _begins("".join(lines[i + 1 : i + 2])))
        ):
            found[i] = 1
            taken += 1
        else:
            block = -1
        above.append((indent, i))
    return found


def _compress_pytest(lines: list[str]) -> tuple[list[str], int]:
    kept: list[str] = []
    dropped = 0
    in_failure_section = False
    # For SPL-wrapped output, classify on the unwrapped child line but emit the original.
    views = _spl_child_views(lines)
    about_failures = _about_failures(views if views is not None else lines)
    for idx, raw in enumerate(lines):
        if views is not None and _is_spl_envelope_line(raw):
            kept.append(raw)
            continue
        ln = views[idx] if views is not None else raw
        stripped = ln.strip()
        if not stripped:
            if in_failure_section and kept and kept[-1] != "":
                kept.append("")
            else:
                dropped += 1
            continue
        if re.match(r"^=+\s*(?:FAILURES|ERRORS|short test summary info)\s*=+$", stripped):
            in_failure_section = True
            kept.append(raw)
            continue
        if idx in about_failures:
            kept.append(raw)
            continue
        if _PYTEST_DOTS_RE.match(stripped) or _PYTEST_PASS_LINE_RE.match(stripped):
            dropped += 1
            continue
        if _PRECOMMIT_PASS_RE.match(stripped):
            dropped += 1
            continue
        if in_failure_section or _PYTEST_SUMMARY_RE.match(ln):
            kept.append(raw)
            continue
        # Preserve the last 5 non-empty lines so final status/exit context is never lost
        if idx >= len(lines) - 5:
            kept.append(raw)
        else:
            dropped += 1
    return _collapse_repeats(kept), dropped


def _compress_compiler(lines: list[str]) -> tuple[list[str], int]:
    kept: list[str] = []
    dropped = 0
    seen_warnings: dict[str, int] = {}
    keep_next = 0
    for idx, ln in enumerate(lines):
        stripped = ln.strip()
        if not stripped:
            dropped += 1
            continue
        if _COMPILER_ERR_RE.search(ln) or _FAILURE_SIGNAL_RE.search(ln) or _FAILED_LINE_RE.search(ln):
            if "warning:" in ln.lower() and "error:" not in ln.lower():
                seen_warnings[stripped] = seen_warnings.get(stripped, 0) + 1
                if seen_warnings[stripped] > 2:
                    dropped += 1
                    continue
            kept.append(ln)
            keep_next = 3  # keep caret/source context lines immediately following error/warning
            continue
        if keep_next > 0:
            kept.append(ln)
            keep_next -= 1
            continue
        if idx >= len(lines) - 6:
            kept.append(ln)
        else:
            dropped += 1
    extra = [f"# collapsed duplicate warning [x{cnt}]: {w[:120]}" for w, cnt in seen_warnings.items() if cnt > 2]
    if extra:
        kept.extend(extra[:10])
    return _collapse_repeats(kept), dropped


def _compress_diff(lines: list[str]) -> tuple[list[str], int]:
    kept: list[str] = []
    dropped = 0
    for ln in lines:
        if ln.startswith(("diff --git ", "--- ", "+++ ", "@@ ", "+", "-")) and not ln.startswith(("--- /dev/null",)):
            kept.append(ln)
        elif ln.startswith("--- /dev/null"):
            kept.append(ln)
        else:
            dropped += 1
    return kept, dropped


def _compress_bash(lines: list[str]) -> tuple[list[str], int]:
    kept: list[str] = []
    dropped = 0
    n = len(lines)
    about_failures = _about_failures(lines)
    for idx, ln in enumerate(lines):
        stripped = ln.strip()
        if not stripped:
            dropped += 1
            continue
        if idx in about_failures:
            kept.append(ln)
            continue
        if _GIT_PROGRESS_RE.match(stripped) or _PRECOMMIT_PASS_RE.match(stripped) or _PYTEST_DOTS_RE.match(stripped):
            dropped += 1
            continue
        # Keep head (first 12), tail (last 20), and every error/warning/summary line in between
        if (
            idx < 12
            or idx >= n - 20
            or _COMPILER_ERR_RE.search(ln)
            or _PYTEST_SUMMARY_RE.match(ln)
        ):
            kept.append(ln)
        else:
            dropped += 1
    return _collapse_repeats(kept), dropped


def _utf8_len(text: str) -> int:
    return len(text.encode("utf-8", "replace"))  # a byte that was not UTF-8 counts as one


def _truncate_utf8_right(text: str, max_bytes: int) -> str:
    if max_bytes <= 0:
        return ""
    raw = text.encode("utf-8", "replace")
    if len(raw) <= max_bytes:
        return text
    return text[: len(raw[:max_bytes].decode("utf-8", errors="ignore"))]


def _truncate_failure_line(line: str, max_bytes: int, match: re.Match[str]) -> str:
    """Truncate a failure line to at most ``max_bytes`` UTF-8 bytes while preserving the matched diagnostic."""
    if _utf8_len(line) <= max_bytes:
        return line
    if max_bytes <= 3:
        return "." * max(0, max_bytes)
    # If the matched diagnostic starts late (e.g. a very long compiler path before ":line:col: error:"),
    # anchor near the filename/diagnostic instead of dropping the error itself.
    if _utf8_len(line[: match.end()]) > max_bytes - 3 and match.start() > 0:
        prefix_budget = max(0, (max_bytes - 3) // 3)
        sep = max(line.rfind("/", 0, match.start()), line.rfind("\\", 0, match.start()))
        if sep >= 0 and _utf8_len(line[sep : match.start()]) <= prefix_budget:
            start = sep
        else:
            lead = line[: match.start()].encode("utf-8", "replace")
            tail_lead = lead[-prefix_budget:].decode("utf-8", errors="ignore") if prefix_budget else ""
            start = match.start() - len(tail_lead)
        trimmed = "..." + line[start:]
        if _utf8_len(trimmed) <= max_bytes:
            return trimmed
        return _truncate_utf8_right(trimmed, max_bytes - 3) + "..."
    return _truncate_utf8_right(line, max_bytes - 3) + "..."


def _clip_to_budget(lines: list[str], max_tokens: int, kind: str = "bash") -> tuple[str, bool]:
    text = "\n".join(lines)
    if estimate_tokens(text) <= max_tokens:
        return text, False
    failed_matches: list[tuple[int, re.Match[str]]] = []
    if kind != "diff":
        for i, ln in enumerate(lines):
            if _is_passed_line(ln):
                continue
            m = _FAILED_LINE_RE.search(ln)
            if m is not None:
                failed_matches.append((i, m))
    failed_indices = [i for i, _ in failed_matches]

    max_bytes = max_tokens * 4
    worst_note = f", {len(failed_matches)} of them failures," if failed_matches else ""
    worst_gap = f"... [prism_log clipped {len(lines)} middle line(s){worst_note} to fit {max_tokens} tok budget] ..."
    marker_reserve = _utf8_len(worst_gap) + 1
    content_budget = max(0, max_bytes - marker_reserve)
    kept: dict[int, str] = {}

    # What failed goes first, in at most half the room, so a clipped log never reads as a cleaner run
    # than it was. Bottom up, because the verdict is at the bottom, whatever was printed after it.
    room = content_budget // 2
    width = min(max(120, room // max(1, len(failed_matches)) - 5), max(40, room - 5))
    for i, m in reversed(failed_matches):
        ln = _truncate_failure_line(lines[i], width, m)
        need = _utf8_len(ln) + 5  # its newline, plus a "..." line when the lines before it are clipped
        if need <= room:
            kept[i] = ln
            room -= need

    # Then the other lines about it: those that say what it was before those that belong to them
    room = max(0, content_budget - sum(_utf8_len(ln) + 5 for ln in kept.values())) * 5 // 6
    about = _about_failures(lines) if kind != "diff" else {}
    ranked = sorted(about.keys() - kept.keys(), key=lambda i: (about[i], -i))
    failures = [i for i in ranked if about[i] == 0]
    if failures and not failed_matches and room >= 48 and min(_utf8_len(lines[i]) for i in failures) + 5 > room:
        kept[failures[0]] = _truncate_utf8_right(lines[failures[0]], room - 8) + "..."  # none fits, so the last one is cut
        room = 0
    for i in ranked:
        need = _utf8_len(lines[i]) + 5
        if need <= room:
            kept[i] = lines[i]
            room -= need

    # Then the head (errors start here) and the tail (final summary/verdict) under a strict byte cap
    room = max(0, content_budget - sum(_utf8_len(ln) + 5 for ln in kept.values()))
    head_budget = int(room * 0.55)
    tail_budget = room - head_budget
    head_end = 0
    for i, ln in enumerate(lines):
        if i not in kept:
            need = _utf8_len(ln) + 1
            if need > head_budget:
                break
            kept[i] = ln
            head_budget -= need
        head_end = i + 1
    for i in range(len(lines) - 1, head_end - 1, -1):
        if i not in kept:
            need = _utf8_len(lines[i]) + 1
            if need > tail_budget:
                break
            kept[i] = lines[i]
            tail_budget -= need

    lost = sum(i not in kept for i in failed_indices)
    note = f", {lost} of them failures," if lost else ""
    gap = f"... [prism_log clipped {len(lines) - len(kept)} middle line(s){note} to fit {max_tokens} tok budget] ..."
    parts: list[str] = []
    prev = -1
    for i in [*sorted(kept), len(lines)]:
        if i > prev + 1:
            parts.append(gap)
            gap = "..."
        if i < len(lines):
            parts.append(kept[i])
        prev = i
    return "\n".join(parts), True


def compress_log(
    text: str,
    *,
    kind: str = "auto",
    max_tokens: int = 1200,
) -> dict[str, Any]:
    """Compress test/compiler/diff/bash stdout+stderr while preserving all error signal."""
    if not isinstance(text, str):
        raise ValueError("'text' must be a string.")
    if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens < 64:
        raise ValueError("'max_tokens' must be an integer >= 64.")

    raw_tokens = estimate_tokens(text)
    cleaned = _strip_ansi_and_cr(text)
    lines = cleaned.splitlines()
    resolved_kind = detect_log_kind(cleaned) if kind == "auto" else kind
    if resolved_kind not in ("pytest", "compiler", "diff", "bash"):
        raise ValueError("'kind' must be one of: auto, pytest, compiler, diff, bash.")

    from prism.bio_primitives import score_diff_blast_radius, splice_interleaved_log

    spliced_tracks = 0
    blast_radius: dict[str, Any] | None = None

    if resolved_kind != "diff":
        sp = splice_interleaved_log(cleaned)
        if sp["spliced"]:
            spliced_tracks = int(sp["track_count"])
            lines = sp["rendered"].splitlines()

    if resolved_kind == "pytest":
        kept, dropped = _compress_pytest(lines)
    elif resolved_kind == "compiler":
        kept, dropped = _compress_compiler(lines)
    elif resolved_kind == "diff":
        kept, dropped = _compress_diff(lines)
        blast_radius = score_diff_blast_radius(cleaned)
        alerts = blast_radius.get("sickle_cell_alerts", [])
        if alerts:
            top_al = "; ".join(f"{a['file']}:{','.join(a['reasons'][:2])}" for a in alerts[:3])
            kept = [
                f"# @slot2_blast ({blast_radius['blast_risk']}): {len(alerts)} polarity flip(s) [{top_al}] | wobble={blast_radius['wobble_ratio_pct']}%",
                *kept,
            ]
    else:
        kept, dropped = _compress_bash(lines)

    compressed_text, clipped = _clip_to_budget(kept, max_tokens, resolved_kind)
    comp_tokens = estimate_tokens(compressed_text)
    ratio = round(raw_tokens / max(1, comp_tokens), 2) if raw_tokens else 1.0
    savings_pct = round(100.0 * (1.0 - comp_tokens / max(1, raw_tokens)), 1) if raw_tokens else 0.0
    out: dict[str, Any] = {
        "ok": True,
        "kind": resolved_kind,
        "raw_lines": len(cleaned.splitlines()),
        "kept_lines": len(kept),
        "dropped_lines": dropped,
        "raw_tokens": raw_tokens,
        "compressed_tokens": comp_tokens,
        "compression_ratio": ratio,
        "savings_pct": savings_pct,
        "clipped": clipped,
        "output": compressed_text,
    }
    if spliced_tracks > 0:
        out["spliced_tracks"] = spliced_tracks
    if blast_radius is not None:
        out["blast_radius"] = blast_radius
    return out


@ends_quietly
def main(argv: list[str] | None = None) -> int:
    _utf8_output()
    parser = argparse.ArgumentParser(
        prog="python3 -m prism.log_filter",
        description="Compress noisy pytest/compiler/bash stdout on a pipe before LLM ingestion.",
    )
    parser.add_argument("--kind", default="auto", choices=("auto", "pytest", "compiler", "diff", "bash"))
    parser.add_argument("--max-tokens", type=int, default=1200)
    parser.add_argument("--stats", action="store_true", help="Append compression ratio footer line.")
    args = parser.parse_args(argv)

    # A log need not be UTF-8. With the same handler on both ends, any other byte passes through unchanged.
    raw = _utf8_stdio(sys.stdin, "surrogateescape").read()
    _utf8_stdio(sys.stdout, "surrogateescape")
    res = compress_log(raw, kind=args.kind, max_tokens=args.max_tokens)
    if res["output"]:
        sys.stdout.write(res["output"] + "\n")
    if args.stats:
        sys.stdout.write(
            f"# prism_log ({res['kind']}): {res['raw_tokens']} -> {res['compressed_tokens']} tok "
            f"({res['compression_ratio']}x, {res['savings_pct']}% saved, dropped {res['dropped_lines']} lines)\n"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
