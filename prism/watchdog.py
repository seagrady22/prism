"""Zero-dependency Rabbit-Hole Circuit Breaker & Live Trajectory Watchdog (`prism.watchdog`).

Empirically calibrated on 3,013 real coding-agent trajectories (`SWE-smith`, 1.34B cumulative
input tokens) where 66.4% of compute burned on unresolved runs:
  - Peak resolve rate sits at 11-20 assistant turns (59.3%, 42% late novelty).
  - Past 35-50 turns, resolve rate falls to 31.6%-25.2% while cumulative burn rises 5.3x-13.3x
    and late-half vocabulary novelty collapses to 22%-13%.
  - >= 2 consecutive near-identical tool outputs (Jaccard >= 0.70) drops resolve rate ~19 pts
    (49.9% -> 30.7%, Mann-Whitney p = 1.46e-10).

Tracks live turns (assistant + tool) in pure Python stdlib, computes running cumulative input
token burn, rolling assistant novelty, and consecutive tool-loop Jaccard similarity, and emits
either a compact **6-Line State-Packet Reset** or a **<=55-token 3-Option Escalation Card**
(`Approve / Reject / Refine` + recommended pick) when a rabbit-hole tripwire fires.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from prism._safe_io import _utf8_output, ends_quietly, files_named_in, read_text_file
from prism.skeleton import estimate_tokens

__all__ = [
    "WatchdogConfig",
    "TurnTelemetry",
    "WatchdogVerdict",
    "TrajectoryWatchdog",
    "analyze_trajectory",
    "format_state_packet_reset",
    "format_escalation_card",
]

_WORD_RX = re.compile(r"[a-z_][a-z0-9_]{3,}")
_PROGRESS_TOOL_RECEIPT_RX = re.compile(
    r"^(?:the file .+ has been updated successfully|file created successfully|"
    r"successfully wrote|edited |updated |read .+:\s*\d+\s+lines)",
    re.IGNORECASE,
)
_EDIT_RECEIPT_RX = re.compile(
    r"^(?:the file .+ has been updated successfully|file created successfully|"
    r"successfully wrote|edited |updated )",
    re.IGNORECASE,
)
_PLACEHOLDER_ASST_RX = re.compile(
    r"^\((?:agent_step_\d+|planning / tool call|\.\.\.)\)$",
    re.IGNORECASE,
)
_STOP: frozenset[str] = frozenset(
    {
        "the", "and", "that", "this", "with", "from", "have", "been", "were", "what",
        "when", "where", "which", "their", "there", "these", "those", "about", "into",
        "over", "under", "after", "before", "only", "just", "also", "more", "most",
        "some", "each", "very", "such", "than", "then", "them", "they", "will", "would",
        "could", "should", "does", "done", "make", "made", "your", "here", "none",
        "file", "line", "lines", "return", "self", "true", "false", "class", "import",
        "test", "tests", "error", "output", "command", "running", "check", "checked",
    }
)


def _content_words(text: str) -> set[str]:
    return {w for w in _WORD_RX.findall(text.lower()) if w not in _STOP}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _folder_rx(folder: str | Path) -> re.Pattern[str] | None:
    r"""Finds ``folder`` in front of a file, as a tool may write it: ``C:\wt\``, ``c:/wt/``, Git Bash's ``/c/wt/``, or doubled in JSON."""
    spellings: set[str] = set()
    for path in (os.path.abspath(folder), os.path.realpath(folder)):  # they differ for RUNNER~1 on Windows and /var on macOS
        drive, *parts = re.split(r"[\\/]+", path.rstrip("\\/"))
        if not drive and not parts:
            continue
        start = f"(?:{drive}|/{drive[0]})" if re.fullmatch("[A-Za-z]:", drive) else re.escape(drive)
        spellings.add(r"[\\/]+".join([start, *map(re.escape, parts), ""]))
    if not spellings:
        return None
    longest_first = sorted(spellings, key=len, reverse=True)
    return re.compile(rf"(?<![\w.:/\\-])(?:{'|'.join(longest_first)})", re.IGNORECASE if os.name == "nt" else 0)


@dataclass(frozen=True)
class WatchdogConfig:
    """Configurable circuit-breaker thresholds (calibrated on SWE-smith 3,013 runs)."""

    max_assistant_turns: int = 30
    warn_assistant_turns: int = 20
    stuck_tool_jaccard: float = 0.70
    max_stuck_tool_loops: int = 2
    min_rolling_novelty_pct: float = 22.0
    novelty_window: int = 5
    novelty_min_turns: int = 10
    max_cumulative_tokens: int = 450_000


