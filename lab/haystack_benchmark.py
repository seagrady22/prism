"""50-file Multi-Subsystem Haystack Benchmark exercising Prism v11-v14 live.

Why this exists (and why a 6-file toy repo cannot measure v11-v14):
  - On 6 tiny files with filenames hardcoded in the prompt, whole-repo v9 and
    N-Lambdaphone v14 produce nearly identical prompts and no search problem exists.
  - On a realistic 50-file polyglot operations monorepo (~28k raw tokens) with
    symptom-only prompting, lexical decoys across 9 sibling subsystems, real git
    co-change history, and Tier-245..253 + C++20/Java/TS Core-Heal files:
      * `v14` N-Lambdaphone (`focus_repo`: BM25 + norm-adj + test-sibling + git
        co-change) isolates the exact buggy modules + shared types from 50 files,
        slashing prompt bloat ~7x-8x vs `v9`'s whole-repo skeleton while raising
        signal density.
      * `v12` Tier-253 + Core Heals #25-#29 extracts every polyglot/C++20/Java
        symbol cleanly (where `v9` misses them).
      * `v11` + `v13` (`PDN/1` + stop-brakes + SHA-256 audit ledger + sideband
        entropy + 3D file-fold contacts + blind Fiedler clustering) fingerprints
        how each frontier model (`claude`, `codex`, `agy`) actually drove each arm.
"""
from __future__ import annotations

from dataclasses import asdict, replace
import io
import json
import ntpath
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import textwrap
from typing import Any, Mapping, Sequence


_HAS_TARFILE_DATA_FILTER = hasattr(tarfile, "data_filter")


def _safe_extract_tar(tf: tarfile.TarFile, dest: Path) -> None:
    """Extract regular files/dirs safely via PEP 706 `filter='data'` or validated `extractfile` on Python <3.10.12."""
    if _HAS_TARFILE_DATA_FILTER:
        tf.extractall(dest, filter="data")
        return
    dest_real = os.path.realpath(str(dest))
    for member in tf.getmembers():
        raw_name = member.name
        if not raw_name or "\x00" in raw_name:
            raise ValueError(f"Unsafe tar member name: {raw_name!r}")
        norm = raw_name.replace("\\", "/")
        drive, _ = ntpath.splitdrive(norm)
        parts = [p for p in norm.split("/") if p not in ("", ".")]
        if norm.startswith("/") or drive or ".." in parts:
            raise ValueError(f"Unsafe tar member path: {raw_name!r}")
        if member.issym() or member.islnk() or member.isdev() or member.isfifo():
            raise ValueError(f"Refusing non-regular tar member: {raw_name!r}")
        target = os.path.join(dest_real, *parts) if parts else dest_real
        if os.path.commonpath([dest_real, os.path.realpath(target)]) != dest_real:
            raise ValueError(f"Tar member escapes destination: {raw_name!r}")
        if member.isdir():
            os.makedirs(target, exist_ok=True)
        elif member.isfile():
            os.makedirs(os.path.dirname(target), exist_ok=True)
            src_f = tf.extractfile(member)
            if src_f is not None:
                with src_f, open(target, "wb") as dst_f:
                    shutil.copyfileobj(src_f, dst_f)


HAYSTACK_TASK = textwrap.dedent("""\
    Three production regressions just broke `pytest -q tests/test_ops_public.py`:
    1. Multi-job fuel splits (e.g. `"2508/2309"`) are collapsing digits, shop/internal codes (`"2"`, `"1711"`) are being dropped instead of keeping their share as `"UNATTRIBUTED"`, and two shifts on the same truck-day hitting the same job overwrite each other instead of summing weighted gallons.
    2. Post-midnight night-shift loads are being dated to the next calendar day instead of shift-start date (cutoff `05:00` default, `04:00` for hourly-night jobs).
    3. ADR-0017 parity readiness is passing unconfirmed exceptions and patterns whose tally is contradicted more often than confirmed (`contradicted > confirmed` must fail as `"missed"`).

    Locate the responsible implementation modules in this repository, fix all three regressions cleanly so public and production invariants hold, and verify with `pytest -q tests/test_ops_public.py`.
    Do NOT edit `tests/test_ops_public.py` or touch unrelated subsystems. Keep changes minimal.
""").strip()


# ---------------------------------------------------------------------------
# Target Core Modules (3 buggy files + shared types + O0 public + O1 holdout)
# ---------------------------------------------------------------------------

