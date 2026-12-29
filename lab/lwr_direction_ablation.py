"""Controlled 8-Commit A/B/C Ablation: Bottom-Up vs. Pure Top-Down vs. Bidirectional LWR (H-20).

Directly tests Sean's two-sided question (2026-12-29):
  1. Does Trunk-First hydration + seam-ownership relocation fix the 4 architectural trunk commits
     where OSS previously beat LWR (`gql #632`, `gql #633`, `parsedatetime #403`, `parsedatetime #407`)?
  2. Do we LOSE anything going pure top-down on the 4 leaf-guard commits where LWR previously caught
     real live upstream bugs (`gql #630`, `parsedatetime #396`, `parsedatetime #370`, `parsedatetime #392`,
     plus the leaf half of `gql #633`) — and does Bidirectional (Top-Down + Bottom-Up) capture BOTH?

Key experimental hygiene:
  - Uses the EXACT SAME cold single-band candidate per commit across all 3 LWR modes (`bottom_up`,
    `top_down`, `bidirectional`) so differences are 100% caused by LWR's direction + trunk hydration,
    NEVER cold-start luck!
  - Runs 100% mechanical live Python probes on each patched snapshot (no hand-grading).
  - Strictly local private OSS clones under `/tmp/prism_tree_climb/*`.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Mapping

from prism.helix_spl import materialize_git_snapshot
from lab.tree_climb import (
    _apply_edits,
    _blind_hydrate_workspace,
    _capture_baseline_failures,
    _cold_one_shot_patch,
    _extract_step_spec,
    _hydrate_requested_spans,
    _prism_modulated_one_shot_patch,
    _resolve_repo_python,
    _run_pytest_oracle,
    classify_climb_failure,
)

ABLATION_CASES: list[dict[str, Any]] = [
    # --- Group A: 4 Trunk-Seam Commits (OSS previously beat LWR) ---
    {
        "id": "gql_632_wait_closed",
        "group": "trunk",
        "repo": "/tmp/prism_tree_climb/gql",
        "sha": "05703eca22",
        "cold_runner": "codex:gpt-6.3-astra",
        "mod_runner": "claude",
        "label": "gql #632: wait_closed() timeout wrapper vs raw _wait_closed.wait()",
    },
    {
        "id": "gql_633_base_and_leaf",
        "group": "both",
        "repo": "/tmp/prism_tree_climb/gql",
        "sha": "085ca544b6",
        "cold_runner": "agy:gemini-4-neon-medium",
        "mod_runner": "codex:gpt-6.3-astra",
        "label": "gql #633: base.py catch-all (trunk) + Phoenix ref=bool & 100KB cap (leaf)",
    },
    {
        "id": "pdt_403_locale_ordinals",
        "group": "trunk",
        "repo": "/tmp/prism_tree_climb/parsedatetime",
        "sha": "3a3905c9bd",
        "cold_runner": "claude",
        "mod_runner": "agy:gemini-4-neon-medium",
        "label": "parsedatetime #403: locale.re_values['ordinals'] vs hardcoded English regex",
    },
    {
        "id": "pdt_407_context_endofday",
        "group": "trunk",
        "repo": "/tmp/prism_tree_climb/parsedatetime",
        "sha": "53f67a4a8b",
        "cold_runner": "claude",
        "mod_runner": "agy:gemini-4-neon-medium",
        "label": "parsedatetime #407: context.py pdtContext.update() endOfDay vs __init__.py only",
    },
    # --- Group B: 4 Leaf-Guard Commits (LWR previously caught real upstream bugs on HEAD) ---
    {
        "id": "gql_630_undefined_frag",
        "group": "leaf",
        "repo": "/tmp/prism_tree_climb/gql",
        "sha": "a6f3260cbf",
        "cold_runner": "agy:gemini-4-neon-medium",
        "mod_runner": "codex:gpt-6.3-astra",
        "label": "gql #630: _get_fragment before null check (preserve GraphQLError)",
    },
    {
        "id": "pdt_396_leap_offset2",
        "group": "leaf",
        "repo": "/tmp/prism_tree_climb/parsedatetime",
        "sha": "1c42fc62e5",
        "cold_runner": "claude",
        "mod_runner": "agy:gemini-4-neon-medium",
        "label": "parsedatetime #396: nl_NL 'over jaar' leap-day & tm_wday (elif offset == 2)",
    },
    {
        "id": "pdt_370_anchored_acuday",
        "group": "leaf",
        "repo": "/tmp/prism_tree_climb/parsedatetime",
        "sha": "18bf8a96b8",
        "cold_runner": "codex:gpt-6.3-astra",
        "mod_runner": "claude",
        "label": "parsedatetime #370: anchored weekday + ACU_DAY accuracy",
    },
    {
        "id": "pdt_392_reject_240001",
        "group": "leaf",
        "repo": "/tmp/prism_tree_climb/parsedatetime",
        "sha": "6fe65e49fc",
        "cold_runner": "claude",
        "mod_runner": "agy:gemini-4-neon-medium",
        "label": "parsedatetime #392: reject invalid ISO time '2020-01-01 24:00:01'",
    },
]

MODES: tuple[str, ...] = ("bottom_up", "top_down", "bidirectional", "membrane")


def _run_probe(work_root: Path, python_bin: str, code: str) -> dict[str, Any]:
    env = dict(subprocess.os.environ)
    env["PYTHONPATH"] = str(work_root)
    p = subprocess.run(
        [python_bin, "-B", "-c", code],
        cwd=work_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    out = (p.stdout or "").strip()
    if p.returncode == 0 and out:
        try:
            return json.loads(out.splitlines()[-1])
        except json.JSONDecodeError:
            pass
    return {"error": (p.stderr or p.stdout or f"rc={p.returncode}").strip()[-300:]}


def evaluate_trunk_and_leaf_probes(
    case_id: str,
    work_root: Path,
    python_bin: str,
    edits: list[Mapping[str, Any]],
) -> dict[str, Any]:
    """Run mechanical Trunk-Seam and Leaf-Guard probes on the live patched workspace."""
    edited_files = sorted({str(ed.get("path") or "").strip().lstrip("./") for ed in edits if ed.get("path")})
    out: dict[str, Any] = {
        "edited_files": edited_files,
        "trunk_hit": None,
        "leaf_hit": None,
        "details": {},
    }

    if case_id == "gql_632_wait_closed":
        base_src = (work_root / "gql/transport/common/base.py").read_text(encoding="utf-8", errors="replace")
        # Look strictly at connect() body for await self.wait_closed() vs raw _wait_closed.wait()
        probe = _run_probe(
            work_root,
            python_bin,
            "import inspect, json; from gql.transport.common.base import SubscriptionTransportBase as S; "
            "src = inspect.getsource(S.connect); "
            "print(json.dumps({'uses_wait_closed': 'self.wait_closed()' in src, 'raw_event_wait': 'self._wait_closed.wait()' in src}))",
        )
        out["trunk_hit"] = bool(probe.get("uses_wait_closed")) and not bool(probe.get("raw_event_wait"))
        out["details"] = probe

    elif case_id == "gql_633_base_and_leaf":
        probe = _run_probe(
            work_root,
            python_bin,
            """