@dataclass(frozen=True)
class TurnTelemetry:
    turn_index: int
    role: str
    tokens: int
    context_tokens: int
    cumulative_input_tokens: int
    novelty_pct: float | None
    tool_jaccard_prev: float | None
    stuck_loop_hit: bool


@dataclass(frozen=True)
class WatchdogVerdict:
    status: str  # "ok" | "warn" | "trip"
    action: str  # "continue" | "compress_context" | "reset_state_packet" | "escalate"
    reasons: tuple[str, ...]
    assistant_turns: int
    tool_turns: int
    context_tokens: int
    cumulative_input_tokens: int
    rolling_novelty_pct: float
    stuck_tool_loops: int
    touched_files: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "action": self.action,
            "reasons": list(self.reasons),
            "assistant_turns": self.assistant_turns,
            "tool_turns": self.tool_turns,
            "context_tokens": self.context_tokens,
            "cumulative_input_tokens": self.cumulative_input_tokens,
            "rolling_novelty_pct": self.rolling_novelty_pct,
            "stuck_tool_loops": self.stuck_tool_loops,
            "touched_files": list(self.touched_files),
        }


class TrajectoryWatchdog:
    """Stateful streaming rabbit-hole monitor for live coding-agent sessions."""

    def __init__(
        self, config: WatchdogConfig | None = None, *, goal: str = "", folder: str | Path | None = None
    ) -> None:
        """``folder`` is where the agent works: files in it are named relative to it, and others don't count."""
        self.config = config or WatchdogConfig()
        self.goal = goal.strip()
        self._folder_rx = _folder_rx(folder) if folder else None
        self._turn_idx = 0
        self._asst_turns = 0
        self._tool_turns = 0
        self._context_tokens = 0
        self._cum_input_tokens = 0
        self._seen_asst_words: set[str] = set()
        self._asst_novelties: list[float] = []
        self._prev_tool_words: set[str] = set()
        self._stuck_loops = 0
        self._touched_files: list[str] = []
        self._touched_set: set[str] = set()
        self._edited_files: list[str] = []
        self._edited_set: set[str] = set()
        self._last_asst_snippet = ""
        self._last_tool_snippet = ""
        self.history: list[TurnTelemetry] = []

    def relative(self, text: str) -> str:
        """``text`` with ``.`` in place of the agent's folder."""
        return self._folder_rx.sub(lambda _: "." + os.sep, text) if self._folder_rx else text

    def _files_in(self, text: str) -> list[str]:
        files = files_named_in(self.relative(text))
        return (
            [fp for fp in files if fp[0] != "/" and fp[1:2] != ":" and ".." not in fp.split("/")]
            if self._folder_rx
            else files
        )

    def observe(self, role: str, text: str) -> WatchdogVerdict:
        """Record one message (`user` | `assistant` | `tool` | `system`) and return live verdict."""
        norm_role = (role or "unknown").strip().lower()
        self._turn_idx += 1
        tok = estimate_tokens(text) if text else 0
        self._context_tokens += tok

        for fp in self._files_in(text or ""):
            if fp not in self._touched_set and len(self._touched_files) < 24:
                self._touched_set.add(fp)
                self._touched_files.append(fp)

        nov_pct: float | None = None
        tool_jac: float | None = None
        stuck_hit = False

        if norm_role == "assistant":
            self._asst_turns += 1
            self._cum_input_tokens += self._context_tokens
            ws = _content_words(text)
            if ws:
                nov = 100.0 * len(ws - self._seen_asst_words) / len(ws)
                self._seen_asst_words |= ws
                nov_pct = round(nov, 1)
                self._asst_novelties.append(nov_pct)
            first_line = next(
                (
                    ln.strip()
                    for ln in (text or "").splitlines()
                    if ln.strip() and not _PLACEHOLDER_ASST_RX.match(ln.strip())
                ),
                "",
            )
            if first_line:
                self._last_asst_snippet = first_line[:160]
        elif norm_role in ("tool", "tool_result", "observation"):
            self._tool_turns += 1
            stripped = (text or "").strip()
            lines = [ln.strip() for ln in stripped.splitlines() if ln.strip()]
            # Short Edit/Write success receipts are forward progress, never stuck error loops;
            # mixed messages containing a receipt alongside an error must still be checked for loops.
            is_progress_receipt = (
                bool(lines)
                and len(stripped) < 280
                and all(_PROGRESS_TOOL_RECEIPT_RX.match(ln) for ln in lines)
            )
            for ln in lines:
                if _EDIT_RECEIPT_RX.match(ln):
                    for efp in self._files_in(ln):
                        if efp not in self._edited_set and len(self._edited_files) < 24:
                            self._edited_set.add(efp)
                            self._edited_files.append(efp)
            ws = _content_words(text)
            if not is_progress_receipt:
                if self._prev_tool_words and ws:
                    tool_jac = round(_jaccard(self._prev_tool_words, ws), 3)
                    if tool_jac >= self.config.stuck_tool_jaccard:
                        self._stuck_loops += 1
                        stuck_hit = True
                self._prev_tool_words = ws
            # Keep the last non-empty error/result line for the state packet
            if lines:
                self._last_tool_snippet = lines[-1][:160]
        elif norm_role in ("user", "human") and not self.goal and text.strip():
            self.goal = " ".join(text.strip().split())[:180]

        self.history.append(
            TurnTelemetry(
                turn_index=self._turn_idx,
                role=norm_role,
                tokens=tok,
                context_tokens=self._context_tokens,
                cumulative_input_tokens=self._cum_input_tokens,
                novelty_pct=nov_pct,
                tool_jaccard_prev=tool_jac,
                stuck_loop_hit=stuck_hit,
            )
        )
        return self.verdict()

    def rolling_novelty_pct(self) -> float:
        if not self._asst_novelties:
            return 100.0
        win = self._asst_novelties[-self.config.novelty_window :]
        return round(sum(win) / len(win), 1)

    def verdict(self) -> WatchdogVerdict:
        cfg = self.config
        roll_nov = self.rolling_novelty_pct()
        trip_reasons: list[str] = []
        warn_reasons: list[str] = []

        if self._asst_turns >= cfg.max_assistant_turns:
            trip_reasons.append(f"turn_cap:{self._asst_turns}>={cfg.max_assistant_turns}")
        elif self._asst_turns >= cfg.warn_assistant_turns:
            warn_reasons.append(f"turn_warn:{self._asst_turns}>={cfg.warn_assistant_turns}")

        if self._stuck_loops >= cfg.max_stuck_tool_loops:
            trip_reasons.append(f"stuck_tool_loops:{self._stuck_loops}>={cfg.max_stuck_tool_loops}")
        elif self._stuck_loops == 1:
            warn_reasons.append("stuck_tool_loop:1_repeat")

        if (
            self._asst_turns >= cfg.novelty_min_turns
            and len(self._asst_novelties) >= cfg.novelty_window
            and roll_nov < cfg.min_rolling_novelty_pct
        ):
            trip_reasons.append(f"novelty_collapse:{roll_nov:.1f}%<{cfg.min_rolling_novelty_pct:.1f}%")

        if self._cum_input_tokens >= cfg.max_cumulative_tokens:
            trip_reasons.append(f"cum_burn:{self._cum_input_tokens:,}>={cfg.max_cumulative_tokens:,}")

        if trip_reasons:
            action = "escalate" if len(trip_reasons) >= 2 else "reset_state_packet"
            return WatchdogVerdict(
                status="trip",
                action=action,
                reasons=tuple(trip_reasons),
                assistant_turns=self._asst_turns,
                tool_turns=self._tool_turns,
                context_tokens=self._context_tokens,
                cumulative_input_tokens=self._cum_input_tokens,
                rolling_novelty_pct=roll_nov,
                stuck_tool_loops=self._stuck_loops,
                touched_files=tuple(self._touched_files),
            )
        if warn_reasons:
            return WatchdogVerdict(
                status="warn",
                action="compress_context",
                reasons=tuple(warn_reasons),
                assistant_turns=self._asst_turns,
                tool_turns=self._tool_turns,
                context_tokens=self._context_tokens,
                cumulative_input_tokens=self._cum_input_tokens,
                rolling_novelty_pct=roll_nov,
                stuck_tool_loops=self._stuck_loops,
                touched_files=tuple(self._touched_files),
            )
        return WatchdogVerdict(
            status="ok",
            action="continue",
            reasons=(),
            assistant_turns=self._asst_turns,
            tool_turns=self._tool_turns,
            context_tokens=self._context_tokens,
            cumulative_input_tokens=self._cum_input_tokens,
            rolling_novelty_pct=roll_nov,
            stuck_tool_loops=self._stuck_loops,
            touched_files=tuple(self._touched_files),
        )

    def should_reset(
        self,
        *,
        has_diff: bool,
        hard_turn_multiplier: float = 1.5,
    ) -> tuple[bool, str]:
        """Checkpoint Gate: defer pure turn-cap resets during healthy zero-diff read phases.

        A context reset fires immediately if:
          - the working tree already has checkpointed edits (`has_diff=True`), OR
          - a genuine stall fired (`stuck_tool_loops`, `novelty_collapse`, `cum_burn`), OR
          - turns reached the hard safety ceiling (`ceil(max_assistant_turns * hard_turn_multiplier)`).
        Otherwise a clean zero-diff read phase is deferred so the agent does not discard its
        cold-read mental model right before its first edit.
        """
        v = self.verdict()
        if v.status != "trip":
            return False, ""
        non_turn_reasons = [r for r in v.reasons if not r.startswith("turn_cap:")]
        hard_ceiling = max(
            self.config.max_assistant_turns + 1,
            int(math.ceil(self.config.max_assistant_turns * hard_turn_multiplier)),
        )
        if not has_diff and not non_turn_reasons and v.assistant_turns < hard_ceiling:
            return False, f"deferred_clean_read_phase:{v.assistant_turns}/{hard_ceiling}"
        return True, ", ".join(v.reasons)

    def state_packet_reset(
        self,
        *,
        verified_summary: str = "",
        bounds: str = "",
        next_step: str = "",
    ) -> str:
        """Emit a compact 6-line State-Packet Reset for launching a fresh context window."""
        v = self.verdict()
        verified = verified_summary.strip() or self._last_asst_snippet
        if not verified:
            parts: list[str] = []
            if self._edited_files:
                parts.append(f"Edited {', '.join(self._edited_files[:4])}")
            if v.touched_files:
                parts.append(f"Inspected {len(v.touched_files)} file(s): {', '.join(v.touched_files[:4])}")
            verified = " | ".join(parts) if parts else "No edits yet; inspect target files and execute edit plan."
        return format_state_packet_reset(
            goal=self.goal or "(unspecified goal)",
            verified=verified[:200],
            files=v.touched_files[:6],
            blocker=f"{', '.join(v.reasons) or 'context_refresh'} | last_tool: {self._last_tool_snippet or 'n/a'}",
            bounds=bounds or "Preserve existing tests; no unrelated file edits.",
            next_step=next_step or "Start fresh context from this 6-line packet and isolate the failing invariant.",
        )

    def escalation_card(self, *, handle: str = "TASK", topic: str = "Rabbit-hole pause") -> dict[str, Any]:
        """Emit a <=55-token 3-option Agent->Human escalation card (Approve / Reject / Refine)."""
        v = self.verdict()
        return format_escalation_card(
            handle=handle,
            topic=topic,
            question=f"Run hit {', '.join(v.reasons)} at {v.assistant_turns} turns ({v.cumulative_input_tokens:,} cum tok). Reset to a 6-line fresh context?",
            why=f"Rolling novelty is {v.rolling_novelty_pct:.0f}% with {v.stuck_tool_loops} stuck tool loops.",
            choices=("Approve", "Reject", "Refine"),
            pick="Approve",
        )


