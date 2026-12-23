"""Self-Healing Phase-Lattice Double Helix with Free Movement Inside Fixed 90° Intervals.

Instead of forcing circling models to stay rigidly frozen at exact multiples of 90° (or
staying wounded when one agent times out, trips SPL, or collapses onto a sibling's blind
spot), this engine partitions `[0°, 360°)` into **fixed 90° (or 180°) quadrant corridors**
and applies four mechanical self-healing rules:

  1. **Free Motion Within Fixed 90° Intervals (`FREE_CORRIDOR_SEEK`):**
     Each agent owns its fixed `90°` interval `[origin + 90*k, origin + 90*(k+1))` (with soft
     `wall_margin_deg` padding) and may move **freely** inside that interval to lock onto the
     highest-signal, lowest-overlap VBAP cone / AC seam. This guarantees full 4-quadrant
     coverage without wasting an agent on a dead angle.
  2. **Quadrant-Collision / Phase-Collapse Heal (`QUADRANT_MIGRATE`):**
     If two agents drift into the same `90°` interval (or crowd closer than `min_separation_deg`),
     keeps the stronger/better-grounded agent and migrates the colliding peer into the vacant
     `90°` interval at that corridor's peak signal angle.
  3. **Dead / Blocked Agent Recovery (`RESPAWN_CROSS_FAMILY` or `APERTURE_REBALANCE`):**
     If an agent fails (`TIMEOUT`, `SECURITY_BLOCK`, `WORKLOAD_FAIL`, `ERROR`, `DEAD`, or
     `UNSPECIFIED`), either respawns a healthy replacement from a **different vendor family**
     (avoiding both the failed model and its `180°` antipode's family) OR smoothly re-partitions
     `[0°, 360°)` across the surviving agents (`4 -> 3` at `120°`, `3 -> 2` at `180°`) so no
     blind sector goes dark.
  4. **Blind-Zone / Coverage-Lift Verification:**
     Measures before-vs-after unique file coverage, minimum inter-agent angular separation,
     corridor occupancy, and final Kuramoto order parameter `R`.

Strictly acyclic (`prism.helix_self_heal` imports ONLY stdlib + `prism.resonance`).
Python 3.10+ stdlib only. Zero external dependencies.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import math
import random
from typing import Any, Callable, Mapping, Sequence

from prism.resonance import compute_kuramoto_order

__all__ = [
    "SelfHealPolicy",
    "QuadrantCorridor",
    "build_quadrant_corridors",
    "corridor_index_for_angle",
    "clamp_angle_to_corridor",
    "seek_best_corridor_angle",
    "self_heal_helix_ring",
    "format_self_heal_report",
]

_UNHEALTHY_STATUSES: frozenset[str] = frozenset(
    {"TIMEOUT", "SECURITY_BLOCK", "WORKLOAD_FAIL", "ERROR", "DEAD", "FAILED", "CRASHED"}
)


@dataclass(frozen=True)
class SelfHealPolicy:
    """Flexible rule set governing self-healing & free motion within fixed 90° intervals."""

    corridor_width_deg: float = 90.0
    allow_free_corridor_motion: bool = True
    wall_margin_deg: float = 5.0
    min_separation_deg: float = 45.0
    probe_step_deg: float = 3.0
    refine_one_degree: bool = True
    enable_respawn: bool = True
    enable_aperture_fallback: bool = True
    overlap_penalty: float = 0.25
    unique_file_bonus: float = 0.35


@dataclass(frozen=True)
class QuadrantCorridor:
    """One fixed angular interval `[start_deg, end_deg)` inside which an agent moves freely."""

    index: int
    label: str
    start_deg: float
    end_deg: float
    center_deg: float
    safe_min_deg: float
    safe_max_deg: float
    width_deg: float


def _wrap_360(deg: float) -> float:
    val = float(deg)
    if not math.isfinite(val):
        raise ValueError(f"Angle must be finite, got {deg!r}")
    w = round(val % 360.0, 4)
    return 0.0 if w >= 360.0 else w


def _angular_sep(a_deg: float, b_deg: float) -> float:
    a = _wrap_360(a_deg)
    b = _wrap_360(b_deg)
    diff = abs((a - b) % 360.0)
    return min(diff, 360.0 - diff)


def build_quadrant_corridors(
    num_corridors: int = 4,
    *,
    origin_deg: float = 0.0,
    wall_margin_deg: float = 5.0,
) -> list[QuadrantCorridor]:
    """Partition `[0°, 360°)` into `num_corridors` fixed intervals (default: 4 fixed `90°` intervals)."""
    if num_corridors < 1 or num_corridors > 8:
        raise ValueError(f"num_corridors must be in 1..8, got {num_corridors!r}")
    width = 360.0 / float(num_corridors)
    margin = max(0.0, min(float(wall_margin_deg), width * 0.25))
    labels_4 = ("Q0[0°-90°]", "Q1[90°-180°]", "Q2[180°-270°]", "Q3[270°-360°]")
    labels_2 = ("H0[0°-180°]", "H1[180°-360°]")
    corridors: list[QuadrantCorridor] = []
    for k in range(num_corridors):
        start = _wrap_360(origin_deg + k * width)
        end = _wrap_360(origin_deg + (k + 1) * width)
        center = _wrap_360(origin_deg + (k + 0.5) * width)
        s_min = _wrap_360(origin_deg + k * width + margin)
        s_max = _wrap_360(origin_deg + (k + 1) * width - margin)
        lbl = (
            labels_4[k]
            if num_corridors == 4
            else (labels_2[k] if num_corridors == 2 else f"C{k}[{int(k * width)}°-{int((k + 1) * width)}°]")
        )
        corridors.append(
            QuadrantCorridor(
                index=k,
                label=lbl,
                start_deg=start,
                end_deg=end,
                center_deg=center,
                safe_min_deg=s_min,
                safe_max_deg=s_max,
                width_deg=round(width, 4),
            )
        )
    return corridors


def corridor_index_for_angle(angle_deg: float, *, origin_deg: float = 0.0, num_corridors: int = 4) -> int:
    """Return which fixed angular interval `[0 .. num_corridors-1]` contains `angle_deg`."""
    width = 360.0 / float(max(1, num_corridors))
    rel = (float(angle_deg) - float(origin_deg)) % 360.0
    return min(num_corridors - 1, int(rel // width))


def clamp_angle_to_corridor(
    angle_deg: float,
    corridor: QuadrantCorridor,
    *,
    origin_deg: float = 0.0,
    wall_margin_deg: float = 5.0,
) -> float:
    """Project any angle smoothly into `[corridor_start + margin, corridor_end - margin]`."""
    safe_angle = _wrap_360(angle_deg)
    safe_origin = _wrap_360(origin_deg)
    margin = max(0.0, min(float(wall_margin_deg), corridor.width_deg * 0.25))
    lo = corridor.index * corridor.width_deg + margin
    hi = (corridor.index + 1) * corridor.width_deg - margin
    rel = (safe_angle - safe_origin) % 360.0
    # Compute shortest signed offset into [lo, hi]
    if lo <= rel <= hi:
        return _wrap_360(safe_origin + rel)
    d_lo = _angular_sep(safe_origin + rel, safe_origin + lo)
    d_hi = _angular_sep(safe_origin + rel, safe_origin + hi)
    chosen = lo if d_lo <= d_hi else hi
    return _wrap_360(safe_origin + chosen)


def seek_best_corridor_angle(
    corridor: QuadrantCorridor,
    eval_fn: Callable[[float], Mapping[str, Any]],
    *,
    origin_deg: float = 0.0,
    policy: SelfHealPolicy = SelfHealPolicy(),
    claimed_files: set[str] | None = None,
    neighbor_angles: Sequence[float] = (),
    current_angle_deg: float | None = None,
) -> dict[str, Any]:
    """Allow an agent to move freely inside its fixed `90°` interval to lock onto peak non-overlapping signal."""
    safe_origin = _wrap_360(origin_deg)
    safe_cur = _wrap_360(current_angle_deg) if current_angle_deg is not None else None
    margin = max(0.0, min(float(policy.wall_margin_deg), corridor.width_deg * 0.25))
    lo = corridor.index * corridor.width_deg + margin
    hi = (corridor.index + 1) * corridor.width_deg - margin
    step = max(1.0, float(policy.probe_step_deg))
    claimed = claimed_files or set()

    def _score(rel_offset: float) -> tuple[float, float, dict[str, Any]]:
        az = _wrap_360(safe_origin + rel_offset)
        ev = dict(eval_fn(az))
        files = list(ev.get("active_files") or [])
        raw_card = ev.get("cardioid_response", 0.0)
        card = float(raw_card) if raw_card is not None else 0.0
        new_files = [f for f in files if f not in claimed]
        overlap_files = [f for f in files if f in claimed]
        crowd_pen = 0.0
        for na in neighbor_angles:
            sep = _angular_sep(az, na)
            if sep < policy.min_separation_deg:
                crowd_pen += 0.5 * (policy.min_separation_deg - sep) / max(1.0, policy.min_separation_deg)
        score = card + policy.unique_file_bonus * len(new_files) - policy.overlap_penalty * len(overlap_files) - crowd_pen
        # Tiny tie-breaker preferring smaller displacement from current angle or corridor center
        anchor = corridor.center_deg if safe_cur is None else safe_cur
        score -= 1e-4 * _angular_sep(az, anchor)
        return round(score, 6), az, ev

    # Coarse sweep across the entire free corridor
    candidates: list[float] = []
    cur = lo
    while cur <= hi + 1e-9:
        candidates.append(min(hi, cur))
        cur += step
    if safe_cur is not None:
        rel_cur = (safe_cur - safe_origin) % 360.0
        if lo <= rel_cur <= hi:
            candidates.append(rel_cur)

    best_rel = (lo + hi) * 0.5
    best_score, best_az, best_ev = _score(best_rel)
    for rel in candidates:
        sc, az, ev = _score(rel)
        if sc > best_score:
            best_rel, best_score, best_az, best_ev = rel, sc, az, ev

    # Fine ±1° local polish around the corridor winner
    if policy.refine_one_degree:
        for delta in (-2.0, -1.0, 1.0, 2.0):
            cand = best_rel + delta
            if lo <= cand <= hi:
                sc, az, ev = _score(cand)
                if sc > best_score:
                    best_rel, best_score, best_az, best_ev = cand, sc, az, ev

    raw_best_card = best_ev.get("cardioid_response", 0.0)
    return {
        "corridor_index": corridor.index,
        "corridor_label": corridor.label,
        "azimuth_deg": best_az,
        "score": best_score,
        "active_files": list(best_ev.get("active_files") or []),
        "cardioid_response": float(raw_best_card) if raw_best_card is not None else 0.0,
    }


def _is_slot_unhealthy(slot: Mapping[str, Any]) -> tuple[bool, str]:
    status = str(slot.get("status") or "").upper()
    if status in _UNHEALTHY_STATUSES:
        return True, f"status={status}"
    if slot.get("ok") is False:
        return True, "ok=False"
    verdict = str(slot.get("verdict") or "").upper()
    if verdict == "UNSPECIFIED" and slot.get("executed") is True:
        return True, "verdict=UNSPECIFIED"
    return False, ""


def _pick_cross_family_replacement(
    failed_slot: Mapping[str, Any],
    *,
    antipode_family: str | None,
    active_aliases: set[str],
    model_pool: Sequence[Mapping[str, Any]],
    rng: random.Random,
    failed_aliases: set[str] | frozenset[str] = frozenset(),
) -> Mapping[str, Any] | None:
    failed_alias = str(failed_slot.get("model_alias") or failed_slot.get("partner") or "").lower()
    failed_fam = str(failed_slot.get("family") or "").lower()
    blocked_aliases = set(failed_aliases)
    if failed_alias:
        blocked_aliases.add(failed_alias)
    # Prefer unused model from a vendor family distinct from BOTH the failed model and its 180° antipode
    tiers: list[list[Mapping[str, Any]]] = [[], [], []]
    for m in model_pool:
        alias = str(m.get("alias") or "").lower()
        fam = str(m.get("family") or "").lower()
        if not alias or alias in blocked_aliases:
            continue
        if alias not in active_aliases and fam != failed_fam and (not antipode_family or fam != antipode_family):
            tiers[0].append(m)
        elif fam != failed_fam and (not antipode_family or fam != antipode_family):
            tiers[1].append(m)
        elif fam != failed_fam:
            tiers[2].append(m)
    for bucket in tiers:
        if bucket:
            return rng.choice(bucket)
    return None


def self_heal_helix_ring(
    slots: Sequence[Mapping[str, Any]],
    *,
    eval_fn: Callable[[float], Mapping[str, Any]] | None = None,
    origin_deg: float = 0.0,
    model_pool: Sequence[Mapping[str, Any]] = (),
    policy: SelfHealPolicy = SelfHealPolicy(),
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Run 4-stage self-healing + free 90°-corridor optimization on a 2- or 4-agent Helix ring."""
    if not slots:
        return {"ok": False, "self_healed": False, "heal_actions": [], "slots": [], "corridors_covered": 0}

    prng = rng if rng is not None else random.Random(0)
    working = [dict(s) for s in slots]
    n_init = len(working)
    heal_actions: list[dict[str, Any]] = []

    # Baseline unique file coverage before self-healing
    before_files: set[str] = set()
    for s in working:
        if eval_fn is not None and s.get("azimuth_deg") is not None:
            before_files.update(eval_fn(float(s["azimuth_deg"])).get("active_files") or [])
        else:
            before_files.update(s.get("active_files") or s.get("vbap_files") or [])

    # Stage 1: Health Triage -> Cross-Family Respawn OR Dynamic Aperture Rebalance
    surviving: list[dict[str, Any]] = []
    effective_slots = list(working)
    active_aliases = {str(s.get("model_alias") or s.get("partner") or "").lower() for s in working}
    failed_aliases = {
        str(s.get("model_alias") or s.get("partner") or "").lower()
        for s in working
        if _is_slot_unhealthy(s)[0]
    }
    for idx, sl in enumerate(working):
        unhealthy, reason = _is_slot_unhealthy(sl)
        if not unhealthy:
            surviving.append(sl)
            continue
        antipode = effective_slots[(idx + n_init // 2) % n_init] if n_init >= 2 else None
        anti_fam = str(antipode.get("family") or "").lower() if antipode else None
        repl = (
            _pick_cross_family_replacement(
                sl,
                antipode_family=anti_fam,
                active_aliases=active_aliases,
                model_pool=model_pool,
                rng=prng,
                failed_aliases=failed_aliases,
            )
            if (policy.enable_respawn and model_pool)
            else None
        )
        if repl is not None:
            old_m = str(sl.get("model_alias") or sl.get("partner") or "?")
            new_sl = dict(sl)
            new_sl["partner"] = str(repl.get("runner") or repl.get("alias"))
            new_sl["model_alias"] = str(repl.get("alias"))
            new_sl["family"] = str(repl.get("family") or "")
            new_sl["model_id"] = str(repl.get("model_id") or "")
            new_sl["status"] = "RESPAWNED"
            new_sl["ok"] = True
            new_sl.pop("verdict", None)
            new_sl.pop("executed", None)
            new_sl["respawned_from"] = old_m
            active_aliases.add(str(repl.get("alias")).lower())
            effective_slots[idx] = new_sl
            surviving.append(new_sl)
            heal_actions.append(
                {
                    "action": "RESPAWN_CROSS_FAMILY",
                    "slot_id": str(sl.get("slot_id", f"S{idx}")),
                    "reason": reason,
                    "from_model": old_m,
                    "to_model": str(repl.get("alias")),
                    "to_family": str(repl.get("family") or ""),
                }
            )
        elif policy.enable_aperture_fallback:
            heal_actions.append(
                {
                    "action": "APERTURE_REBALANCE",
                    "slot_id": str(sl.get("slot_id", f"S{idx}")),
                    "reason": f"{reason}; no replacement in pool -> expanding surviving corridors",
                }
            )
        else:
            surviving.append(sl)

    if not surviving:
        return {
            "ok": False,
            "self_healed": False,
            "heal_actions": heal_actions,
            "slots": [],
            "corridors_covered": 0,
            "total_corridors": n_init,
            "reason": "all_slots_failed",
        }

    # Build fixed angular corridors (default 90° for 4 agents, dynamically re-spaced if aperture shrunk!)
    num_corridors = len(surviving)
    corridors = build_quadrant_corridors(
        num_corridors,
        origin_deg=origin_deg,
        wall_margin_deg=policy.wall_margin_deg,
    )

    # Stage 2: Detect Quadrant Collisions / Vacant Corridors & Migrate Colliding Peers
    occupied: dict[int, list[int]] = {c.index: [] for c in corridors}
    for i, sl in enumerate(surviving):
        obs_v = sl.get("observed_angle_deg")
        az_v = sl.get("azimuth_deg")
        raw_az = float(obs_v if obs_v is not None else (az_v if az_v is not None else corridors[i].center_deg))
        c_idx = corridor_index_for_angle(raw_az, origin_deg=origin_deg, num_corridors=num_corridors)
        occupied[c_idx].append(i)

    vacant = [c_idx for c_idx, members in occupied.items() if not members]
    assigned_corridor: dict[int, int] = {}
    for c_idx, members in occupied.items():
        if not members:
            continue
        # Keep the strongest/first agent in this corridor; migrate duplicates into vacant corridors
        members_sorted = sorted(
            members,
            key=lambda m_i: (-(float(surviving[m_i].get("cardioid_response")) if surviving[m_i].get("cardioid_response") is not None else 0.0), m_i),
        )
        assigned_corridor[members_sorted[0]] = c_idx
        for extra_i in members_sorted[1:]:
            if vacant:
                dest_c = vacant.pop(0)
                obs_az = surviving[extra_i].get("observed_angle_deg")
                az_fallback = surviving[extra_i].get("azimuth_deg")
                old_az = float(obs_az if obs_az is not None else (az_fallback if az_fallback is not None else 0.0))
                assigned_corridor[extra_i] = dest_c
                new_az = corridors[dest_c].center_deg
                surviving[extra_i]["azimuth_deg"] = new_az
                heal_actions.append(
                    {
                        "action": "QUADRANT_MIGRATE",
                        "slot_id": str(surviving[extra_i].get("slot_id", f"S{extra_i}")),
                        "reason": f"phase_collapse_in_{corridors[c_idx].label}",
                        "from_deg": round(old_az, 2),
                        "to_deg": new_az,
                        "to_corridor": corridors[dest_c].label,
                    }
                )
            else:
                assigned_corridor[extra_i] = c_idx

    # Stage 3: Free Movement Inside Fixed 90° Intervals (Peak-Seeking + Wrap-Around Separation + Monotonic Coverage Guard)
    had_structural_wound = any(
        a["action"] in ("RESPAWN_CROSS_FAMILY", "APERTURE_REBALANCE", "QUADRANT_MIGRATE")
        for a in heal_actions
    )
    snapshot_before_seek = [dict(s) for s in surviving]
    claimed_files: set[str] = set()
    placed_angles: list[float] = []
    seek_actions: list[dict[str, Any]] = []

    for i, sl in enumerate(surviving):
        c_idx = assigned_corridor[i]
        corr = corridors[c_idx]
        cur_az = float(sl.get("azimuth_deg", corr.center_deg))
        if policy.allow_free_corridor_motion and eval_fn is not None:
            # Include all already-placed angles AND upcoming corridors' current angles to prevent Q3<->Q0 wrap-around crowding
            other_angles = [
                *placed_angles,
                *[float(surviving[j].get("azimuth_deg", corridors[assigned_corridor[j]].center_deg)) for j in range(i + 1, len(surviving))],
            ]
            seek = seek_best_corridor_angle(
                corr,
                eval_fn,
                origin_deg=origin_deg,
                policy=policy,
                claimed_files=claimed_files,
                neighbor_angles=other_angles,
                current_angle_deg=cur_az,
            )
            new_az = seek["azimuth_deg"]
            if _angular_sep(cur_az, new_az) >= 0.5:
                seek_actions.append(
                    {
                        "action": "FREE_CORRIDOR_SEEK",
                        "slot_id": str(sl.get("slot_id", f"S{i}")),
                        "corridor": corr.label,
                        "from_deg": round(cur_az, 2),
                        "to_deg": new_az,
                        "cardioid_response": seek["cardioid_response"],
                    }
                )
            sl["azimuth_deg"] = new_az
            sl["active_files"] = seek["active_files"]
            sl["vbap_files"] = seek["active_files"]
            sl["cardioid_response"] = seek["cardioid_response"]
            claimed_files.update(seek["active_files"])
        else:
            clamped = clamp_angle_to_corridor(cur_az, corr, origin_deg=origin_deg, wall_margin_deg=policy.wall_margin_deg)
            sl["azimuth_deg"] = clamped
            if eval_fn is not None:
                ev = eval_fn(clamped)
                sl["active_files"] = list(ev.get("active_files") or [])
                sl["vbap_files"] = sl["active_files"]
                sl["cardioid_response"] = float(ev.get("cardioid_response", 0.0))
                claimed_files.update(sl["active_files"])
            else:
                claimed_files.update(sl.get("active_files") or sl.get("vbap_files") or [])

        sl["corridor_index"] = corr.index
        sl["corridor_label"] = corr.label
        sl["corridor_bounds_deg"] = [corr.start_deg, corr.end_deg]
        placed_angles.append(float(sl["azimuth_deg"]))

    # Monotonic non-regression guard: on a healthy ring, never accept a free-corridor move that
    # loses unique file coverage OR drops below min_separation_deg!
    if policy.allow_free_corridor_motion and eval_fn is not None and not had_structural_wound:
        cand_min_sep = 360.0
        for i in range(len(placed_angles)):
            for j in range(i + 1, len(placed_angles)):
                cand_min_sep = min(cand_min_sep, _angular_sep(placed_angles[i], placed_angles[j]))
        if len(claimed_files) < len(before_files) or (len(placed_angles) >= 2 and cand_min_sep < policy.min_separation_deg):
            # Roll back to pre-seek angles (clamped gently only if outside corridor) preserving full unique coverage
            surviving = snapshot_before_seek
            claimed_files = set()
            placed_angles = []
            seek_actions = []
            for i, sl in enumerate(surviving):
                corr = corridors[assigned_corridor[i]]
                az = float(sl.get("azimuth_deg", corr.center_deg))
                ev = eval_fn(az)
                sl["active_files"] = list(ev.get("active_files") or [])
                sl["vbap_files"] = sl["active_files"]
                sl["cardioid_response"] = float(ev.get("cardioid_response", 0.0))
                sl["corridor_index"] = corr.index
                sl["corridor_label"] = corr.label
                sl["corridor_bounds_deg"] = [corr.start_deg, corr.end_deg]
                claimed_files.update(sl["active_files"])
                placed_angles.append(az)
    heal_actions.extend(seek_actions)

    # Stage 4: Compute Post-Heal Geometry & Coverage Telemetry
    min_sep = 360.0
    for i in range(len(placed_angles)):
        for j in range(i + 1, len(placed_angles)):
            min_sep = min(min_sep, _angular_sep(placed_angles[i], placed_angles[j]))
    if len(placed_angles) < 2:
        min_sep = 360.0

    kur_r = round(float(compute_kuramoto_order([math.radians(a) for a in placed_angles]).order_r), 6) if len(placed_angles) >= 2 else 1.0
    corridors_hit = len({int(s["corridor_index"]) for s in surviving})
    after_files = set(claimed_files)
    coverage_gain = len(after_files) - len(before_files)

    return {
        "ok": corridors_hit == num_corridors and all(not _is_slot_unhealthy(s)[0] for s in surviving),
        "self_healed": bool(heal_actions),
        "heal_action_count": len(heal_actions),
        "heal_actions": heal_actions,
        "policy": asdict(policy),
        "corridor_width_deg": round(360.0 / float(num_corridors), 2),
        "corridors_covered": corridors_hit,
        "total_corridors": num_corridors,
        "min_separation_deg": round(min_sep, 2),
        "kuramoto_order_r": kur_r,
        "unique_files_before": len(before_files),
        "unique_files_after": len(after_files),
        "coverage_gain_files": coverage_gain,
        "slots": surviving,
    }


def format_self_heal_report(res: Mapping[str, Any]) -> str:
    lines = [
        f"Self-Heal Ring : ok={res.get('ok')} | healed={res.get('self_healed')} ({res.get('heal_action_count', 0)} action(s)) | "
        f"corridors={res.get('corridors_covered')}/{res.get('total_corridors')} ({res.get('corridor_width_deg')}° each)",
        f"  Geometry     : min_sep={res.get('min_separation_deg')}° | R={res.get('kuramoto_order_r')} | "
        f"unique_files={res.get('unique_files_before')}->{res.get('unique_files_after')} ({res.get('coverage_gain_files', 0):+d})",
    ]
    for act in (res.get("heal_actions") or [])[:8]:
        lines.append(f"  - [{act.get('action')}] {act.get('slot_id')}: { {k: v for k, v in act.items() if k not in ('action', 'slot_id')} }")
    return "\n".join(lines)