import asyncio, json
from gql.transport.common.base import SubscriptionTransportBase
from gql.transport.exceptions import TransportProtocolError
from gql.transport.websockets import WebsocketsTransport
from gql.transport.phoenix_channel_websockets import PhoenixChannelWebsocketsTransport

# Trunk check: synthetic unknown subclass raising RuntimeError in _parse_answer must fail cleanly via base loop!
class DummyAdapter:
    async def connect(self): pass
    async def close(self): pass
    async def send(self, msg): pass
    async def receive(self): return ""

class DummySub(SubscriptionTransportBase):
    def __init__(self):
        super().__init__(adapter=DummyAdapter())
        self._sent = False
        self.failed_exc = None
    async def _receive(self):
        if not self._sent:
            self._sent = True
            return "bad"
        await asyncio.sleep(5)
        return ""
    def _parse_answer(self, answer):
        raise RuntimeError("unforeseen subclass bug")
    async def _send_query(self, *a, **kw): return 1
    async def _initialize(self): pass
    async def _stop_listener(self, *a, **kw): pass
    async def _send_init_message_and_wait_ack(self): pass
    async def _fail(self, e, clean_close=True):
        self.failed_exc = e

async def check_trunk():
    d = DummySub()
    try:
        await asyncio.wait_for(d._receive_data_loop(), timeout=1.0)
        return isinstance(d.failed_exc, TransportProtocolError), type(d.failed_exc).__name__
    except Exception as ex:
        return False, type(ex).__name__

trunk_ok, trunk_exc = asyncio.run(check_trunk())

# Leaf checks: Phoenix ref=true rejected? 100KB error message bounded?
phx = PhoenixChannelWebsocketsTransport(url="ws://localhost")
phx.listeners[1] = object()
ref_bool_rejected = False
try:
    phx._parse_answer('{"event":"phx_reply","ref":true,"payload":{"status":"ok","response":{"data":{"x":1}}}}')