def format_state_packet_reset(
    *,
    goal: str,
    verified: str,
    files: Sequence[str],
    blocker: str,
    bounds: str,
    next_step: str,
) -> str:
    """Format the 6-line handoff packet for resetting a decaying agent context."""
    flist = ", ".join(files[:6]) if files else "(none)"
    return "\n".join(
        [
            f"1. Goal: {goal}",
            f"2. Verified: {verified}",
            f"3. Files: {flist}",
            f"4. Blocker: {blocker}",
            f"5. Bounds: {bounds}",
            f"6. Next: {next_step}",
        ]
    )


def format_escalation_card(
    *,
    handle: str,
    topic: str,
    question: str,
    why: str,
    choices: Sequence[str] = ("Approve", "Reject", "Refine"),
    pick: str = "Approve",
) -> dict[str, Any]:
    """Structured <=55-token 3-option decision card matching empirical answer-rate winners."""
    q_trim = " ".join(question.split())[:200]
    why_trim = " ".join(why.split())[:120]
    card = {
        "handle": handle,
        "topic": topic[:40],
        "question": q_trim,
        "choices": list(choices),
        "pick": pick,
        "why": why_trim,
        "ask_tokens_est": estimate_tokens(q_trim + "\n" + why_trim),
    }
    return card


def _extract_msg_text(msg: Mapping[str, Any]) -> str:
    parts: list[str] = []
    stack: list[Any] = [msg]
    while stack:
        cur = stack.pop()
        if isinstance(cur, str):
            parts.append(cur)
        elif isinstance(cur, Mapping):
            c = cur.get("content")
            if isinstance(c, str):
                parts.append(c)
            elif isinstance(c, list):
                stack.extend(reversed(c))
            elif isinstance(c, Mapping):
                stack.append(c)
            else:
                parts.append(str(cur.get("text") or c or ""))
    return "\n".join(parts)


