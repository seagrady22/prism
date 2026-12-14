#!/usr/bin/env python3
"""Run the full Prism LLM Anatomy empirical audit over a fetched LLM corpus directory.

Produces:
  - `<corpus_root>/audit_results.json` (all exact measurements)

Executes 5 reproducible experiments using zero-dep `prism.llm_anatomy`:
  A. Compression & Information-Density Experiment (`dolma`, `llm.c`, `OLMo`, `lm-evaluation-harness`, + 20 arXiv papers)
  B. Stage-1 Eval Grader Scar Audit across all 6 eval harness repos
  C. Stage-1 Dataset Pipeline Scar Audit across all 5 dataset pipeline repos
  D. Coupled Model <-> Dataset <-> Eval Triad Alignment, Benchmark Saturation & Orthogonal Void Audit
  E. Eidophone Spectral Audit (`sweep_eidophone` + `scan_open_triads`) on `OLMo`, `dolma`, `lm-evaluation-harness` (+ `datatrove`, `SWE-bench`, `inspect_ai`)
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time
from typing import Any

# Allow running from repo root without installing package
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from prism.llm_anatomy import (
    audit_triad_repo_spectral,
    audit_yaml_task_saturation,
    extract_llm_skeleton,
    measure_compression_density,
    scan_dataset_pipeline_scars,
    scan_eval_grader_scars,
    scan_triad_gaps,
)

CORPUS_ROOT = Path(os.environ.get("PRISM_LLM_CORPUS", str(Path.home() / "llm_prism_corpus")))

_SKIP_DIRS = {
    ".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build",
    "target", ".pytest_cache", ".mypy_cache", "assets", "images", "docs/images",
}
_CODE_EXTS = {
    ".py", ".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".cu", ".cuh",
    ".rs", ".go", ".ts", ".tsx", ".js", ".mjs", ".yaml", ".yml", ".md", ".sh",
}


def _collect_repo_sources(
    repo_dir: Path,
    *,
    prefix: str,
    exts: set[str] = _CODE_EXTS,
    max_files: int = 400,
    max_file_bytes: int = 260_000,
) -> dict[str, str]:
    """Deterministic stratified file collector (balances code + configs + docs when repo has thousands of files)."""
    cands: list[Path] = []
    for fp in repo_dir.rglob("*"):
        if not fp.is_file() or fp.is_symlink():
            continue
        rel_parts = fp.relative_to(repo_dir).parts
        if any(p in _SKIP_DIRS or p.startswith(".") for p in rel_parts[:-1]):
            continue
        if fp.suffix.lower() not in exts:
            continue
        try:
            sz = fp.stat().st_size
        except OSError:
            continue
        if sz == 0 or sz > max_file_bytes:
            continue
        cands.append(fp)

    cands.sort(key=lambda p: p.relative_to(repo_dir).as_posix())
    if len(cands) > max_files:
        # Prioritize code files (.py/.c/.cu/.cpp/.rs/.h) first, then evenly stride YAML/MD
        code_first = [p for p in cands if p.suffix.lower() not in (".yaml", ".yml", ".md")]
        cfg_docs = [p for p in cands if p.suffix.lower() in (".yaml", ".yml", ".md")]
        chosen: list[Path] = []
        if len(code_first) <= int(max_files * 0.7):
            chosen.extend(code_first)
            rem = max_files - len(chosen)
            if cfg_docs and rem > 0:
                step = max(1, len(cfg_docs) // rem)
                chosen.extend(cfg_docs[::step][:rem])
        else:
            step_c = max(1, len(code_first) // int(max_files * 0.75))
            chosen.extend(code_first[::step_c][: int(max_files * 0.75)])
            rem = max_files - len(chosen)
            if cfg_docs and rem > 0:
                step_d = max(1, len(cfg_docs) // rem)
                chosen.extend(cfg_docs[::step_d][:rem])
        cands = sorted(chosen, key=lambda p: p.relative_to(repo_dir).as_posix())

    out: dict[str, str] = {}
    for fp in cands:
        rel = f"{prefix}/{fp.relative_to(repo_dir).as_posix()}"
        try:
            out[rel] = fp.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
    return out


def _verify_disjoint_all(sources: dict[str, str], vertex_hint: str) -> dict[str, int]:
    files_checked = 0
    events_checked = 0
    violations = 0
    for path, src in sources.items():
        evs = extract_llm_skeleton(src, path, reclassify_bands=True, vertex_hint=vertex_hint)
        if not evs:
            continue
        files_checked += 1
        n_lines = len(src.splitlines())
        prev_end = 0
        for ev in evs:
            events_checked += 1
            if not (1 <= ev.start_line <= ev.end_line <= n_lines) or ev.start_line <= prev_end:
                violations += 1
            prev_end = ev.end_line
    return {
        "files_checked": files_checked,
        "events_checked": events_checked,
        "disjoint_violations": violations,
    }


def main(argv: list[str] | None = None) -> int:
    global CORPUS_ROOT
    ap = argparse.ArgumentParser(description="Run full Prism LLM Anatomy empirical audit.")
    ap.add_argument("--corpus", type=Path, default=CORPUS_ROOT, help="Path to fetched corpus directory")
    args = ap.parse_args(argv)
    CORPUS_ROOT = args.corpus.resolve()

    t0 = time.monotonic()
    manifest_path = CORPUS_ROOT / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    repos_ok = [r for r in manifest["repos"] if r["status"] in ("ok", "cached")]
    papers_ok = [p for p in manifest["papers"] if p["status"] in ("ok", "cached")]
    print(f"[audit] Loaded manifest: {len(repos_ok)} repos, {len(papers_ok)} papers", flush=True)

    # ------------------------------------------------------------------
    # Experiment A: Training-Set Compression & Information-Density Slice
    # ------------------------------------------------------------------
    print("[A] Running compression & information-density experiment ...", flush=True)
    comp_targets = [
        ("allenai_dolma", "dataset", 250),
        ("karpathy_llm.c", "model", 150),
        ("allenai_OLMo", "model", 250),
        ("EleutherAI_lm-evaluation-harness", "eval", 300),
    ]
    comp_by_repo: dict[str, Any] = {}
    combined_slice_sources: dict[str, str] = {}
    disjoint_audit: dict[str, Any] = {}

    for slug, vtx, limit in comp_targets:
        rec = next(r for r in repos_ok if r["slug"] == slug)
        srcs = _collect_repo_sources(Path(rec["local_path"]), prefix=slug, max_files=limit)
        comp_by_repo[slug] = measure_compression_density(srcs, vertex_hint=vtx, hydrate_sample_n=16)
        disjoint_audit[slug] = _verify_disjoint_all(srcs, vtx)
        combined_slice_sources.update(srcs)
        c = comp_by_repo[slug]
        print(
            f"  [comp] {slug}: files={c['files_parsed']}, raw={c['raw_file_tokens']:,}, "
            f"stub={c['stub_skeleton_tokens']:,} ({c['stub_compression_ratio']}x), "
            f"mb={c['multiband_compressed_tokens']:,} ({c['multiband_compression_ratio']}x), "
            f"hydrate={c['hydration_lossless_pct']}%",
            flush=True,
        )

    # Also measure compression across all 20 arXiv technical reports (.wp.txt)
    paper_sources_by_vertex: dict[str, dict[str, str]] = {"model": {}, "dataset": {}, "eval": {}}
    all_paper_sources: dict[str, str] = {}
    for p in papers_ok:
        wp = Path(p["wp_txt_path"])
        txt = wp.read_text(encoding="utf-8", errors="replace")
        key = f"papers/{p['vertex']}/{p['slug']}.wp.txt"
        paper_sources_by_vertex[p["vertex"]][key] = txt
        all_paper_sources[key] = txt

    comp_papers = measure_compression_density(all_paper_sources, vertex_hint="model", hydrate_sample_n=20)
    disjoint_audit["arxiv_20_papers"] = _verify_disjoint_all(all_paper_sources, "model")
    combined_slice_sources.update(all_paper_sources)
    comp_combined = measure_compression_density(combined_slice_sources, hydrate_sample_n=32)
    print(
        f"  [comp] COMBINED (4 repos + 20 papers): files={comp_combined['files_parsed']}, "
        f"raw={comp_combined['raw_file_tokens']:,}, stub={comp_combined['stub_skeleton_tokens']:,} "
        f"({comp_combined['stub_compression_ratio']}x), mb={comp_combined['multiband_compressed_tokens']:,} "
        f"({comp_combined['multiband_compression_ratio']}x), hydrate={comp_combined['hydration_lossless_pct']}%",
        flush=True,
    )

    # ------------------------------------------------------------------
    # Experiment B: Stage-1 Eval Grader Scar Audit (all 6 eval repos)
    # ------------------------------------------------------------------
    print("[B] Scanning 6 Eval Harness repos for grader/sandbox/seed/format scars ...", flush=True)
    eval_scars_by_repo: dict[str, Any] = {}
    eval_all_sources: dict[str, str] = {}
    for rec in repos_ok:
        if rec["vertex"] != "eval":
            continue
        limit = 1000 if rec["slug"] == "EleutherAI_lm-evaluation-harness" else 400
        srcs = _collect_repo_sources(Path(rec["local_path"]), prefix=rec["slug"], max_files=limit)
        eval_all_sources.update(srcs)
        scars = scan_eval_grader_scars(srcs, max_findings=200)
        by_type = Counter(s["scar_type"] for s in scars)
        eval_scars_by_repo[rec["slug"]] = {
            "repo": rec["repo"],
            "files_scanned": len(srcs),
            "total_scars": len(scars),
            "by_type": dict(by_type),
            "top_findings": scars[:15],
        }
        print(f"  [eval-scars] {rec['repo']}: scanned={len(srcs)}, scars={len(scars)} -> {dict(by_type)}", flush=True)

    # Full-directory YAML saturation audit on lm-evaluation-harness (no sampling bias!)
    lm_eval_tasks_dir = CORPUS_ROOT / "repos/eval/EleutherAI_lm-evaluation-harness/lm_eval/tasks"
    yaml_saturation = audit_yaml_task_saturation(lm_eval_tasks_dir)
    print(
        f"  [yaml-sat] lm-evaluation-harness tasks: total={yaml_saturation['total_yaml_tasks']:,}, "
        f"saturated={yaml_saturation['saturated_yaml_tasks']:,} ({yaml_saturation['saturated_share_of_total_pct']}% of all YAMLs, "
        f"{yaml_saturation['saturated_vs_resistant_pct']}% vs frontier-resistant={yaml_saturation['frontier_resistant_yaml_tasks']})",
        flush=True,
    )

    # ------------------------------------------------------------------
    # Experiment C: Stage-1 Dataset Pipeline Scar Audit (all 5 dataset repos)
    # ------------------------------------------------------------------
    print("[C] Scanning 5 Dataset Pipeline repos for dedup/decontam/PII/synthetic scars ...", flush=True)
    dataset_scars_by_repo: dict[str, Any] = {}
    dataset_all_sources: dict[str, str] = {}
    for rec in repos_ok:
        if rec["vertex"] != "dataset":
            continue
        srcs = _collect_repo_sources(Path(rec["local_path"]), prefix=rec["slug"], max_files=400)
        dataset_all_sources.update(srcs)
        scars = scan_dataset_pipeline_scars(srcs, max_findings=100)
        by_type = Counter(s["scar_type"] for s in scars)
        dataset_scars_by_repo[rec["slug"]] = {
            "repo": rec["repo"],
            "files_scanned": len(srcs),
            "total_scars": len(scars),
            "by_type": dict(by_type),
            "findings": scars[:20],
        }
        print(f"  [data-scars] {rec['repo']}: scanned={len(srcs)}, scars={len(scars)} -> {dict(by_type)}", flush=True)

    # ------------------------------------------------------------------
    # Experiment D: Coupled Model <-> Dataset <-> Eval Triad Gap Audit
    # ------------------------------------------------------------------
    print("[D] Computing Model <-> Dataset <-> Eval Triad Alignment & Orthogonal Voids ...", flush=True)
    model_all_sources: dict[str, str] = {}
    for rec in repos_ok:
        if rec["vertex"] != "model":
            continue
        limit = 350 if rec["slug"] in ("ggml-org_llama.cpp", "allenai_OLMo") else 250
        srcs = _collect_repo_sources(Path(rec["local_path"]), prefix=rec["slug"], max_files=limit)
        model_all_sources.update(srcs)

    # Include technical reports in their respective vertices
    model_triad_docs = {**model_all_sources, **paper_sources_by_vertex["model"]}
    dataset_triad_docs = {**dataset_all_sources, **paper_sources_by_vertex["dataset"]}
    eval_triad_docs = {**eval_all_sources, **paper_sources_by_vertex["eval"]}

    triad_full = scan_triad_gaps(model_triad_docs, dataset_triad_docs, eval_triad_docs)
    # Also compute CODE-ONLY triad (excluding arXiv papers) to expose prose-vs-code divergence!
    triad_code_only = scan_triad_gaps(model_all_sources, dataset_all_sources, eval_all_sources)
    print(
        f"  [triad-full] docs={triad_full['vertex_doc_counts']}, closure={triad_full['triad_closure_pct']}%, "
        f"untested_voids={len(triad_full['untested_capability_voids'])}, "
        f"sat_share={triad_full['saturation_exposure']['saturation_share_pct']}%",
        flush=True,
    )
    print(
        f"  [triad-code] docs={triad_code_only['vertex_doc_counts']}, closure={triad_code_only['triad_closure_pct']}%, "
        f"untested_voids={len(triad_code_only['untested_capability_voids'])}, "
        f"sat_share={triad_code_only['saturation_exposure']['saturation_share_pct']}%",
        flush=True,
    )

    # ------------------------------------------------------------------
    # Experiment E: Eidophone Spectral Audit (OLMo, dolma, lm-evaluation-harness + bonus)
    # ------------------------------------------------------------------
    print("[E] Running Eidophone Spectral Audit + Open-Triad Hub Scan ...", flush=True)
    spectral_targets = [
        ("allenai_OLMo", "model", ["olmo", "hf_olmo", "inference", "evaluation", "scripts", "tests"], 1500),
        ("allenai_dolma", "dataset", ["python", "src", "tests"], 1500),
        ("EleutherAI_lm-evaluation-harness", "eval", ["lm_eval", "tests"], 1800),
        ("huggingface_datatrove", "dataset", ["src", "tests"], 1000),
        ("princeton-nlp_SWE-bench", "eval", ["swebench", "tests"], 1000),
        ("UKGovernmentBEIS_inspect_ai", "eval", ["src", "tests"], 1800),
    ]
    spectral_audits: dict[str, Any] = {}
    for slug, vtx, subdirs, max_f in spectral_targets:
        rec = next(r for r in repos_ok if r["slug"] == slug)
        root_p = Path(rec["local_path"])
        existing_subdirs = [s for s in subdirs if (root_p / s).exists()] or None
        sp = audit_triad_repo_spectral(
            root_p,
            slug=rec["repo"],
            vertex=vtx,
            include_subdirs=existing_subdirs,
            max_files=max_f,
            min_degree=4,
            max_open_triads=15,
        )
        spectral_audits[slug] = sp
        print(
            f"  [eidophone] {rec['repo']}: nodes={sp['nodes_count']}, tests={sp['test_nodes_count']}, "
            f"lcc={sp['lcc_size']}, fiedler={sp['fiedler_value']}, K*={sp['eigengap_k']}, "
            f"cycles={sp['rootless_cycles']['cycle_count']} ({sp['rootless_cycles']['cycle_nodes']} nodes), "
            f"open_triads={sp['open_triads_count']}",
            flush=True,
        )

    results = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "elapsed_s": round(time.monotonic() - t0, 2),
        "corpus_summary": manifest["summary"],
        "disjoint_invariants": disjoint_audit,
        "compression_experiment": {
            "per_repo": comp_by_repo,
            "arxiv_20_papers": comp_papers,
            "combined_slice": comp_combined,
        },
        "eval_grader_scars": eval_scars_by_repo,
        "lm_eval_yaml_saturation": yaml_saturation,
        "dataset_pipeline_scars": dataset_scars_by_repo,
        "triad_alignment_full": triad_full,
        "triad_alignment_code_only": triad_code_only,
        "eidophone_spectral_audits": spectral_audits,
    }

    out_path = CORPUS_ROOT / "audit_results.json"
    out_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"[done] Wrote {out_path} in {results['elapsed_s']}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
