"""Zero-dependency Prism Helix, Double-Helix (180°) & Quad-Helix (90°) orchestrator.

Helix Geometry & Angular Control:
  - **Single Helix (`prism helix`, 1 peer model + SPL):** Rotates chronologically up or down a
    git branch, separating **Code motion** (files, LOC, Prism skeleton symbol deltas, AST defects)
    from **Dynamic AC motion** (`.ac` laws, expanded observations, Astra AC 0.20 verified vs.
    predicted support via `prism.ac.assess`, and backward-compatible `default` extension checks).
  - **Double Helix (`prism double-helix`, 2 peer models at 180°):** Places 2 additional models
    strictly **180° apart** (`theta`, `theta + 180°`) circling up (`+1`) or down (`-1`) the git
    branch around the fork point (`merge-base`), each receiving an Ambisonic B-Format view
    steered to its antipodal angle across **Code, Prompt, AC, and SHA-256-pinned Local Datasets**.
  - **Quad Helix (`prism double-helix --models 4` / `prism quad-helix`, 4 models at 90° corners):**
    Places 4 models at **90° orthogonal corners** (`0°, 90°, 180°, 270°` + pitch rotation) to
    provide full `I/Q` quadrature demodulation (`atan2(Q, I)`), expose Prism's `X = 0` lateral
    terminator (`±90°` VBAP cone lift), and eliminate the 2-model quadrature blind spot.
  - **Shot-Angle Extraction & `±1°` Micro-Iteration:** Extracts exact shot angles from Prism's
    B-Format `(W, X, Y, Z)` field, 4-surface `(I, Q)` compass, and 90° quadrature corners, then
    probes **`+1°` forward and `-1°` back** for all circling models on CPU (coupled rigid rotation
    preserving `180°`/`90°` + differential trim restoring collapsed phase + exact 1° VBAP cone
    boundary crossings).

Safe by default: read-only analysis + dry-run SPL/Tag-Team plans unless `--exec` / `--exec-spl`
is explicitly requested, and zero implicit network fetches unless `dataset pull` / `--pull-datasets`
is explicitly invoked. Python 3.10+ stdlib only.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
import datetime
import hashlib
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any, Mapping, Sequence
import urllib.error
import urllib.parse
import urllib.request

from prism import ac as prism_ac
from prism._safe_io import safe_read_regular_file
from prism.ac.syntax import _identity as _ac_identity
from prism.defects import scan_python_defects
from prism.dsp_fx import ambisonic_bformat_encode, solve_vbap_3d
from prism.eidophone import _is_test_rel
from prism.helix_recursive import (
    MODEL_ROSTER,
    PROPAGATION_ACTIONS,
    ModelCandidate,
    analyze_branch_divergence,
    build_disagreement_pipe_packet,
    compute_snapshot_energy,
    energy_strictly_improves,
    format_recursive_helix_report,
    format_stats_leaderboard,
    materialize_causal_cone,
    parse_model_pool,
    propose_ac_refinement,
    record_recursive_stats,
    resolve_model_candidate,
    run_recursive_helix,
    sample_random_pair,
    sample_random_quad,
    suggest_blame_anchor,
    summarize_recursive_stats,
)
from prism.helix_self_heal import (
    QuadrantCorridor,
    SelfHealPolicy,
    build_quadrant_corridors,
    clamp_angle_to_corridor,
    corridor_index_for_angle,
    format_self_heal_report,
    seek_best_corridor_angle,
    self_heal_helix_ring,
)
from prism.helix_spl import (
    SPL_BACKENDS,
    SPL_FLAVORS,
    build_per_agent_spl_specs,
    build_spl_helix_spec,
    extract_tar_bytes_safely,
    materialize_git_snapshot,
    reconcile_helix_verdicts,
    run_per_agent_spl_pool,
    run_spl_gate,
)
from prism.lang_registry import resolve_extractor_name
from prism.prompt_lint import lint_prompt
from prism.resonance import compute_kuramoto_order
from prism.security_gate import SecurityError, _matches_deny_list
from prism.skeleton import SUPPORTED_SKELETON_SUFFIXES, extract_skeleton
from prism.tag_team import plan_tag_team, run_tag_team
from prism.watchdog import analyze_trajectory

__all__ = [
    "HELIX_MODES",
    "SINGLE_PARTNERS",
    "DEFAULT_DOUBLE_PARTNERS",
    "DEFAULT_QUAD_PARTNERS",
    "SPL_FLAVORS",
    "SPL_BACKENDS",
    "BUILTIN_DATASETS",
    "DatasetSpec",
    "HelixTurn",
    "HelixOrbitReport",
    "ensure_helix_ring",
    "extract_shot_angle",
    "step_helix_one_degree",
    "iterate_helix_angles",
    "measure_model_shot_angle",
    "analyze_helix_orbit",
    "format_helix_report",
    "build_spl_helix_spec",
    "run_spl_gate",
    "build_staggered_spacetime_cell",
    "extract_tar_bytes_safely",
    "materialize_git_snapshot",
    "build_per_agent_spl_specs",
    "run_per_agent_spl_pool",
    "reconcile_helix_verdicts",
    "ModelCandidate",
    "MODEL_ROSTER",
    "PROPAGATION_ACTIONS",
    "resolve_model_candidate",
    "parse_model_pool",
    "sample_random_pair",
    "sample_random_quad",
    "analyze_branch_divergence",
    "build_disagreement_pipe_packet",
    "materialize_causal_cone",
    "compute_snapshot_energy",
    "energy_strictly_improves",
    "propose_ac_refinement",
    "suggest_blame_anchor",
    "record_recursive_stats",
    "summarize_recursive_stats",
    "format_stats_leaderboard",
    "format_recursive_helix_report",
    "run_recursive_helix",
    "SelfHealPolicy",
    "QuadrantCorridor",
    "build_quadrant_corridors",
    "corridor_index_for_angle",
    "clamp_angle_to_corridor",
    "seek_best_corridor_angle",
    "self_heal_helix_ring",
    "format_self_heal_report",
    "list_local_datasets",
    "index_local_datasets",
    "pull_local_datasets",
    "verify_local_datasets",
    "run_helix",
    "run_double_helix",
    "main",
]

HELIX_MODES: tuple[str, ...] = ("helix", "double-helix", "quad-helix")
SINGLE_PARTNERS: tuple[str, ...] = ("claude", "codex", "gemini")
DEFAULT_DOUBLE_PARTNERS: tuple[str, str] = ("claude", "codex")
DEFAULT_QUAD_PARTNERS: tuple[str, str, str, str] = ("claude", "codex", "claude", "codex")

_SKIP_SCAN_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "env",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "target",
        "dist",
        "build",
        ".prism_hub",
        ".prism_tag_team",
        ".prism_swarm",
    }
)
_DOC_OR_CONFIG_EXTS: frozenset[str] = frozenset(
    {
        ".md", ".markdown", ".rst", ".txt", ".json", ".jsonl", ".yaml", ".yml",
        ".toml", ".ini", ".cfg", ".csv", ".tsv", ".cff", ".xml", ".html", ".css",
        ".svg", ".lock",
    }
)
_BINARY_OR_ASSET_EXTS: frozenset[str] = frozenset(
    {
        ".gif", ".png", ".jpg", ".jpeg", ".webp", ".ico", ".bmp", ".tif", ".tiff",
        ".mp4", ".mov", ".webm", ".mp3", ".wav", ".ogg",
        ".whl", ".zip", ".tar", ".gz", ".bz2", ".xz", ".zst", ".7z", ".rar",
        ".pdf", ".docx", ".xlsx", ".pptx", ".pyc", ".pyo", ".so", ".dylib", ".dll",
        ".o", ".a", ".obj", ".exe", ".bin", ".wasm", ".ttf", ".otf", ".woff", ".woff2",
        ".sqlite", ".db", ".parquet",
    }
)
_NONCODE_EXACT_NAMES: frozenset[str] = frozenset(
    {
        "LICENSE", "LICENSE.txt", "LICENSE.md", "COPYING", "NOTICE", "AUTHORS",
        "CITATION.cff", "MANIFEST.in", ".gitignore", ".gitattributes", ".editorconfig",
        "CHANGELOG.md", "README.md", "README.txt",
    }
)
_CODE_SKELETON_EXTS: frozenset[str] = frozenset(SUPPORTED_SKELETON_SUFFIXES) - {".md", ".markdown", ".ac"}
_MCP_SAFE_FILE_BYTES: int = 900_000  # strictly below PrismMCPServer's 1,000,000 B per-file cap
_DATASET_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


@dataclass(frozen=True)
class DatasetSpec:
    """Declarative specification for a local or opt-in pullable reference dataset."""

    name: str
    kind: str  # "local_ac_dir" | "local_file" | "local_studies" | "https"
    description: str
    source: str  # repo-relative path or https URL
    filename: str
    max_bytes: int = 2_000_000
    domain: str = "general"


BUILTIN_DATASETS: tuple[DatasetSpec, ...] = (
    DatasetSpec(
        name="prism-ac-laws",
        kind="local_ac_dir",
        description="Repo-local Prism .ac law files compiled into SHA-256-pinned positional observation JSON.",
        source="lab/cartography/laws",
        filename="prism-ac-laws.observations.json",
        domain="acceptance-criteria",
    ),
    DatasetSpec(
        name="prism-h16-acceptance",
        kind="local_file",
        description="H-16 release acceptance tables (Prism Furnace & industrial load quantity).",
        source="notes/16-acceptance.json",
        filename="prism-h16-acceptance.json",
        domain="acceptance-criteria",
    ),
    DatasetSpec(
        name="prism-local-studies",
        kind="local_studies",
        description="Index of locally cached .prism_hub/studies/ reference datasets (CODATA, PDG, PubChem, Lean4, PDB).",
        source=".prism_hub/studies/manifest.json",
        filename="prism-local-studies.summary.json",
        domain="science",
    ),
    DatasetSpec(
        name="codata-2022",
        kind="https",
        description="NIST CODATA 2022 fundamental physical constants ASCII table (opt-in HTTPS pull).",
        source="https://physics.nist.gov/cuu/Constants/Table/allascii.txt",
        filename="codata_2022.txt",
        max_bytes=512_000,
        domain="physics",
    ),
    DatasetSpec(
        name="pubchem-famous",
        kind="https",
        description="PubChem 5 reference compounds JSON (aspirin, caffeine, ethanol, water, benzene; opt-in HTTPS pull).",
        source="https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/2244,2519,702,962,241/property/Title,IUPACName,MolecularFormula,MolecularWeight/JSON",
        filename="pubchem_famous.json",
        max_bytes=512_000,
        domain="chemistry",
    ),
    DatasetSpec(
        name="lean-prime-infinite",
        kind="https",
        description="Mathlib4 Nat.Prime.Infinite Lean 4 theorem source (opt-in HTTPS pull).",
        source="https://raw.githubusercontent.com/leanprover-community/mathlib4/master/Mathlib/Data/Nat/Prime/Infinite.lean",
        filename="lean_prime_infinite.lean",
        max_bytes=256_000,
        domain="mathematics",
    ),
)

_BUILTIN_BY_NAME: dict[str, DatasetSpec] = {d.name: d for d in BUILTIN_DATASETS}


@dataclass
class HelixTurn:
    """One rotation step around the git branch comparing Code creation vs. dynamic AC support."""

    index: int
    rev: str
    short_sha: str
    date: str
    subject: str
    is_working_tree: bool
    on_branch: bool
    quadrant: str
    code_files: list[str]
    test_files: list[str]
    ac_files_changed: list[str]
    other_files: list[str]
    code_insertions: int
    code_deletions: int
    code_net_loc: int
    test_insertions: int
    test_deletions: int
    ac_insertions: int
    ac_deletions: int
    symbols_added: int
    symbols_removed: int
    symbols_modified: int
    ac_domains: list[str]
    ac_laws_count: int
    ac_records_count: int
    ac_laws_added: int
    ac_laws_removed: int
    ac_laws_modified: int
    ac_records_added: int
    ac_records_removed: int
    ac_records_changed: int
    defaults_added: int
    goalpost_shift: str  # "INITIAL" | "FROZEN" | "EXPANDED_ADDITIVE" | "LOOSENED_OR_REWRITTEN" | "NO_AC"
    head_target_records: int
    satisfied_head_records: int
    verified_head_records: int
    predicted_head_records: int
    remaining_head_records: int
    head_preserves_rev_records: int
    rev_total_records: int
    evidence_hits: int | None = None
    evidence_total: int | None = None
    evidence_remaining: int | None = None
    ac_errors: list[str] = field(default_factory=list)


@dataclass
class HelixOrbitReport:
    """Full git-branch helix rotation, AC 0.20 support reinforcement, and burn-down report."""

    root: str
    branch: str
    base_branch: str | None
    merge_base_sha: str | None
    direction: str  # "up" | "down"
    rev_spec: str
    ac_paths: list[str]
    turns: list[HelixTurn]
    quadrant_counts: dict[str, int]
    dominant_signal: str
    code_created_loc: int
    code_symbols_added: int
    ac_laws_start: int
    ac_laws_end: int
    ac_records_start: int
    ac_records_end: int
    verified_start: int
    verified_end: int
    predicted_start: int
    predicted_end: int
    remaining_start: int
    remaining_end: int
    net_burndown: int
    branch_support: dict[str, Any]
    goalpost_drift_turns: int
    historical_regression_turns: int
    changed_paths_union: list[str]
    skipped_paths: list[str] = field(default_factory=list)
    diff_excerpt: str = ""
    ast_defects_head: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "branch": self.branch,
            "base_branch": self.base_branch,
            "merge_base_sha": self.merge_base_sha,
            "direction": self.direction,
            "rev_spec": self.rev_spec,
            "ac_paths": self.ac_paths,
            "turns": [asdict(t) for t in self.turns],
            "quadrant_counts": self.quadrant_counts,
            "dominant_signal": self.dominant_signal,
            "code_created_loc": self.code_created_loc,
            "code_symbols_added": self.code_symbols_added,
            "ac_laws_start": self.ac_laws_start,
            "ac_laws_end": self.ac_laws_end,
            "ac_records_start": self.ac_records_start,
            "ac_records_end": self.ac_records_end,
            "verified_start": self.verified_start,
            "verified_end": self.verified_end,
            "predicted_start": self.predicted_start,
            "predicted_end": self.predicted_end,
            "remaining_start": self.remaining_start,
            "remaining_end": self.remaining_end,
            "net_burndown": self.net_burndown,
            "branch_support": self.branch_support,
            "goalpost_drift_turns": self.goalpost_drift_turns,
            "historical_regression_turns": self.historical_regression_turns,
            "changed_paths_union": self.changed_paths_union,
            "skipped_paths": self.skipped_paths,
            "ast_defects_head": self.ast_defects_head,
        }


# ---------------------------------------------------------------------------
# Helix Angular Geometry: 180° (2-Model) / 90° (4-Model) Ring, Shot Angle & ±1° Stepping
# ---------------------------------------------------------------------------


def _wrap_360(deg: float) -> float:
    return round(float(deg) % 360.0, 4)


def _wrap_signed_180(deg: float) -> float:
    x = ((float(deg) + 180.0) % 360.0) - 180.0
    if x == -180.0:
        return 180.0
    return round(x, 4)


def _angular_diff_signed(target_deg: float, ref_deg: float) -> float:
    """Signed shortest angle ``target - ref`` in ``(-180, +180]``."""
    return _wrap_signed_180(target_deg - ref_deg)


def ensure_helix_ring(
    models: int,
    *,
    base_angle_deg: float = 0.0,
    turn_index: int = 0,
    direction: str = "up",
    pitch_deg: float | None = None,
    elevation_span_deg: float = 20.0,
) -> dict[str, Any]:
    """Guarantee a true helical ring around the branch axis (`M=2 -> 180°`, `M=4 -> 90°` corners).

    Checks phase symmetry via Prism's Kuramoto order parameter ``R`` (`prism.resonance`):
    a balanced 2-model 180° antipode or 4-model 90° square achieves ``R == 0.0`` (zero collapse).
    """
    if models not in (1, 2, 4):
        raise ValueError(f"Helix ring expects 1 (single), 2 (180° double), or 4 (90° quad) models; got {models!r}")
    if direction not in ("up", "down"):
        raise ValueError(f"Helix direction must be 'up' or 'down', got {direction!r}")
    dir_sign = 1.0 if direction == "up" else -1.0
    spacing = 360.0 / float(models)
    eff_pitch = float(pitch_deg) if pitch_deg is not None else (30.0 if models <= 2 else 15.0)
    turn_origin = _wrap_360(base_angle_deg + dir_sign * turn_index * eff_pitch)

    corner_labels_4 = ("+X/Code-Forward (0°)", "+Y/Prompt-Divergence (90°)", "-X/Antipode-Skeptic (180°)", "-Y/AC-Support (270°)")
    corner_labels_2 = ("+X/Forward-Strand (0°)", "-X/Antipode-Strand (180°)")

    ring: list[dict[str, Any]] = []
    angles_rad: list[float] = []
    for k in range(models):
        az = _wrap_360(turn_origin + k * spacing)
        az_signed = _wrap_signed_180(az)
        # Helical elevation tilts gently with axial direction + antipodal polarity
        el = round(max(-60.0, min(60.0, dir_sign * elevation_span_deg * math.cos(math.radians(k * spacing)))), 2)
        angles_rad.append(math.radians(az))
        label = corner_labels_4[k] if models == 4 else (corner_labels_2[k] if models == 2 else "Solo-Orbit")
        ring.append(
            {
                "slot": k,
                "azimuth_deg": az,
                "steer_azimuth_deg": az_signed,
                "elevation_deg": el,
                "corner_label": label,
            }
        )

    kur = compute_kuramoto_order(angles_rad) if models >= 2 else None
    order_r = round(kur.order_r, 6) if kur is not None else 1.0
    balanced = True if models == 1 else (order_r < 1e-4)
    return {
        "models": models,
        "spacing_deg": spacing,
        "direction": direction,
        "pitch_deg": eff_pitch,
        "turn_index": turn_index,
        "base_angle_deg": _wrap_360(base_angle_deg),
        "turn_origin_deg": turn_origin,
        "kuramoto_order_r": order_r,
        "helix_balanced": balanced,
        "slots": ring,
    }


def _build_fast_speaker_field(
    sources_by_path: Mapping[str, str],
    events_by_path: Mapping[str, Sequence[Any]],
    *,
    task: str = "",
) -> dict[str, Any]:
    """Precompute per-file Ambisonic B-Format speaker vectors ONCE so any angle probe runs in <0.2 ms."""
    paths = list(sources_by_path.keys())
    if not paths:
        return {"paths": [], "bformat": {"W": 0.0, "X": 0.0, "Y": 0.0, "Z": 0.0}, "speakers": {}, "ring": []}
    enc0 = ambisonic_bformat_encode(
        sources_by_path,
        events_by_path,
        task=task,
        budget_tokens=900,
        steer_azimuth_deg=0.0,
        steer_elevation_deg=0.0,
    )
    bf = enc0["bformat"]
    ring = bf.get("speaker_ring") or []
    n_files = max(1, len(ring))
    speakers: dict[str, tuple[float, float, float]] = {}
    for f_idx, row in enumerate(ring):
        ang = 2.0 * math.pi * f_idx / n_files
        # Mirror prism.dsp_fx.ambisonic_bformat_encode speaker ring placement exactly
        speakers[row["file"]] = (
            float(row["X"]) + 0.15 * math.cos(ang),
            float(row["Y"]) * (1.0 if f_idx % 2 == 0 else -1.0) + 0.15 * math.sin(ang),
            float(row["Z"]),
        )
    return {
        "paths": paths,
        "bformat": {k: float(bf.get(k, 0.0)) for k in ("W", "X", "Y", "Z")},
        "diffuseness": float(bf.get("diffuseness", 0.0)),
        "speakers": speakers,
        "ring": ring,
    }


def _eval_angle_fast(field: Mapping[str, Any], az_deg: float, el_deg: float = 0.0) -> dict[str, Any]:
    """Evaluate exact 3D VBAP triplet + B-Format cardioid gain at `(az_deg, el_deg)` in O(N)."""
    speakers = field.get("speakers") or {}
    if not speakers:
        return {"azimuth_deg": _wrap_360(az_deg), "vbap": [], "active_files": [], "cardioid_response": 0.0, "y_projection": 0.0}
    psi = math.radians(az_deg)
    theta = math.radians(el_deg)
    ux = math.cos(theta) * math.cos(psi)
    uy = math.cos(theta) * math.sin(psi)
    uz = math.sin(theta)
    triplet = solve_vbap_3d(speakers, (ux, uy, uz))
    bf = field["bformat"]
    w = max(1e-6, float(bf.get("W", 0.0)))
    # Directional cardioid response normalized by W
    dot = (float(bf.get("X", 0.0)) * ux + float(bf.get("Y", 0.0)) * uy + float(bf.get("Z", 0.0)) * uz) / w
    cardioid = 0.5 + 0.5 * dot
    # Summed VBAP directional power on active files + signed lateral Y projection
    y_proj = sum(
        float(r["gain"]) * float(speakers[r["file"]][1])
        for r in triplet
        if r["file"] in speakers
    )
    return {
        "azimuth_deg": _wrap_360(az_deg),
        "steer_azimuth_deg": _wrap_signed_180(az_deg),
        "vbap": triplet,
        "active_files": [r["file"] for r in triplet],
        "cardioid_response": round(cardioid, 5),
        "y_projection": round(y_proj, 4),
    }


def extract_shot_angle(
    sources_by_path: Mapping[str, str],
    events_by_path: Mapping[str, Sequence[Any]],
    *,
    task: str = "",
    orbit: HelixOrbitReport | None = None,
    prompt_audit: Mapping[str, Any] | None = None,
    dataset_count: int = 0,
    base_angle_deg: float = 0.0,
) -> dict[str, Any]:
    """Extract the exact branch shot angle from Prism B-Format, 4-surface (I,Q) compass, and 90° corners.

    Returns:
      - ``bformat_azimuth_deg`` / ``bformat_elevation_deg``: raw ``atan2(Y, X)`` from Prism's B-Format field.
      - ``compass_shot_angle_deg``: 4-surface `(I, Q)` shot angle where
        `I = Code(0°) - Defects/Drift(180°)` and `Q = Prompt/BlindSpots(90°) - AC/DatasetSupport(270°)`.
      - ``quadrature_shot_angle_deg``: exact 4-corner 90° demodulation ``atan2(S(90)-S(270), S(0)-S(180))``.
      - ``corner_90_analysis``: proves what the 90°/270° corners expose that a 0°/180° pair misses
        (new VBAP cone files, `X=0` lateral terminator flip, quadrature blind-spot energy share).
    """
    field = _build_fast_speaker_field(sources_by_path, events_by_path, task=task)
    bf = field["bformat"]
    bx, by, bz, bw = bf["X"], bf["Y"], bf["Z"], bf["W"]
    bf_az = _wrap_360(math.degrees(math.atan2(by, bx))) if (abs(bx) > 1e-9 or abs(by) > 1e-9) else 0.0
    bf_el = round(math.degrees(math.atan2(bz, math.hypot(bx, by) or 1e-9)), 2) if abs(bz) > 1e-9 else 0.0
    bf_coherence = round(math.sqrt(bx * bx + by * by + bz * bz) / (math.sqrt(2.0) * bw + 1e-9), 4) if bw > 0 else 0.0

    # 1. Four-Corner 90° Quadrature Shot (0°, 90°, 180°, 270° relative to base_angle_deg)
    c0 = _eval_angle_fast(field, base_angle_deg + 0.0)
    c90 = _eval_angle_fast(field, base_angle_deg + 90.0)
    c180 = _eval_angle_fast(field, base_angle_deg + 180.0)
    c270 = _eval_angle_fast(field, base_angle_deg + 270.0)

    # Scalar corner energy: cardioid response weighted by active cone diversity & non-fallback lock
    def _corner_sig(c: Mapping[str, Any]) -> float:
        vbap = c["vbap"]
        exact_bonus = 0.25 if any(not r.get("fallback", False) for r in vbap) else 0.0
        return float(c["cardioid_response"]) + exact_bonus + 0.05 * len(c["active_files"])

    s0, s90, s180, s270 = _corner_sig(c0), _corner_sig(c90), _corner_sig(c180), _corner_sig(c270)
    i_quad = s0 - s180
    q_quad = s90 - s270
    quad_err = math.degrees(math.atan2(q_quad, i_quad)) if (abs(i_quad) > 1e-9 or abs(q_quad) > 1e-9) else 0.0
    quad_shot_az = _wrap_360(base_angle_deg + quad_err)
    quad_blindspot_share = round(abs(q_quad) / (abs(i_quad) + abs(q_quad) + 1e-9), 4)

    pair_files = set(c0["active_files"]) | set(c180["active_files"])
    quad_files = pair_files | set(c90["active_files"]) | set(c270["active_files"])
    corner_only_files = sorted(quad_files - pair_files)

    # 2. Four-Surface Helix Compass (Code 0°, Prompt/Div 90°, Defects/Drift 180°, AC/Dataset 270°)
    e_code = 0.0
    e_defect = 0.0
    e_ac = 0.0
    e_prompt = 0.0
    if orbit is not None:
        e_code = math.log1p(max(0, orbit.code_created_loc)) + 1.5 * max(0, orbit.code_symbols_added)
        e_defect = (
            3.0 * len(orbit.ast_defects_head)
            + 5.0 * orbit.goalpost_drift_turns
            + 5.0 * orbit.historical_regression_turns
            + 0.5 * orbit.remaining_end
        )
        e_ac = math.log1p(max(0, orbit.ac_records_end)) + 2.0 * max(0, orbit.verified_end) + 1.5 * max(0, dataset_count)
    if prompt_audit:
        voc = prompt_audit.get("vocoder_audit") or {}
        blind_n = int(voc.get("prompt_blind_spot_count", len(voc.get("prompt_blind_spots") or [])))
        e_prompt = 2.0 * blind_n + max(0.0, (100.0 - float(prompt_audit.get("score", 100))) / 15.0)
    else:
        e_prompt = abs(by) / (bw + 1.0) * 4.0

    i_comp = e_code - e_defect
    q_comp = e_prompt - e_ac
    compass_az = _wrap_360(math.degrees(math.atan2(q_comp, i_comp))) if (abs(i_comp) > 1e-9 or abs(q_comp) > 1e-9) else bf_az
    compass_total = e_code + e_defect + e_prompt + e_ac
    compass_strength = round(math.hypot(i_comp, q_comp) / (compass_total + 1e-9), 4) if compass_total > 0 else 0.0

    return {
        "bformat": bf,
        "bformat_azimuth_deg": bf_az,
        "bformat_elevation_deg": bf_el,
        "bformat_coherence": bf_coherence,
        "compass_energies": {
            "code_0deg": round(e_code, 3),
            "prompt_div_90deg": round(e_prompt, 3),
            "defect_drift_180deg": round(e_defect, 3),
            "ac_support_270deg": round(e_ac, 3),
        },
        "compass_iq": {"I": round(i_comp, 4), "Q": round(q_comp, 4)},
        "compass_shot_angle_deg": compass_az,
        "compass_strength": compass_strength,
        "quadrature_iq": {"I": round(i_quad, 5), "Q": round(q_quad, 5)},
        "quadrature_shot_angle_deg": quad_shot_az,
        "quadrature_blindspot_share": quad_blindspot_share,
        "corner_90_analysis": {
            "corners_deg": [c0["azimuth_deg"], c90["azimuth_deg"], c180["azimuth_deg"], c270["azimuth_deg"]],
            "corner_active_files": {
                "0": c0["active_files"],
                "90": c90["active_files"],
                "180": c180["active_files"],
                "270": c270["active_files"],
            },
            "pair_0_180_file_count": len(pair_files),
            "quad_all4_file_count": len(quad_files),
            "corner_90_new_files": corner_only_files,
            "corner_90_lift_pct": round(100.0 * len(corner_only_files) / max(1, len(pair_files)), 1),
            "terminator_y_flip": (c90["y_projection"] * c270["y_projection"]) < 0.0,
        },
        "_field": field,
    }


def _score_ring_configuration(
    field: Mapping[str, Any],
    angles_deg: Sequence[float],
    shot_angle_deg: float,
) -> dict[str, Any]:
    """Deterministic multi-model objective ``J(Theta)`` measuring coverage, non-overlap, shot-lock, and balance."""
    evals = [_eval_angle_fast(field, a) for a in angles_deg]
    all_paths = field.get("paths") or []
    n_total = max(1, len(all_paths))

    union_files: set[str] = set()
    sets = [set(e["active_files"]) for e in evals]
    for s in sets:
        union_files |= s
    coverage = len(union_files) / n_total

    # Mean pairwise Jaccard overlap (lower = more complementary / orthogonal)
    overlaps: list[float] = []
    for i in range(len(sets)):
        for j in range(i + 1, len(sets)):
            u = len(sets[i] | sets[j])
            overlaps.append(len(sets[i] & sets[j]) / u if u else 0.0)
    mean_overlap = sum(overlaps) / len(overlaps) if overlaps else 0.0

    # Shot alignment: reward slot 0 aligning near shot_angle_deg (or bracketing antipodally)
    align_err = abs(_angular_diff_signed(angles_deg[0], shot_angle_deg)) if angles_deg else 0.0
    shot_lock = 0.5 * (1.0 + math.cos(math.radians(align_err)))

    # Contrast: total cardioid + lateral Y dynamic range across models
    cards = [e["cardioid_response"] for e in evals]
    y_projs = [e["y_projection"] for e in evals]
    contrast = (max(cards) - min(cards)) if len(cards) >= 2 else cards[0]
    y_span = (max(y_projs) - min(y_projs)) if len(y_projs) >= 2 else abs(y_projs[0])
    y_norm = math.tanh(y_span / 25.0)

    # Phase balance: 1 - Kuramoto R (1.0 when perfectly balanced 180° or 90°)
    if len(angles_deg) >= 2:
        order_r = compute_kuramoto_order([math.radians(a) for a in angles_deg]).order_r
        balance = 1.0 - order_r
    else:
        balance = 1.0

    # Composite objective J in [0, 1]
    score_j = (
        0.35 * coverage
        + 0.25 * (1.0 - mean_overlap)
        + 0.20 * shot_lock
        + 0.10 * min(1.0, contrast)
        + 0.05 * y_norm
        + 0.05 * balance
    )
    return {
        "J": round(score_j, 6),
        "coverage": round(coverage, 4),
        "mean_overlap": round(mean_overlap, 4),
        "shot_lock": round(shot_lock, 4),
        "contrast": round(contrast, 4),
        "balance": round(balance, 4),
        "evals": evals,
    }


def step_helix_one_degree(
    sources_by_path: Mapping[str, str],
    events_by_path: Mapping[str, Sequence[Any]],
    *,
    angles_deg: Sequence[float],
    shot_angle_deg: float,
    task: str = "",
    step_deg: float = 1.0,
    observed_angles_deg: Sequence[float] | None = None,
    _field: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Probe ``-step_deg`` back and ``+step_deg`` forward (default ``±1°``) for ALL circling models.

    Evaluates:
      1. **Coupled rigid rotation** (`-1°` back vs `0°` hold vs `+1°` forward for ALL models together,
         strictly preserving `180°` or `90°` separation).
      2. **Per-model independent `±1°` sensitivity** (`dJ/dθ_k`, `d²J/dθ_k²`, and exact VBAP cone
         boundary crossings when nudging model `k` by `-1°` or `+1°`).
      3. **Differential phase trim** (if ``observed_angles_deg`` shows collapsed separation, pushes
         one model `+1°` forward and its partner `-1°` back to restore exact `180°`/`90°` spacing).
    """
    if not angles_deg:
        raise ValueError("step_helix_one_degree requires at least 1 model angle.")
    if step_deg <= 0.0 or step_deg > 45.0:
        raise ValueError(f"step_deg must be in (0, 45], got {step_deg!r}")
    field = _field if _field is not None else _build_fast_speaker_field(sources_by_path, events_by_path, task=task)
    cur = [_wrap_360(a) for a in angles_deg]
    minus_all = [_wrap_360(a - step_deg) for a in cur]
    plus_all = [_wrap_360(a + step_deg) for a in cur]

    s_minus = _score_ring_configuration(field, minus_all, shot_angle_deg)
    s_cur = _score_ring_configuration(field, cur, shot_angle_deg)
    s_plus = _score_ring_configuration(field, plus_all, shot_angle_deg)

    grad_coupled = round((s_plus["J"] - s_minus["J"]) / (2.0 * step_deg), 6)
    curv_coupled = round((s_plus["J"] - 2.0 * s_cur["J"] + s_minus["J"]) / (step_deg * step_deg), 6)

    # Per-model independent ±1° probes + exact VBAP cone boundary crossing detection
    per_model: list[dict[str, Any]] = []
    any_cone_cliff = False
    for k, ang in enumerate(cur):
        e_cur = s_cur["evals"][k]
        e_m = s_minus["evals"][k]
        e_p = s_plus["evals"][k]
        m_list = list(cur)
        m_list[k] = _wrap_360(ang - step_deg)
        p_list = list(cur)
        p_list[k] = _wrap_360(ang + step_deg)
        jm = _score_ring_configuration(field, m_list, shot_angle_deg)["J"]
        jp = _score_ring_configuration(field, p_list, shot_angle_deg)["J"]

        cur_set = set(e_cur["active_files"])
        minus_set = set(e_m["active_files"])
        plus_set = set(e_p["active_files"])
        cliff_minus = sorted(minus_set ^ cur_set)
        cliff_plus = sorted(plus_set ^ cur_set)
        if cliff_minus or cliff_plus:
            any_cone_cliff = True
        per_model.append(
            {
                "slot": k,
                "angle_deg": ang,
                "minus_1deg": m_list[k],
                "plus_1deg": p_list[k],
                "dJ_dtheta": round((jp - jm) / (2.0 * step_deg), 6),
                "d2J_dtheta2": round((jp - 2.0 * s_cur["J"] + jm) / (step_deg * step_deg), 6),
                "cone_cliff_minus_1deg": cliff_minus,
                "cone_cliff_plus_1deg": cliff_plus,
                "active_files_at_cur": e_cur["active_files"],
            }
        )

    # Choose coupled rigid move (+1°, -1°, or 0° hold)
    if s_plus["J"] > s_cur["J"] + 1e-6 and s_plus["J"] >= s_minus["J"]:
        move = f"+{step_deg:g}deg_forward"
        next_angles = plus_all
        next_j = s_plus["J"]
    elif s_minus["J"] > s_cur["J"] + 1e-6 and s_minus["J"] > s_plus["J"]:
        move = f"-{step_deg:g}deg_back"
        next_angles = minus_all
        next_j = s_minus["J"]
    else:
        move = "0deg_hold"
        next_angles = cur
        next_j = s_cur["J"]

    # Optional differential trim if observed angles drifted away from rigid 180° / 90° separation
    differential_trim: dict[str, Any] | None = None
    if observed_angles_deg and len(observed_angles_deg) == len(cur) and len(cur) >= 2:
        target_sep = 360.0 / len(cur)
        obs = [_wrap_360(a) for a in observed_angles_deg]
        actual_sep = _wrap_360(obs[1] - obs[0])
        sep_err = _angular_diff_signed(actual_sep, target_sep)
        if abs(sep_err) >= 2.0 * step_deg:
            # Push model 0 and model 1 in opposite 1° directions to restore exact target_sep
            sgn = 1.0 if sep_err > 0 else -1.0
            trimmed = list(obs)
            trimmed[0] = _wrap_360(obs[0] + sgn * step_deg)
            trimmed[1] = _wrap_360(obs[1] - sgn * step_deg)
            differential_trim = {
                "needed": True,
                "target_separation_deg": target_sep,
                "observed_separation_deg": actual_sep,
                "separation_error_deg": sep_err,
                "trimmed_angles_deg": trimmed,
                "note": f"Applied differential ±{step_deg:g}° trim to restore {target_sep:g}° spacing.",
            }
        else:
            differential_trim = {
                "needed": False,
                "target_separation_deg": target_sep,
                "observed_separation_deg": actual_sep,
                "separation_error_deg": sep_err,
                "trimmed_angles_deg": obs,
            }

    return {
        "step_deg": step_deg,
        "shot_angle_deg": _wrap_360(shot_angle_deg),
        "current_angles_deg": cur,
        "minus_angles_deg": minus_all,
        "plus_angles_deg": plus_all,
        "J_minus": s_minus["J"],
        "J_current": s_cur["J"],
        "J_plus": s_plus["J"],
        "coupled_gradient_per_deg": grad_coupled,
        "coupled_curvature": curv_coupled,
        "cone_cliff_detected": any_cone_cliff,
        "recommended_move": move,
        "next_angles_deg": next_angles,
        "next_J": next_j,
        "per_model": per_model,
        "differential_trim": differential_trim,
    }