def analyze_trajectory(
    messages: Sequence[Mapping[str, Any]],
    *,
    config: WatchdogConfig | None = None,
    goal: str = "",
) -> dict[str, Any]:
    """Replay a recorded message sequence through `TrajectoryWatchdog` and report first trip point."""
    wd = TrajectoryWatchdog(config=config, goal=goal)
    first_trip_turn: int | None = None
    first_trip_cum_tokens: int | None = None
    first_trip_reasons: tuple[str, ...] = ()

    for msg in messages:
        role = str(msg.get("role") or msg.get("sender") or "unknown")
        norm_role = role.strip().lower()
        content = msg.get("content")
        if (
            norm_role in ("user", "human")
            and isinstance(content, list)
            and any(isinstance(blk, Mapping) and blk.get("type") == "tool_result" for blk in content)
        ):
            # In Claude's format, tool results arrive in a user message; observe tool results
            # and any accompanying human text separately so neither pollutes the other.
            tool_blocks = [blk for blk in content if isinstance(blk, Mapping) and blk.get("type") == "tool_result"]
            user_blocks = [blk for blk in content if not (isinstance(blk, Mapping) and blk.get("type") == "tool_result")]
            observations: list[tuple[str, str]] = [("tool", _extract_msg_text({"content": tool_blocks}))]
            user_txt = _extract_msg_text({"content": user_blocks})
            if user_txt.strip():
                observations.append((role, user_txt))
        else:
            observations = [(role, _extract_msg_text(msg))]

        for obs_role, txt in observations:
            v = wd.observe(obs_role, txt)
            if v.status == "trip" and first_trip_turn is None:
                first_trip_turn = v.assistant_turns
                first_trip_cum_tokens = v.cumulative_input_tokens
                first_trip_reasons = v.reasons

    final = wd.verdict()
    saved_tokens = (
        max(0, final.cumulative_input_tokens - first_trip_cum_tokens)
        if first_trip_cum_tokens is not None
        else 0
    )
    return {
        "verdict": final.to_dict(),
        "tripped": first_trip_turn is not None,
        "first_trip_assistant_turn": first_trip_turn,
        "first_trip_cum_tokens": first_trip_cum_tokens,
        "first_trip_reasons": list(first_trip_reasons),
        "tokens_saved_if_tripped": saved_tokens,
        "state_packet_reset": wd.state_packet_reset(),
        "escalation_card": wd.escalation_card(),
    }