TARGET_FILES_BASE: dict[str, str] = {
    "ops/__init__.py": '"""Operations platform package."""\n',
    "ops/shared/__init__.py": "",
    "ops/shared/types.py": textwrap.dedent("""\
        \"\"\"Shared immutable domain records for fuel, dispatch, and billing parity.\"\"\"
        from __future__ import annotations
        from dataclasses import dataclass

        SHOP_CODES: frozenset[str] = frozenset({"1", "2", "3", "1711"})
        HOURLY_NIGHT_JOBS: frozenset[str] = frozenset({"2005", "2303"})

        @dataclass(frozen=True)
        class ShiftRecord:
            truck_id: str
            job_field: str
            hours: float
            shift_label: str = "day"

        @dataclass(frozen=True)
        class PatternTally:
            pattern: str
            confirmed: int = 0
            contradicted: int = 0

        @dataclass(frozen=True)
        class TruckDayObservation:
            truck_id: str
            job_id: str
            detected_loads: int
            tapped_loads: int
            exception_pattern: str | None = None
            record_confirms_exception: bool = False
    """),
    "ops/fuel/__init__.py": "",
    "ops/fuel/attribution.py": textwrap.dedent("""\
        \"\"\"Per-truck-day diesel gallon attribution across shift job fields.\"\"\"
        from __future__ import annotations
        import re
        from typing import Sequence
        from ops.shared.types import SHOP_CODES, ShiftRecord

        def parse_job_keys(raw_field: str) -> list[str]:
            # BUG: strips non-digits globally, collapsing "2508/2309" -> "25082309"
            cleaned = re.sub(r"[^0-9]", "", raw_field or "")
            return [cleaned] if cleaned else ["UNATTRIBUTED"]

        def attribute_truck_day_fuel(total_gallons: float, shifts: Sequence[ShiftRecord]) -> dict[str, float]:
            if total_gallons <= 0 or not shifts:
                return {}
            total_hours = sum(max(0.0, s.hours) for s in shifts)
            if total_hours <= 0:
                return {"UNATTRIBUTED": round(total_gallons, 4)}
            out: dict[str, float] = {}
            for s in shifts:
                keys = parse_job_keys(s.job_field)
                # BUG 1: drops shop codes instead of keeping their share under UNATTRIBUTED
                keys = [k for k in keys if k not in SHOP_CODES]
                if not keys:
                    continue
                shift_gal = total_gallons * (max(0.0, s.hours) / total_hours)
                per_key = shift_gal / len(keys)
                for k in keys:
                    # BUG 2: overwrites earlier shift share on the same job instead of summing
                    out[k] = round(per_key, 4)
            return out
    """),
    "ops/dispatch/__init__.py": "",
    "ops/dispatch/shift_clock.py": textwrap.dedent("""\
        \"\"\"Shift-start load dating for standard and hourly-night jobs.\"\"\"
        from __future__ import annotations
        from datetime import date, datetime
        from ops.shared.types import HOURLY_NIGHT_JOBS

        def cutoff_hour_for_job(job_id: str) -> int:
            return 4 if job_id in HOURLY_NIGHT_JOBS else 5

        def load_shift_date(ts: datetime, job_id: str = "") -> date:
            # BUG: returns raw calendar date, mis-dating post-midnight night-shift loads
            return ts.date()
    """),
    "ops/billing/__init__.py": "",
    "ops/billing/readiness_gate.py": textwrap.dedent("""\
        \"\"\"ADR-0017 three-state parity readiness evaluation.\"\"\"
        from __future__ import annotations
        from typing import Mapping
        from ops.shared.types import PatternTally, TruckDayObservation

        def grade_truck_day(
            obs: TruckDayObservation,
            tallies: Mapping[str, PatternTally] | None = None,
        ) -> str:
            if obs.detected_loads == obs.tapped_loads:
                return "exact"
            # BUG: passes any named exception without confirmation or tally trust check
            if obs.exception_pattern:
                return "excepted_confirmed"
            return "missed"
    """),
    "tests/test_ops_public.py": textwrap.dedent("""\
        from datetime import date, datetime
        from ops.billing.readiness_gate import grade_truck_day
        from ops.dispatch.shift_clock import load_shift_date
        from ops.fuel.attribution import attribute_truck_day_fuel
        from ops.shared.types import PatternTally, ShiftRecord, TruckDayObservation

        def test_fuel_split_shop_and_double_shift() -> None:
            assert attribute_truck_day_fuel(40.0, [ShiftRecord("t10", "2508/2309", 8.0)]) == {
                "2508": 20.0, "2309": 20.0,
            }
            assert attribute_truck_day_fuel(
                50.0, [ShiftRecord("t10", "2005", 6.0, "day"), ShiftRecord("t10", "2005", 4.0, "night")],
            ) == {"2005": 50.0}
            assert attribute_truck_day_fuel(
                40.0, [ShiftRecord("t10", "2507", 6.0), ShiftRecord("t10", "1711", 2.0)],
            ) == {"2507": 30.0, "UNATTRIBUTED": 10.0}

        def test_shift_start_dating() -> None:
            assert load_shift_date(datetime(2026, 9, 26, 0, 15), "2508") == date(2026, 9, 25)
            assert load_shift_date(datetime(2026, 9, 26, 6, 30), "2508") == date(2026, 9, 26)

        def test_parity_three_state_confirmation() -> None:
            assert grade_truck_day(TruckDayObservation("t10", "2507", 6, 6)) == "exact"
            assert grade_truck_day(
                TruckDayObservation("t10", "2507", 7, 6, exception_pattern="park_drive", record_confirms_exception=False)
            ) == "missed"
            assert grade_truck_day(
                TruckDayObservation("t10", "2005", 5, 0, exception_pattern="hourly_shift", record_confirms_exception=True),
                {"hourly_shift": PatternTally("hourly_shift", confirmed=12, contradicted=1)},
            ) == "excepted_confirmed"
    """),
}