def iterate_helix_angles(
    sources_by_path: Mapping[str, str],
    events_by_path: Mapping[str, Sequence[Any]],
    *,
    initial_angles_deg: Sequence[float],
    shot_angle_deg: float,
    task: str = "",
    step_deg: float = 1.0,
    max_steps: int = 5,
    _field: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Iteratively micro-step all circling models ``±1°`` forward/back until locking on a local optimum."""
    field = _field if _field is not None else _build_fast_speaker_field(sources_by_path, events_by_path, task=task)
    cur = [_wrap_360(a) for a in initial_angles_deg]
    trace: list[dict[str, Any]] = []
    cliffs_hit: list[dict[str, Any]] = []
    for step_idx in range(max(1, max_steps)):
        probe = step_helix_one_degree(
            sources_by_path,
            events_by_path,
            angles_deg=cur,
            shot_angle_deg=shot_angle_deg,
            task=task,
            step_deg=step_deg,
            _field=field,
        )
        trace.append(
            {
                "iter": step_idx + 1,
                "angles_deg": probe["current_angles_deg"],
                "J": probe["J_current"],
                "move": probe["recommended_move"],
                "next_angles_deg": probe["next_angles_deg"],
                "next_J": probe["next_J"],
                "cone_cliff": probe["cone_cliff_detected"],
            }
        )
        if probe["cone_cliff_detected"]:
            cliffs_hit.append(
                {
                    "iter": step_idx + 1,
                    "angles_deg": probe["current_angles_deg"],
                    "per_model_cliffs": [
                        {
                            "slot": pm["slot"],
                            "minus": pm["cone_cliff_minus_1deg"],
                            "plus": pm["cone_cliff_plus_1deg"],
                        }
                        for pm in probe["per_model"]
                        if pm["cone_cliff_minus_1deg"] or pm["cone_cliff_plus_1deg"]
                    ],
                }
            )
        cur = probe["next_angles_deg"]
        if probe["recommended_move"] == "0deg_hold":
            break
    return {
        "initial_angles_deg": [_wrap_360(a) for a in initial_angles_deg],
        "final_angles_deg": cur,
        "steps_taken": len(trace),
        "converged": bool(trace and trace[-1]["move"] == "0deg_hold"),
        "cliffs_hit": cliffs_hit,
        "last_probe": probe,
        "trace": trace,
    }


def measure_model_shot_angle(
    cited_paths: Sequence[str],
    sources_by_path: Mapping[str, str],
    events_by_path: Mapping[str, Sequence[Any]],
    *,
    planned_angle_deg: float,
    task: str = "",
) -> dict[str, Any]:
    """Measure the actual observed angle of a model's response/touched files vs. its planned angle."""
    sub_sources = {p: sources_by_path[p] for p in cited_paths if p in sources_by_path}
    if not sub_sources:
        return {
            "planned_angle_deg": _wrap_360(planned_angle_deg),
            "observed_angle_deg": None,
            "angular_residual_deg": None,
            "matched_paths": [],
        }
    sub_events = {p: events_by_path.get(p, ()) for p in sub_sources}
    enc = ambisonic_bformat_encode(sub_sources, sub_events, task=task, budget_tokens=600, steer_azimuth_deg=0.0, steer_elevation_deg=0.0)
    bf = enc["bformat"]
    obs_az = _wrap_360(math.degrees(math.atan2(float(bf["Y"]), float(bf["X"]))))
    return {
        "planned_angle_deg": _wrap_360(planned_angle_deg),
        "observed_angle_deg": obs_az,
        "angular_residual_deg": _angular_diff_signed(obs_az, planned_angle_deg),
        "matched_paths": sorted(sub_sources),
    }


# ---------------------------------------------------------------------------
# Safe Git Helpers (Zero external deps; no shell=True)
# ---------------------------------------------------------------------------


def _git_run(repo_dir: Path, args: Sequence[str], *, timeout: int = 30) -> tuple[int, str, str]:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_LFS_SKIP_SMUDGE="1")
    proc = subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=timeout,
        errors="replace",
    )
    return proc.returncode, proc.stdout, proc.stderr


def _is_git_repo(repo_dir: Path) -> bool:
    rc, out, _ = _git_run(repo_dir, ["rev-parse", "--is-inside-work-tree"])
    return rc == 0 and out.strip() == "true"


def _git_branch(repo_dir: Path) -> str:
    rc, out, _ = _git_run(repo_dir, ["rev-parse", "--abbrev-ref", "HEAD"])
    if rc == 0 and out.strip():
        return out.strip()
    return "DETACHED"


def _resolve_base_branch_and_merge_base(
    repo_dir: Path,
    current_branch: str,
    explicit_base: str | None = None,
) -> tuple[str | None, str | None]:
    if not _is_git_repo(repo_dir):
        return None, None
    if explicit_base is not None:
        explicit_base = _validate_git_ref(explicit_base)
    candidates = [explicit_base] if explicit_base else ["main", "master", "codex/clock-boundary"]
    for cand in candidates:
        if not cand or cand == current_branch:
            continue
        rc_v, _, _ = _git_run(repo_dir, ["rev-parse", "--verify", f"{cand}^{{commit}}"])
        if rc_v != 0:
            continue
        rc_m, mb_out, _ = _git_run(repo_dir, ["merge-base", cand, "HEAD"])
        if rc_m == 0 and mb_out.strip():
            return cand, mb_out.strip()
    return explicit_base, None


def _git_show_blob(repo_dir: Path, rev: str, rel_path: str) -> str | None:
    if rev == "WORKTREE":
        fp = (repo_dir / rel_path).resolve()
        try:
            if os.path.commonpath([str(fp), str(repo_dir.resolve())]) != str(repo_dir.resolve()):
                return None
        except ValueError:
            return None
        if not fp.is_file() or _matches_deny_list(str(fp)):
            return None
        text, _, err = safe_read_regular_file(fp, strict_utf8=False, follow_symlink=False)
        return None if err else text
    rc, out, _ = _git_run(repo_dir, ["show", f"{rev}:{rel_path}"])
    return out if rc == 0 else None


def _is_prism_ac_source(rel_path: str, text: str) -> bool:
    if not rel_path.lower().endswith(".ac"):
        return False
    return resolve_extractor_name(rel_path, text) == "extract_ac_skeleton"


def _discover_ac_files_at_rev(repo_dir: Path, rev: str, explicit_ac: Sequence[str] | None = None) -> list[str]:
    candidates: list[str] = []
    if explicit_ac:
        for p in explicit_ac:
            rel = str(p).replace("\\", "/").lstrip("./")
            if rel and rel not in candidates:
                candidates.append(rel)
        return candidates

    if rev == "WORKTREE":
        for dirpath, dirnames, filenames in os.walk(repo_dir):
            dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_SCAN_DIRS and not d.startswith("."))
            for fn in sorted(filenames):
                if fn.lower().endswith(".ac"):
                    fp = Path(dirpath) / fn
                    if not fp.is_symlink():
                        rel = fp.relative_to(repo_dir).as_posix()
                        if not _matches_deny_list(rel):
                            candidates.append(rel)
    else:
        rc, out, _ = _git_run(repo_dir, ["ls-tree", "-r", "--name-only", rev])
        if rc == 0:
            for ln in out.splitlines():
                rel = ln.strip()
                if rel.lower().endswith(".ac") and not _matches_deny_list(rel):
                    candidates.append(rel)

    valid: list[str] = []
    for rel in sorted(set(candidates)):
        src = _git_show_blob(repo_dir, rev, rel)
        if src is not None and _is_prism_ac_source(rel, src):
            valid.append(rel)
    return valid


def _validate_git_ref(ref: str, *, allow_range: bool = False) -> str:
    """Reject leading-dash, range-smuggled, or control-character git revision specs to block option injection."""
    raw = str(ref or "").strip()
    if not raw or raw.startswith("-") or any(c.isspace() or ord(c) < 32 for c in raw):
        raise SecurityError(f"Unsafe git revision rejected (possible option injection): {ref!r}")
    if ".." in raw:
        if not allow_range:
            raise SecurityError(f"Range syntax not permitted in single git revision: {ref!r}")
        for part in re.split(r"\.{2,3}", raw):
            if part and part.startswith("-"):
                raise SecurityError(f"Unsafe git revision range rejected (possible option injection): {ref!r}")
    return raw


def _resolve_revisions(
    repo_dir: Path,
    *,
    rev_range: str | None = None,
    revs: Sequence[str] | None = None,
    use_tags: bool = False,
    max_commits: int = 8,
    include_working_tree: bool | None = None,
    merge_base_sha: str | None = None,
) -> tuple[list[tuple[str, str, str, str]], str]:
    """Return chronological ``(rev, short_sha, date, subject)`` tuples and a rev spec label."""
    if not _is_git_repo(repo_dir):
        return [("WORKTREE", "WORKTREE", datetime.date.today().isoformat(), "working tree (non-git)")], "WORKTREE"

    raw_revs: list[str] = []
    spec_label = ""
    if revs:
        if isinstance(revs, str):
            if ".." in revs and "," not in revs:
                rev_range = revs.strip()
            else:
                raw_revs = [r.strip() for r in revs.split(",") if r.strip()]
                spec_label = ",".join(raw_revs)
        else:
            raw_revs = [str(r).strip() for r in revs if str(r).strip()]
            spec_label = ",".join(raw_revs)
    if not raw_revs:
        if use_tags:
            rc, out, _ = _git_run(repo_dir, ["tag", "--sort=creatordate"])
            if rc == 0:
                tags = [t.strip() for t in out.splitlines() if t.strip()]
                raw_revs = tags[-max(1, max_commits) :]
            spec_label = f"tags(last {len(raw_revs)})"
        elif rev_range:
            safe_range = _validate_git_ref(rev_range, allow_range=True)
            rc, out, _ = _git_run(repo_dir, ["rev-list", "--reverse", f"-n{max(1, max_commits)}", safe_range])
            if rc != 0:
                raise ValueError(f"Invalid git revision range: {rev_range!r}")
            raw_revs = [h.strip() for h in out.splitlines() if h.strip()]
            if ".." in safe_range:
                base_ref = safe_range.split("..", 1)[0].strip()
                if base_ref:
                    safe_base = _validate_git_ref(base_ref)
                    rc_b, base_sha, _ = _git_run(repo_dir, ["rev-parse", "--verify", f"{safe_base}^{{commit}}"])
                    if rc_b == 0 and base_sha.strip() and base_sha.strip() not in raw_revs:
                        raw_revs.insert(0, base_sha.strip())
            if not raw_revs:
                raise ValueError(f"Git revision range resolved to zero commits: {rev_range!r}")
            spec_label = safe_range
        else:
            rc, out, _ = _git_run(repo_dir, ["rev-list", "--reverse", f"-n{max(1, max_commits)}", "HEAD"])
            if rc == 0:
                raw_revs = [h.strip() for h in out.splitlines() if h.strip()]
            if merge_base_sha and merge_base_sha not in raw_revs:
                # Ensure fork point is anchored at the start of the orbit when on a feature branch
                raw_revs.insert(0, merge_base_sha)
            spec_label = f"HEAD~{max(0, len(raw_revs) - 1)}..HEAD" if raw_revs else "HEAD"

    resolved: list[tuple[str, str, str, str]] = []
    seen: set[str] = set()
    for ref in raw_revs:
        if ref == "WORKTREE":
            resolved.append(("WORKTREE", "WORKTREE", datetime.date.today().isoformat(), "working tree"))
            continue
        safe_ref = _validate_git_ref(ref)
        rc_c, commit_sha, _ = _git_run(repo_dir, ["rev-parse", "--verify", f"{safe_ref}^{{commit}}"])
        if rc_c != 0 or not commit_sha.strip():
            raise ValueError(f"Unknown or non-commit git revision: {ref!r}")
        rc, out, _ = _git_run(repo_dir, ["show", "-s", "--format=%H|%h|%ad|%s", "--date=short", commit_sha.strip()])
        if rc != 0 or not out.strip():
            raise ValueError(f"Unknown git revision: {ref!r}")
        line = out.splitlines()[0]
        parts = line.split("|", 3)
        if len(parts) == 4 and parts[0] not in seen:
            seen.add(parts[0])
            resolved.append((parts[0], parts[1], parts[2], parts[3]))

    if include_working_tree is not False and (not resolved or resolved[-1][0] != "WORKTREE"):
        rc_s, status_out, _ = _git_run(repo_dir, ["status", "--porcelain"])
        has_dirty = rc_s == 0 and bool(status_out.strip())
        if include_working_tree is True or has_dirty or not resolved:
            resolved.append(("WORKTREE", "WORKTREE", datetime.date.today().isoformat(), "working tree (uncommitted)"))
            spec_label = f"{spec_label}+WORKTREE" if spec_label else "WORKTREE"

    return resolved, spec_label or "HEAD"


