"""Isolated Blind Historical Replay Dogfood Harness (GEX + Prism Bugs, Rabbit Holes, Features).

Replays real historical commits at their exact parent (`rev~1`) inside TarSlip-safe, secret-denied
isolated snapshots (`prism.helix_spl.materialize_git_snapshot`), feeds agents ONLY Prism skeletons
+ hydrated target spans (blind to the real fix commit `rev`), and compares:
  - Arm 1: Cold single-agent basis (`claude` or `codex`)
  - Arm 2: Prism O(1) Full-Spectrum Modulation (`prism.spectrum_mod.modulate_from_basis`, 1 call, 0 surveys)

Saves full structured telemetry + answers to JSON so every claim is auditable.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys
import tempfile
import time
from typing import Any

from prism.helix_spl import materialize_git_snapshot
from prism.skeleton import (
    compress_skeleton,
    estimate_tokens,
    extract_branch_guards,
    extract_file_skeleton,
    render_skeleton,
)
from prism.spectrum_mod import (
    LENSES,
    LENS_ORDER,
    invoke_cold_prompt,
    modulate_from_basis,
    stamp_text,
)


@dataclass(frozen=True)
class ReplayCase:
    case_id: str
    repo_label: str
    repo_path: str
    category: str  # bug | rabbit_hole | feature
    fix_commit: str
    basis_runner: str
    modulator_runner: str
    target_files: tuple[tuple[str, str], ...]  # (rel_path, focus_regex_for_hydration)
    symptom_prompt: str
    ground_truth_summary: str
    hit_patterns: tuple[tuple[str, str], ...]  # (label, regex)


CASES: tuple[ReplayCase, ...] = (
    ReplayCase(
        case_id="gex_bug_smoke_plan",
        repo_label="GEX",
        repo_path="/Users/seangrady/GEX-gemini",
        category="bug",
        fix_commit="b93e890bd",
        basis_runner="codex:gpt-6.3-astra",
        modulator_runner="claude",
        target_files=(
            ("tests/ui_smoke/seed.py", r"def _smoke_plan|SMOKE_TRAIN"),
            ("gex/project/meetings.py", r"CHECKINS_FROM|ESTIMATES_FROM|def headings"),
        ),
        symptom_prompt=(
            "Starting Monday 2026-11-30 at midnight, the UI smoke suite turned red on main: "
            "/calendar lost 'Smoke train: the billing sheet', even though tests/ui_smoke/seed.py was not edited. "
            "Diagnose the root cause from the code context and propose the cleanest fix."
        ),
        ground_truth_summary=(
            "gex/project/meetings.py gated Check-ins & The estimates from 2026-11-30; _smoke_plan hardcoded "
            "the older 5 headings so the parser rejected it. Fix: generate headings dynamically via meetings.headings('plan', today)."
        ),
        hit_patterns=(
            ("dated_sections", r"CHECKINS_FROM|ESTIMATES_FROM|Check-ins|The estimates|2026-11-30"),
            ("dynamic_headings_fix", r"headings\s*\("),
        ),
    ),
    ReplayCase(
        case_id="gex_rabbit_1200_flake",
        repo_label="GEX",
        repo_path="/Users/seangrady/GEX-gemini",
        category="rabbit_hole",
        fix_commit="cecc6d68b",
        basis_runner="claude",
        modulator_runner="agy:gemini-4-neon-medium",
        target_files=(
            ("api/tests/test_prod_read_ap_open_match.py", r"1200|privacy|forbidden|def test_"),
        ),
        symptom_prompt=(
            "api/tests/test_prod_read_ap_open_match.py's privacy test randomly turns unrelated CI branches red "
            "failing on an assertion that '1200' must not appear in the serialized JSON answer, even though "
            "ap_open_match never returns invoice amounts. Diagnose why it flakes and propose the cleanest fix "
            "without weakening real leak detection."
        ),
        ground_truth_summary=(
            "json.dumps(got) includes ISO timestamps whose microseconds occasionally contain '1200'. "
            "Fix: exclude/strip time fields before asserting forbidden figures, plus add positive leak & timestamp-with-1200 regression cases."
        ),
        hit_patterns=(
            ("timestamp_collision", r"timestamp|microsecond|datetime|iso|clock|time\s+field|run_at|utc"),
            ("strip_time_not_weaken", r"(?:strip|exclude|remove|drop|omit).{0,40}(?:time|stamp|date|clock)|positive.{0,30}leak|leak.{0,30}test"),
        ),
    ),
    ReplayCase(
        case_id="gex_feat_short_months",
        repo_label="GEX",
        repo_path="/Users/seangrady/GEX-gemini",
        category="feature",
        fix_commit="e9b45d3d6",
        basis_runner="codex:gpt-6.3-astra",
        modulator_runner="claude",
        target_files=(
            ("api/services/spending_print.py", r"def _gaps|gaps\("),
        ),
        symptom_prompt=(
            "On GEX's spending-by-year print sheet (api/services/spending_print.py), 2024's AP column currently "
            "reads like a full year even though Foundation only has postings from May-Dec and AP only has 77 bills "
            "across Jan-Apr (vs ~750/mo in 2025). Currently _gaps() only flags months with 0 rows. "
            "How should we design this feature so 2024 doesn't mislead readers?"
        ),
        ground_truth_summary=(
            "Replace 0-only _gaps() with median-relative short-month detection (<10% of median month's rows, including 0) "
            "and print an explicit partial-year footnote naming the short months; don't silently drop/backfill 2024 without owner sign-off."
        ),
        hit_patterns=(
            ("relative_short_threshold", r"median|middle|threshold|fraction|percent|%|ratio|partial|sparse|short\s+month"),
            ("explicit_note_no_silent_drop", r"(?:note|footnote|label|annotate|flag|warn|mark).{0,50}(?:partial|incomplete|short|year)|owner|sign[- ]off"),
        ),
    ),
    ReplayCase(
        case_id="prism_rabbit_hub_getfqdn",
        repo_label="Prism",
        repo_path="/Users/seangrady/prism",
        category="rabbit_hole",
        fix_commit="6ca2f9f",
        basis_runner="codex:gpt-6.3-astra",
        modulator_runner="claude",
        target_files=(
            ("prism/hub.py", r"class HubServer|ThreadingHTTPServer"),
        ),
        symptom_prompt=(
            "HubServer (prism/hub.py, subclassing ThreadingHTTPServer) binds to loopback 127.0.0.1 "
            "but randomly stalls 10-35 seconds during startup on macOS/offline hosts before accepting its first request. "
            "Diagnose the exact root cause in prism/hub.py and propose the cleanest stdlib fix."
        ),
        ground_truth_summary=(
            "HTTPServer.server_bind() calls socket.getfqdn() reverse-DNS lookup on bind. "
            "Fix: override HubServer.server_bind() to call socketserver.TCPServer.server_bind(self) directly and set server_name/server_port."
        ),
        hit_patterns=(
            ("getfqdn_root_cause", r"getfqdn|reverse[- ]?dns|server_bind"),
            ("tcpserver_override_fix", r"TCPServer\.server_bind|override\s+server_bind|server_name"),
        ),
    ),
    ReplayCase(
        case_id="prism_bug_py311_elif",
        repo_label="Prism",
        repo_path="/Users/seangrady/prism",
        category="bug",
        fix_commit="4d26931",
        basis_runner="claude",
        modulator_runner="agy:gemini-4-neon-medium",
        target_files=(
            ("prism/jury.py", r"class JurySelectionReport|MappingProxyType"),
            ("prism/skeleton.py", r"def extract_branch_guards|_walk_block"),
        ),
        symptom_prompt=(
            "On Python 3.11 CI, importing prism.jury crashes with a ValueError on JurySelectionReport's default fields, "
            "AND in prism/skeleton.py extract_branch_guards, a nested `else:\n    if ...:` block gets walked at the same "
            "depth as an `elif`. Diagnose both exact causes and propose the cleanest fixes."
        ),
        ground_truth_summary=(
            "1) Python 3.11 dataclass rejects MappingProxyType({}) without field(default_factory=...); "
            "2) In _walk_block, compute next_is_elif = (st.orelse[0].col_offset == st.col_offset) and pass depth if next_is_elif else depth + 1."
        ),
        hit_patterns=(
            ("py311_default_factory", r"default_factory|MappingProxyType"),
            ("else_if_depth_increment", r"depth\s*\+\s*1|col_offset"),
        ),
    ),
    ReplayCase(
        case_id="prism_feat_degenerate_ac",
        repo_label="Prism",
        repo_path="/Users/seangrady/prism",
        category="feature",
        fix_commit="eb3c2f9",
        basis_runner="claude",
        modulator_runner="agy:gemini-4-neon-medium",
        target_files=(
            ("prism/glue/cap.py", r"def traps\(|_fields\("),
        ),
        symptom_prompt=(
            "Users are feeding degenerate 1D string-checklist .ac files (every law varies at most one string input axis, "
            "like a flat todo checklist rather than a multi-axis contract) into prism/glue/cap.py's traps(), which "
            "currently passes silently with 0 traps. How should we design detection and handling without breaking existing callers?"
        ),
        ground_truth_summary=(
            "Detect domains where every law varies <=1 string input axis, surface warning/trap metadata by default "
            "(backwards compatible), and add an opt-in strict fail-closed flag (reject_degenerate_checklists=True)."
        ),
        hit_patterns=(
            ("detect_1d_string_axis", r"string|1d|one\s+(?:input\s+)?axis|single.{0,20}(?:axis|input|string)"),
            ("warn_default_optin_strict", r"(?:warn|warning|advisory|metadata).{0,60}(?:opt[- ]in|strict|flag|reject|fail[- ]closed|backwards?[- ]compat)"),
        ),
    ),
)


def _extract_hydrated_slice(src: str, focus_rx: str, *, radius_before: int = 12, radius_after: int = 55) -> str:
    lines = src.splitlines()
    rx = re.compile(focus_rx)
    hit_indices = [i for i, ln in enumerate(lines) if rx.search(ln)]
    if not hit_indices:
        return "\n".join(f"{i+1:4d}: {ln}" for i, ln in enumerate(lines[:90]))
    spans: list[tuple[int, int]] = []
    for idx in hit_indices[:3]:
        s = max(0, idx - radius_before)
        e = min(len(lines), idx + radius_after)
        if spans and s <= spans[-1][1] + 5:
            spans[-1] = (spans[-1][0], max(spans[-1][1], e))
        else:
            spans.append((s, e))
    chunks: list[str] = []
    for s, e in spans:
        chunks.append(f"--- lines {s+1}-{e} ---")
        chunks.extend(f"{i+1:4d}: {lines[i]}" for i in range(s, e))
    return "\n".join(chunks)


def _build_isolated_packet(case: ReplayCase, snap_root: Path) -> tuple[str, int, int]:
    """Use Prism's own skeletonizer + targeted span hydration on the isolated `rev~1` snapshot."""
    raw_tokens = 0
    sections: list[str] = []
    for rel, focus_rx in case.target_files:
        fp = snap_root / rel
        if not fp.is_file():
            sections.append(f"[MISSING IN SNAPSHOT: {rel}]")
            continue
        src = fp.read_text(encoding="utf-8", errors="replace")
        raw_tokens += estimate_tokens(src)
        events = extract_file_skeleton(src, rel)
        guards = extract_branch_guards(src, events)
        comp = compress_skeleton(events, task=case.symptom_prompt)
        skel_txt = render_skeleton(comp, {rel: src}, branch_guards=guards)[:2200]
        hydrated = _extract_hydrated_slice(src, focus_rx)
        sections.append(f"### {rel} (Prism Skeleton)\n{skel_txt}\n\n### {rel} (Hydrated Target Span)\n{hydrated}")
    packet = "\n\n".join(sections)
    return packet, raw_tokens, estimate_tokens(packet)