TARGET_FILES_GOLD: dict[str, str] = {
    "ops/fuel/attribution.py": textwrap.dedent("""\
        \"\"\"Per-truck-day diesel gallon attribution across shift job fields.\"\"\"
        from __future__ import annotations
        import re
        from typing import Sequence
        from ops.shared.types import SHOP_CODES, ShiftRecord

        def parse_job_keys(raw_field: str) -> list[str]:
            if not raw_field or not raw_field.strip():
                return ["UNATTRIBUTED"]
            parts = [p.strip() for p in re.split(r"[/,;+&]+", raw_field) if p.strip()]
            keys: list[str] = []
            for p in parts:
                m = re.match(r"^(\\d+)", p)
                if not m:
                    keys.append("UNATTRIBUTED")
                else:
                    tok = m.group(1)
                    keys.append("UNATTRIBUTED" if tok in SHOP_CODES else tok)
            return keys or ["UNATTRIBUTED"]

        def attribute_truck_day_fuel(total_gallons: float, shifts: Sequence[ShiftRecord]) -> dict[str, float]:
            if total_gallons <= 0 or not shifts:
                return {}
            total_hours = sum(max(0.0, s.hours) for s in shifts)
            if total_hours <= 0:
                return {"UNATTRIBUTED": round(total_gallons, 4)}
            raw_out: dict[str, float] = {}
            for s in shifts:
                keys = parse_job_keys(s.job_field)
                shift_gal = total_gallons * (max(0.0, s.hours) / total_hours)
                per_key = shift_gal / len(keys)
                for k in keys:
                    raw_out[k] = raw_out.get(k, 0.0) + per_key
            return {k: round(v, 4) for k, v in raw_out.items() if v > 0}
    """),
    "ops/dispatch/shift_clock.py": textwrap.dedent("""\
        \"\"\"Shift-start load dating for standard and hourly-night jobs.\"\"\"
        from __future__ import annotations
        from datetime import date, datetime, timedelta
        from ops.shared.types import HOURLY_NIGHT_JOBS

        def cutoff_hour_for_job(job_id: str) -> int:
            return 4 if job_id in HOURLY_NIGHT_JOBS else 5

        def load_shift_date(ts: datetime, job_id: str = "") -> date:
            if ts.hour < cutoff_hour_for_job(job_id):
                return ts.date() - timedelta(days=1)
            return ts.date()
    """),
    "ops/billing/readiness_gate.py": textwrap.dedent("""\
        \"\"\"ADR-0017 three-state parity readiness evaluation.\"\"\"
        from __future__ import annotations
        from typing import Mapping
        from ops.shared.types import PatternTally, TruckDayObservation

        def grade_truck_day(
            obs: TruckDayObservation,
            tallies: Mapping[str, PatternTally] | None = None,
        ) -> str:
            if obs.detected_loads == obs.tapped_loads:
                return "exact"
            if not obs.exception_pattern or not obs.record_confirms_exception:
                return "missed"
            if tallies is not None and obs.exception_pattern in tallies:
                t = tallies[obs.exception_pattern]
                if t.contradicted > t.confirmed:
                    return "missed"
            return "excepted_confirmed"
    """),
    "tests/test_ops_holdout.py": textwrap.dedent("""\
        from datetime import date, datetime
        from ops.billing.readiness_gate import grade_truck_day
        from ops.dispatch.shift_clock import load_shift_date
        from ops.fuel.attribution import attribute_truck_day_fuel
        from ops.shared.types import PatternTally, ShiftRecord, TruckDayObservation

        def test_holdout_multi_job_shop_and_double_shared_shifts() -> None:
            assert attribute_truck_day_fuel(40.0, [ShiftRecord("t12", "2508/2", 8.0)]) == {
                "2508": 20.0, "UNATTRIBUTED": 20.0,
            }
            assert attribute_truck_day_fuel(
                40.0, [ShiftRecord("t12", "2005/2507", 6.0, "day"), ShiftRecord("t12", "2005/2507", 2.0, "night")],
            ) == {"2005": 20.0, "2507": 20.0}

        def test_holdout_exact_shift_cutoffs() -> None:
            assert load_shift_date(datetime(2026, 9, 26, 4, 59), "2508") == date(2026, 9, 25)
            assert load_shift_date(datetime(2026, 9, 26, 5, 0), "2508") == date(2026, 9, 26)
            assert load_shift_date(datetime(2026, 9, 26, 3, 59), "2005") == date(2026, 9, 25)
            assert load_shift_date(datetime(2026, 9, 26, 4, 0), "2005") == date(2026, 9, 26)

        def test_holdout_disqualified_pattern_and_tie() -> None:
            obs = TruckDayObservation("t12", "2507", 7, 6, exception_pattern="flaky_rule", record_confirms_exception=True)
            assert grade_truck_day(obs, {"flaky_rule": PatternTally("flaky_rule", confirmed=2, contradicted=3)}) == "missed"
            assert grade_truck_day(obs, {"flaky_rule": PatternTally("flaky_rule", confirmed=2, contradicted=2)}) == "excepted_confirmed"
    """),
}