def _numstat_between(repo_dir: Path, prev_rev: str | None, cur_rev: str) -> dict[str, tuple[int, int]]:
    """Return ``{rel_path: (insertions, deletions)}`` between ``prev_rev`` and ``cur_rev``."""
    stats: dict[str, tuple[int, int]] = {}
    if cur_rev == "WORKTREE":
        base_args = (
            ["diff", "--no-renames", "--numstat", prev_rev]
            if (prev_rev and prev_rev != "WORKTREE")
            else ["diff", "--no-renames", "--numstat", "HEAD"]
        )
        rc, out, _ = _git_run(repo_dir, base_args)
        if rc == 0:
            for ln in out.splitlines():
                parts = ln.split("\t")
                if len(parts) >= 3:
                    ins = int(parts[0]) if parts[0].isdigit() else 0
                    dels = int(parts[1]) if parts[1].isdigit() else 0
                    stats[parts[-1]] = (ins, dels)
        rc_u, u_out, _ = _git_run(repo_dir, ["ls-files", "--others", "--exclude-standard"])
        if rc_u == 0:
            for rel in u_out.splitlines():
                rel = rel.strip()
                if not rel or rel in stats or _matches_deny_list(rel):
                    continue
                src = _git_show_blob(repo_dir, "WORKTREE", rel)
                if src is not None:
                    stats[rel] = (len(src.splitlines()), 0)
        return stats

    if prev_rev is None:
        rc, out, _ = _git_run(repo_dir, ["diff-tree", "--no-commit-id", "--root", "--no-renames", "--numstat", "-r", cur_rev])
    else:
        rc, out, _ = _git_run(repo_dir, ["diff", "--no-renames", "--numstat", prev_rev, cur_rev])
    if rc == 0:
        for ln in out.splitlines():
            parts = ln.split("\t")
            if len(parts) >= 3:
                ins = int(parts[0]) if parts[0].isdigit() else 0
                dels = int(parts[1]) if parts[1].isdigit() else 0
                stats[parts[-1]] = (ins, dels)
    return stats


def _diff_text_for_range(repo_dir: Path, first_rev: str, last_rev: str, max_chars: int = 32_000) -> str:
    if not _is_git_repo(repo_dir):
        return ""
    if last_rev == "WORKTREE":
        if first_rev == "WORKTREE":
            rc, out, _ = _git_run(repo_dir, ["diff", "--unified=1", "HEAD"])
        else:
            rc, out, _ = _git_run(repo_dir, ["diff", "--unified=1", first_rev])
    elif first_rev == last_rev:
        rc, out, _ = _git_run(repo_dir, ["show", "--format=", "--unified=1", last_rev])
    else:
        rc, out, _ = _git_run(repo_dir, ["diff", "--unified=1", first_rev, last_rev])
    if rc != 0:
        return ""
    return out[:max_chars]


def _classify_changed_path(rel_path: str, known_ac_paths: set[str]) -> str:
    """Strictly separate AC files, tests, real code, and docs/binary/metadata assets."""
    if rel_path in known_ac_paths:
        return "ac"
    base = Path(rel_path).name
    ext = Path(rel_path).suffix.lower()
    if ext in _BINARY_OR_ASSET_EXTS or base in _NONCODE_EXACT_NAMES or ext in _DOC_OR_CONFIG_EXTS:
        return "other"
    if _is_test_rel(rel_path):
        return "test"
    if ext in _CODE_SKELETON_EXTS or base in ("Makefile", "GNUmakefile", "Dockerfile", "Containerfile", "Kconfig", "Kbuild"):
        return "code"
    return "other"


def _is_text_mcp_eligible(fp: Path) -> bool:
    """Reject oversized (>900 KB), binary/NUL-byte, or non-source asset files before Tag-Team / MCP."""
    if not fp.is_file() or fp.is_symlink():
        return False
    ext = fp.suffix.lower()
    if ext in _BINARY_OR_ASSET_EXTS:
        return False
    try:
        st = fp.stat()
    except OSError:
        return False
    if st.st_size == 0 or st.st_size > _MCP_SAFE_FILE_BYTES:
        return False
    try:
        with fp.open("rb") as fh:
            head = fh.read(2048)
        if b"\x00" in head:
            return False
    except OSError:
        return False
    return True


def _symbol_delta(repo_dir: Path, prev_rev: str | None, cur_rev: str, code_files: Sequence[str], cap: int = 24) -> tuple[int, int, int]:
    """Compare Prism skeleton signatures across ``prev_rev -> cur_rev`` for changed code files."""
    added = removed = modified = 0
    for rel in list(code_files)[:cap]:
        if Path(rel).suffix.lower() not in _CODE_SKELETON_EXTS:
            continue
        before_src = _git_show_blob(repo_dir, prev_rev, rel) if prev_rev else None
        after_src = _git_show_blob(repo_dir, cur_rev, rel)
        before_map: dict[str, str] = {}
        after_map: dict[str, str] = {}
        if before_src:
            for ev in extract_skeleton(before_src, rel):
                if ev.kind not in ("import", "comment", "doc"):
                    before_map[ev.event_id] = f"{ev.signature}|{ev.end_line - ev.start_line}"
        if after_src:
            for ev in extract_skeleton(after_src, rel):
                if ev.kind not in ("import", "comment", "doc"):
                    after_map[ev.event_id] = f"{ev.signature}|{ev.end_line - ev.start_line}"
        b_keys, a_keys = set(before_map), set(after_map)
        added += len(a_keys - b_keys)
        removed += len(b_keys - a_keys)
        modified += sum(1 for k in (a_keys & b_keys) if before_map[k] != after_map[k])
    return added, removed, modified


# ---------------------------------------------------------------------------
# Dynamic AC 0.20 Parsing, Default-Safe Diffing & Verified-vs-Predicted Support
# ---------------------------------------------------------------------------


@dataclass
class _ParsedACSnapshot:
    path: str
    domain: str
    defaults: dict[str, Any]
    laws: list[Any]
    law_by_name: dict[str, dict[tuple[Any, ...], dict[str, Any]]]
    records_by_key: dict[tuple[Any, ...], dict[str, Any]]
    combined_cases: list[tuple[dict[str, Any], dict[str, Any]]]
    program: dict[str, Any]


def _parse_ac_snapshot(rel_path: str, text: str) -> tuple[_ParsedACSnapshot | None, str | None]:
    try:
        domain, laws = prism_ac.parse(text)
        defaults, combined = prism_ac.combine(laws)
        prog = prism_ac.compile_release(laws)
    except (ValueError, ArithmeticError, RecursionError) as exc:
        return None, f"{rel_path}: {exc}"

    records_by_key: dict[tuple[Any, ...], dict[str, Any]] = {}
    for x, y in combined:
        records_by_key[_ac_identity(x)] = dict(y)

    law_by_name: dict[str, dict[tuple[Any, ...], dict[str, Any]]] = {}
    for law in laws:
        law_map: dict[tuple[Any, ...], dict[str, Any]] = {}
        for x, y in law.cases:
            law_map[_ac_identity(x)] = dict(y)
        law_by_name[law.name] = law_map

    return (
        _ParsedACSnapshot(
            path=rel_path,
            domain=domain,
            defaults=dict(defaults),
            laws=laws,
            law_by_name=law_by_name,
            records_by_key=records_by_key,
            combined_cases=combined,
            program=prog,
        ),
        None,
    )


def _same_ac_val(a: Any, b: Any) -> bool:
    return type(a) is type(b) and a == b


def _diff_ac_snapshots(
    prev_map: Mapping[str, _ParsedACSnapshot],
    cur_map: Mapping[str, _ParsedACSnapshot],
) -> dict[str, Any]:
    """Semantically diff AC snapshots while preserving backward-compatible `default` schema extensions."""
    laws_added = laws_removed = laws_modified = 0
    recs_added = recs_removed = recs_changed = 0
    defaults_added = defaults_changed = 0

    all_paths = sorted(set(prev_map) | set(cur_map))
    for p in all_paths:
        prev_s = prev_map.get(p)
        cur_s = cur_map.get(p)
        if prev_s is None and cur_s is not None:
            laws_added += len(cur_s.law_by_name)
            recs_added += len(cur_s.records_by_key)
            defaults_added += len(cur_s.defaults)
            continue
        if prev_s is not None and cur_s is None:
            laws_removed += len(prev_s.law_by_name)
            recs_removed += len(prev_s.records_by_key)
            continue
        assert prev_s is not None and cur_s is not None

        # Check default changes vs backward-compatible default additions
        new_defaults: dict[str, Any] = {}
        for dk, dv in cur_s.defaults.items():
            if dk not in prev_s.defaults:
                defaults_added += 1
                new_defaults[dk] = dv
            elif not _same_ac_val(prev_s.defaults[dk], dv):
                defaults_changed += 1
        for dk in prev_s.defaults.keys() - cur_s.defaults.keys():
            defaults_changed += 1

        p_laws, c_laws = prev_s.law_by_name, cur_s.law_by_name
        laws_added += len(c_laws.keys() - p_laws.keys())
        laws_removed += len(p_laws.keys() - c_laws.keys())
        for name in p_laws.keys() & c_laws.keys():
            if p_laws[name] != c_laws[name]:
                laws_modified += 1

        # Expand previous input records with newly added defaults so schema extension never false-flags removal
        p_recs: dict[tuple[Any, ...], dict[str, Any]] = {}
        if new_defaults:
            for old_x, old_y in prev_s.combined_cases:
                p_recs[_ac_identity({**new_defaults, **old_x})] = dict(old_y)
        else:
            p_recs = prev_s.records_by_key

        c_recs = cur_s.records_by_key
        for k, y_new in c_recs.items():
            if k not in p_recs:
                recs_added += 1
            else:
                y_old = p_recs[k]
                if any(ok not in y_new for ok in y_old):
                    recs_removed += 1
                elif any(ok in y_old and not _same_ac_val(y_old[ok], ov) for ok, ov in y_new.items()):
                    recs_changed += 1
                elif y_new.keys() - y_old.keys():
                    recs_added += 1
        for k in p_recs.keys() - c_recs.keys():
            recs_removed += 1

    if not cur_map and not prev_map:
        shift = "NO_AC"
    elif laws_removed > 0 or recs_removed > 0 or recs_changed > 0 or defaults_changed > 0:
        shift = "LOOSENED_OR_REWRITTEN"
    elif laws_added > 0 or recs_added > 0 or laws_modified > 0 or defaults_added > 0:
        shift = "EXPANDED_ADDITIVE"
    else:
        shift = "FROZEN"

    return {
        "laws_added": laws_added,
        "laws_removed": laws_removed,
        "laws_modified": laws_modified,
        "records_added": recs_added,
        "records_removed": recs_removed,
        "records_changed": recs_changed,
        "defaults_added": defaults_added,
        "defaults_changed": defaults_changed,
        "goalpost_shift": shift,
    }


def _assess_snapshot_against_cases(
    cur_snap: _ParsedACSnapshot,
    target_cases: Sequence[tuple[dict[str, Any], dict[str, Any]]],
    *,
    target_defaults: Mapping[str, Any] | None = None,
) -> tuple[int, int, int]:
    """Use Astra AC 0.20 ``prism.ac.assess`` to split ``(satisfied, verified, predicted)`` on ``target_cases``."""
    satisfied = verified = predicted = 0
    cur_input_keys = set(cur_snap.defaults.keys()) | {k for x, _ in cur_snap.combined_cases for k in x}
    t_defs = target_defaults or {}
    for x, y in target_cases:
        unseen_keys = [k for k in x if cur_input_keys and k not in cur_input_keys]
        unseen_non_default = any(k not in t_defs or not _same_ac_val(x[k], t_defs[k]) for k in unseen_keys)
        proj_x = {k: v for k, v in x.items() if k in cur_input_keys} if cur_input_keys else dict(x)
        try:
            rep = prism_ac.assess(cur_snap.program, proj_x, cur_snap.laws)
        except ValueError:
            continue
        actual = {**rep["predicted"], **rep["verified"]}
        ok_all = all(k in actual and _same_ac_val(actual[k], v) for k, v in y.items())
        if not ok_all:
            continue
        satisfied += 1
        # Unseen non-default input fields cannot be counted as `verified` (only `predicted`)
        if not unseen_non_default and all(k in rep["verified"] for k in y):
            verified += 1
        else:
            predicted += 1
    return satisfied, verified, predicted


def _load_evidence_cases(evidence_path: Path | None) -> list[tuple[dict[str, Any], dict[str, Any]]] | None:
    """Load `{inputs, expected}` OR Astra-style `{x, y}` evidence JSON cleanly."""
    if evidence_path is None:
        return None
    text, _, err = safe_read_regular_file(evidence_path, strict_utf8=True, follow_symlink=True)
    if text is None:
        raise ValueError(err or f"Cannot read evidence file: {evidence_path}")
    raw = json.loads(text)
    if not isinstance(raw, list) or not raw:
        raise ValueError("Evidence JSON must be a non-empty list of {inputs, expected} objects.")
    from prism.ac.learning import _row

    cases: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("Each evidence item must be a JSON object.")
        if {"inputs", "expected"} <= item.keys():
            cases.append((_row(item["inputs"]), _row(item["expected"])))
        elif {"x", "y"} <= item.keys() and isinstance(item["x"], dict):
            y_val = item["y"] if isinstance(item["y"], dict) else {"clear": item["y"]}
            cases.append((_row(item["x"]), _row(y_val)))
        else:
            raise ValueError("Each evidence item requires ('inputs', 'expected') or ('x', 'y') keys.")
    return cases


def _classify_turn_quadrant(
    *,
    is_initial: bool,
    has_ac: bool,
    code_moved: bool,
    ac_moved: bool,
    goalpost_shift: str,
    code_net_loc: int,
    symbols_added: int,
    test_files_count: int,
    burndown_reduced: bool,
) -> str:
    if is_initial:
        if code_moved and ac_moved:
            return "CO_EVOLVING"
        if ac_moved:
            return "AC_EXPANDING"
        if code_moved:
            return "CODE_BURN_DOWN" if has_ac else "CODE_PRE_AC"
        return "IDLE"
    loosened = goalpost_shift == "LOOSENED_OR_REWRITTEN"
    if loosened and code_moved:
        return "CO_EVOLVING_GOALPOST_RISK"
    if loosened:
        return "AC_GOALPOST_SHIFT"
    if ac_moved and code_moved:
        return "CO_EVOLVING"
    if ac_moved:
        return "AC_EXPANDING"
    if code_moved:
        if not has_ac:
            return "CODE_PRE_AC"
        if burndown_reduced or symbols_added > 0 or test_files_count > 0:
            return "CODE_BURN_DOWN"
        return "CODE_CHURN_NO_BURN"
    return "IDLE"