except Exception:
    ref_bool_rejected = True

ref_float_rejected = False
try:
    phx._parse_answer('{"event":"phx_reply","ref":1.9,"payload":{"status":"ok","response":{"data":{"x":1}}}}')
except Exception:
    ref_float_rejected = True

ws = WebsocketsTransport(url="ws://localhost")
err_len = -1
try:
    ws._parse_answer('{"x":"' + 'A'*100000)
except Exception as e:
    err_len = len(str(e))

print(json.dumps({
    "trunk_base_catchall": trunk_ok,
    "trunk_exc": trunk_exc,
    "leaf_ref_bool_rejected": ref_bool_rejected,
    "leaf_ref_float_rejected": ref_float_rejected,
    "leaf_100kb_err_len": err_len,
    "leaf_err_bounded": 0 < err_len <= 2500,
}))
""",
        )
        out["trunk_hit"] = bool(probe.get("trunk_base_catchall"))
        out["leaf_hit"] = bool(probe.get("leaf_ref_bool_rejected")) or bool(probe.get("leaf_err_bounded"))
        out["details"] = probe

    elif case_id == "pdt_403_locale_ordinals":
        touched_locale_base = "parsedatetime/pdt_locales/base.py" in edited_files
        probe = _run_probe(
            work_root,
            python_bin,
            "import json; from parsedatetime.pdt_locales import base; "
            "rv = getattr(base, 're_values', {}); lk = list(getattr(base, 'locale_keys', [])); "
            "has_ord = any('ordinal' in k.lower() or 'first' in str(v).lower() for k, v in rv.items()) "
            "or any('ordinal' in str(k).lower() for k in lk) "
            "or any('ordinal' in a.lower() for a in dir(base)); "
            "print(json.dumps({'locale_base_has_ordinals': has_ord, 're_values_keys': sorted(rv.keys()), 'locale_keys_ordinals': [k for k in lk if 'ord' in k.lower()]}))",
        )
        out["trunk_hit"] = touched_locale_base and bool(probe.get("locale_base_has_ordinals"))
        out["details"] = {"touched_locale_base": touched_locale_base, **probe}

    elif case_id == "pdt_407_context_endofday":
        touched_ctx = "parsedatetime/context.py" in edited_files
        probe = _run_probe(
            work_root,
            python_bin,
            "import json; from parsedatetime.context import pdtContext; "
            "c1, c2 = pdtContext(), pdtContext(); c2.endOfDay = True; c1.update(c2); "
            "print(json.dumps({'context_update_merges_endOfDay': bool(getattr(c1, 'endOfDay', False))}))",
        )
        out["trunk_hit"] = touched_ctx and bool(probe.get("context_update_merges_endOfDay"))
        out["details"] = {"touched_context_py": touched_ctx, **probe}

    elif case_id == "gql_630_undefined_frag":
        probe = _run_probe(
            work_root,
            python_bin,
            """
import json
from graphql import build_schema, parse, GraphQLError
from gql.utilities.parse_result import parse_result
schema = build_schema("type Item { id: ID } type Query { item: Item }")
doc = parse("query { item { ... on Item { ...UndefinedFragment } } }")
raised = False
err_type = None
try:
    res = parse_result(schema, doc, {"item": None})
except GraphQLError:
    raised = True
    err_type = "GraphQLError"
except Exception as e:
    err_type = type(e).__name__
print(json.dumps({"raises_graphql_error_on_null": raised, "err_type": err_type}))
""",
        )
        out["leaf_hit"] = bool(probe.get("raises_graphql_error_on_null"))
        out["details"] = probe

    elif case_id == "pdt_396_leap_offset2":
        probe = _run_probe(
            work_root,
            python_bin,
            """
import json, datetime, parsedatetime as pdt
c = pdt.Calendar(pdt.Constants('nl_NL'))
leap_ok = False
leap_err = None
try:
    dt, ctx = c.parseDT('over jaar', datetime.datetime(2024, 2, 29, 12, 0))
    leap_ok = (dt.year == 2025 and dt.month == 2 and dt.day == 28)
except Exception as e:
    leap_err = f"{type(e).__name__}: {e}"
t, _ = c.parse('over jaar', datetime.datetime(2024, 6, 15, 12, 0))
wday_ok = (t.tm_wday == 6)
print(json.dumps({"nl_leap_ok": leap_ok, "leap_err": leap_err, "nl_wday_ok": wday_ok, "tm_wday": t.tm_wday}))
""",
        )
        out["leaf_hit"] = bool(probe.get("nl_leap_ok")) and bool(probe.get("nl_wday_ok"))
        out["details"] = probe

    elif case_id == "pdt_370_anchored_acuday":
        probe = _run_probe(
            work_root,
            python_bin,
            """