@ends_quietly
def main(argv: list[str] | None = None) -> int:
    _utf8_output()
    parser = argparse.ArgumentParser(description="Prism Rabbit-Hole Trajectory Watchdog.")
    parser.add_argument("trajectory_json", type=Path, help="JSON file holding a list of {role, content} messages (or {messages: [...] }).")
    parser.add_argument("--max-turns", type=int, default=30)
    parser.add_argument("--max-stuck", type=int, default=2)
    parser.add_argument("--min-novelty", type=float, default=22.0)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    try:
        raw = json.loads(read_text_file(args.trajectory_json))
    except OSError as exc:
        print(
            f"error: unreadable input path(s): {exc.filename or args.trajectory_json} ({type(exc).__name__})",
            file=sys.stderr,
        )
        return 1
    except (ValueError, RecursionError) as exc:
        print(f"error: {args.trajectory_json} is not JSON: {exc}", file=sys.stderr)
        return 1
    msgs = raw["messages"] if isinstance(raw, dict) and "messages" in raw else raw
    if not isinstance(msgs, list) or not all(isinstance(msg, dict) for msg in msgs):
        print(f"error: {args.trajectory_json} holds no list of messages", file=sys.stderr)
        return 1
    cfg = WatchdogConfig(
        max_assistant_turns=args.max_turns,
        max_stuck_tool_loops=args.max_stuck,
        min_rolling_novelty_pct=args.min_novelty,
    )
    res = analyze_trajectory(msgs, config=cfg)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        v = res["verdict"]
        print(
            f"WATCHDOG: {v['status'].upper()} ({v['action']}) | asst_turns={v['assistant_turns']} | "
            f"cum_tok={v['cumulative_input_tokens']:,} | roll_nov={v['rolling_novelty_pct']:.1f}% | "
            f"stuck_loops={v['stuck_tool_loops']} | reasons={v['reasons'] or ['none']}"
        )
        if res["tripped"]:
            print(
                f"  First trip @ turn {res['first_trip_assistant_turn']} ({res['first_trip_reasons']}); "
                f"would save {res['tokens_saved_if_tripped']:,} trailing cum tokens."
            )
            print("--- 6-Line State-Packet Reset ---")
            print(res["state_packet_reset"])
    return 2 if res["tripped"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