def analyze_helix_orbit(
    root: str | Path = ".",
    *,
    ac_paths: Sequence[str] | None = None,
    rev_range: str | None = None,
    revs: Sequence[str] | None = None,
    use_tags: bool = False,
    max_commits: int = 8,
    include_working_tree: bool | None = None,
    evidence_path: str | Path | None = None,
    base_branch: str | None = None,
    direction: str = "up",
    scan_defects: bool = True,
) -> HelixOrbitReport:
    """Rotate across a git branch (up or down) measuring Code creation vs. dynamic AC verified support."""
    repo_dir = Path(root).expanduser().resolve()
    if not repo_dir.is_dir():
        raise ValueError(f"Repository root does not exist: {root!r}")
    if direction not in ("up", "down"):
        raise ValueError(f"direction must be 'up' or 'down', got {direction!r}")

    ev_cases = _load_evidence_cases(Path(evidence_path).expanduser().resolve()) if evidence_path else None
    cur_branch = _git_branch(repo_dir) if _is_git_repo(repo_dir) else "NON_GIT"
    resolved_base, merge_base_sha = _resolve_base_branch_and_merge_base(repo_dir, cur_branch, explicit_base=base_branch)

    resolved_revs, spec_label = _resolve_revisions(
        repo_dir,
        rev_range=rev_range,
        revs=revs,
        use_tags=use_tags,
        max_commits=max_commits,
        include_working_tree=include_working_tree,
        merge_base_sha=merge_base_sha,
    )

    # Identify which commits are strictly on the forked branch (after merge_base_sha)
    branch_shas: set[str] = set()
    if merge_base_sha and _is_git_repo(repo_dir):
        rc_b, out_b, _ = _git_run(repo_dir, ["rev-list", f"{merge_base_sha}..HEAD"])
        if rc_b == 0:
            branch_shas = {h.strip() for h in out_b.splitlines() if h.strip()}

    # Parse AC snapshots at every chronological revision
    rev_ac_maps: list[dict[str, _ParsedACSnapshot]] = []
    rev_ac_errors: list[list[str]] = []
    all_ac_paths: set[str] = set()
    for rev, _, _, _ in resolved_revs:
        found_ac = _discover_ac_files_at_rev(repo_dir, rev, explicit_ac=ac_paths)
        all_ac_paths.update(found_ac)
        snap_map: dict[str, _ParsedACSnapshot] = {}
        errs: list[str] = []
        for ap in found_ac:
            src = _git_show_blob(repo_dir, rev, ap)
            if src is None:
                continue
            parsed, err = _parse_ac_snapshot(ap, src)
            if parsed is not None:
                snap_map[ap] = parsed
            elif err:
                errs.append(err)
        rev_ac_maps.append(snap_map)
        rev_ac_errors.append(errs)

    # Latest chronological revision defines the target dynamic AC ceiling
    head_ac_map = rev_ac_maps[-1] if rev_ac_maps else {}
    head_target_records = sum(len(s.combined_cases) for s in head_ac_map.values())

    turns: list[HelixTurn] = []
    changed_union: set[str] = set()
    skipped_paths: set[str] = set()
    prev_rev: str | None = None
    prev_ac_map: dict[str, _ParsedACSnapshot] = {}
    prev_remaining: int | None = None
    prev_ev_remaining: int | None = None

    for idx, (rev, short_sha, dt, subj) in enumerate(resolved_revs):
        cur_ac_map = rev_ac_maps[idx]
        cur_errs = rev_ac_errors[idx]
        numstat = _numstat_between(repo_dir, prev_rev, rev) if _is_git_repo(repo_dir) else {}

        code_files: list[str] = []
        test_files: list[str] = []
        ac_files_changed: list[str] = []
        other_files: list[str] = []
        code_ins = code_del = test_ins = test_del = ac_ins = ac_del = 0

        for rel, (ins, dels) in sorted(numstat.items()):
            if _matches_deny_list(rel):
                skipped_paths.add(rel)
                continue
            bucket = _classify_changed_path(rel, all_ac_paths)
            if bucket == "ac":
                ac_files_changed.append(rel)
                ac_ins += ins
                ac_del += dels
                changed_union.add(rel)
            elif bucket == "test":
                test_files.append(rel)
                test_ins += ins
                test_del += dels
                changed_union.add(rel)
            elif bucket == "code":
                code_files.append(rel)
                code_ins += ins
                code_del += dels
                changed_union.add(rel)
            else:
                other_files.append(rel)

        sym_add, sym_rem, sym_mod = _symbol_delta(repo_dir, prev_rev, rev, code_files)

        if idx == 0:
            ac_diff = {
                "laws_added": sum(len(s.laws) for s in cur_ac_map.values()),
                "laws_removed": 0,
                "laws_modified": 0,
                "records_added": sum(len(s.combined_cases) for s in cur_ac_map.values()),
                "records_removed": 0,
                "records_changed": 0,
                "defaults_added": sum(len(s.defaults) for s in cur_ac_map.values()),
                "defaults_changed": 0,
                "goalpost_shift": "INITIAL" if cur_ac_map else "NO_AC",
            }
        else:
            ac_diff = _diff_ac_snapshots(prev_ac_map, cur_ac_map)

        # Cross-revision dynamic AC 0.20 support check: split satisfied -> verified vs predicted!
        satisfied_head = verified_head = predicted_head = 0
        for ap, head_snap in head_ac_map.items():
            cur_snap = cur_ac_map.get(ap)
            if cur_snap is not None:
                sat_n, ver_n, pred_n = _assess_snapshot_against_cases(cur_snap, head_snap.combined_cases)
                satisfied_head += sat_n
                verified_head += ver_n
                predicted_head += pred_n
        remaining_head = max(0, head_target_records - satisfied_head)

        rev_total = sum(len(s.combined_cases) for s in cur_ac_map.values())
        head_preserves_rev = 0
        for ap, cur_snap in cur_ac_map.items():
            head_snap = head_ac_map.get(ap)
            if head_snap is not None:
                sat_h, _, _ = _assess_snapshot_against_cases(head_snap, cur_snap.combined_cases)
                head_preserves_rev += sat_h

        ev_hits: int | None = None
        ev_total: int | None = None
        ev_rem: int | None = None
        if ev_cases is not None and cur_ac_map:
            ev_out_keys = {k for _, y in ev_cases for k in y}
            target_snap = next(
                (s for s in cur_ac_map.values() if ev_out_keys <= set(s.program["outputs"].keys())),
                next(iter(cur_ac_map.values())),
            )
            hits_n, tot_n = prism_ac.score(target_snap.program, ev_cases)
            ev_hits, ev_total, ev_rem = hits_n, tot_n, max(0, tot_n - hits_n)

        code_moved = bool(code_files or test_files)
        has_ac_now = bool(cur_ac_map)
        ac_moved = (
            ac_diff["goalpost_shift"] in ("EXPANDED_ADDITIVE", "LOOSENED_OR_REWRITTEN")
            or (idx == 0 and has_ac_now)
            or (idx > 0 and bool(ac_files_changed) and bool(cur_errs != rev_ac_errors[idx - 1]))
        )
        burndown_reduced = (
            (prev_remaining is not None and remaining_head < prev_remaining)
            or (prev_ev_remaining is not None and ev_rem is not None and ev_rem < prev_ev_remaining)
        )
        quadrant = _classify_turn_quadrant(
            is_initial=(idx == 0),
            has_ac=has_ac_now,
            code_moved=code_moved,
            ac_moved=ac_moved,
            goalpost_shift=ac_diff["goalpost_shift"],
            code_net_loc=code_ins - code_del,
            symbols_added=sym_add,
            test_files_count=len(test_files),
            burndown_reduced=burndown_reduced,
        )

        on_br = (rev == "WORKTREE") or (rev in branch_shas) if merge_base_sha else True
        turns.append(
            HelixTurn(
                index=idx + 1,
                rev=rev,
                short_sha=short_sha,
                date=dt,
                subject=subj[:96],
                is_working_tree=(rev == "WORKTREE"),
                on_branch=on_br,
                quadrant=quadrant,
                code_files=code_files,
                test_files=test_files,
                ac_files_changed=ac_files_changed,
                other_files=other_files,
                code_insertions=code_ins,
                code_deletions=code_del,
                code_net_loc=code_ins - code_del,
                test_insertions=test_ins,
                test_deletions=test_del,
                ac_insertions=ac_ins,
                ac_deletions=ac_del,
                symbols_added=sym_add,
                symbols_removed=sym_rem,
                symbols_modified=sym_mod,
                ac_domains=sorted(s.domain for s in cur_ac_map.values()),
                ac_laws_count=sum(len(s.laws) for s in cur_ac_map.values()),
                ac_records_count=rev_total,
                ac_laws_added=ac_diff["laws_added"],
                ac_laws_removed=ac_diff["laws_removed"],
                ac_laws_modified=ac_diff["laws_modified"],
                ac_records_added=ac_diff["records_added"],
                ac_records_removed=ac_diff["records_removed"],
                ac_records_changed=ac_diff["records_changed"],
                defaults_added=ac_diff["defaults_added"],
                goalpost_shift=ac_diff["goalpost_shift"],
                head_target_records=head_target_records,
                satisfied_head_records=satisfied_head,
                verified_head_records=verified_head,
                predicted_head_records=predicted_head,
                remaining_head_records=remaining_head,
                head_preserves_rev_records=head_preserves_rev,
                rev_total_records=rev_total,
                evidence_hits=ev_hits,
                evidence_total=ev_total,
                evidence_remaining=ev_rem,
                ac_errors=cur_errs,
            )
        )
        prev_rev = rev
        prev_ac_map = cur_ac_map
        prev_remaining = remaining_head
        prev_ev_remaining = ev_rem

    quadrant_counts: dict[str, int] = {}
    for t in turns:
        quadrant_counts[t.quadrant] = quadrant_counts.get(t.quadrant, 0) + 1

    # Focus signal classification on active branch turns (or post-baseline turns when not forked)
    branch_only = [t for t in turns if t.on_branch]
    motion_turns = branch_only if (merge_base_sha and branch_only) else (turns[1:] if len(turns) > 1 else turns)
    drift_turns = sum(1 for t in motion_turns if t.goalpost_shift == "LOOSENED_OR_REWRITTEN")
    reg_turns = sum(1 for t in turns if t.rev_total_records > 0 and t.head_preserves_rev_records < t.rev_total_records)
    code_turns = sum(1 for t in motion_turns if t.quadrant == "CODE_BURN_DOWN")
    ac_turns = sum(1 for t in motion_turns if t.quadrant == "AC_EXPANDING")
    coevo_turns = sum(1 for t in motion_turns if t.quadrant in ("CO_EVOLVING", "CO_EVOLVING_GOALPOST_RISK"))
    churn_turns = sum(1 for t in motion_turns if t.quadrant == "CODE_CHURN_NO_BURN")

    if not all_ac_paths:
        dominant = "NO_AC_FOUND"
    elif drift_turns > 0 or reg_turns > 0:
        dominant = "GOALPOST_DRIFT_RISK"
    elif coevo_turns >= max(code_turns, ac_turns) and coevo_turns > 0:
        dominant = "CO_EVOLVING_HELIX"
    elif code_turns > ac_turns:
        dominant = "CODE_DRIVING_BURNDOWN"
    elif ac_turns > code_turns:
        dominant = "AC_MOVING_FASTER_THAN_CODE"
    elif code_turns == ac_turns and code_turns > 0:
        dominant = "CO_EVOLVING_HELIX"
    elif churn_turns > 0:
        dominant = "STALLED_OR_CHURN"
    else:
        dominant = "STEADY_STATE"

    # Branch support reinforcement summary (comparing fork anchor vs HEAD)
    fork_turn = next((t for t in turns if merge_base_sha and t.rev == merge_base_sha), turns[0])
    head_turn = turns[-1]
    branch_support = {
        "base_branch": resolved_base,
        "merge_base_sha": merge_base_sha[:12] if merge_base_sha else None,
        "branch_commits": len(branch_only) if merge_base_sha else len(turns),
        "verified_at_fork": fork_turn.verified_head_records,
        "verified_at_head": head_turn.verified_head_records,
        "predicted_at_fork": fork_turn.predicted_head_records,
        "predicted_at_head": head_turn.predicted_head_records,
        "verified_support_gain": head_turn.verified_head_records - fork_turn.verified_head_records,
        "defaults_added_on_branch": sum(t.defaults_added for t in motion_turns),
        "branch_reinforced": bool(
            all_ac_paths
            and drift_turns == 0
            and reg_turns == 0
            and (
                head_turn.verified_head_records > fork_turn.verified_head_records
                or head_turn.ac_laws_count > fork_turn.ac_laws_count
                or (code_turns > 0 and head_turn.remaining_head_records == 0)
            )
        ),
    }

    # Fast AST defect scan on latest changed Python files
    ast_defects: list[dict[str, Any]] = []
    if scan_defects and changed_union:
        last_rev = resolved_revs[-1][0]
        py_sources: dict[str, str] = {}
        for rel in sorted(changed_union):
            if rel.endswith(".py"):
                src = _git_show_blob(repo_dir, last_rev, rel)
                if src:
                    py_sources[rel] = src
        if py_sources:
            ast_defects = scan_python_defects(py_sources, max_findings=15)

    # Branch-scoped diff excerpt (merge_base..HEAD when on a forked branch, else first..last)
    diff_start = merge_base_sha if (merge_base_sha and len(resolved_revs) >= 2) else (resolved_revs[0][0] if resolved_revs else "HEAD")
    diff_excerpt = _diff_text_for_range(repo_dir, diff_start, resolved_revs[-1][0]) if resolved_revs else ""

    ordered_turns = list(reversed(turns)) if direction == "down" else turns
    if direction == "down":
        for new_i, t in enumerate(ordered_turns, 1):
            t.index = new_i

    first_t, last_t = turns[0], turns[-1]
    return HelixOrbitReport(
        root=str(repo_dir),
        branch=cur_branch,
        base_branch=resolved_base,
        merge_base_sha=merge_base_sha,
        direction=direction,
        rev_spec=spec_label,
        ac_paths=sorted(all_ac_paths),
        turns=ordered_turns,
        quadrant_counts=quadrant_counts,
        dominant_signal=dominant,
        code_created_loc=sum(t.code_net_loc for t in motion_turns),
        code_symbols_added=sum(t.symbols_added for t in motion_turns),
        ac_laws_start=first_t.ac_laws_count,
        ac_laws_end=last_t.ac_laws_count,
        ac_records_start=first_t.ac_records_count,
        ac_records_end=last_t.ac_records_count,
        verified_start=first_t.verified_head_records,
        verified_end=last_t.verified_head_records,
        predicted_start=first_t.predicted_head_records,
        predicted_end=last_t.predicted_head_records,
        remaining_start=first_t.remaining_head_records,
        remaining_end=last_t.remaining_head_records,
        net_burndown=first_t.remaining_head_records - last_t.remaining_head_records,
        branch_support=branch_support,
        goalpost_drift_turns=drift_turns,
        historical_regression_turns=reg_turns,
        changed_paths_union=sorted(changed_union | all_ac_paths),
        skipped_paths=sorted(skipped_paths),
        diff_excerpt=diff_excerpt,
        ast_defects_head=ast_defects,
    )


def format_helix_report(
    orbit: HelixOrbitReport,
    *,
    mode: str = "helix",
    spl_spec: Mapping[str, Any] | None = None,
    spl_pool: Mapping[str, Any] | None = None,
    staggered_cell: Mapping[str, Any] | None = None,
    prompt_audit: Mapping[str, Any] | None = None,
    dataset_summary: Mapping[str, Any] | None = None,
    tag_team_summary: Mapping[str, Any] | None = None,
    helix_geometry: Mapping[str, Any] | None = None,
) -> str:
    """Render a compact, readable Helix / Double-Helix / Quad-Helix / Staggered report."""
    title = {
        "double-helix": "PRISM DOUBLE-HELIX (180°)",
        "quad-helix": "PRISM QUAD-HELIX (90° CORNERS)",
        "staggered-helix": "PRISM STAGGERED HELIX (BEFORE/AFTER SPL)",
    }.get(mode, "PRISM HELIX")
    bs = orbit.branch_support
    lines = [
        f"=== {title} | branch={orbit.branch} (base={orbit.base_branch or 'none'}, dir={orbit.direction}) | revs={orbit.rev_spec} ===",
        f"Signal         : {orbit.dominant_signal}",
        f"AC Files       : {len(orbit.ac_paths)} ({', '.join(orbit.ac_paths[:6]) or 'none'})",
        f"Code Created   : {orbit.code_created_loc:+d} net LOC | +{orbit.code_symbols_added} symbols",
        f"Dynamic AC     : laws {orbit.ac_laws_start} -> {orbit.ac_laws_end} | records {orbit.ac_records_start} -> {orbit.ac_records_end}",
        f"AC 0.20 Support: verified {orbit.verified_start} -> {orbit.verified_end} | predicted {orbit.predicted_start} -> {orbit.predicted_end} | remaining {orbit.remaining_start} -> {orbit.remaining_end} (net: {orbit.net_burndown:+d})",
        f"Branch Support : reinforced={bs.get('branch_reinforced')} | verified_gain={bs.get('verified_support_gain', 0):+d} | defaults_added={bs.get('defaults_added_on_branch', 0)}",
        f"Goalpost Audit : drift_turns={orbit.goalpost_drift_turns} | historical_regressions={orbit.historical_regression_turns}",
        "",
        "Turn | Rev      | Quadrant                  | Code(files/LOC/sym) | AC(laws/rec/shift)       | Support(ver+pred/tot)",
        "-----+----------+---------------------------+---------------------+--------------------------+----------------------",
    ]
    for t in orbit.turns:
        code_col = f"{len(t.code_files)}f/{t.code_net_loc:+d}L/+{t.symbols_added}s"
        ac_col = f"{t.ac_laws_count}L/{t.ac_records_count}r/{t.goalpost_shift[:8]}"
        sup_col = f"{t.verified_head_records}v+{t.predicted_head_records}p/{t.head_target_records} (rem:{t.remaining_head_records})"
        if t.evidence_remaining is not None and t.evidence_total is not None:
            sup_col += f" ev:{t.evidence_hits}/{t.evidence_total}"
        lines.append(
            f"{t.index:>4} | {t.short_sha:<8} | {t.quadrant:<25} | {code_col:<19} | {ac_col:<24} | {sup_col}"
        )
    if orbit.ast_defects_head:
        lines.append(f"\nAST Defects (changed .py): {len(orbit.ast_defects_head)} finding(s)")
        for d in orbit.ast_defects_head[:5]:
            loc = d.get("file") or d.get("path") or "?"
            lines.append(f"  - [{d.get('severity', '?')}] {loc}:{d.get('line')} {d.get('scar_type')}")
    if helix_geometry:
        ring = helix_geometry.get("ring") or {}
        shot = helix_geometry.get("shot") or {}
        step = helix_geometry.get("one_degree_iteration") or {}
        c90 = shot.get("corner_90_analysis") or {}
        lines.append(
            f"\nHelix Geometry : models={ring.get('models')} spacing={ring.get('spacing_deg')}° "
            f"dir={ring.get('direction')} balanced={ring.get('helix_balanced')} (R={ring.get('kuramoto_order_r')})"
        )
        lines.append(
            f"  Shot Angle   : bformat={shot.get('bformat_azimuth_deg')}° | "
            f"compass={shot.get('compass_shot_angle_deg')}° | quadrature={shot.get('quadrature_shot_angle_deg')}° "
            f"(90° lift=+{c90.get('corner_90_lift_pct', 0)}% new files={len(c90.get('corner_90_new_files') or [])})"
        )
        if step:
            lines.append(
                f"  ±1° Iterate  : {step.get('initial_angles_deg')} -> {step.get('final_angles_deg')} "
                f"(steps={step.get('steps_taken')}, converged={step.get('converged')}, cliffs={len(step.get('cliffs_hit') or [])})"
            )
        sh = helix_geometry.get("self_heal")
        if sh:
            lines.append(format_self_heal_report(sh))
    if prompt_audit:
        lines.append(
            f"\nPrompt Audit   : grade={prompt_audit.get('grade')} ({prompt_audit.get('score')}/100, {prompt_audit.get('tokens')} tok)"
        )
        voc = prompt_audit.get("vocoder_audit") or {}
        if voc:
            lines.append(
                f"  Diff Vocoder : excitation={voc.get('prompt_excitation_pct', 0)}% | "
                f"blind_spots={voc.get('prompt_blind_spot_count', len(voc.get('prompt_blind_spots') or []))}"
            )
    if dataset_summary:
        lines.append(
            f"\nLocal Datasets : {dataset_summary.get('ready_count', 0)} ready | "
            f"verified={dataset_summary.get('verified_ok', False)} | dir={dataset_summary.get('dataset_dir')}"
        )
    if staggered_cell:
        prec = staggered_cell.get("precession") or {}
        mx = staggered_cell.get("ac_matrix_2x2") or {}
        fc = staggered_cell.get("factorial_contrasts") or {}
        lines.append(
            f"\nStaggered Cell : {staggered_cell.get('before_short_sha')} -> {staggered_cell.get('after_short_sha')} "
            f"(stagger={staggered_cell.get('stagger')}, agents={staggered_cell.get('total_agents')}, "
            f"spacing={staggered_cell.get('spacing_deg')}°, R={staggered_cell.get('kuramoto_order_r')})"
        )
        lines.append(
            f"  Precession   : bformat={prec.get('bformat_azimuth_delta_deg', 0):+.2f}° | "
            f"quadrature={prec.get('quadrature_azimuth_delta_deg', 0):+.2f}° | "
            f"elev={prec.get('elevation_delta_deg', 0):+.2f}°"
        )
        bob = mx.get("before_on_before") or {}
        boa = mx.get("before_on_after") or {}
        aob = mx.get("after_on_before") or {}
        aoa = mx.get("after_on_after") or {}
        lines.append(
            f"  2x2 AC Matrix: b->b={bob.get('verified', 0)}v+{bob.get('predicted', 0)}p/{bob.get('total', 0)} | "
            f"b->a={boa.get('verified', 0)}v+{boa.get('predicted', 0)}p/{boa.get('total', 0)} | "
            f"a->b={aob.get('verified', 0)}v+{aob.get('predicted', 0)}p/{aob.get('total', 0)} | "
            f"a->a={aoa.get('verified', 0)}v+{aoa.get('predicted', 0)}p/{aoa.get('total', 0)}"
        )
        lines.append(
            f"  Contrasts    : temporal={fc.get('temporal_delta', 0):+.4f} | "
            f"strand={fc.get('strand_delta', 0):+.4f} | helical_twist={fc.get('helical_twist', 0):+.4f}"
        )
        for sl in staggered_cell.get("slots") or []:
            blind_tag = "blind" if sl.get("hindsight_blind") else "after"
            lines.append(
                f"  Slot {sl.get('slot_id'):<3}     : {sl.get('partner'):<6} {sl.get('short_sha'):<8} "
                f"{sl.get('azimuth_deg'):>5.1f}° [{blind_tag}] key={sl.get('sliding_window_cache_key')}"
            )
    if spl_pool:
        lines.append(
            f"\nSPL Agent Pool : units={spl_pool.get('agent_spl_count', 0)} | status={spl_pool.get('status')} | "
            f"in_vm_agent={spl_pool.get('in_vm_agent', False)} | ledger_ok={spl_pool.get('ledger_ok', 'pending')}"
        )
        for u in spl_pool.get("units") or []:
            u_spl = u.get("spl") or {}
            lines.append(
                f"  SPL {u.get('slot_id'):<3}      : {u.get('partner'):<6} {u.get('snapshot_role'):<6} "
                f"{u.get('short_sha'):<8} status={u.get('status', u_spl.get('status'))} "
                f"mat={u.get('materialized', False)}"
            )
    elif spl_spec:
        lines.append(f"\nSPL Gate       : mode={spl_spec.get('mode')} | flavor={spl_spec.get('flavor')} | status={spl_spec.get('status')}")
        lines.append(f"  Command      : {spl_spec.get('command_preview')}")
    if tag_team_summary:
        lines.append(
            f"\nTag-Team       : partners={','.join(tag_team_summary.get('partners', []))} | "
            f"mode={tag_team_summary.get('mode')} | ok={tag_team_summary.get('ok')}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Local Dataset Cache & Pull Constraint (Offline/SPL-Ready, Security-Gated)
# ---------------------------------------------------------------------------


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _atomic_write_text(dest: Path, text: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(dest.parent), prefix=".tmp_", suffix=dest.suffix)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp_name, dest)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _atomic_write_bytes(dest: Path, data: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(dest.parent), prefix=".tmp_", suffix=dest.suffix)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp_name, dest)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _validate_public_https_url(url: str) -> urllib.parse.ParseResult:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        raise SecurityError(f"Only https:// URLs are permitted for dataset pulls (got {parsed.scheme!r})")
    if not parsed.hostname:
        raise SecurityError("Dataset URL missing hostname")
    if parsed.username or parsed.password:
        raise SecurityError("Credentials embedded in dataset URLs are forbidden")
    host = parsed.hostname.strip().lower()
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
        raise SecurityError(f"Refusing local hostname in dataset pull: {host!r}")
    port = parsed.port or 443
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"Could not resolve dataset host {host!r}: {exc}") from exc
    if not infos:
        raise ValueError(f"No IP addresses resolved for {host!r}")
    for info in infos:
        addr = ipaddress.ip_address(info[4][0])
        if (
            addr.is_private
            or addr.is_loopback
            or addr.is_link_local
            or addr.is_multicast
            or addr.is_reserved
            or addr.is_unspecified
        ):
            raise SecurityError(f"Refusing non-public IP {addr} resolved for {host!r}")
    return parsed


class _SafeHTTPSRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        _validate_public_https_url(resolved)
        return super().redirect_request(req, fp, code, msg, headers, resolved)


def _download_https_capped(url: str, *, max_bytes: int = 5_000_000, timeout: int = 20) -> bytes:
    try:
        from importlib.metadata import version as _pkg_version
        _prism_ver = _pkg_version("prism-tokens")
    except Exception:
        _prism_ver = "0.21.0b10"

    _validate_public_https_url(url)
    opener = urllib.request.build_opener(_SafeHTTPSRedirectHandler())
    req = urllib.request.Request(url, headers={"User-Agent": f"prism-helix/{_prism_ver}"})
    chunks: list[bytes] = []
    total = 0
    with opener.open(req, timeout=timeout) as resp:
        while True:
            blk = resp.read(65536)
            if not blk:
                break
            total += len(blk)
            if total > max_bytes:
                raise ValueError(f"Dataset download exceeded max_bytes={max_bytes} for {url}")
            chunks.append(blk)
    return b"".join(chunks)


def _default_dataset_dir(root: Path, dataset_dir: str | Path | None = None) -> Path:
    if dataset_dir is not None:
        return Path(dataset_dir).expanduser().resolve()
    return (root / ".prism_hub" / "datasets").resolve()


def _load_dataset_manifest(ds_dir: Path) -> dict[str, Any]:
    mf = ds_dir / "manifest.json"
    if not mf.is_file():
        return {"format": "prism-helix-datasets-1", "updated_utc": "", "datasets": {}}
    text, _, err = safe_read_regular_file(mf, strict_utf8=True, follow_symlink=False)
    if text is None:
        raise ValueError(err or f"Cannot read dataset manifest: {mf}")
    data = json.loads(text)
    if not isinstance(data, dict) or not isinstance(data.get("datasets"), dict):
        raise ValueError(f"Invalid dataset manifest format in {mf}")
    return data