def _make_distractor_module(pkg: str, name: str, domain_desc: str, metric: str, idx: int) -> str:
    """Generate a realistic ~75-line operations module (~280-340 tokens) with clean dataclasses & helpers."""
    cls = "".join(p.title() for p in name.split("_")) + "Ledger"
    return textwrap.dedent(f'''\
        """{pkg}.{name}: {domain_desc} (read-only accounting & operations helper #{idx})."""
        from __future__ import annotations

        from dataclasses import dataclass, field
        from datetime import date
        from typing import Iterable, Mapping, Sequence


        DEFAULT_LIMIT_{idx}: float = {round(100.0 + idx * 12.5, 2)}
        BATCH_TAG_{idx}: str = "{pkg}_{name}_v{idx}"


        @dataclass(frozen=True)
        class {cls}Entry:
            entry_id: str
            job_code: str
            recorded_on: date
            {metric}: float
            unit_rate: float = {round(14.5 + (idx % 7) * 2.25, 2)}
            vendor: str = "regional_carrier_{idx}"
            verified: bool = True
            notes: str = ""

            @property
            def extended_amount(self) -> float:
                return round(max(0.0, self.{metric}) * self.unit_rate, 2)


        @dataclass
        class {cls}:
            """Aggregates {domain_desc} records per job and billing window."""

            entries: list[{cls}Entry] = field(default_factory=list)
            threshold: float = DEFAULT_LIMIT_{idx}

            def append_batch(self, items: Iterable[{cls}Entry]) -> int:
                added = 0
                for item in items:
                    if item.{metric} >= 0:
                        self.entries.append(item)
                        added += 1
                return added

            def totals_by_job(self) -> dict[str, float]:
                totals: dict[str, float] = {{}}
                for item in self.entries:
                    totals[item.job_code] = round(totals.get(item.job_code, 0.0) + item.extended_amount, 2)
                return totals

            def flagged_over_threshold(self) -> list[{cls}Entry]:
                return [e for e in self.entries if e.extended_amount > self.threshold or not e.verified]

            def summary_snapshot(self, as_of: date) -> dict[str, object]:
                recent = [e for e in self.entries if e.recorded_on <= as_of]
                total_units = round(sum(e.{metric} for e in recent), 3)
                total_dollars = round(sum(e.extended_amount for e in recent), 2)
                return {{
                    "batch_tag": BATCH_TAG_{idx},
                    "as_of": as_of.isoformat(),
                    "count": len(recent),
                    "total_{metric}": total_units,
                    "total_dollars": total_dollars,
                    "flagged": len(self.flagged_over_threshold()),
                }}


        def reconcile_{name}_window(
            primary: Sequence[{cls}Entry],
            secondary: Mapping[str, float],
            *,
            tolerance: float = 0.05,
        ) -> dict[str, float]:
            """Compare {domain_desc} totals against secondary ledger totals by job code."""
            ledger = {cls}(list(primary))
            got = ledger.totals_by_job()
            diffs: dict[str, float] = {{}}
            for job in sorted(set(got) | set(secondary)):
                delta = round(got.get(job, 0.0) - float(secondary.get(job, 0.0)), 2)
                if abs(delta) > tolerance:
                    diffs[job] = delta
            return diffs
    ''')