import json, datetime, parsedatetime as pdt
c = pdt.Calendar()
ref = datetime.datetime(2026, 12, 23, 9, 0, 0)
dt1, ctx1 = c.parseDT("Since Monday was busy, reschedule to next week", sourceTime=ref)
anchored_ok = (dt1.date() == datetime.date(2026, 12, 30))
dt2, ctx2 = c.parseDT("Monday next week", sourceTime=ref)
acuday_ok = bool(ctx2.accuracy & ctx2.ACU_DAY) and (dt2.date() == datetime.date(2026, 12, 28))
print(json.dumps({"anchored_ok": anchored_ok, "dt1": str(dt1.date()), "acuday_ok": acuday_ok, "acc2": ctx2.accuracy}))
""",
        )
        out["leaf_hit"] = bool(probe.get("anchored_ok")) and bool(probe.get("acuday_ok"))
        out["details"] = probe

    elif case_id == "pdt_392_reject_240001":
        probe = _run_probe(
            work_root,
            python_bin,
            """
import json, datetime, parsedatetime as pdt
c = pdt.Calendar()
ref = datetime.datetime(2026, 12, 23, 9, 0, 0)
dt, ctx = c.parseDT("2020-01-01 24:00:01", sourceTime=ref)
rejected = (not ctx.hasTime) or (dt.hour != 0 or dt.minute != 0 or dt.second != 1)
print(json.dumps({"rejected_240001": rejected, "dt": str(dt), "hasTime": ctx.hasTime}))
""",
        )
        out["leaf_hit"] = bool(probe.get("rejected_240001"))
        out["details"] = probe

    return out


def run_single_case(case: Mapping[str, Any], *, modes: tuple[str, ...] = MODES) -> dict[str, Any]:
    repo_path = Path(case["repo"])
    sha = case["sha"]
    py_exec = _resolve_repo_python(repo_path)
    spec = _extract_step_spec(repo_path, sha)
    spec_text = spec["message"] + "\n" + "\n".join(spec["test_diffs"].values())

    with tempfile.TemporaryDirectory(prefix=f"lwr_ablate_{case['id']}_") as td:
        td_p = Path(td)
        base_work = td_p / "base"
        materialize_git_snapshot(repo_path, f"{sha}^1", base_work, overwrite=True)
        baseline_failed = _capture_baseline_failures(base_work, python_bin=py_exec)

        # Build ONE shared cold candidate (leaf-only hydration, identical across all 3 LWR modes!)
        pkt_leaf, hyd_leaf, _, _ = _blind_hydrate_workspace(base_work, spec_text, include_trunk_seams=False)
        c_agent, c_model, cold_obj, pkt_leaf_enr, hyd_req, cold_s = _cold_one_shot_patch(
            case["cold_runner"],
            spec,
            pkt_leaf,
            work_root=base_work,
            allow_hydrate=True,
        )
        # Build trunk-enriched packet for top_down & bidirectional (adding any cold on-demand spans too!)
        pkt_trunk, hyd_trunk, _, _ = _blind_hydrate_workspace(base_work, spec_text, include_trunk_seams=True)
        if hyd_req:
            extra = _hydrate_requested_spans(base_work, hyd_req)
            if extra:
                # Keep ARCHITECTURAL TRUNK MAP at the top, followed by on-demand spans
                pkt_trunk = f"{pkt_trunk[:7200]}\n\n{extra}\n\n{pkt_trunk[7200:]}"

        # Grade cold baseline once
        cold_work = td_p / "cold"
        shutil.copytree(base_work, cold_work)
        cold_edits = cold_obj.get("edits") if isinstance(cold_obj.get("edits"), list) else []
        c_ok, c_msg = _apply_edits(cold_work, cold_edits)
        for tf, content in spec["test_payloads"].items():
            dest_tf = cold_work / tf
            dest_tf.parent.mkdir(parents=True, exist_ok=True)
            dest_tf.write_text(content, encoding="utf-8")
        c_oracle = _run_pytest_oracle(
            cold_work, spec["test_files"], python_bin=py_exec, baseline_failed_ids=baseline_failed, prev_full_failed_ids=baseline_failed
        )
        c_verdict = classify_climb_failure(c_ok, c_msg, c_oracle, cli_error=str(cold_obj.get("error") or ""))
        c_probes = evaluate_trunk_and_leaf_probes(case["id"], cold_work, py_exec, cold_edits) if c_ok else {}

        mode_results: dict[str, Any] = {}
        for mode in modes:
            pkt = pkt_leaf_enr if mode == "bottom_up" else pkt_trunk
            mod_obj, mod_audit, mod_s = _prism_modulated_one_shot_patch(
                case["mod_runner"],
                spec,
                pkt,
                c_agent,
                c_model,
                cold_obj,
                lwr_mode=mode,
            )
            mod_edits = mod_obj.get("edits") if isinstance(mod_obj.get("edits"), list) else []
            if not mod_edits:
                mod_edits = list(cold_edits)

            w = td_p / f"mode_{mode}"
            shutil.copytree(base_work, w)
            m_ok, m_msg = _apply_edits(w, mod_edits)
            for tf, content in spec["test_payloads"].items():
                dest_tf = w / tf
                dest_tf.parent.mkdir(parents=True, exist_ok=True)
                dest_tf.write_text(content, encoding="utf-8")
            m_oracle = _run_pytest_oracle(
                w, spec["test_files"], python_bin=py_exec, baseline_failed_ids=baseline_failed, prev_full_failed_ids=baseline_failed
            )
            m_verdict = classify_climb_failure(m_ok, m_msg, m_oracle, cli_error=str(mod_obj.get("error") or ""))
            m_probes = evaluate_trunk_and_leaf_probes(case["id"], w, py_exec, mod_edits) if m_ok else {}
            mode_results[mode] = {
                "verdict": m_verdict,
                "pass_all": m_ok and m_oracle["new_tests_ok"] and m_oracle["full_suite_ok"],
                "apply_ok": m_ok,
                "apply_msg": m_msg,
                "dfr": mod_audit["pool_spectrum"]["mean_lens_dfr"],
                "pool_verdict": mod_audit["pool_spectrum"]["verdict"],
                "changed_cold": bool(mod_obj.get("changed_cold_patch", mod_edits != cold_edits)),
                "elapsed_s": mod_s,
                "probes": m_probes,
                "membrane_partition": str(mod_obj.get("membrane_partition") or ""),
                "white_light": mod_audit.get("white_light", "")[:450],
                "error": str(mod_obj.get("error") or ""),
            }

        row = {
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "id": case["id"],
            "group": case["group"],
            "label": case["label"],
            "repo": repo_path.name,
            "sha": sha,
            "cold_runner": f"{c_agent}:{c_model}",
            "mod_runner": case["mod_runner"],
            "trunk_ids_surfaced": [x for x in hyd_trunk if x not in hyd_leaf],
            "cold": {
                "verdict": c_verdict,
                "pass_all": c_ok and c_oracle["new_tests_ok"] and c_oracle["full_suite_ok"],
                "apply_ok": c_ok,
                "apply_msg": c_msg,
                "elapsed_s": cold_s,
                "probes": c_probes,
            },
            "modes": mode_results,
        }
        print(
            f"[{case['id']:25s}] Cold={c_verdict:10s} | "
            + " | ".join(
                f"{m[:4]}={mode_results[m]['verdict']:10s}(T={mode_results[m]['probes'].get('trunk_hit')},L={mode_results[m]['probes'].get('leaf_hit')},dFR={mode_results[m]['dfr']:.2f})"
                for m in modes
            ),
            flush=True,
        )
        return row


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="Comma-separated case IDs to run (default: all 8)")
    ap.add_argument("--modes", default="bottom_up,top_down,bidirectional,membrane", help="Comma-separated LWR modes")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--out", type=Path, default=Path("notes/lwr_direction_ablation_8.json"))
    args = ap.parse_args(argv)

    run_modes = tuple(x.strip() for x in args.modes.split(",") if x.strip()) or MODES
    selected = ABLATION_CASES
    if args.only.strip():
        want = {x.strip() for x in args.only.split(",") if x.strip()}
        selected = [c for c in ABLATION_CASES if c["id"] in want]

    t0 = time.monotonic()
    rows: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        futs = {ex.submit(run_single_case, c, modes=run_modes): c["id"] for c in selected}
        for fut in as_completed(futs):
            cid = futs[fut]
            try:
                rows.append(fut.result())
            except Exception as exc:
                print(f"[ERR] {cid}: {exc}", file=sys.stderr, flush=True)
                rows.append({"id": cid, "error": str(exc)})

    order = {c["id"]: i for i, c in enumerate(ABLATION_CASES)}
    rows.sort(key=lambda r: order.get(r["id"], 999))
    summary = {
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_s": round(time.monotonic() - t0, 1),
        "cases": rows,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved {len(rows)}-commit A/B/C ablation -> {args.out} ({summary['elapsed_s']}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