def _save_dataset_manifest(ds_dir: Path, manifest: dict[str, Any]) -> Path:
    manifest["format"] = "prism-helix-datasets-1"
    manifest["updated_utc"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    mf = ds_dir / "manifest.json"
    _atomic_write_text(mf, json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    index_payload = {
        "format": "prism-helix-dataset-index-1",
        "updated_utc": manifest["updated_utc"],
        "dataset_count": len(manifest["datasets"]),
        "datasets": [
            {
                "name": name,
                "domain": entry.get("domain", "general"),
                "kind": entry.get("kind"),
                "file": entry.get("file"),
                "summary_file": entry.get("summary_file"),
                "bytes": entry.get("bytes", 0),
                "sha256": entry.get("sha256", ""),
                "record_count": entry.get("record_count"),
            }
            for name, entry in sorted(manifest["datasets"].items())
        ],
    }
    _atomic_write_text(ds_dir / "index.json", json.dumps(index_payload, indent=2, sort_keys=True) + "\n")
    return mf


def list_local_datasets(root: str | Path = ".", *, dataset_dir: str | Path | None = None) -> dict[str, Any]:
    """List built-in catalog entries and currently materialized local datasets."""
    repo_dir = Path(root).expanduser().resolve()
    ds_dir = _default_dataset_dir(repo_dir, dataset_dir)
    manifest = _load_dataset_manifest(ds_dir)
    entries = manifest.get("datasets", {})
    return {
        "dataset_dir": str(ds_dir),
        "ready_count": len(entries),
        "ready": sorted(entries.values(), key=lambda e: str(e.get("name", ""))),
        "catalog": [asdict(s) for s in BUILTIN_DATASETS],
    }


def index_local_datasets(
    root: str | Path = ".",
    *,
    dataset_dir: str | Path | None = None,
    extra_paths: Sequence[str | Path] = (),
) -> dict[str, Any]:
    """Materialize and SHA-256 index zero-network local datasets (repo AC laws, H-16 tables, local studies, extra files)."""
    repo_dir = Path(root).expanduser().resolve()
    ds_dir = _default_dataset_dir(repo_dir, dataset_dir)
    ds_dir.mkdir(parents=True, exist_ok=True)
    manifest = _load_dataset_manifest(ds_dir)
    datasets = manifest.setdefault("datasets", {})
    indexed: list[str] = []

    # 1. Repo .ac laws -> compiled positional observations JSON (Prism-MCP readable)
    ac_files = _discover_ac_files_at_rev(repo_dir, "WORKTREE")
    if ac_files:
        compiled_entries: list[dict[str, Any]] = []
        total_obs = 0
        for rel in ac_files:
            src = _git_show_blob(repo_dir, "WORKTREE", rel)
            if src is None:
                continue
            try:
                domain, laws = prism_ac.parse(src)
                obs = prism_ac.observations(laws)
                total_obs += len(obs)
                compiled_entries.append(
                    {
                        "path": rel,
                        "domain": domain,
                        "sha256": _sha256_bytes(src.encode("utf-8")),
                        "laws": len(laws),
                        "records": len(obs),
                        "observations": json.loads(json.dumps(obs, default=prism_ac.serial)),
                    }
                )
            except (ValueError, ArithmeticError):
                continue
        if compiled_entries:
            out_name = "prism-ac-laws.observations.json"
            out_path = ds_dir / out_name
            payload = json.dumps({"domains": compiled_entries}, indent=2, sort_keys=True) + "\n"
            _atomic_write_text(out_path, payload)
            datasets["prism-ac-laws"] = {
                "name": "prism-ac-laws",
                "kind": "local_ac_dir",
                "domain": "acceptance-criteria",
                "source": "repo:*.ac",
                "file": out_name,
                "summary_file": out_name,
                "bytes": out_path.stat().st_size,
                "sha256": _sha256_file(out_path),
                "record_count": total_obs,
            }
            indexed.append("prism-ac-laws")
    elif "prism-ac-laws" in datasets:
        # Branch switched to a tree with zero .ac files: clear stale auto-indexed AC entry
        datasets.pop("prism-ac-laws", None)

    # 2. H-16 acceptance JSON if present in repo
    h16_src = repo_dir / "notes" / "16-acceptance.json"
    if h16_src.is_file() and not h16_src.is_symlink():
        raw_bytes = h16_src.read_bytes()
        out_name = "prism-h16-acceptance.json"
        out_path = ds_dir / out_name
        _atomic_write_bytes(out_path, raw_bytes)
        try:
            parsed_h16 = json.loads(raw_bytes.decode("utf-8"))
            rec_cnt = len(parsed_h16) if isinstance(parsed_h16, (list, dict)) else 1
        except Exception:
            rec_cnt = 1
        datasets["prism-h16-acceptance"] = {
            "name": "prism-h16-acceptance",
            "kind": "local_file",
            "domain": "acceptance-criteria",
            "source": "notes/16-acceptance.json",
            "file": out_name,
            "summary_file": out_name,
            "bytes": len(raw_bytes),
            "sha256": _sha256_bytes(raw_bytes),
            "record_count": rec_cnt,
        }
        indexed.append("prism-h16-acceptance")

    # 3. Existing .prism_hub/studies/manifest.json if present locally
    studies_mf = repo_dir / ".prism_hub" / "studies" / "manifest.json"
    if studies_mf.is_file() and not studies_mf.is_symlink():
        try:
            rows = json.loads(studies_mf.read_text(encoding="utf-8"))
        except Exception:
            rows = []
        if isinstance(rows, list):
            ok_items = []
            studies_dir = studies_mf.parent
            for item in rows:
                if not isinstance(item, dict) or not item.get("ok"):
                    continue
                rel_f = str(item.get("file", ""))
                cand = (studies_dir / rel_f).resolve()
                try:
                    if os.path.commonpath([str(cand), str(studies_dir.resolve())]) != str(studies_dir.resolve()):
                        continue
                except ValueError:
                    continue
                if cand.is_file() and not cand.is_symlink():
                    ok_items.append(
                        {
                            "file": rel_f,
                            "bytes": cand.stat().st_size,
                            "sha256": _sha256_file(cand),
                            "url": item.get("url", ""),
                        }
                    )
            if ok_items:
                out_name = "prism-local-studies.summary.json"
                out_path = ds_dir / out_name
                _atomic_write_text(out_path, json.dumps({"studies_dir": ".prism_hub/studies", "files": ok_items}, indent=2) + "\n")
                datasets["prism-local-studies"] = {
                    "name": "prism-local-studies",
                    "kind": "local_studies",
                    "domain": "science",
                    "source": ".prism_hub/studies/manifest.json",
                    "file": out_name,
                    "summary_file": out_name,
                    "bytes": out_path.stat().st_size,
                    "sha256": _sha256_file(out_path),
                    "record_count": len(ok_items),
                }
                indexed.append("prism-local-studies")

    # 4. Explicit user-supplied local dataset paths (confined & security-gate checked)
    for raw_ep in extra_paths:
        ep = Path(raw_ep).expanduser().resolve()
        if not ep.is_file():
            raise FileNotFoundError(f"Local dataset file not found: {raw_ep}")
        if _matches_deny_list(str(ep)):
            raise SecurityError(f"Refusing denied dataset path (security gate): {raw_ep}")
        stem = re.sub(r"[^A-Za-z0-9._-]+", "-", ep.stem).strip("-") or "dataset"
        if not _DATASET_NAME_RE.match(stem):
            stem = f"ds-{hashlib.sha256(str(ep).encode()).hexdigest()[:8]}"
        raw_bytes = ep.read_bytes()
        ext = ep.suffix.lower() or ".txt"
        out_name = f"{stem}{ext}"
        out_path = ds_dir / out_name
        _atomic_write_bytes(out_path, raw_bytes)
        rec_count = len(raw_bytes.splitlines())
        summary_name = f"{stem}.summary.json"
        summary_path = ds_dir / summary_name
        preview_lines = raw_bytes.decode("utf-8", errors="replace").splitlines()[:12]
        _atomic_write_text(
            summary_path,
            json.dumps(
                {
                    "name": stem,
                    "source_file": ep.name,
                    "bytes": len(raw_bytes),
                    "sha256": _sha256_bytes(raw_bytes),
                    "line_count": rec_count,
                    "head_preview": preview_lines,
                },
                indent=2,
            )
            + "\n",
        )
        datasets[stem] = {
            "name": stem,
            "kind": "local_file",
            "domain": "custom",
            "source": ep.name,
            "file": out_name,
            "summary_file": summary_name,
            "bytes": len(raw_bytes),
            "sha256": _sha256_bytes(raw_bytes),
            "record_count": rec_count,
        }
        indexed.append(stem)

    _save_dataset_manifest(ds_dir, manifest)
    return {
        "ok": True,
        "dataset_dir": str(ds_dir),
        "indexed": indexed,
        "ready_count": len(datasets),
        "index_file": str(ds_dir / "index.json"),
    }


def pull_local_datasets(
    root: str | Path = ".",
    *,
    presets: Sequence[str] = (),
    urls: Mapping[str, str] | None = None,
    dataset_dir: str | Path | None = None,
    max_bytes: int = 5_000_000,
    timeout: int = 20,
    force: bool = False,
) -> dict[str, Any]:
    """Opt-in pull of local/HTTPS datasets into ``.prism_hub/datasets/`` with SHA-256 pinning."""
    repo_dir = Path(root).expanduser().resolve()
    ds_dir = _default_dataset_dir(repo_dir, dataset_dir)
    ds_dir.mkdir(parents=True, exist_ok=True)
    manifest = _load_dataset_manifest(ds_dir)
    datasets = manifest.setdefault("datasets", {})

    pulled: list[dict[str, Any]] = []
    skipped: list[str] = []
    errors: list[str] = []

    local_wanted = [p for p in presets if p in _BUILTIN_BY_NAME and _BUILTIN_BY_NAME[p].kind != "https"]
    if local_wanted:
        idx_res = index_local_datasets(repo_dir, dataset_dir=ds_dir)
        manifest = _load_dataset_manifest(ds_dir)
        datasets = manifest.setdefault("datasets", {})
        for name in local_wanted:
            if name in idx_res["indexed"]:
                pulled.append({"name": name, "source": "local", "status": "indexed"})
            else:
                errors.append(f"{name}: local source not present in {repo_dir}")

    https_targets: list[tuple[str, str, str, str, int]] = []
    for name in presets:
        if name not in _BUILTIN_BY_NAME:
            raise ValueError(f"Unknown dataset preset {name!r}; available: {', '.join(sorted(_BUILTIN_BY_NAME))}")
        spec = _BUILTIN_BY_NAME[name]
        if spec.kind == "https":
            https_targets.append((spec.name, spec.source, spec.filename, spec.domain, min(max_bytes, spec.max_bytes)))

    for name, url in (urls or {}).items():
        clean_name = name.strip()
        if not _DATASET_NAME_RE.match(clean_name):
            raise ValueError(f"Invalid dataset name {clean_name!r}")
        parsed = _validate_public_https_url(url)
        base_ext = Path(parsed.path).suffix.lower()
        if base_ext not in (".json", ".jsonl", ".txt", ".md", ".ac", ".lean", ".py", ".xml"):
            base_ext = ".txt"
        https_targets.append((clean_name, url, f"{clean_name}{base_ext}", "custom", max_bytes))

    for name, url, filename, domain, cap in https_targets:
        dest = ds_dir / filename
        if not force and name in datasets and dest.is_file():
            if _sha256_file(dest) == datasets[name].get("sha256"):
                skipped.append(name)
                continue
        try:
            data = _download_https_capped(url, max_bytes=cap, timeout=timeout)
        except (urllib.error.URLError, OSError, ValueError, SecurityError) as exc:
            errors.append(f"{name}: {exc}")
            continue
        _atomic_write_bytes(dest, data)
        digest = _sha256_bytes(data)
        preview = data.decode("utf-8", errors="replace").splitlines()[:12]
        summary_name = f"{name}.summary.json"
        _atomic_write_text(
            ds_dir / summary_name,
            json.dumps(
                {
                    "name": name,
                    "domain": domain,
                    "url": url,
                    "file": filename,
                    "bytes": len(data),
                    "sha256": digest,
                    "line_count": len(data.splitlines()),
                    "head_preview": preview,
                },
                indent=2,
            )
            + "\n",
        )
        datasets[name] = {
            "name": name,
            "kind": "https",
            "domain": domain,
            "source": url,
            "file": filename,
            "summary_file": summary_name,
            "bytes": len(data),
            "sha256": digest,
            "record_count": len(data.splitlines()),
        }
        pulled.append({"name": name, "file": filename, "bytes": len(data), "sha256": digest[:16]})

    _save_dataset_manifest(ds_dir, manifest)
    return {
        "ok": not errors,
        "dataset_dir": str(ds_dir),
        "pulled": pulled,
        "skipped_cached": skipped,
        "errors": errors,
        "ready_count": len(datasets),
    }


def verify_local_datasets(root: str | Path = ".", *, dataset_dir: str | Path | None = None) -> dict[str, Any]:
    """Verify SHA-256 digests of every dataset recorded in ``manifest.json``."""
    repo_dir = Path(root).expanduser().resolve()
    ds_dir = _default_dataset_dir(repo_dir, dataset_dir)
    manifest = _load_dataset_manifest(ds_dir)
    entries = manifest.get("datasets", {})
    verified: list[str] = []
    missing: list[str] = []
    tampered: list[str] = []

    for name, entry in sorted(entries.items()):
        rel_f = str(entry.get("file", ""))
        cand = (ds_dir / rel_f).resolve()
        try:
            if os.path.commonpath([str(cand), str(ds_dir.resolve())]) != str(ds_dir.resolve()):
                tampered.append(name)
                continue
        except ValueError:
            tampered.append(name)
            continue
        if not cand.is_file():
            missing.append(name)
            continue
        if _sha256_file(cand) != entry.get("sha256"):
            tampered.append(name)
        else:
            verified.append(name)

    return {
        "ok": not missing and not tampered,
        "verified_ok": not missing and not tampered,
        "dataset_dir": str(ds_dir),
        "ready_count": len(verified),
        "verified": verified,
        "missing": missing,
        "tampered": tampered,
    }


# ---------------------------------------------------------------------------
# Staggered Before/After Spacetime Helix Cell (`t - stagger` vs `t`)
# ---------------------------------------------------------------------------


def _load_rev_sources_and_ac(
    repo_dir: Path,
    rev: str,
    rel_paths: Sequence[str],
    ac_paths: Sequence[str],
) -> tuple[dict[str, str], dict[str, list[Any]], dict[str, _ParsedACSnapshot]]:
    sources: dict[str, str] = {}
    events: dict[str, list[Any]] = {}
    for rel in dict.fromkeys([*ac_paths, *rel_paths]):
        src = _git_show_blob(repo_dir, rev, rel)
        if src is None or "\x00" in src[:2048] or len(src.encode("utf-8", errors="ignore")) > _MCP_SAFE_FILE_BYTES:
            continue
        sources[rel] = src
        events[rel] = extract_skeleton(src, rel)

    ac_snaps: dict[str, _ParsedACSnapshot] = {}
    for ap in ac_paths:
        if ap in sources:
            parsed, _ = _parse_ac_snapshot(ap, sources[ap])
            if parsed is not None:
                ac_snaps[ap] = parsed
    return sources, events, ac_snaps


def _cross_release_ac_cell(
    model_snaps: Mapping[str, _ParsedACSnapshot],
    target_snaps: Mapping[str, _ParsedACSnapshot],
) -> dict[str, int]:
    total = satisfied = verified = predicted = 0
    for ap, target in target_snaps.items():
        total += len(target.combined_cases)
        cur = model_snaps.get(ap)
        if cur is not None:
            sat_n, ver_n, pred_n = _assess_snapshot_against_cases(
                cur, target.combined_cases, target_defaults=target.defaults
            )
            satisfied += sat_n
            verified += ver_n
            predicted += pred_n
    return {
        "total": total,
        "satisfied": satisfied,
        "verified": verified,
        "predicted": predicted,
        "remaining": max(0, total - satisfied),
    }


def _sliding_cache_key(rev: str, partner: str, angle_deg: float, ac_digest: str) -> str:
    raw = f"{rev}|{partner}|{int(round(angle_deg)) % 360}|{ac_digest}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def build_staggered_spacetime_cell(
    repo_dir: str | Path,
    orbit: HelixOrbitReport,
    *,
    partners: Sequence[str],
    target_paths: Sequence[str],
    stagger: int = 1,
    task: str = "",
    base_angle_deg: float | None = None,
    step_deg: float = 1.0,
    iterate_steps: int = 4,
    dataset_count: int = 0,
    prompt_audit: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a staggered before/after spacetime helix cell (`t - stagger` vs `t`).

    - `len(partners) == 1` + `stagger >= 1` -> **2 staggered agents** (`S0` @ `t-1` `0°`, `S1` @ `t` `180°`).
    - `len(partners) >= 2` + `stagger >= 1` -> **4 staggered agents** (`A0` @ `t-1` `0°`, `B0` @ `t-1` `90°`,
      `A1` @ `t` `180°`, `B1` @ `t` `270°`), forming a 2×2 spacetime factorial cell with Kuramoto `R = 0.0`.
    """
    if stagger < 1:
        raise ValueError(f"stagger must be >= 1, got {stagger!r}")
    root = Path(repo_dir).expanduser().resolve()

    chron_turns = list(reversed(orbit.turns)) if orbit.direction == "down" else list(orbit.turns)
    if len(chron_turns) <= stagger:
        raise ValueError(
            f"--stagger {stagger} requires at least {stagger + 1} revisions in the orbit (found {len(chron_turns)})."
        )
    before_turn = chron_turns[-1 - stagger]
    after_turn = chron_turns[-1]

    ac_all_paths = list(orbit.ac_paths)
    srcs_before, evs_before, snaps_before = _load_rev_sources_and_ac(root, before_turn.rev, target_paths, ac_all_paths)
    srcs_after, evs_after, snaps_after = _load_rev_sources_and_ac(root, after_turn.rev, target_paths, ac_all_paths)

    shot_before_raw = extract_shot_angle(
        srcs_before, evs_before, task=task, dataset_count=dataset_count, base_angle_deg=base_angle_deg or 0.0
    )
    field_before = shot_before_raw.pop("_field")
    shot_after_raw = extract_shot_angle(
        srcs_after,
        evs_after,
        task=task,
        orbit=orbit,
        prompt_audit=prompt_audit,
        dataset_count=dataset_count,
        base_angle_deg=base_angle_deg or 0.0,
    )
    field_after = shot_after_raw.pop("_field")

    bf_precession = _angular_diff_signed(shot_after_raw["bformat_azimuth_deg"], shot_before_raw["bformat_azimuth_deg"])
    quad_precession = _angular_diff_signed(
        shot_after_raw["quadrature_shot_angle_deg"], shot_before_raw["quadrature_shot_angle_deg"]
    )
    el_precession = round(shot_after_raw["bformat_elevation_deg"] - shot_before_raw["bformat_elevation_deg"], 2)

    ac_matrix_2x2 = {
        "before_on_before": _cross_release_ac_cell(snaps_before, snaps_before),
        "before_on_after": _cross_release_ac_cell(snaps_before, snaps_after),
        "after_on_before": _cross_release_ac_cell(snaps_after, snaps_before),
        "after_on_after": _cross_release_ac_cell(snaps_after, snaps_after),
    }

    # AC 0.20 continuation decisions (`prism_ac.extend`) between before -> after
    ac_continuation: dict[str, Any] = {}
    for ap, aft in snaps_after.items():
        bef = snaps_before.get(ap)
        if bef is not None:
            try:
                _, decs = prism_ac.extend(bef.program, aft.laws)
                ac_continuation[ap] = json.loads(json.dumps(decs, default=prism_ac.serial))
            except Exception as exc:
                ac_continuation[ap] = {"error": str(exc)}

    is_quad = len(partners) >= 2
    total_agents = 4 if is_quad else 2
    # Hindsight-blind origin: `before` ring derives strictly from `shot_before_raw` (zero after leakage!)
    before_origin_az = shot_before_raw["quadrature_shot_angle_deg"] if base_angle_deg is None else _wrap_360(base_angle_deg)
    after_origin_az = shot_after_raw["quadrature_shot_angle_deg"] if base_angle_deg is None else _wrap_360(base_angle_deg)
    ring_before = ensure_helix_ring(total_agents, base_angle_deg=before_origin_az, turn_index=0, direction=orbit.direction)
    ring_after = ensure_helix_ring(total_agents, base_angle_deg=after_origin_az, turn_index=0, direction=orbit.direction)

    iter_before = iterate_helix_angles(
        srcs_before,
        evs_before,
        initial_angles_deg=[s["azimuth_deg"] for s in ring_before["slots"]],
        shot_angle_deg=shot_before_raw["quadrature_shot_angle_deg"],
        task=task,
        step_deg=step_deg,
        max_steps=iterate_steps,
        _field=field_before,
    )
    iter_after = iterate_helix_angles(
        srcs_after,
        evs_after,
        initial_angles_deg=[s["azimuth_deg"] for s in ring_after["slots"]],
        shot_angle_deg=shot_after_raw["quadrature_shot_angle_deg"],
        task=task,
        step_deg=step_deg,
        max_steps=iterate_steps,
        _field=field_after,
    )
    locked_before_angles = iter_before["final_angles_deg"]
    locked_after_angles = iter_after["final_angles_deg"]

    # Content-based AC digests (not just filenames!) so edits to the same .ac file produce distinct cache keys
    ac_dig_before = hashlib.sha256(
        "\x00".join(f"{ap}:{srcs_before.get(ap, '')}" for ap in sorted(snaps_before)).encode("utf-8")
    ).hexdigest()[:12]
    ac_dig_after = hashlib.sha256(
        "\x00".join(f"{ap}:{srcs_after.get(ap, '')}" for ap in sorted(snaps_after)).encode("utf-8")
    ).hexdigest()[:12]

    slots: list[dict[str, Any]] = []
    if is_quad:
        if len(partners) >= 4:
            p_a0, p_b0, p_a1, p_b1 = partners[0], partners[1], partners[2], partners[3]
        elif len(partners) == 3:
            # Put distinct models across BOTH 180° diagonals: (p0 vs p2) and (p1 vs p0)
            p_a0, p_b0, p_a1, p_b1 = partners[0], partners[1], partners[2], partners[0]
        else:
            # 2 partners: stagger across 180° so p0 (0°) faces p1 (180°) and p1 (90°) faces p0 (270°),
            # while still giving BOTH partners a before (t-1) and after (t) snapshot!
            p_a0, p_b0, p_a1, p_b1 = partners[0], partners[1], partners[1], partners[0]
        layout = [
            ("A0", p_a0, "before", before_turn, locked_before_angles[0], field_before, ac_dig_before, True, "Before (t-1) 0° (+X Code/AC Baseline — hindsight-blind)"),
            ("B0", p_b0, "before", before_turn, locked_before_angles[1], field_before, ac_dig_before, True, "Before (t-1) 90° (+Y Prompt/Lateral Seams — hindsight-blind)"),
            ("A1", p_a1, "after",  after_turn,  locked_after_angles[2],  field_after,  ac_dig_after,  False, "After (t) 180° (-X Antipode Code/AC Verification)"),
            ("B1", p_b1, "after",  after_turn,  locked_after_angles[3],  field_after,  ac_dig_after,  False, "After (t) 270° (-Y AC 0.20 Verified Support & Datasets)"),
        ]
    else:
        p0 = partners[0]
        layout = [
            ("S0", p0, "before", before_turn, locked_before_angles[0], field_before, ac_dig_before, True, "Before (t-1) 0° Baseline — hindsight-blind"),
            ("S1", p0, "after",  after_turn,  locked_after_angles[1],  field_after,  ac_dig_after,  False, "After (t) 180° Antipode Verification"),
        ]

    slot_responses: dict[str, float] = {}
    for idx, (sid, partner, role, turn_obj, az, fld, ac_dig, blind_flag, focus_desc) in enumerate(layout):
        ev = _eval_angle_fast(fld, az)
        slot_ac_paths = sorted(snaps_before) if role == "before" else sorted(snaps_after)
        resp_score = round(
            float(ev["cardioid_response"])
            + 0.1 * len(ev["active_files"])
            + (0.25 if turn_obj.ac_laws_count > 0 else 0.0),
            5,
        )
        slot_responses[sid] = resp_score
        # Hindsight-blind brief for before slots: NEVER reference after_turn SHA, after diff, or after AC!
        if blind_flag:
            brief = (
                f"PRISM STAGGERED HELIX [{sid} | BEFORE SNAPSHOT | HINDSIGHT-BLIND]\n"
                f"Rev={turn_obj.short_sha} ({turn_obj.date}) Angle={az:.1f}deg VBAP=[{', '.join(Path(f).name for f in ev['active_files'][:3])}]\n"
                f"AC_Laws={turn_obj.ac_laws_count} AC_Records={turn_obj.ac_records_count} AC_Files={slot_ac_paths}\n"
                f"Focus: {focus_desc}\n"
                "Rule: You are strictly blind to any later commit. Record only what holds at THIS revision; "
                "reply <=10 lines with motion(...), goalpost_integrity(INTACT|DRIFT), next_distinguishing_case, verdict(HOLDS|FAULT)."
            )
        else:
            brief = (
                f"PRISM STAGGERED HELIX [{sid} | AFTER SNAPSHOT]\n"
                f"Rev={turn_obj.short_sha} ({turn_obj.date}) Angle={az:.1f}deg VBAP=[{', '.join(Path(f).name for f in ev['active_files'][:3])}]\n"
                f"AC_Laws={turn_obj.ac_laws_count} AC_Records={turn_obj.ac_records_count} Verified={turn_obj.verified_head_records} "
                f"Predicted={turn_obj.predicted_head_records} Remaining={turn_obj.remaining_head_records}\n"
                f"Focus: {focus_desc}\n"
                f"Objective: {task or 'Verify after-state AC support, regressions, and blind spots.'}\n"
                "Reply <=10 lines with motion(...), goalpost_integrity(INTACT|DRIFT), next_distinguishing_case, verdict(HOLDS|FAULT)."
            )
        slots.append(
            {
                "slot": idx,
                "slot_id": sid,
                "partner": partner,
                "snapshot_role": role,
                "rev": turn_obj.rev,
                "short_sha": turn_obj.short_sha,
                "azimuth_deg": az,
                "steer_azimuth_deg": _wrap_signed_180(az),
                "hindsight_blind": blind_flag,
                "focus": focus_desc,
                "ac_paths": slot_ac_paths,
                "vbap_files": ev["active_files"],
                "cardioid_response": ev["cardioid_response"],
                "slot_response_score": resp_score,
                "sliding_window_cache_key": _sliding_cache_key(turn_obj.rev, partner, az, ac_dig),
                "brief": brief,
            }
        )

    if is_quad:
        a0, b0, a1, b1 = slot_responses["A0"], slot_responses["B0"], slot_responses["A1"], slot_responses["B1"]
        contrasts = {
            "temporal_delta": round((a1 + b1) - (a0 + b0), 5),
            "strand_delta": round((a0 + a1) - (b0 + b1), 5),
            "helical_twist": round((a0 - b0) - (a1 - b1), 5),
            "next_step_before_reuse": {
                "A1_becomes_next_A0": slots[2]["sliding_window_cache_key"],
                "B1_becomes_next_B0": slots[3]["sliding_window_cache_key"],
            },
        }
    else:
        s0, s1 = slot_responses["S0"], slot_responses["S1"]
        contrasts = {
            "temporal_delta": round(s1 - s0, 5),
            "strand_delta": 0.0,
            "helical_twist": 0.0,
            "next_step_before_reuse": {"S1_becomes_next_S0": slots[1]["sliding_window_cache_key"]},
        }

    # Recompute Kuramoto order R on the ACTUAL final slot angles (plus per-slice R)
    final_slot_r = round(float(compute_kuramoto_order([math.radians(s["azimuth_deg"]) for s in slots]).order_r), 6)
    before_ring_r = round(float(compute_kuramoto_order([math.radians(a) for a in locked_before_angles]).order_r), 6)
    after_ring_r = round(float(compute_kuramoto_order([math.radians(a) for a in locked_after_angles]).order_r), 6)
    return {
        "stagger": stagger,
        "total_agents": total_agents,
        "spacing_deg": ring_after["spacing_deg"],
        "kuramoto_order_r": final_slot_r,
        "before_ring_kuramoto_r": before_ring_r,
        "after_ring_kuramoto_r": after_ring_r,
        "helix_balanced": bool(before_ring_r < 1e-4 and after_ring_r < 1e-4),
        "before_rev": before_turn.rev,
        "before_short_sha": before_turn.short_sha,
        "after_rev": after_turn.rev,
        "after_short_sha": after_turn.short_sha,
        "shot_before": shot_before_raw,
        "shot_after": shot_after_raw,
        "precession": {
            "bformat_azimuth_delta_deg": bf_precession,
            "quadrature_azimuth_delta_deg": quad_precession,
            "elevation_delta_deg": el_precession,
            "before_cliffs": len(iter_before["cliffs_hit"]),
            "after_cliffs": len(iter_after["cliffs_hit"]),
        },
        "ac_matrix_2x2": ac_matrix_2x2,
        "ac_continuation": ac_continuation,
        "factorial_contrasts": contrasts,
        "slots": slots,
    }


def _summarize_spl_pool(spl_pool: Mapping[str, Any], *, spl_flavor: str, spl_backend: str, cpu_slots: int) -> dict[str, Any]:
    units = list(spl_pool.get("units") or [])
    first_spl = units[0]["spl"] if units else {}
    return {
        "mode": "per_agent_spl_pool",
        "flavor": spl_flavor,
        "backend": spl_backend,
        "spl_host": first_spl.get("spl_host"),
        "spl_host_exists": bool(first_spl.get("spl_host_exists", False)),
        "agent_spl_count": spl_pool.get("agent_spl_count", len(units)),
        "in_vm_agent": bool(spl_pool.get("in_vm_agent", False)),
        "cpu_slots": cpu_slots,
        "status": spl_pool.get("status", "PLANNED_DRY_RUN"),
        "ok": bool(spl_pool.get("ok", True)),
        "ledger_ok": spl_pool.get("ledger_ok"),
        "failed_slots": list(spl_pool.get("failed_slots") or []),
        "command_preview": (
            f"{len(units)} parallel SPL microVMs (cpu_slots={cpu_slots}); "
            f"unit[0]: {first_spl.get('command_preview', 'none')}"
        ),
        "verify_ledger_preview": first_spl.get("verify_ledger_preview", ""),
    }


def _dispatch_pool_or_staggered_tag_team(
    *,
    repo_dir: Path,
    slots: Sequence[Mapping[str, Any]],
    spl_pool: Mapping[str, Any] | None,
    target_paths: Sequence[str],
    in_vm_agent: bool,
    stagger: int,
    execute: bool,
    budget: int,
    timeout: int,
    worktree_base: str | Path | None,
    state_dir: str | Path | None,
    claude_model: str | None,
    codex_model: str | None,
    single_model: str | None,
    effort: str | None,
    readonly: bool,
    spacing_deg: float,
) -> dict[str, Any]:
    """Dispatch either Option-A in-VM SPL agents or per-slot staggered Tag-Team plans (preserving hindsight blindness)."""
    units_by_sid = {str(u["slot_id"]): u for u in (spl_pool.get("units") or [])} if spl_pool else {}
    partners = [str(s["partner"]) for s in slots]

    if in_vm_agent:
        strands_out: dict[str, Any] = {}
        verdicts: list[dict[str, Any]] = []
        ran_live = bool(spl_pool and spl_pool.get("status") not in ("PLANNED_DRY_RUN", "EMPTY_POOL"))
        for sl in slots:
            sid = str(sl["slot_id"])
            u = units_by_sid.get(sid) or {}
            strands_out[sid] = {
                "partner": sl["partner"],
                "provider": u.get("provider"),
                "model": u.get("model"),
                "snapshot_role": sl.get("snapshot_role", "after"),
                "rev": sl.get("rev"),
                "short_sha": sl.get("short_sha"),
                "angle_deg": sl.get("azimuth_deg"),
                "hindsight_blind": bool(sl.get("hindsight_blind", False)),
                "vbap_files": sl.get("vbap_files") or [],
                "snapshot_root": u.get("snapshot_root"),
                "virtio_proxy": u.get("virtio_proxy"),
                "spl_status": u.get("status", (u.get("spl") or {}).get("status")),
            }
            # Extract verdict JSON cleanly via PRISM_SPL_VERDICT_JSON marker (immune to 20-line tail truncation)
            u_spl = u.get("spl") or {}
            marker = str(u_spl.get("verdict_marker") or "").strip()
            raw_json_str = ""
            if marker.startswith("PRISM_SPL_VERDICT_JSON:"):
                raw_json_str = marker[len("PRISM_SPL_VERDICT_JSON:") :].strip()
            else:
                tail = str(u_spl.get("stdout_tail") or "").strip()
                if tail.startswith("{"):
                    raw_json_str = tail
            if ran_live and raw_json_str:
                try:
                    parsed_v = json.loads(raw_json_str)
                    if isinstance(parsed_v, dict) and isinstance(parsed_v.get("verdict"), dict):
                        verdicts.append(
                            {
                                "slot_id": sid,
                                "partner": sl["partner"],
                                "snapshot_role": sl.get("snapshot_role", "after"),
                                **parsed_v["verdict"],
                            }
                        )
                except Exception:
                    pass
        reconciliation = (
            reconcile_helix_verdicts(verdicts, expected_spacing_deg=spacing_deg)
            if verdicts
            else None
        )
        # Fail closed: reconciliation failure (DRIFT/FAULT/INCOMPLETE) MUST fail payload["ok"]!
        pool_ok = bool(spl_pool.get("ok", True)) if spl_pool else True
        recon_ok = bool(reconciliation["ok"]) if reconciliation is not None else True
        payload: dict[str, Any] = {
            "ok": pool_ok and recon_ok,
            "mode": "in_vm_spl_agent" if ran_live else "in_vm_spl_agent_dry_run",
            "runner": "spl_agent",
            "partners": partners,
            "partner_count": len(slots),
            "spacing_deg": spacing_deg,
            "stagger": stagger,
            "strands": strands_out,
        }
        if reconciliation is not None:
            payload["reconciliation"] = reconciliation
        return payload

    base_sd = Path(state_dir).expanduser().resolve() if state_dir else None
    strands_out = {}
    all_ok = True
    last_mode = "dry_run"
    for idx, sl in enumerate(slots):
        sid = str(sl["slot_id"])
        p_runner = str(sl["partner"])
        u = units_by_sid.get(sid) or {}
        use_snap = bool(u.get("materialized") and u.get("snapshot_root") and Path(str(u["snapshot_root"])).is_dir())
        slot_root = Path(str(u["snapshot_root"])) if use_snap else repo_dir
        raw_cands = list(dict.fromkeys([*(sl.get("vbap_files") or []), *(sl.get("ac_paths") or []), *target_paths]))
        slot_targets = [p for p in raw_cands if (slot_root / p).is_file()][:20]
        if slot_targets:
            plan_k = plan_tag_team(
                root=slot_root,
                targets=slot_targets,
                task=str(sl.get("brief") or ""),
                workers=1,
                budget_per_worker=budget,
            )
            chosen_model = (
                claude_model
                if p_runner == "claude"
                else (codex_model if p_runner == "codex" else single_model)
            )
            res_k = run_tag_team(
                plan_k,
                runner=p_runner,
                execute=execute,
                concurrency=1,
                timeout_seconds=timeout,
                worktree_base=worktree_base,
                state_dir=(base_sd / f"slot_{sid}") if base_sd else None,
                model=chosen_model,
                effort=effort,
                readonly=readonly,
                strict_mcp=True,
            )
            all_ok = all_ok and bool(res_k.get("ok", True))
            last_mode = str(res_k.get("mode", "dry_run"))
        else:
            res_k = {"ok": True, "mode": "no-eligible-paths"}
        strands_out[sid] = {
            "partner": p_runner,
            "snapshot_role": sl.get("snapshot_role", "after"),
            "rev": sl.get("rev"),
            "short_sha": sl.get("short_sha"),
            "angle_deg": sl.get("azimuth_deg"),
            "hindsight_blind": bool(sl.get("hindsight_blind", False)),
            "vbap_files": sl.get("vbap_files") or [],
            "snapshot_root": str(slot_root),
            "sliding_window_cache_key": sl.get("sliding_window_cache_key"),
            "result": res_k,
        }
    return {
        "ok": all_ok,
        "mode": last_mode,
        "runner": "+".join(partners),
        "partners": partners,
        "partner_count": len(slots),
        "spacing_deg": spacing_deg,
        "stagger": stagger,
        "strands": strands_out,
    }


# ---------------------------------------------------------------------------
# Single Helix (1 Partner), Double Helix (2 Models @ 180°), Quad Helix (4 Models @ 90°)
# ---------------------------------------------------------------------------


def _validate_single_partner(partner: str) -> str:
    clean = (partner or "").strip().lower()
    if clean == "triad" or "," in clean:
        raise ValueError(
            f"Single helix requires exactly 1 additional Tag-Team model (got {partner!r}); "
            "use double-helix for 2 additional models."
        )
    if clean not in SINGLE_PARTNERS:
        raise ValueError(f"Unsupported single-helix partner {partner!r}; choose one of: {', '.join(SINGLE_PARTNERS)}")
    return clean


def _validate_multi_partners(partners: Sequence[str] | str, *, models: int = 2) -> tuple[str, ...]:
    if models not in (2, 4):
        raise ValueError(f"Multi-model helix supports 2 (180° double) or 4 (90° quad) models; got {models!r}")
    if isinstance(partners, str):
        raw = [p.strip().lower() for p in partners.split(",") if p.strip()]
    else:
        raw = [str(p).strip().lower() for p in partners if str(p).strip()]
    if raw == ["triad"]:
        return DEFAULT_QUAD_PARTNERS if models == 4 else DEFAULT_DOUBLE_PARTNERS
    for p in raw:
        if p not in SINGLE_PARTNERS:
            raise ValueError(f"Unsupported helix partner {p!r}; choose from: {', '.join(SINGLE_PARTNERS)}")
    if models == 2:
        dedup = list(dict.fromkeys(raw))
        if len(dedup) != 2:
            raise ValueError(
                f"Double helix strictly requires 2 distinct additional models using Prism (got {raw!r}); "
                "example: --partners claude,codex"
            )
        return (dedup[0], dedup[1])
    # models == 4 (90° corners): require at least 2 distinct model families across the 4 corners
    if len(raw) == 2 and len(set(raw)) == 2:
        return (raw[0], raw[1], raw[0], raw[1])
    if len(raw) == 4 and len(set(raw)) >= 2:
        return tuple(raw)
    raise ValueError(
        f"Quad helix (90° corners) requires 4 model slots spanning >=2 distinct families "
        f"(or a 2-family pair that alternates across the 4 corners, e.g. 'claude,codex'); got {raw!r}"
    )


def _compose_helix_task_prompt(
    orbit: HelixOrbitReport,
    *,
    mode: str,
    user_task: str,
    spl_spec: Mapping[str, Any],
    prompt_audit: Mapping[str, Any] | None = None,
    dataset_summary: Mapping[str, Any] | None = None,
    strand_focus: str = "",
    slot_angle_deg: float | None = None,
    shot_angle_deg: float | None = None,
    steered_vbap: Sequence[str] = (),
) -> str:
    label = {"double-helix": "DOUBLE-HELIX (180°)", "quad-helix": "QUAD-HELIX (90° CORNERS)"}.get(mode, "HELIX")
    parts = [
        f"PRISM {label} AUDIT",
        f"Branch={orbit.branch} Base={orbit.base_branch or 'none'} Dir={orbit.direction} Revs={orbit.rev_spec} Signal={orbit.dominant_signal}",
        f"CodeDelta={orbit.code_created_loc:+d}LOC/+{orbit.code_symbols_added}sym | "
        f"AC={orbit.ac_laws_start}->{orbit.ac_laws_end} laws, {orbit.ac_records_start}->{orbit.ac_records_end} records | "
        f"AC0.20Support=verified:{orbit.verified_start}->{orbit.verified_end}, predicted:{orbit.predicted_start}->{orbit.predicted_end}, remaining:{orbit.remaining_start}->{orbit.remaining_end} | "
        f"GoalpostDriftTurns={orbit.goalpost_drift_turns} HistoricalRegressions={orbit.historical_regression_turns}",
        f"SPLGate={spl_spec.get('status')} ({spl_spec.get('flavor')})",
    ]
    if slot_angle_deg is not None:
        vbap_txt = ",".join(Path(f).name for f in steered_vbap[:3]) or "none"
        parts.append(
            f"HelixAngle={slot_angle_deg:.1f}deg (shot={shot_angle_deg if shot_angle_deg is not None else 'n/a'}deg, VBAP_cone=[{vbap_txt}])"
        )
    if prompt_audit:
        voc = prompt_audit.get("vocoder_audit") or {}
        parts.append(
            f"PromptLint={prompt_audit.get('grade')}({prompt_audit.get('score')}/100) "
            f"Excitation={voc.get('prompt_excitation_pct', 'n/a')}% "
            f"BlindSpots={voc.get('prompt_blind_spot_count', len(voc.get('prompt_blind_spots') or []))}"
        )
    if dataset_summary:
        parts.append(
            f"LocalDatasets={dataset_summary.get('ready_count', 0)} "
            f"(verified={dataset_summary.get('verified_ok', False)}, index=.prism_hub/datasets/index.json)"
        )
    if strand_focus:
        parts.append(f"StrandFocus: {strand_focus}")
    if user_task:
        parts.append(f"Objective: {user_task}")
    parts.append(
        "Done when: verify via prism-mcp whether real code is burning down verified AC support or AC is moving/loosening; "
        "restrict findings to grounded file:line & law names; reply <=10 lines with "
        "motion(CODE_BURN_DOWN|AC_EXPANDING|AC_GOALPOST_SHIFT|CO_EVOLVING|CODE_CHURN_NO_BURN|CODE_PRE_AC), "
        "goalpost_integrity(INTACT|DRIFT), next_distinguishing_case, verdict(HOLDS|FAULT)."
    )
    return "\n".join(parts)


def _select_target_paths(
    repo_dir: Path,
    orbit: HelixOrbitReport,
    explicit_paths: Sequence[str] | None,
    extra_files: Sequence[str] = (),
) -> tuple[list[str], list[str]]:
    """Select up to 20 MCP-safe, non-binary, <=900 KB paths and report any skipped files."""
    selected: list[str] = []
    skipped: list[str] = []
    candidates = list(explicit_paths or []) or list(orbit.changed_paths_union)
    for rel in [*candidates, *extra_files]:
        norm = str(rel).replace("\\", "/").lstrip("./")
        if not norm or norm in selected:
            continue
        fp = (repo_dir / norm).resolve()
        try:
            if os.path.commonpath([str(fp), str(repo_dir)]) != str(repo_dir):
                skipped.append(norm)
                continue
        except ValueError:
            skipped.append(norm)
            continue
        if _matches_deny_list(str(fp)) or not _is_text_mcp_eligible(fp):
            skipped.append(norm)
            continue
        selected.append(norm)
    return selected[:20], skipped


def _load_sources_and_events(repo_dir: Path, rel_paths: Sequence[str]) -> tuple[dict[str, str], dict[str, list[Any]]]:
    sources: dict[str, str] = {}
    events: dict[str, list[Any]] = {}
    for rel in rel_paths:
        fp = (repo_dir / rel).resolve()
        if not _is_text_mcp_eligible(fp):
            continue
        txt, _, err = safe_read_regular_file(fp, strict_utf8=False, follow_symlink=False)
        if txt is None or err:
            continue
        sources[rel] = txt
        events[rel] = extract_skeleton(txt, rel)
    return sources, events


def run_helix(
    root: str | Path = ".",
    *,
    partner: str = "claude",
    ac_paths: Sequence[str] | None = None,
    paths: Sequence[str] | None = None,
    task: str = "",
    rev_range: str | None = None,
    revs: Sequence[str] | None = None,
    use_tags: bool = False,
    max_commits: int = 8,
    include_working_tree: bool | None = None,
    evidence_path: str | Path | None = None,
    base_branch: str | None = None,
    direction: str = "up",
    base_angle_deg: float | None = None,
    pitch_deg: float | None = None,
    step_deg: float = 1.0,
    iterate_steps: int = 3,
    self_heal: bool = False,
    corridor_margin_deg: float = 5.0,
    spl_host: str | Path | None = None,
    spl_mode: str = "run-job",
    spl_flavor: str = "python-dev",
    spl_backend: str = "auto",
    pkg_lock: str | Path | None = None,
    spl_cmd: str | None = None,
    stagger: int = 0,
    spl_per_agent: bool = False,
    in_vm_agent: bool = False,
    materialize_snapshots: bool = False,
    cpu_slots: int = 10,
    execute: bool = False,
    execute_spl: bool = False,
    model: str | None = None,
    effort: str | None = None,
    budget: int = 1600,
    timeout: int = 300,
    state_dir: str | Path | None = None,
    worktree_base: str | Path | None = None,
    readonly: bool = True,
) -> dict[str, Any]:
    """Run Single Helix: git-branch AC 0.20 support orbit + shot angle + SPL gate + 1 partner model."""
    if stagger < 0:
        raise ValueError(f"--stagger must be >= 0 (got {stagger!r})")
    repo_dir = Path(root).expanduser().resolve()
    partner_runner = _validate_single_partner(partner)
    orbit = analyze_helix_orbit(
        repo_dir,
        ac_paths=ac_paths,
        rev_range=rev_range,
        revs=revs,
        use_tags=use_tags,
        max_commits=max_commits,
        include_working_tree=include_working_tree,
        evidence_path=evidence_path,
        base_branch=base_branch,
        direction=direction,
    )

    target_paths, skipped = _select_target_paths(repo_dir, orbit, paths)
    orbit.skipped_paths = sorted(set(orbit.skipped_paths) | set(skipped))
    sources_map, events_map = _load_sources_and_events(repo_dir, target_paths)

    shot_raw = extract_shot_angle(sources_map, events_map, task=task, orbit=orbit, base_angle_deg=base_angle_deg or 0.0)
    field = shot_raw.pop("_field")
    shot_az = shot_raw["compass_shot_angle_deg"]
    start_az = shot_az if base_angle_deg is None else _wrap_360(base_angle_deg)
    # Single helix still circles 180° opposite the orchestrator (model slot 0 at start_az + 180°!)
    ring = ensure_helix_ring(2, base_angle_deg=start_az, turn_index=len(orbit.turns) - 1, direction=direction, pitch_deg=pitch_deg)
    iter_res = iterate_helix_angles(
        sources_map,
        events_map,
        initial_angles_deg=[s["azimuth_deg"] for s in ring["slots"]],
        shot_angle_deg=shot_az,
        task=task,
        step_deg=step_deg,
        max_steps=iterate_steps,
        _field=field,
    )
    partner_angle = iter_res["final_angles_deg"][1]
    partner_eval = _eval_angle_fast(field, partner_angle)
    self_heal_res: dict[str, Any] | None = None
    if self_heal:
        sh_policy = SelfHealPolicy(
            corridor_width_deg=180.0,
            wall_margin_deg=float(corridor_margin_deg),
            min_separation_deg=90.0,
        )
        self_heal_res = self_heal_helix_ring(
            [
                {"slot": 0, "slot_id": "ORCH", "partner": "orchestrator", "azimuth_deg": iter_res["final_angles_deg"][0], "ok": True},
                {"slot": 1, "slot_id": "S0", "partner": partner_runner, "azimuth_deg": partner_angle, "ok": True},
            ],
            eval_fn=lambda az: _eval_angle_fast(field, az),
            origin_deg=start_az,
            model_pool=[asdict(m) for m in MODEL_ROSTER],
            policy=sh_policy,
        )
        partner_angle = float(self_heal_res["slots"][1]["azimuth_deg"])
        partner_eval = _eval_angle_fast(field, partner_angle)
    helix_geometry = {
        "ring": ring,
        "shot": shot_raw,
        "one_degree_iteration": iter_res,
        "self_heal": self_heal_res,
        "orchestrator_angle_deg": float(self_heal_res["slots"][0]["azimuth_deg"]) if self_heal_res else iter_res["final_angles_deg"][0],
        "partner_angle_deg": partner_angle,
    }

    staggered_cell: dict[str, Any] | None = None
    if stagger >= 1:
        staggered_cell = build_staggered_spacetime_cell(
            repo_dir,
            orbit,
            partners=[partner_runner],
            target_paths=target_paths,
            stagger=stagger,
            task=task,
            base_angle_deg=base_angle_deg,
            step_deg=step_deg,
            iterate_steps=iterate_steps,
        )

    use_spl_pool = bool(spl_per_agent or stagger >= 1 or in_vm_agent)
    spl_pool: dict[str, Any] | None = None
    pool_slots: list[dict[str, Any]] = []

    if use_spl_pool:
        if staggered_cell is not None:
            pool_slots = list(staggered_cell["slots"])
        else:
            head_t = orbit.turns[0] if orbit.direction == "down" else orbit.turns[-1]
            single_brief = _compose_helix_task_prompt(
                orbit,
                mode="helix",
                user_task=task,
                spl_spec={"status": "PER_AGENT_SPL", "flavor": spl_flavor},
                slot_angle_deg=partner_angle,
                shot_angle_deg=shot_az,
                steered_vbap=partner_eval["active_files"],
            )
            pool_slots = [
                {
                    "slot": 0,
                    "slot_id": "S0",
                    "partner": partner_runner,
                    "snapshot_role": "after",
                    "rev": head_t.rev,
                    "short_sha": head_t.short_sha,
                    "azimuth_deg": partner_angle,
                    "hindsight_blind": False,
                    "ac_paths": list(orbit.ac_paths),
                    "vbap_files": partner_eval["active_files"] or list(target_paths),
                    "brief": single_brief,
                }
            ]
        prov_map = (
            {{"claude": "anthropic", "codex": "openai", "gemini": "gemini"}[partner_runner]: model}
            if model
            else None
        )
        should_mat = bool(materialize_snapshots or ((execute_spl or execute) and (stagger >= 1 or in_vm_agent or spl_per_agent)))
        spl_pool = build_per_agent_spl_specs(
            repo_dir,
            pool_slots,
            spl_host=spl_host,
            spl_flavor=spl_flavor,
            spl_backend=spl_backend,
            pkg_lock=pkg_lock,
            spl_cmd=spl_cmd,
            state_dir=state_dir,
            materialize_snapshots=should_mat,
            in_vm_agent=in_vm_agent,
            provider_models=prov_map,
        )
        spl_spec = _summarize_spl_pool(spl_pool, spl_flavor=spl_flavor, spl_backend=spl_backend, cpu_slots=cpu_slots)
        if execute_spl or (execute and spl_spec["spl_host"] is not None):
            spl_pool = run_per_agent_spl_pool(spl_pool, cpu_slots=cpu_slots, timeout=timeout)
            spl_spec = _summarize_spl_pool(spl_pool, spl_flavor=spl_flavor, spl_backend=spl_backend, cpu_slots=cpu_slots)
            if not spl_pool.get("ok"):
                out_halt: dict[str, Any] = {
                    "ok": False,
                    "mode": "staggered-helix" if stagger >= 1 else "helix",
                    "halted_by": "SPL_POOL_GATE",
                    "orbit": orbit.to_dict(),
                    "helix_geometry": helix_geometry,
                    "spl": spl_spec,
                    "spl_pool": spl_pool,
                    "tag_team": {
                        "ok": False,
                        "mode": "halted_before_llm",
                        "partners": [s["partner"] for s in pool_slots],
                        "partner_count": len(pool_slots),
                        "reason": f"Per-agent SPL pool failed ({spl_pool.get('status')}, failed_slots={spl_pool.get('failed_slots')}); 0 LLM tokens spent.",
                    },
                }
                if staggered_cell is not None:
                    out_halt["staggered_cell"] = staggered_cell
                return out_halt
    else:
        spl_spec = build_spl_helix_spec(
            repo_dir,
            ac_paths=orbit.ac_paths,
            code_paths=target_paths,
            mode="helix",
            spl_host=spl_host,
            spl_mode=spl_mode,
            spl_flavor=spl_flavor,
            spl_backend=spl_backend,
            pkg_lock=pkg_lock,
            spl_cmd=spl_cmd,
            workers=1,
            runner=partner_runner,
            prompt=task,
            execute_tagteam=False,
        )
        if execute_spl or (execute and spl_spec["spl_host"] is not None):
            spl_spec = run_spl_gate(spl_spec, timeout=timeout)
            if not spl_spec.get("ok"):
                return {
                    "ok": False,
                    "mode": "helix",
                    "halted_by": "SPL_GATE",
                    "orbit": orbit.to_dict(),
                    "helix_geometry": helix_geometry,
                    "spl": spl_spec,
                    "tag_team": {
                        "ok": False,
                        "mode": "halted_before_llm",
                        "partners": [partner_runner],
                        "partner_count": 1,
                        "reason": f"SPL gate failed ({spl_spec.get('status')}); 0 LLM tokens spent.",
                    },
                }

    tag_team_payload: dict[str, Any]
    if in_vm_agent or staggered_cell is not None:
        tag_team_payload = _dispatch_pool_or_staggered_tag_team(
            repo_dir=repo_dir,
            slots=pool_slots,
            spl_pool=spl_pool,
            target_paths=target_paths,
            in_vm_agent=in_vm_agent,
            stagger=stagger,
            execute=execute,
            budget=budget,
            timeout=timeout,
            worktree_base=worktree_base,
            state_dir=state_dir,
            claude_model=model if partner_runner == "claude" else None,
            codex_model=model if partner_runner == "codex" else None,
            single_model=model,
            effort=effort,
            readonly=readonly,
            spacing_deg=float(staggered_cell["spacing_deg"]) if staggered_cell else 180.0,
        )
    elif target_paths:
        helix_task = _compose_helix_task_prompt(
            orbit,
            mode="helix",
            user_task=task,
            spl_spec=spl_spec,
            slot_angle_deg=partner_angle,
            shot_angle_deg=shot_az,
            steered_vbap=partner_eval["active_files"],
        )
        plan = plan_tag_team(
            root=repo_dir,
            targets=target_paths,
            task=helix_task,
            workers=1,
            budget_per_worker=budget,
        )
        tt_res = run_tag_team(
            plan,
            runner=partner_runner,
            execute=execute,
            concurrency=1,
            timeout_seconds=timeout,
            worktree_base=worktree_base,
            state_dir=state_dir,
            model=model,
            effort=effort,
            readonly=readonly,
            strict_mcp=True,
        )
        tag_team_payload = {
            "ok": bool(tt_res.get("ok", True)),
            "mode": tt_res.get("mode", "dry_run"),
            "partners": [partner_runner],
            "partner_count": 1,
            "partner_angle_deg": partner_angle,
            "run_id": tt_res.get("run_id"),
            "result": tt_res,
        }
    else:
        tag_team_payload = {
            "ok": True,
            "mode": "no-eligible-paths",
            "partners": [partner_runner],
            "partner_count": 1,
            "partner_angle_deg": partner_angle,
            "result": None,
        }

    overall_ok = bool(tag_team_payload["ok"]) and bool(spl_spec.get("ok", True))
    out: dict[str, Any] = {
        "ok": overall_ok,
        "mode": "staggered-helix" if stagger >= 1 else "helix",
        "orbit": orbit.to_dict(),
        "helix_geometry": helix_geometry,
        "spl": spl_spec,
        "tag_team": tag_team_payload,
    }
    if staggered_cell is not None:
        out["staggered_cell"] = staggered_cell
    if spl_pool is not None:
        out["spl_pool"] = spl_pool
    return out


def run_double_helix(
    root: str | Path = ".",
    *,
    partners: Sequence[str] | str = DEFAULT_DOUBLE_PARTNERS,
    models: int = 2,
    ac_paths: Sequence[str] | None = None,
    paths: Sequence[str] | None = None,
    task: str = "",
    prompt_text: str = "",
    prompt_file: str | Path | None = None,
    trajectory_file: str | Path | None = None,
    dataset_dir: str | Path | None = None,
    dataset_presets: Sequence[str] = (),
    dataset_files: Sequence[str | Path] = (),
    pull_datasets: bool = False,
    require_local_datasets: bool = False,
    rev_range: str | None = None,
    revs: Sequence[str] | None = None,
    use_tags: bool = False,
    max_commits: int = 8,
    include_working_tree: bool | None = None,
    evidence_path: str | Path | None = None,
    base_branch: str | None = None,
    direction: str = "up",
    base_angle_deg: float | None = None,
    pitch_deg: float | None = None,
    step_deg: float = 1.0,
    iterate_steps: int = 4,
    self_heal: bool = False,
    corridor_margin_deg: float = 5.0,
    spl_host: str | Path | None = None,
    spl_mode: str = "run-job",
    spl_flavor: str = "python-dev",
    spl_backend: str = "auto",
    pkg_lock: str | Path | None = None,
    spl_cmd: str | None = None,
    stagger: int = 0,
    spl_per_agent: bool = False,
    in_vm_agent: bool = False,
    materialize_snapshots: bool = False,
    cpu_slots: int = 10,
    execute: bool = False,
    execute_spl: bool = False,
    claude_model: str | None = None,
    codex_model: str | None = None,
    effort: str | None = None,
    budget: int = 1800,
    timeout: int = 300,
    state_dir: str | Path | None = None,
    worktree_base: str | Path | None = None,
    readonly: bool = True,
) -> dict[str, Any]:
    """Run Double Helix (2 models @ 180°), Quad Helix (4 models @ 90° corners), or Staggered 4-Agent Helix over Prism + SPL."""
    if stagger < 0:
        raise ValueError(f"--stagger must be >= 0 (got {stagger!r})")
    repo_dir = Path(root).expanduser().resolve()
    partner_tuple = _validate_multi_partners(partners, models=models)
    mode_name = "staggered-helix" if stagger >= 1 else ("quad-helix" if models == 4 else "double-helix")

    # 1. Code + AC Git-Branch Rotation (Astra AC 0.20 support semantics)
    orbit = analyze_helix_orbit(
        repo_dir,
        ac_paths=ac_paths,
        rev_range=rev_range,
        revs=revs,
        use_tags=use_tags,
        max_commits=max_commits,
        include_working_tree=include_working_tree,
        evidence_path=evidence_path,
        base_branch=base_branch,
        direction=direction,
    )

    # 2. Local Datasets — always refresh repo-local .ac index so branch switches stay fresh!
    ds_dir = _default_dataset_dir(repo_dir, dataset_dir)
    if pull_datasets and dataset_presets:
        pull_local_datasets(repo_dir, presets=dataset_presets, dataset_dir=ds_dir)
    index_local_datasets(repo_dir, dataset_dir=ds_dir, extra_paths=dataset_files)
    ds_verify = verify_local_datasets(repo_dir, dataset_dir=ds_dir)
    if require_local_datasets and (ds_verify["ready_count"] == 0 or not ds_verify["ok"]):
        raise ValueError(
            f"{mode_name} local dataset constraint unsatisfied (ready={ds_verify['ready_count']}, ok={ds_verify['ok']}). "
            "Run `prism helix dataset index` or `prism helix dataset pull --preset ...` first."
        )

    # 3. Prompt + Diff Vocoder Audit (+ optional Watchdog)
    resolved_prompt = prompt_text.strip()
    prompt_rel: str | None = None
    if prompt_file is not None:
        pf = Path(prompt_file).expanduser().resolve()
        if _matches_deny_list(str(pf)):
            raise SecurityError(f"Prompt file blocked by security gate: {prompt_file}")
        txt, _, err = safe_read_regular_file(pf, strict_utf8=True, follow_symlink=True)
        if txt is None:
            raise ValueError(err or f"Cannot read prompt file: {prompt_file}")
        resolved_prompt = txt.strip()
        try:
            if os.path.commonpath([str(pf), str(repo_dir)]) == str(repo_dir):
                prompt_rel = pf.relative_to(repo_dir).as_posix()
        except ValueError:
            prompt_rel = None
    elif not resolved_prompt:
        resolved_prompt = task.strip()

    prompt_audit: dict[str, Any] | None = None
    if resolved_prompt:
        prompt_audit = lint_prompt(
            resolved_prompt,
            diff_text=orbit.diff_excerpt,
            prompt_label=prompt_rel or "prompt.md",
        )
    watchdog_audit: dict[str, Any] | None = None
    if trajectory_file is not None:
        tf = Path(trajectory_file).expanduser().resolve()
        if _matches_deny_list(str(tf)):
            raise SecurityError(f"Trajectory file blocked by security gate: {trajectory_file}")
        t_txt, _, t_err = safe_read_regular_file(tf, strict_utf8=True, follow_symlink=True)
        if t_txt is None:
            raise ValueError(t_err or f"Cannot read trajectory file: {trajectory_file}")
        turns_json = json.loads(t_txt)
        if isinstance(turns_json, list):
            watchdog_audit = analyze_trajectory(turns_json)

    # Collect MCP-safe, non-binary targets spanning Code, AC, Prompt, and Local Dataset Index
    extra_surface_files: list[str] = []
    if prompt_rel:
        extra_surface_files.append(prompt_rel)
    ds_index = ds_dir / "index.json"
    if ds_index.is_file():
        try:
            if os.path.commonpath([str(ds_index), str(repo_dir)]) == str(repo_dir):
                extra_surface_files.append(ds_index.relative_to(repo_dir).as_posix())
        except ValueError:
            pass

    target_paths, skipped = _select_target_paths(repo_dir, orbit, paths, extra_files=extra_surface_files)
    orbit.skipped_paths = sorted(set(orbit.skipped_paths) | set(skipped))
    sources_map, events_map = _load_sources_and_events(repo_dir, target_paths)

    # 4. Helix Ring Geometry (180° for 2 models, 90° corners for 4 models) + Shot Angle + ±1° Iteration
    shot_raw = extract_shot_angle(
        sources_map,
        events_map,
        task=resolved_prompt or task,
        orbit=orbit,
        prompt_audit=prompt_audit,
        dataset_count=ds_verify.get("ready_count", 0),
        base_angle_deg=base_angle_deg or 0.0,
    )
    field = shot_raw.pop("_field")
    shot_az = shot_raw["quadrature_shot_angle_deg"] if models == 4 else shot_raw["compass_shot_angle_deg"]
    start_az = shot_az if base_angle_deg is None else _wrap_360(base_angle_deg)
    ring = ensure_helix_ring(
        models,
        base_angle_deg=start_az,
        turn_index=max(0, len(orbit.turns) - 1),
        direction=direction,
        pitch_deg=pitch_deg,
    )
    iter_res = iterate_helix_angles(
        sources_map,
        events_map,
        initial_angles_deg=[s["azimuth_deg"] for s in ring["slots"]],
        shot_angle_deg=shot_az,
        task=resolved_prompt or task,
        step_deg=step_deg,
        max_steps=iterate_steps,
        _field=field,
    )
    final_angles = iter_res["final_angles_deg"]
    slot_evals = [_eval_angle_fast(field, a) for a in final_angles]
    self_heal_res: dict[str, Any] | None = None
    if self_heal:
        heal_slots = [
            {
                "slot": idx,
                "slot_id": f"Q{idx}" if models == 4 else f"S{idx}",
                "partner": partner_tuple[idx],
                "azimuth_deg": final_angles[idx],
                "active_files": slot_evals[idx]["active_files"],
                "cardioid_response": slot_evals[idx]["cardioid_response"],
                "ok": True,
            }
            for idx in range(models)
        ]
        sh_policy = SelfHealPolicy(
            corridor_width_deg=360.0 / float(models),
            wall_margin_deg=float(corridor_margin_deg),
            min_separation_deg=min(45.0, 180.0 / float(models)),
        )
        self_heal_res = self_heal_helix_ring(
            heal_slots,
            eval_fn=lambda az: _eval_angle_fast(field, az),
            origin_deg=start_az,
            model_pool=[asdict(m) for m in MODEL_ROSTER],
            policy=sh_policy,
        )
        final_angles = [float(s["azimuth_deg"]) for s in self_heal_res["slots"]]
        slot_evals = [_eval_angle_fast(field, a) for a in final_angles]

    helix_geometry = {
        "ring": ring,
        "shot": shot_raw,
        "one_degree_iteration": iter_res,
        "final_slot_angles_deg": final_angles,
        "self_heal": self_heal_res,
        "slot_vbap_cones": [
            {
                "slot": idx,
                "partner": partner_tuple[idx],
                "angle_deg": final_angles[idx],
                "steer_azimuth_deg": _wrap_signed_180(final_angles[idx]),
                "corner_label": ring["slots"][idx]["corner_label"],
                "corridor_bounds_deg": (
                    self_heal_res["slots"][idx].get("corridor_bounds_deg")
                    if self_heal_res and idx < len(self_heal_res["slots"])
                    else None
                ),
                "active_files": slot_evals[idx]["active_files"],
                "cardioid_response": slot_evals[idx]["cardioid_response"],
            }
            for idx in range(models)
        ],
    }

    # 5. Staggered Spacetime Cell & SPL Gate / Per-Agent SPL Pool
    strand_focus_4 = (
        "CORNER 0° (+X Code-Forward): verify implementation burn-down, symbol creation, and SPL receipts.",
        "CORNER 90° (+Y Prompt/Divergence): verify prompt-diff blind spots and cross-file contract divergence.",
        "CORNER 180° (-X Antipode/Skeptic): hunt regressions, AST defects, and falsifying counterexamples.",
        "CORNER 270° (-Y AC/Dataset Support): verify Astra AC 0.20 verified-vs-predicted support and local datasets.",
    )
    strand_focus_2 = (
        "STRAND A (0° Code <-> AC): verify code creation vs verified AC support, regressions, and SPL receipts.",
        "STRAND B (180° Antipode Prompt <-> Datasets <-> AC): verify prompt-diff blind spots, local datasets, and falsifying counterexamples.",
    )

    staggered_cell: dict[str, Any] | None = None
    if stagger >= 1:
        distinct_partners = list(dict.fromkeys(partner_tuple))[:4]
        staggered_cell = build_staggered_spacetime_cell(
            repo_dir,
            orbit,
            partners=distinct_partners,
            target_paths=target_paths,
            stagger=stagger,
            task=resolved_prompt or task,
            base_angle_deg=base_angle_deg,
            step_deg=step_deg,
            iterate_steps=iterate_steps,
            dataset_count=ds_verify.get("ready_count", 0),
            prompt_audit=prompt_audit,
        )

    use_spl_pool = bool(spl_per_agent or stagger >= 1 or in_vm_agent)
    spl_pool: dict[str, Any] | None = None
    pool_slots: list[dict[str, Any]] = []

    if use_spl_pool:
        if staggered_cell is not None:
            pool_slots = list(staggered_cell["slots"])
        else:
            head_t = orbit.turns[0] if orbit.direction == "down" else orbit.turns[-1]
            focus_labels = strand_focus_4 if models == 4 else strand_focus_2
            slot_names = ("Q0", "Q1", "Q2", "Q3") if models == 4 else ("A0", "B0")
            for idx in range(models):
                s_brief = _compose_helix_task_prompt(
                    orbit,
                    mode=mode_name,
                    user_task=task,
                    spl_spec={"status": "PER_AGENT_SPL", "flavor": spl_flavor},
                    prompt_audit=prompt_audit,
                    dataset_summary=ds_verify,
                    strand_focus=focus_labels[idx],
                    slot_angle_deg=final_angles[idx],
                    shot_angle_deg=shot_az,
                    steered_vbap=slot_evals[idx]["active_files"],
                )
                pool_slots.append(
                    {
                        "slot": idx,
                        "slot_id": slot_names[idx],
                        "partner": partner_tuple[idx],
                        "snapshot_role": "after",
                        "rev": head_t.rev,
                        "short_sha": head_t.short_sha,
                        "azimuth_deg": final_angles[idx],
                        "hindsight_blind": False,
                        "ac_paths": list(orbit.ac_paths),
                        "vbap_files": slot_evals[idx]["active_files"] or list(target_paths),
                        "brief": s_brief,
                    }
                )
        prov_models = {k: v for k, v in (("anthropic", claude_model), ("openai", codex_model)) if v}
        should_mat = bool(materialize_snapshots or ((execute_spl or execute) and (stagger >= 1 or in_vm_agent or spl_per_agent)))
        spl_pool = build_per_agent_spl_specs(
            repo_dir,
            pool_slots,
            spl_host=spl_host,
            spl_flavor=spl_flavor,
            spl_backend=spl_backend,
            pkg_lock=pkg_lock,
            spl_cmd=spl_cmd,
            state_dir=state_dir,
            materialize_snapshots=should_mat,
            in_vm_agent=in_vm_agent,
            provider_models=prov_models or None,
        )
        spl_spec = _summarize_spl_pool(spl_pool, spl_flavor=spl_flavor, spl_backend=spl_backend, cpu_slots=cpu_slots)
        if execute_spl or (execute and spl_spec["spl_host"] is not None):
            spl_pool = run_per_agent_spl_pool(spl_pool, cpu_slots=cpu_slots, timeout=timeout)
            spl_spec = _summarize_spl_pool(spl_pool, spl_flavor=spl_flavor, spl_backend=spl_backend, cpu_slots=cpu_slots)
            if not spl_pool.get("ok"):
                halt_out: dict[str, Any] = {
                    "ok": False,
                    "mode": mode_name,
                    "halted_by": "SPL_POOL_GATE",
                    "orbit": orbit.to_dict(),
                    "helix_geometry": helix_geometry,
                    "prompt_audit": prompt_audit,
                    "watchdog_audit": watchdog_audit,
                    "datasets": ds_verify,
                    "spl": spl_spec,
                    "spl_pool": spl_pool,
                    "tag_team": {
                        "ok": False,
                        "mode": "halted_before_llm",
                        "partners": [s["partner"] for s in pool_slots],
                        "partner_count": len(pool_slots),
                        "reason": f"Per-agent SPL pool failed ({spl_pool.get('status')}, failed_slots={spl_pool.get('failed_slots')}); 0 LLM tokens spent.",
                    },
                }
                if staggered_cell is not None:
                    halt_out["staggered_cell"] = staggered_cell
                return halt_out
    else:
        spl_runner = "triad" if set(partner_tuple) == {"claude", "codex"} else partner_tuple[0]
        spl_spec = build_spl_helix_spec(
            repo_dir,
            ac_paths=orbit.ac_paths,
            code_paths=target_paths,
            mode=mode_name,
            spl_host=spl_host,
            spl_mode=spl_mode,
            spl_flavor=spl_flavor,
            spl_backend=spl_backend,
            pkg_lock=pkg_lock,
            spl_cmd=spl_cmd,
            workers=models,
            runner=spl_runner,
            prompt=resolved_prompt or task,
            execute_tagteam=False,
            with_audit=True,
        )
        if execute_spl or (execute and spl_spec["spl_host"] is not None):
            spl_spec = run_spl_gate(spl_spec, timeout=timeout)
            if not spl_spec.get("ok"):
                return {
                    "ok": False,
                    "mode": mode_name,
                    "halted_by": "SPL_GATE",
                    "orbit": orbit.to_dict(),
                    "helix_geometry": helix_geometry,
                    "prompt_audit": prompt_audit,
                    "watchdog_audit": watchdog_audit,
                    "datasets": ds_verify,
                    "spl": spl_spec,
                    "tag_team": {
                        "ok": False,
                        "mode": "halted_before_llm",
                        "partners": list(partner_tuple),
                        "partner_count": models,
                        "reason": f"SPL gate failed ({spl_spec.get('status')}); 0 LLM tokens spent.",
                    },
                }

    # 6. Steered Multi-Strand Tag-Team Dispatch (180° pair, 90° quad, staggered 4-agent, or Option-A in-VM SPL agents)
    tag_team_payload: dict[str, Any]
    if in_vm_agent or staggered_cell is not None:
        tag_team_payload = _dispatch_pool_or_staggered_tag_team(
            repo_dir=repo_dir,
            slots=pool_slots,
            spl_pool=spl_pool,
            target_paths=target_paths,
            in_vm_agent=in_vm_agent,
            stagger=stagger,
            execute=execute,
            budget=budget,
            timeout=timeout,
            worktree_base=worktree_base,
            state_dir=state_dir,
            claude_model=claude_model,
            codex_model=codex_model,
            single_model=None,
            effort=effort,
            readonly=readonly,
            spacing_deg=float(staggered_cell["spacing_deg"]) if staggered_cell else (360.0 / float(models)),
        )
    elif target_paths:
        if models == 2 and set(partner_tuple) == {"claude", "codex"} and readonly:
            strand_tasks = [
                _compose_helix_task_prompt(
                    orbit,
                    mode=mode_name,
                    user_task=task,
                    spl_spec=spl_spec,
                    prompt_audit=prompt_audit,
                    dataset_summary=ds_verify,
                    strand_focus=strand_focus_2[i],
                    slot_angle_deg=final_angles[i],
                    shot_angle_deg=shot_az,
                    steered_vbap=slot_evals[i]["active_files"],
                )
                for i in range(2)
            ]
            plan = plan_tag_team(
                root=repo_dir,
                targets=target_paths,
                task=strand_tasks[0] + "\n---\n" + strand_tasks[1],
                workers=1,
                budget_per_worker=budget,
            )
            tt_res = run_tag_team(
                plan,
                runner="triad",
                execute=execute,
                concurrency=2,
                timeout_seconds=timeout,
                worktree_base=worktree_base,
                state_dir=state_dir,
                claude_model=claude_model,
                codex_model=codex_model,
                effort=effort,
                readonly=True,
                strict_mcp=True,
            )
            tag_team_payload = {
                "ok": bool(tt_res.get("ok", True)),
                "mode": tt_res.get("mode", "dry_run"),
                "runner": "triad",
                "partners": list(partner_tuple),
                "partner_count": 2,
                "spacing_deg": 180.0,
                "strands": {
                    "strand_a": {"partner": partner_tuple[0], "angle_deg": final_angles[0], "vbap_files": slot_evals[0]["active_files"], "surfaces": ["code", "ac", "spl"]},
                    "strand_b": {"partner": partner_tuple[1], "angle_deg": final_angles[1], "vbap_files": slot_evals[1]["active_files"], "surfaces": ["prompt", "datasets", "ac"]},
                },
                "result": tt_res,
            }
        else:
            focus_labels = strand_focus_4 if models == 4 else strand_focus_2
            base_sd = Path(state_dir).expanduser().resolve() if state_dir else None
            strands_out: dict[str, Any] = {}
            all_ok_strands = True
            last_mode = "dry_run"
            for idx in range(models):
                p_runner = partner_tuple[idx]
                s_task = _compose_helix_task_prompt(
                    orbit,
                    mode=mode_name,
                    user_task=task,
                    spl_spec=spl_spec,
                    prompt_audit=prompt_audit,
                    dataset_summary=ds_verify,
                    strand_focus=focus_labels[idx],
                    slot_angle_deg=final_angles[idx],
                    shot_angle_deg=shot_az,
                    steered_vbap=slot_evals[idx]["active_files"],
                )
                # Focus each strand on its steered VBAP cone + AC files when >3 targets exist
                cone_paths = slot_evals[idx]["active_files"]
                strand_targets = list(dict.fromkeys([*cone_paths, *orbit.ac_paths, *target_paths]))[:20]
                plan_k = plan_tag_team(root=repo_dir, targets=strand_targets, task=s_task, workers=1, budget_per_worker=budget)
                res_k = run_tag_team(
                    plan_k,
                    runner=p_runner,
                    execute=execute,
                    concurrency=1,
                    timeout_seconds=timeout,
                    worktree_base=worktree_base,
                    state_dir=(base_sd / f"strand_{idx}") if base_sd else None,
                    model=claude_model if p_runner == "claude" else (codex_model if p_runner == "codex" else None),
                    effort=effort,
                    readonly=readonly,
                    strict_mcp=True,
                )
                all_ok_strands = all_ok_strands and bool(res_k.get("ok", True))
                last_mode = res_k.get("mode", "dry_run")
                key_name = f"strand_{chr(ord('a') + idx)}"
                strands_out[key_name] = {
                    "partner": p_runner,
                    "angle_deg": final_angles[idx],
                    "corner_label": ring["slots"][idx]["corner_label"],
                    "vbap_files": cone_paths,
                    "result": res_k,
                }
            tag_team_payload = {
                "ok": all_ok_strands,
                "mode": last_mode,
                "runner": "+".join(partner_tuple),
                "partners": list(partner_tuple),
                "partner_count": models,
                "spacing_deg": 360.0 / float(models),
                "strands": strands_out,
            }
    else:
        tag_team_payload = {
            "ok": True,
            "mode": "no-eligible-paths",
            "partners": list(partner_tuple),
            "partner_count": models,
            "spacing_deg": 360.0 / float(models),
            "result": None,
        }

    overall_ok = bool(tag_team_payload["ok"]) and bool(spl_spec.get("ok", True)) and bool(ds_verify.get("ok", True))
    out: dict[str, Any] = {
        "ok": overall_ok,
        "mode": mode_name,
        "surfaces_inspected": ["code", "prompt", "ac", "datasets"],
        "orbit": orbit.to_dict(),
        "helix_geometry": helix_geometry,
        "prompt_audit": prompt_audit,
        "watchdog_audit": watchdog_audit,
        "datasets": ds_verify,
        "spl": spl_spec,
        "tag_team": tag_team_payload,
    }
    if staggered_cell is not None:
        out["staggered_cell"] = staggered_cell
    if spl_pool is not None:
        out["spl_pool"] = spl_pool
    return out


# ---------------------------------------------------------------------------
# CLI Entrypoint (`prism helix`, `prism double-helix`, `prism quad-helix`)
# ---------------------------------------------------------------------------


def _add_orbit_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("root", nargs="?", default=".", help="Repository root directory (default: .)")
    p.add_argument("--ac", action="append", default=None, help="Explicit Prism .ac file path(s) (repeatable; default: auto-discover).")
    p.add_argument("--paths", nargs="*", default=None, help="Explicit code/target paths inside root for Tag-Team & SPL.")
    p.add_argument("--task", default="", help="Objective for the Helix Tag-Team brief.")
    p.add_argument("--rev-range", default=None, help="Git revision range to rotate over (e.g., main..HEAD).")
    p.add_argument("--revs", default=None, help="Comma-separated explicit git revisions to walk chronologically.")
    p.add_argument("--tags", action="store_true", help="Rotate across recent git tags chronologically.")
    p.add_argument("--base-branch", default=None, help="Base branch for merge-base fork & branch-support anchoring.")
    p.add_argument("--direction", choices=("up", "down"), default="up", help="Helix branch direction: up (base->HEAD) or down (HEAD->base).")
    p.add_argument("--angle", type=float, default=None, help="Starting azimuth angle in degrees (default: locked from Prism shot angle).")
    p.add_argument("--pitch-deg", type=float, default=None, help="Helical pitch rotation in degrees per turn (default: 30° for 2-model, 15° for 4-model).")
    p.add_argument("--step-deg", type=float, default=1.0, help="Angular micro-step size in degrees (default: 1.0°).")
    p.add_argument("--iterate-steps", type=int, default=4, help="Max ±1° micro-iteration steps (default: 4).")
    p.add_argument("--self-heal", action="store_true", help="Enable self-healing free motion inside fixed 90°/180° intervals + collision migration + cross-family respawn.")
    p.add_argument("--corridor-margin", type=float, default=5.0, help="Soft boundary margin in degrees inside each fixed 90°/180° corridor (default: 5.0°).")
    p.add_argument("--max-commits", type=int, default=8, help="Max git revisions in the helix orbit (default: 8).")
    p.add_argument("--no-working-tree", action="store_true", help="Exclude uncommitted working-tree edits from the final turn.")
    p.add_argument("--evidence", default=None, help="Optional JSON observations file ([{inputs, expected}] or [{x, y}]).")
    p.add_argument("--spl-host", default=None, help="Path to spl_host_v2.py (or set SPL_HOST env var).")
    p.add_argument("--spl-mode", choices=("run-job", "dispatch"), default="run-job", help="SPL command mode (default: run-job).")
    p.add_argument("--spl-flavor", choices=SPL_FLAVORS, default="python-dev", help="Pinned SPL flavor (default: python-dev).")
    p.add_argument("--spl-backend", choices=SPL_BACKENDS, default="auto", help="SPL VMM backend (default: auto).")
    p.add_argument("--pkg-lock", default=None, help="Host-only prism.lock.json strictly outside --root for /opt/prism-pkg RO overlay.")
    p.add_argument("--spl-cmd", default=None, help="Custom shell verification command to run inside sealed SPL Kernel A.")
    p.add_argument("--stagger", type=int, default=0, help="Stagger before/after snapshots by N commits (e.g., 1 -> 2-agent S0/S1 or 4-agent A0/B0/A1/B1).")
    p.add_argument("--spl-per-agent", action="store_true", help="Spawn 1 dedicated SPL microVM instance per agent slot in parallel.")
    p.add_argument("--in-vm-agent", action="store_true", help="Run zero-dep in-VM Prism agent (python3 -m prism.spl_agent) over virtio-serial secret-proxy relay.")
    p.add_argument("--materialize-snapshots", action="store_true", help="Export TarSlip-safe git archive snapshots per revision under state dir.")
    p.add_argument("--cpu-slots", type=int, default=10, help="Max concurrent per-agent SPL microVMs (default: 10).")
    p.add_argument("--exec-spl", action="store_true", help="Execute the SPL gate before planning/running Tag-Team.")
    p.add_argument("--exec", dest="execute", action="store_true", help="Actually invoke Tag-Team runner subprocess(es) (and SPL if --spl-host set).")
    p.add_argument("--effort", choices=("low", "medium", "high", "xhigh", "max"), default=None)
    p.add_argument("--budget", type=int, default=1600, help="Per-worker Prism brief token budget (default: 1600).")
    p.add_argument("--timeout", type=int, default=300, help="Per-worker/SPL timeout in seconds (default: 300).")
    p.add_argument("--state-dir", default=None, help="Directory for board.jsonl, prism-mcp config, logs, and baton.md.")
    p.add_argument("--worktree-base", default=None, help="Persistent non-/tmp base dir for isolated git worktrees.")
    p.add_argument("--writable", action="store_true", help="Allow workspace writes (default: read-only audit).")
    p.add_argument("--strict", action="store_true", help="Exit 2 if goalpost drift or historical AC regressions are detected.")
    p.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")


def _parse_url_bindings(raw_items: Sequence[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in raw_items:
        if "=" not in item:
            raise ValueError(f"--url must use NAME=HTTPS_URL format (got {item!r})")
        k, v = item.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def main(argv: Sequence[str] | None = None, *, default_subcmd: str = "orbit") -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    known_subcmds = {"orbit", "run", "double", "quad", "staggered", "recurse", "stats", "dataset", "-h", "--help"}
    if not raw:
        raw = [default_subcmd]
    elif raw[0] not in known_subcmds:
        raw = [default_subcmd, *raw]

    prog_name = {
        "double": "prism double-helix",
        "quad": "prism quad-helix",
        "staggered": "prism staggered-helix",
        "recurse": "prism recursive-helix",
    }.get(default_subcmd, "prism helix")
    parser = argparse.ArgumentParser(
        prog=prog_name,
        description="Prism Helix (1 partner + SPL), Double-Helix (2 models @ 180°), Quad-Helix (4 models @ 90°), and Staggered Before/After SPL Helix.",
    )
    sub = parser.add_subparsers(dest="subcmd", required=True)

    p_orbit = sub.add_parser("orbit", aliases=["run"], help="Single Helix: git-branch AC 0.20 support + SPL + 1 Tag-Team partner.")
    _add_orbit_args(p_orbit)
    p_orbit.add_argument("--partner", default="claude", help="Single additional Tag-Team partner model: claude, codex, or gemini (default: claude).")
    p_orbit.add_argument("--model", default=None, help="Optional model override for the single partner runner.")

    for sub_name, def_models, help_s in (
        ("double", 2, "Double Helix: 2 models circling 180° inspecting Code, Prompt, AC, and Local Datasets."),
        ("quad", 4, "Quad Helix: 4 models at 90° orthogonal corners with I/Q shot demodulation and ±1° stepping."),
        ("staggered", 2, "Staggered Double Helix: 4 SPL-isolated agents (A0/B0 @ t-1 0°/90° blind + A1/B1 @ t 180°/270°)."),
    ):
        p_m = sub.add_parser(sub_name, help=help_s)
        _add_orbit_args(p_m)
        if sub_name == "staggered":
            p_m.set_defaults(stagger=1, spl_per_agent=True)
        p_m.add_argument("--models", type=int, choices=(2, 4), default=def_models, help=f"Circling model count: 2 (180°) or 4 (90° corners; default: {def_models}).")
        p_m.add_argument("--partners", default="claude,codex", help="Peer runners (2 distinct for 180°, or 4/2-alternating across >=2 families for 90°).")
        p_m.add_argument("--claude-model", default=None, help="Optional Claude model override.")
        p_m.add_argument("--codex-model", default=None, help="Optional Codex model override (default: astra).")
        p_m.add_argument("--prompt", default="", help="Inline task prompt to lint & diff-audit via prism.prompt_lint.")
        p_m.add_argument("--prompt-file", default=None, help="Path to prompt/brief file for prism.prompt_lint + diff vocoder audit.")
        p_m.add_argument("--trajectory", default=None, help="Optional JSON trajectory file for prism.watchdog stall analysis.")
        p_m.add_argument("--dataset-dir", default=None, help="Local dataset cache directory (default: <root>/.prism_hub/datasets).")
        p_m.add_argument("--dataset-preset", action="append", default=[], help="Dataset preset(s) to pull/index (repeatable).")
        p_m.add_argument("--dataset-file", action="append", default=[], help="Additional local dataset file(s) to index (repeatable).")
        p_m.add_argument("--pull-datasets", action="store_true", help="Opt-in pull of requested --dataset-preset HTTPS entries.")
        p_m.add_argument("--require-local-datasets", action="store_true", help="Fail if no verified local datasets are materialized.")

    p_rec = sub.add_parser(
        "recurse",
        help="Retrograde Recursive Fixed-Point Helix: blind A/B (0°/180°) -> pipe -> t-1 causal-cone skeptics (90°/270°) with random model selection.",
    )
    p_rec.add_argument("root", nargs="?", default=".", help="Repository root directory (default: .)")
    p_rec.add_argument("--base-rev", default="HEAD", help="Starting revision t to branch A and B off (default: HEAD).")
    p_rec.add_argument("--task", default="", help="Objective for the recursive retrograde pass.")
    p_rec.add_argument("--pool", default="all", help="Comma-separated model aliases to sample randomly (default: all = astra,sol,opus,sonnet,neon,carbon,helium).")
    p_rec.add_argument("--no-cross-family", action="store_true", help="Allow same-family antipodal pairs during random sampling.")
    p_rec.add_argument("--seed", type=int, default=None, help="PRNG seed for reproducible random model assignment.")
    p_rec.add_argument("--max-rounds", type=int, default=4, help="Max fixed-point recursion rounds (default: 4).")
    p_rec.add_argument("--max-backtrack-depth", type=int, default=3, help="Max commits to walk backward (default: 3).")
    p_rec.add_argument("--spl-host", default=None, help="Path to spl_host_v2.py (or set SPL_HOST env var).")
    p_rec.add_argument("--spl-flavor", choices=SPL_FLAVORS, default="python-dev")
    p_rec.add_argument("--spl-backend", choices=SPL_BACKENDS, default="auto")
    p_rec.add_argument("--pkg-lock", default=None, help="Host-only prism.lock.json strictly outside --root.")
    p_rec.add_argument("--in-vm-agent", action="store_true", help="Plan/run in-VM Prism SPL agent over virtio-serial.")
    p_rec.add_argument("--cpu-slots", type=int, default=4, help="Max concurrent per-agent SPL microVMs (default: 4).")
    p_rec.add_argument("--exec-spl", action="store_true", help="Execute per-agent SPL pools.")
    p_rec.add_argument("--exec", dest="execute", action="store_true", help="Run recursive rounds (dry-run when omitted).")
    p_rec.add_argument("--state-dir", default=None, help="Directory for shadow branches, causal cones, and SPL specs.")
    p_rec.add_argument("--stats-path", default=None, help="Path to JSONL recursive stats ledger.")
    p_rec.add_argument("--timeout", type=int, default=180, help="Per-SPL timeout seconds (default: 180).")
    p_rec.add_argument("--json", action="store_true", help="Emit JSON output.")

    p_st = sub.add_parser("stats", help="Display randomized per-model & per-seat Recursive Helix leaderboard.")
    p_st.add_argument("root", nargs="?", default=".", help="Repository root directory (default: .)")
    p_st.add_argument("--stats-path", default=None, help="Override path to JSONL stats ledger.")
    p_st.add_argument("--json", action="store_true", help="Emit JSON output.")

    p_ds = sub.add_parser("dataset", help="Manage SHA-256-pinned local datasets for fast offline/SPL Helix access.")
    ds_sub = p_ds.add_subparsers(dest="ds_action", required=True)
    for act, help_txt in (
        ("list", "List built-in catalog and materialized local datasets."),
        ("index", "Index repo .ac laws, H-16 acceptance tables, local studies, and extra local files (offline)."),
        ("pull", "Opt-in pull of local or public HTTPS datasets into local cache with SHA-256 pinning."),
        ("verify", "Verify SHA-256 integrity of every cached local dataset."),
    ):
        sp = ds_sub.add_parser(act, help=help_txt)
        sp.add_argument("root", nargs="?", default=".", help="Repository root directory (default: .)")
        sp.add_argument("--dataset-dir", default=None, help="Override dataset cache directory.")
        if act == "index":
            sp.add_argument("--file", action="append", default=[], help="Extra local dataset file to index (repeatable).")
        if act == "pull":
            sp.add_argument("--preset", action="append", default=[], help="Built-in preset name to pull/index (repeatable).")
            sp.add_argument("--url", action="append", default=[], help="Custom public HTTPS dataset as NAME=HTTPS_URL (repeatable).")
            sp.add_argument("--max-bytes", type=int, default=5_000_000, help="Per-file download byte cap (default: 5000000).")
            sp.add_argument("--timeout", type=int, default=20, help="HTTP timeout seconds (default: 20).")
            sp.add_argument("--force", action="store_true", help="Re-download even if cached SHA-256 matches.")
        sp.add_argument("--json", action="store_true", help="Emit JSON output.")

    args = parser.parse_args(raw)
    try:
        if args.subcmd == "recurse":
            res = run_recursive_helix(
                args.root,
                base_rev=args.base_rev,
                task=args.task,
                model_pool=args.pool,
                cross_family=not args.no_cross_family,
                seed=args.seed,
                max_rounds=args.max_rounds,
                max_backtrack_depth=args.max_backtrack_depth,
                spl_host=args.spl_host,
                spl_flavor=args.spl_flavor,
                spl_backend=args.spl_backend,
                pkg_lock=args.pkg_lock,
                in_vm_agent=args.in_vm_agent,
                cpu_slots=args.cpu_slots,
                execute_spl=args.exec_spl,
                execute=args.execute,
                state_dir=args.state_dir,
                stats_path=args.stats_path,
                timeout=args.timeout,
            )
            if args.json:
                print(json.dumps(res, indent=2))
            else:
                print(format_recursive_helix_report(res))
            return 0 if res.get("ok") else 1

        if args.subcmd == "stats":
            sp = (
                Path(args.stats_path).expanduser().resolve()
                if args.stats_path
                else (Path(args.root).expanduser().resolve() / ".prism_hub" / "helix_stats" / "recursive_helix.jsonl")
            )
            summ = summarize_recursive_stats(sp)
            if args.json:
                print(json.dumps(summ, indent=2))
            else:
                print(format_stats_leaderboard(summ))
            return 0

        if args.subcmd == "dataset":
            if args.ds_action == "list":
                res = list_local_datasets(args.root, dataset_dir=args.dataset_dir)
            elif args.ds_action == "index":
                res = index_local_datasets(args.root, dataset_dir=args.dataset_dir, extra_paths=args.file)
            elif args.ds_action == "pull":
                url_map = _parse_url_bindings(args.url)
                if not args.preset and not url_map:
                    parser.error("dataset pull requires at least one --preset or --url NAME=HTTPS_URL")
                res = pull_local_datasets(
                    args.root,
                    presets=args.preset,
                    urls=url_map,
                    dataset_dir=args.dataset_dir,
                    max_bytes=args.max_bytes,
                    timeout=args.timeout,
                    force=args.force,
                )
            else:
                res = verify_local_datasets(args.root, dataset_dir=args.dataset_dir)
            print(json.dumps(res, indent=2))
            return 0 if res.get("ok", True) else 1

        revs_list = [r.strip() for r in args.revs.split(",") if r.strip()] if args.revs else None
        inc_wt: bool | None = False if args.no_working_tree else None
        if args.subcmd in ("orbit", "run"):
            res = run_helix(
                args.root,
                partner=args.partner,
                ac_paths=args.ac,
                paths=args.paths,
                task=args.task,
                rev_range=args.rev_range,
                revs=revs_list,
                use_tags=args.tags,
                max_commits=args.max_commits,
                include_working_tree=inc_wt,
                evidence_path=args.evidence,
                base_branch=args.base_branch,
                direction=args.direction,
                base_angle_deg=args.angle,
                pitch_deg=args.pitch_deg,
                step_deg=args.step_deg,
                iterate_steps=args.iterate_steps,
                self_heal=args.self_heal,
                corridor_margin_deg=args.corridor_margin,
                spl_host=args.spl_host,
                spl_mode=args.spl_mode,
                spl_flavor=args.spl_flavor,
                spl_backend=args.spl_backend,
                pkg_lock=args.pkg_lock,
                spl_cmd=args.spl_cmd,
                stagger=args.stagger,
                spl_per_agent=args.spl_per_agent,
                in_vm_agent=args.in_vm_agent,
                materialize_snapshots=args.materialize_snapshots,
                cpu_slots=args.cpu_slots,
                execute=args.execute,
                execute_spl=args.exec_spl,
                model=args.model,
                effort=args.effort,
                budget=args.budget,
                timeout=args.timeout,
                state_dir=args.state_dir,
                worktree_base=args.worktree_base,
                readonly=not args.writable,
            )
            orbit_obj = HelixOrbitReport(
                **{k: v for k, v in res["orbit"].items() if k != "turns"},
                turns=[HelixTurn(**t) for t in res["orbit"]["turns"]],
            )
            if args.json:
                print(json.dumps(res, indent=2))
            else:
                print(
                    format_helix_report(
                        orbit_obj,
                        mode=res["mode"],
                        spl_spec=res.get("spl"),
                        spl_pool=res.get("spl_pool"),
                        staggered_cell=res.get("staggered_cell"),
                        tag_team_summary=res.get("tag_team"),
                        helix_geometry=res.get("helix_geometry"),
                    )
                )
        else:
            res = run_double_helix(
                args.root,
                partners=args.partners,
                models=args.models,
                ac_paths=args.ac,
                paths=args.paths,
                task=args.task,
                prompt_text=args.prompt,
                prompt_file=args.prompt_file,
                trajectory_file=args.trajectory,
                dataset_dir=args.dataset_dir,
                dataset_presets=args.dataset_preset,
                dataset_files=args.dataset_file,
                pull_datasets=args.pull_datasets,
                require_local_datasets=args.require_local_datasets,
                rev_range=args.rev_range,
                revs=revs_list,
                use_tags=args.tags,
                max_commits=args.max_commits,
                include_working_tree=inc_wt,
                evidence_path=args.evidence,
                base_branch=args.base_branch,
                direction=args.direction,
                base_angle_deg=args.angle,
                pitch_deg=args.pitch_deg,
                step_deg=args.step_deg,
                iterate_steps=args.iterate_steps,
                self_heal=args.self_heal,
                corridor_margin_deg=args.corridor_margin,
                spl_host=args.spl_host,
                spl_mode=args.spl_mode,
                spl_flavor=args.spl_flavor,
                spl_backend=args.spl_backend,
                pkg_lock=args.pkg_lock,
                spl_cmd=args.spl_cmd,
                stagger=args.stagger,
                spl_per_agent=args.spl_per_agent,
                in_vm_agent=args.in_vm_agent,
                materialize_snapshots=args.materialize_snapshots,
                cpu_slots=args.cpu_slots,
                execute=args.execute,
                execute_spl=args.exec_spl,
                claude_model=args.claude_model,
                codex_model=args.codex_model,
                effort=args.effort,
                budget=args.budget,
                timeout=args.timeout,
                state_dir=args.state_dir,
                worktree_base=args.worktree_base,
                readonly=not args.writable,
            )
            orbit_obj = HelixOrbitReport(
                **{k: v for k, v in res["orbit"].items() if k != "turns"},
                turns=[HelixTurn(**t) for t in res["orbit"]["turns"]],
            )
            if args.json:
                print(json.dumps(res, indent=2))
            else:
                print(
                    format_helix_report(
                        orbit_obj,
                        mode=res["mode"],
                        spl_spec=res.get("spl"),
                        spl_pool=res.get("spl_pool"),
                        staggered_cell=res.get("staggered_cell"),
                        prompt_audit=res.get("prompt_audit"),
                        dataset_summary=res.get("datasets"),
                        tag_team_summary=res.get("tag_team"),
                        helix_geometry=res.get("helix_geometry"),
                    )
                )

        if args.strict and (
            res["orbit"].get("goalpost_drift_turns", 0) > 0
            or res["orbit"].get("historical_regression_turns", 0) > 0
        ):
            return 2
        return 0 if res.get("ok") else 1
    except (SecurityError, ValueError, FileNotFoundError, OSError) as exc:
        sys.stderr.write(f"prism helix error: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