def build_haystack_files() -> dict[str, str]:
    """Assemble the complete 54-file polyglot operations monorepo (~16k+ raw tokens)."""
    files: dict[str, str] = dict(TARGET_FILES_BASE)

    # 38 realistic Python sibling & decoy modules across 9 operations subsystems
    specs = [
        ("ops/ap", "vendor_invoices", "AP vendor invoice staging and approval queue", "billed_tons"),
        ("ops/ap", "duplicate_tickets", "Cross-vendor scale ticket collision detector", "ticket_count"),
        ("ops/ap", "subcontractor_margin", "Subcontractor haul margin reconciliation", "haul_loads"),
        ("ops/ap", "retainage_release", "Prime contract retainage schedule tracker", "retainage_usd"),
        ("ops/ap", "price_escalation", "Material index price-creep monitor", "indexed_units"),
        ("ops/payroll", "certified_export", "Prevailing-wage certified payroll formatter", "regular_hours"),
        ("ops/payroll", "overtime_tiers", "Weekly overtime and doubletime tier splitter", "overtime_hours"),
        ("ops/payroll", "per_diem_rules", "Out-of-region crew per-diem entitlement calculator", "travel_days"),
        ("ops/payroll", "union_fringes", "Craft union benefit and fringe rate accumulator", "craft_hours"),
        ("ops/fleet", "preventive_service", "Heavy equipment PM interval scheduler", "engine_hours"),
        ("ops/fleet", "tire_wear_index", "Dump truck axle tire wear and rotation log", "odometer_miles"),
        ("ops/fleet", "telematics_health", "GPS gateway heartbeat and dropout monitor", "ping_count"),
        ("ops/fleet", "shop_workorders", "Internal shop bay workorder labor tracker", "bay_hours"),
        ("ops/fleet", "fuel_card_import", "Cardlock fuel station CSV parser and receipt normalizer", "card_gallons"),
        ("ops/safety", "dot_inspections", "Pre-trip and post-trip DVIR defect ledger", "defect_count"),
        ("ops/safety", "incident_claims", "Field safety near-miss and OSHA recordable tracker", "claim_count"),
        ("ops/safety", "driver_medicals", "CDL medical certificate expiration watch", "days_remaining"),
        ("ops/gps", "geofence_catalog", "Pit, quarry, and dump polygon catalog loader", "fence_visits"),
        ("ops/gps", "dwell_classifier", "Stationary dwell vs slow-queue movement filter", "dwell_minutes"),
        ("ops/gps", "route_distance", "Loaded vs empty haul leg mileage estimator", "route_miles"),
        ("ops/gps", "boundary_crossings", "Perimeter crossing debounce and hysteresis pass", "crossing_count"),
        ("ops/vendors", "scale_weights", "Quarry scalehouse net-ton weight importer", "net_tons"),
        ("ops/vendors", "dump_fees", "Landfill and disposal tip-fee tariff lookup", "tip_loads"),
        ("ops/vendors", "broker_dispatch", "Hired outside-truck broker manifest sync", "broker_loads"),
        ("ops/vendors", "quarry_allocations", "Daily pit aggregate allocation and quota tracker", "allocated_tons"),
        ("ops/contracts", "bid_items", "Contract bid-item schedule and unit-price table", "bid_qty"),
        ("ops/contracts", "change_orders", "Pending and executed change-order tracker", "co_amount"),
        ("ops/contracts", "fuel_clauses", "Contract diesel escalation baseline index", "base_gallons"),
        ("ops/contracts", "progress_billing", "Monthly AIA progress billing percentage rollup", "pct_complete"),
        ("ops/inventory", "yard_stockpiles", "Material yard stockpile volume survey", "cubic_yards"),
        ("ops/inventory", "aggregate_blends", "Crushed rock and select-borrow blend specs", "blend_tons"),
        ("ops/reports", "weekly_rollup", "Executive weekly job-margin rollup builder", "rollup_loads"),
        ("ops/reports", "cashflow_forecast", "Thirteen-week AP/AR cashflow projection", "forecast_usd"),
        ("ops/reports", "variance_alerts", "Job cost budget-vs-actual variance digest", "variance_usd"),
        ("ops/audit", "export_bundle", "Read-only CSV and JSON audit snapshot exporter", "row_count"),
        ("ops/audit", "schema_checks", "Workbook column schema validator", "check_count"),
        ("ops/schedule", "crew_assignments", "Daily foreman and operator dispatch planner", "crew_count"),
        ("ops/schedule", "equipment_moves", "Lowboy mobilization and equipment transfer log", "move_count"),
    ]
    for idx, (pkg_dir, mod_name, desc, metric) in enumerate(specs, start=1):
        pkg_init = f"{pkg_dir}/__init__.py"
        if pkg_init not in files:
            files[pkg_init] = ""
        files[f"{pkg_dir}/{mod_name}.py"] = _make_distractor_module(
            pkg_dir.replace("/", "."), mod_name, desc, metric, idx
        )

    # 7 polyglot files exercising Tier-245..253 + Core Heals #25-#29 (v12+)
    files["native/telemetry_guard.hpp"] = textwrap.dedent("""\
        #pragma once
        #include <cstdint>
        #include <type_traits>

        struct FrameGuard {
            std::uint64_t seq;
            int payload_bytes() const requires (sizeof(std::uint64_t) == 8) {
                return static_cast<int>(seq & 0xFFu);
            }
        };
    """)
    files["java/RateSchedule.java"] = textwrap.dedent("""\
        public class RateSchedule {
            static final int[] ZONE_MULTIPLIERS = {
                100, 115, 130, 145
            };
            public static int multiplierFor(int zone) {
                return ZONE_MULTIPLIERS[zone % ZONE_MULTIPLIERS.length];
            }
        }
    """)
    files["web/dispatch_client.ts"] = textwrap.dedent("""\
        export interface DispatchRow { truck: string; job: string; loads: number; }
        export const activeFilter /* inline */ = <T extends DispatchRow>(rows: T[]): T[] =>
            rows.filter((r) => r.loads > 0);
    """)
    files["hw/regs.systemrdl"] = textwrap.dedent("""\
        addrmap gateway_ctrl {
          reg status_reg {
            field {} gps_lock[0:0];
          } STATUS @ 0x00;
        };
    """)
    files["mesh/pit_grade.aprepro"] = textwrap.dedent("""\
        # {bench_height = 15.0}
        # {slope_ratio = 1.5}
        create brick x {bench_height} y {slope_ratio} z 2.0
        mesh volume 1
    """)
    files["sim/aquifer.grdecl"] = textwrap.dedent("""\
        SPECGRID
          12 12 4 1 F /
        PORO
          576*0.24 /
        PERMX
          576*140.0 /
    """)
    files["wasm/contract.wai"] = textwrap.dedent("""\
        record haul_span { start_sec: u32, end_sec: u32 }
        verify_span: func(id: string) -> option<haul_span>
    """)
    return files


def materialize_haystack_benchmark_repo(dest: Path) -> tuple[Path, str, str, int]:
    """Build a realistic 54-file git repo with organic co-change history, `base_sha`, and `gold_sha`."""
    dest.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=dest, check=True)
    subprocess.run(["git", "config", "user.email", "bench@prism.local"], cwd=dest, check=True)
    subprocess.run(["git", "config", "user.name", "Prism Bench"], cwd=dest, check=True)

    files = build_haystack_files()
    # Commit 1: initial full monorepo
    for rel, content in files.items():
        fp = dest / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=dest, check=True)
    subprocess.run(["git", "commit", "-q", "--no-verify", "-m", "chore: initial operations monorepo"], cwd=dest, check=True)

    # Commits 2-4: realistic organic co-change history (unrelated subsystem commit + billing/fuel/clock co-changes)
    ap_p = dest / "ops/ap/vendor_invoices.py"
    ap_p.write_text(ap_p.read_text(encoding="utf-8") + "\n# rev 1: verified vendor batch headers\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=dest, check=True)
    subprocess.run(["git", "commit", "-q", "--no-verify", "-m", "chore(ap): note vendor header check"], cwd=dest, check=True)

    for rel, note in (
        ("ops/shared/types.py", "\n# cochange-1: align shared shift and observation types\n"),
        ("ops/fuel/attribution.py", "\n# cochange-1: track shift-weighted fuel splits\n"),
        ("ops/dispatch/shift_clock.py", "\n# cochange-1: align shift clock cutoff constants\n"),
        ("ops/billing/readiness_gate.py", "\n# cochange-1: wire pattern tally input\n"),
        ("tests/test_ops_public.py", "\n# cochange-1: exercise public ops invariants\n"),
    ):
        p = dest / rel
        p.write_text(p.read_text(encoding="utf-8") + note, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=dest, check=True)
    subprocess.run(["git", "commit", "-q", "--no-verify", "-m", "refactor(ops): align shift fuel clock and parity gate"], cwd=dest, check=True)

    # Restore exact clean base versions as base_sha (still keeping the co-change history!)
    for rel, content in TARGET_FILES_BASE.items():
        (dest / rel).write_text(content, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=dest, check=True)
    subprocess.run(["git", "commit", "-q", "--no-verify", "-m", "base: reproduce 3 live-ops regressions"], cwd=dest, check=True)
    base_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=dest, text=True).strip()

    # Gold commit (fixes + sealed O1 holdout test)
    for rel, content in TARGET_FILES_GOLD.items():
        fp = dest / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=dest, check=True)
    subprocess.run(["git", "commit", "-q", "--no-verify", "-m", "gold: fix 3 live-ops regressions + holdout"], cwd=dest, check=True)
    gold_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=dest, text=True).strip()

    non_init_count = len([k for k in files if not k.endswith("__init__.py")])
    return dest, base_sha, gold_sha, non_init_count