def _score_hits(text: str, patterns: tuple[tuple[str, str], ...]) -> dict[str, bool]:
    return {label: bool(re.search(rx, text, re.IGNORECASE | re.DOTALL)) for label, rx in patterns}


def run_single_case(case: ReplayCase) -> dict[str, Any]:
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix=f"prism_dogfood_{case.case_id}_") as tmp_dir:
        snap_dir = Path(tmp_dir) / "repo"
        snap_info = materialize_git_snapshot(
            case.repo_path,
            f"{case.fix_commit}~1",
            snap_dir,
            overwrite=True,
            paths=[rel for rel, _ in case.target_files],
        )
        packet, raw_toks, pkt_toks = _build_isolated_packet(case, snap_dir)
        compression = round(raw_toks / max(1, pkt_toks), 2)

        # Arm 1: Cold Single-Agent Basis (isolated, blind to `fix_commit`)
        t_basis = time.monotonic()
        basis_prompt = (
            f"You are inspecting an isolated pre-fix snapshot of {case.repo_label} (blind to any later fix).\n"
            "Answer concisely (4-6 sentences max): diagnose the root cause and propose the cleanest fix.\n\n"
            f"=== PROBLEM ===\n{case.symptom_prompt}\n\n"
            f"=== PRISM SKELETON + HYDRATED SPANS ===\n{packet}"
        )
        b_agent, b_model, basis_txt = invoke_cold_prompt(case.basis_runner, basis_prompt, timeout_s=120)
        basis_s = round(time.monotonic() - t_basis, 1)
        basis_fp = stamp_text(basis_txt, agent_id=b_agent, model=b_model)

        # Arm 2: Prism O(1) Full-Spectrum Modulation (ZERO .ac file, 1 single cross-vendor call!)
        t_mod = time.monotonic()
        mod_question = (
            f"[{case.repo_label} · {case.category.upper()}] {case.symptom_prompt}\n\n"
            f"Code Context (Prism Skeleton + Hydrated Spans):\n{packet[:6000]}"
        )
        mod_res = modulate_from_basis(
            mod_question,
            basis_txt,
            ac_source=None,  # Zero-.ac Valence-0 auto-lift!
            basis_agent=b_agent,
            basis_model=b_model,
            modulator_spec=case.modulator_runner,
            timeout_s=120,
        )
        mod_s = round(time.monotonic() - t_mod, 1)

    basis_hits = _score_hits(basis_txt, case.hit_patterns)
    all_mod_text = "\n".join([
        mod_res.get("inferred_ac", ""),
        *(b["text"] for b in mod_res["bands"].values()),
        mod_res.get("white_light", ""),
    ])
    mod_hits = _score_hits(all_mod_text, case.hit_patterns)

    band_summary = {}
    for k in LENS_ORDER:
        b = mod_res["bands"].get(k)
        if not b:
            continue
        fp = b["fingerprint"]
        band_summary[k] = {
            "role": b["role"],
            "landed": f"{fp.color}:{fp.dominant_lens}",
            "took_hold": b["took_hold"],
            "shift_dfr": b["shift_dfr"],
            "text": b["text"],
        }

    return {
        "case_id": case.case_id,
        "repo": case.repo_label,
        "category": case.category,
        "parent_rev": f"{case.fix_commit}~1",
        "fix_commit": case.fix_commit,
        "snapshot_files": snap_info["files"],
        "raw_tokens": raw_toks,
        "packet_tokens": pkt_toks,
        "compression_x": compression,
        "basis_agent": f"{b_agent}:{b_model}",
        "basis_color": f"{basis_fp.color}:{basis_fp.dominant_lens}",
        "basis_mix": basis_fp.lens_distribution,
        "basis_s": basis_s,
        "basis_hits": basis_hits,
        "basis_score": f"{sum(basis_hits.values())}/{len(basis_hits)}",
        "basis_text": basis_txt.strip(),
        "modulator": mod_res["modulator"],
        "mod_s": mod_s,
        "total_s": round(time.monotonic() - t0, 1),
        "pool_verdict": mod_res["pool_spectrum"]["verdict"],
        "mean_lens_dfr": mod_res["pool_spectrum"]["mean_lens_dfr"],
        "pool_mix": mod_res["pool_spectrum"]["pool_mix"],
        "blind_spots": mod_res["pool_spectrum"]["blind_spots"],
        "inferred_ac": mod_res.get("inferred_ac", ""),
        "bands": band_summary,
        "white_light": mod_res.get("white_light", ""),
        "mod_hits": mod_hits,
        "mod_score": f"{sum(mod_hits.values())}/{len(mod_hits)}",
        "ground_truth": case.ground_truth_summary,
    }


def main() -> int:
    out_path = Path("notes/dogfood_replay_v026.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    results: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(run_single_case, c): c for c in CASES}
        for fut in as_completed(futs):
            c = futs[fut]
            try:
                res = fut.result()
                results[c.case_id] = res
                print(
                    f"[DONE] {c.case_id:25s} | {c.repo_label:5s} {c.category:11s} | "
                    f"comp={res['compression_x']:4.1f}x | basis={res['basis_color']:14s} ({res['basis_score']}) -> "
                    f"mod={res['pool_verdict']:16s} dFR={res['mean_lens_dfr']:.3f} ({res['mod_score']}) | {res['total_s']}s",
                    flush=True,
                )
            except Exception as exc:
                results[c.case_id] = {"case_id": c.case_id, "error": str(exc)}
                print(f"[ERR ] {c.case_id}: {exc}", file=sys.stderr, flush=True)

    ordered = [results[c.case_id] for c in CASES if c.case_id in results]
    out_path.write_text(json.dumps(ordered, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved full replay log -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