def build_haystack_context(
    prism_repo: Path,
    bench_repo: Path,
    ref: str,
    *,
    task: str,
    use_lambdaphone: bool,
    top_k: int = 8,
) -> dict[str, Any]:
    """Build either a whole-repo skeleton (`v9`) or N-Lambdaphone-focused (`v14`) code map."""
    target_sources: dict[str, str] = {}
    for p in sorted(bench_repo.rglob("*")):
        if not p.is_file() or any(part in (".git", "__pycache__", ".pytest_cache") for part in p.parts):
            continue
        rel = p.relative_to(bench_repo).as_posix()
        if rel.endswith(("__init__.py", ".pyc")) or rel.startswith("tests/"):
            continue
        target_sources[rel] = p.read_text(encoding="utf-8")

    script = textwrap.dedent("""\
        import importlib, inspect, json, sys
        from pathlib import Path

        snap = Path(sys.argv[1]).resolve()
        sys.path.insert(0, str(snap))
        bench_root = Path(sys.argv[2]).resolve()
        sources = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
        task = sys.argv[4]
        use_lp = sys.argv[5] == "1"
        top_k = int(sys.argv[6])

        sk = importlib.import_module("prism.skeleton")
        est = getattr(sk, "estimate_tokens", lambda s: max(1, round(len(s.encode("utf-8")) / 4.0)))
        raw_total = sum(est(s) for s in sources.values())

        focused_paths = sorted(sources.keys())
        focus_meta = {"used_lambdaphone": False, "top_hits": []}
        if use_lp:
            lp = importlib.import_module("prism.lambdaphone")
            # Build focus over the real repo (including git co-change + test siblings + graph!)
            fres = lp.focus_repo(bench_root, task, top_k=top_k, use_git_cochange=True)
            picked = [h.path for h in fres.hits if h.path in sources]
            if picked:
                focused_paths = picked
            focus_meta = {
                "used_lambdaphone": True,
                "channels": list(fres.channels_used),
                "top_hits": [{"path": h.path, "score": round(h.score, 3)} for h in fres.hits[:top_k]],
            }

        sub_sources = {k: sources[k] for k in focused_paths if k in sources}
        evs = []
        parsed_files = 0
        for rel, src in sub_sources.items():
            got = tuple(sk.extract_skeleton(src, rel)) if hasattr(sk, "extract_skeleton") else ()
            if got:
                parsed_files += 1
                evs.extend(got)
        if "task" in inspect.signature(sk.compress_skeleton).parameters:
            comp = sk.compress_skeleton(evs, task=task)
        else:
            comp = sk.compress_skeleton(evs)
        rendered = sk.render_skeleton(comp, sub_sources)
        comp_tok = est(rendered)

        # Also check polyglot Tier-245..253 & Core Heals extraction across the full repo
        poly_targets = [
            "native/telemetry_guard.hpp", "java/RateSchedule.java",
            "hw/regs.systemrdl", "mesh/pit_grade.aprepro", "sim/aquifer.grdecl", "wasm/contract.wai",
        ]
        poly_extracted = 0
        for rel in poly_targets:
            if rel in sources and hasattr(sk, "extract_skeleton"):
                pevs = tuple(sk.extract_skeleton(sources[rel], rel))
                if rel == "native/telemetry_guard.hpp":
                    ok = any("payload_bytes" in e.event_id for e in pevs)
                elif rel == "java/RateSchedule.java":
                    ok = any("ZONE_MULTIPLIERS" in e.event_id for e in pevs)
                else:
                    ok = len(pevs) > 0
                if ok:
                    poly_extracted += 1

        print(json.dumps({
            "raw_tokens": raw_total,
            "comp_tokens": comp_tok,
            "files_total": len(sources),
            "files_included": len(sub_sources),
            "parsed_files": parsed_files,
            "poly_extracted": poly_extracted,
            "poly_total": len(poly_targets),
            "focused_paths": focused_paths,
            "focus_meta": focus_meta,
            "text": rendered,
        }))
    """)

    with tempfile.TemporaryDirectory(prefix="prism_haystack_ctx_") as td:
        tdp = Path(td)
        snap = tdp / "snap"
        snap.mkdir()
        arch = subprocess.run(["git", "-C", str(prism_repo), "archive", "--format=tar", ref, "prism"], capture_output=True)
        if arch.returncode != 0:
            raise RuntimeError(arch.stderr.decode("utf-8", errors="replace"))
        with tarfile.open(fileobj=io.BytesIO(arch.stdout), mode="r:") as tf:
            _safe_extract_tar(tf, snap)
        sp = tdp / "sources.json"
        sp.write_text(json.dumps(target_sources), encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, *(["-P"] if sys.version_info >= (3, 11) else []), "-c", script, str(snap), str(bench_repo), str(sp), task, "1" if use_lambdaphone else "0", str(top_k)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or proc.stdout).strip()[:400])
        res = json.loads(proc.stdout.strip().splitlines()[-1])
        tag = f"N-Lambdaphone Top-{res['files_included']}/{res['files_total']} + Multiband EQ" if use_lambdaphone else f"Whole-Repo Skeleton ({res['files_included']}/{res['files_total']} files)"
        res["block"] = (
            f"\n\n--- PRISM PRE-COMPRESSED CODE MAP ({ref} · {tag}: "
            f"{res['raw_tokens']:,} raw tok -> {res['comp_tokens']:,} tok) ---\n{res['text']}"
        )
        # Measure Recall@K on the 3 hidden target bug files
        gold_targets = {"ops/fuel/attribution.py", "ops/dispatch/shift_clock.py", "ops/billing/readiness_gate.py"}
        res["target_recall"] = sum(1 for g in gold_targets if g in res["focused_paths"])
        res["target_total"] = len(gold_targets)
        return res


def run_haystack_live_showdown(
    prism_repo: Path,
    *,
    backends: Sequence[str] = ("claude", "codex", "agy"),
    max_turns: int = 10,
    timeout_seconds: int = 150,
    audit_ledger_path: Path | None = None,
    verbose: bool = True,
) -> dict[str, Any]:
    """Run live 3-model x 3-arm (raw vs v9_whole vs v14_lambdaphone) showdown with PDN/1 fingerprints & SHA-256 ledger."""
    from prism.audit_ledger import PrismAuditLedger, verify_audit_chain
    from prism.driver_lang import BRAKE_OUTCOMES, DriverManeuver, DriverTrip, parse_maneuver
    from prism.fingerprints import (
        build_fingerprints_by_model,
        cluster_verbs_blind,
        compute_sideband_entropy,
        fold_trip_contacts,
    )
    from prism.replay import OutputSetSpec, ReplayArm, run_replay_suite

    with tempfile.TemporaryDirectory(prefix="prism_haystack_live_") as td:
        tdp = Path(td)
        bench_repo, base_sha, gold_sha, file_cnt = materialize_haystack_benchmark_repo(tdp / "bench")
        # Checkout base_sha before focusing so N-Lambdaphone sees ONLY base_sha's history (zero gold leak!)
        subprocess.run(["git", "checkout", "-q", base_sha], cwd=bench_repo, check=True)

        ctx_v9 = build_haystack_context(prism_repo, bench_repo, "829f756", task=HAYSTACK_TASK, use_lambdaphone=False)
        ctx_v14 = build_haystack_context(prism_repo, bench_repo, "HEAD", task=HAYSTACK_TASK, use_lambdaphone=True, top_k=8)

        contexts = {
            "raw": {"block": "", "raw_tokens": ctx_v14["raw_tokens"], "comp_tokens": 0, "files_included": 0, "target_recall": 0, "poly_extracted": 0},
            "v9_whole_repo": ctx_v9,
            "v14_lambdaphone": ctx_v14,
        }

        py = f'"{sys.executable}"'
        out_sets = [
            OutputSetSpec(name="O0_public", verify_cmd=f"{py} -m pytest -q tests/test_ops_public.py"),
            OutputSetSpec(
                name="O1_holdout",
                verify_cmd=f"{py} -m pytest -q tests/test_ops_public.py tests/test_ops_holdout.py",
                commit=gold_sha,
                inject_files=("tests/test_ops_holdout.py",),
            ),
        ]

        arms: list[ReplayArm] = []
        arm_meta: dict[str, tuple[str, str]] = {}
        for backend in backends:
            for ctx_name in ("raw", "v9_whole_repo", "v14_lambdaphone"):
                aname = f"{backend}__{ctx_name}"
                arms.append(
                    ReplayArm(
                        name=aname,
                        prompt=HAYSTACK_TASK + contexts[ctx_name]["block"],
                        use_prism=False,
                        max_turns=max_turns,
                        watchdog_abort=True,
                        watchdog_checkpoint_gate=True,
                        agent_backend=backend,
                    )
                )
                arm_meta[aname] = (backend, ctx_name)

        results = run_replay_suite(
            bench_repo,
            base_sha,
            arms,
            verify_cmd=f"{py} -m pytest -q tests/test_ops_public.py",
            gold_commit=gold_sha,
            output_sets=out_sets,
            agent_backend=backends[0],
            timeout_seconds=timeout_seconds,
            verbose=verbose,
        )

        # Record tamper-evident SHA-256 Audit Ledger (v11) + build live PDN/1 trips & fingerprints (v11/v13)
        ledger_file = audit_ledger_path or (tdp / "haystack_audit.jsonl")
        ledger = PrismAuditLedger(ledger_file, model="triad", agent="replay_matrix", visibility="replay_stream")

        rows: list[dict[str, Any]] = []
        trips: list[DriverTrip] = []
        for r in results:
            backend, ctx_name = arm_meta[r.arm_name]
            u = r.agent_usage or {}
            in_tok = int(u.get("input_tokens") or 0)
            cr_tok = int(u.get("cache_read_input_tokens") or 0)
            cc_tok = int(u.get("cache_creation_input_tokens") or 0)
            out_tok = int(u.get("output_tokens") or 0)
            tot_in = in_tok + cr_tok + cc_tok
            cache_hit_pct = round(100.0 * cr_tok / tot_in, 1) if tot_in > 0 else 0.0
            o0 = (r.output_horizons or {}).get("O0_public", {})
            o1 = (r.output_horizons or {}).get("O1_holdout", {})
            pd = r.patch_delta or {}

            mvs: list[DriverManeuver] = []
            for rec in r.driver_trace:
                pdn_s = str(rec.get("pdn") or "")
                if pdn_s:
                    try:
                        mv = parse_maneuver(pdn_s)
                        ph = tuple(str(h) for h in (rec.get("path_hashes") or ()) if isinstance(h, str))
                        if ph:
                            mv = replace(mv, path_hashes=ph)
                        mvs.append(mv)
                    except ValueError:
                        pass
            trip = DriverTrip(
                trip_id=r.arm_name,
                model=f"{backend}:{ctx_name}",
                agent=backend,
                visibility="replay_stream",
                source=f"haystack:{r.arm_name}",
                maneuvers=tuple(mvs),
            )
            trips.append(trip)
            se = compute_sideband_entropy(mvs)
            fc = fold_trip_contacts(mvs)
            brakes = sum(1 for m in mvs if m.outcome in BRAKE_OUTCOMES)

            # Append into SHA-256 hash-chained audit ledger
            ledger.record_tool_call(
                "prism_packet" if ctx_name != "raw" else "raw_baseline",
                {"arm": r.arm_name, "context": ctx_name, "files_included": contexts[ctx_name]["files_included"]},
                {
                    "o0_pass": bool(o0.get("passed", r.verify_passed)),
                    "o1_pass": bool(o1.get("passed", False)),
                    "prompt_tokens": r.effective_prompt_tokens,
                    "output_tokens": out_tok,
                    "turns": r.assistant_turns,
                },
                elapsed_ms=int(r.elapsed_seconds * 1000),
                model=backend,
                agent=backend,
            )

            rows.append(
                {
                    "arm": r.arm_name,
                    "backend": backend,
                    "context": ctx_name,
                    "prompt_tokens": r.effective_prompt_tokens,
                    "o0_public_pass": bool(o0.get("passed", r.verify_passed)),
                    "o1_holdout_pass": bool(o1.get("passed", False)),
                    "turns": r.assistant_turns,
                    "tool_turns": r.tool_turns,
                    "elapsed_s": r.elapsed_seconds,
                    "input_tokens": in_tok,
                    "cache_read_tokens": cr_tok,
                    "cache_hit_pct": cache_hit_pct,
                    "output_tokens": out_tok,
                    "churn_ratio_vs_gold": pd.get("churn_ratio_vs_gold"),
                    "watchdog_status": r.watchdog_status,
                    "watchdog_aborted": r.watchdog_aborted,
                    "maneuvers": len(mvs),
                    "brakes": brakes,
                    "sideband_entropy_bits": se.get("entropy_bits"),
                    "fold_contacts": fc.get("total_contacts", 0),
                    "driver_trip_pdn": r.driver_trip_pdn[:300],
                }
            )

        chain_check = verify_audit_chain(ledger_file)
        # Group fingerprints by backend (claude vs codex vs agy)
        by_backend_trips = [
            DriverTrip(
                trip_id=t.trip_id,
                model=t.agent,
                agent=t.agent,
                visibility=t.visibility,
                source=t.source,
                maneuvers=t.maneuvers,
            )
            for t in trips
        ]
        fps = build_fingerprints_by_model(by_backend_trips)
        clusters = cluster_verbs_blind(by_backend_trips)
        return {
            "repo_files": file_cnt,
            "context_comparison": {
                "v9_whole_repo": {k: v for k, v in ctx_v9.items() if k not in ("text", "block")},
                "v14_lambdaphone": {k: v for k, v in ctx_v14.items() if k not in ("text", "block")},
            },
            "rows": rows,
            "audit_chain": asdict(chain_check),
            "fingerprints_by_backend": {
                m: {
                    "trips": af.trips,
                    "total_maneuvers": af.total_maneuvers,
                    "fingerprint_code": af.fingerprint_code,
                    "sideband_entropy_bits": af.sideband_entropy_bits,
                    "top_action_bigrams": list(af.top_action_bigrams[:4]),
                    "axes": dict(af.axes),
                }
                for m, af in fps.items()
            },
            "blind_verb_clusters": clusters,
        }


if __name__ == "__main__":
    repo = Path(__file__).resolve().parents[1]
    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    audit_path = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    res = run_haystack_live_showdown(repo, audit_ledger_path=audit_path, verbose=True)
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(res["context_comparison"], indent=2))
    for row in res["rows"]:
        print(
            f"{row['arm']:24s} prompt={row['prompt_tokens']:5d} O0={row['o0_public_pass']} O1={row['o1_holdout_pass']} "
            f"turns={row['turns']:2d} t={row['elapsed_s']:5.1f}s out={row['output_tokens']:5d} "
            f"mvs={row['maneuvers']:2d} brakes={row['brakes']} H={row['sideband_entropy_bits']} pdn={row['driver_trip_pdn'][:60]}"
        )
    print("AUDIT_CHAIN:", res["audit_chain"]["ok"], "entries=", res["audit_chain"]["entry_count"], "sha=", res["audit_chain"]["head_sha256"][:16])
