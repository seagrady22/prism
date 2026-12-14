#!/usr/bin/env python3
"""Pull open-access LLM, Dataset Pipeline, and Eval Harness repos + arXiv technical reports.

Stores downloaded artifacts OUTSIDE git (default: `$PRISM_LLM_CORPUS` or `~/llm_prism_corpus/`)
with a reproducible `manifest.json`. Strictly pulls unauthenticated public repos/papers and skips any
gated, unreachable, or anti-bot origin cleanly.

Optional dependency: `pypdf` (for PDF -> `.wp.txt` text extraction). Zero impact on `prism/` core.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Any

DEFAULT_OUT_DIR = Path(os.environ.get("PRISM_LLM_CORPUS", str(Path.home() / "llm_prism_corpus")))

REPOS: tuple[tuple[str, str, str], ...] = (
    # (vertex, slug, github_repo)
    # --- Vertex 1: Open LLM Architectures & Training Stacks ---
    ("model", "allenai_OLMo", "allenai/OLMo"),
    ("model", "deepseek_DeepSeek-V3", "deepseek-ai/DeepSeek-V3"),
    ("model", "deepseek_DeepSeek-R1", "deepseek-ai/DeepSeek-R1"),
    ("model", "QwenLM_Qwen2.5", "QwenLM/Qwen2.5"),
    ("model", "QwenLM_Qwen3", "QwenLM/Qwen3"),
    ("model", "meta-llama_llama-models", "meta-llama/llama-models"),
    ("model", "google-deepmind_gemma", "google-deepmind/gemma"),
    ("model", "mistralai_mistral-inference", "mistralai/mistral-inference"),
    ("model", "karpathy_llm.c", "karpathy/llm.c"),
    ("model", "ggml-org_llama.cpp", "ggml-org/llama.cpp"),
    # --- Vertex 2: Open Training Set Pipelines & Dataset Cards ---
    ("dataset", "allenai_dolma", "allenai/dolma"),
    ("dataset", "huggingface_datatrove", "huggingface/datatrove"),
    ("dataset", "togethercomputer_RedPajama-Data", "togethercomputer/RedPajama-Data"),
    ("dataset", "EleutherAI_the-pile", "EleutherAI/the-pile"),
    ("dataset", "bigcode-project_starcoder2", "bigcode-project/starcoder2"),
    # --- Vertex 3: Canonical Eval Harnesses & Test Suites ---
    ("eval", "EleutherAI_lm-evaluation-harness", "EleutherAI/lm-evaluation-harness"),
    ("eval", "openai_simple-evals", "openai/simple-evals"),
    ("eval", "princeton-nlp_SWE-bench", "princeton-nlp/SWE-bench"),
    ("eval", "LiveCodeBench_LiveCodeBench", "LiveCodeBench/LiveCodeBench"),
    ("eval", "UKGovernmentBEIS_inspect_ai", "UKGovernmentBEIS/inspect_ai"),
    ("eval", "evalplus_evalplus", "evalplus/evalplus"),
)

ARXIV_PAPERS: tuple[tuple[str, str, str, str], ...] = (
    # (vertex, slug, arxiv_id, title)
    ("model", "olmo_2024", "2402.00838", "OLMo: Accelerating the Science of Language Models"),
    ("model", "olmo2_2025", "2501.00656", "2 OLMo 2 Furious"),
    ("model", "deepseek_v3_2024", "2412.19437", "DeepSeek-V3 Technical Report"),
    ("model", "deepseek_r1_2025", "2501.12948", "DeepSeek-R1 Technical Report"),
    ("model", "qwen25_2024", "2412.15115", "Qwen2.5 Technical Report"),
    ("model", "qwen3_2025", "2505.09388", "Qwen3 Technical Report"),
    ("model", "llama3_2024", "2407.21783", "The Llama 3 Herd of Models"),
    ("model", "gemma2_2024", "2408.00118", "Gemma 2 Technical Report"),
    ("model", "gemma3_2025", "2503.19786", "Gemma 3 Technical Report"),
    ("model", "mistral7b_2023", "2310.06825", "Mistral 7B"),
    ("model", "mixtral_2024", "2401.04088", "Mixtral of Experts"),
    ("model", "chinchilla_2022", "2203.15556", "Training Compute-Optimal Large Language Models"),
    ("dataset", "dolma_2024", "2402.00159", "Dolma: an Open Corpus of Three Trillion Tokens"),
    ("dataset", "fineweb_2024", "2406.17557", "The FineWeb Datasets: Decanting the Web"),
    ("dataset", "the_pile_2020", "2101.00027", "The Pile: An 800GB Dataset of Diverse Text"),
    ("dataset", "starcoder2_stackv2_2024", "2402.19173", "StarCoder 2 and The Stack v2"),
    ("dataset", "redpajama_2024", "2411.12372", "RedPajama: an Open Dataset for Training LLMs"),
    ("eval", "swebench_2023", "2310.06770", "SWE-bench: Can Language Models Resolve Real-World GitHub Issues?"),
    ("eval", "livecodebench_2024", "2403.07974", "LiveCodeBench: Holistic and Contamination Free Evaluation"),
    ("eval", "evalplus_2023", "2305.01210", "EvalPlus: Rigorous Evaluation of LLMs for Code Generation"),
)

_COUNT_EXTS = {
    ".py", ".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".cu", ".cuh",
    ".rs", ".go", ".ts", ".tsx", ".js", ".md", ".yaml", ".yml", ".json", ".sh", ".tex",
}


def _repo_stats(repo_dir: Path) -> dict[str, Any]:
    ext_counts: dict[str, int] = {}
    total_files = 0
    total_bytes = 0
    for fp in repo_dir.rglob("*"):
        if not fp.is_file() or fp.is_symlink():
            continue
        if ".git" in fp.parts:
            continue
        total_files += 1
        try:
            total_bytes += fp.stat().st_size
        except OSError:
            pass
        ext = fp.suffix.lower()
        if ext in _COUNT_EXTS:
            ext_counts[ext] = ext_counts.get(ext, 0) + 1
    head_sha = ""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            timeout=10,
        )
        if proc.returncode == 0:
            head_sha = proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return {
        "head_sha": head_sha,
        "total_files": total_files,
        "total_bytes": total_bytes,
        "ext_counts": dict(sorted(ext_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
    }


def _clone_repo(out_dir: Path, vertex: str, slug: str, gh_repo: str, timeout_s: int = 180) -> dict[str, Any]:
    url = f"https://github.com/{gh_repo}.git"
    dest = out_dir / "repos" / vertex / slug
    dest.parent.mkdir(parents=True, exist_ok=True)
    rec: dict[str, Any] = {
        "vertex": vertex,
        "slug": slug,
        "repo": gh_repo,
        "url": url,
        "local_path": str(dest),
    }
    if (dest / ".git").exists():
        rec["status"] = "cached"
        rec.update(_repo_stats(dest))
        return rec

    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_ASKPASS"] = "true"
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            ["git", "clone", "--depth", "1", "--single-branch", url, str(dest)],
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
    except subprocess.TimeoutExpired:
        rec["status"] = "skipped_timeout"
        rec["error"] = f"clone exceeded {timeout_s}s"
        return rec
    except OSError as exc:
        rec["status"] = "skipped_os_error"
        rec["error"] = str(exc)
        return rec

    rec["elapsed_s"] = round(time.monotonic() - t0, 2)
    if proc.returncode != 0:
        rec["status"] = "skipped_unavailable"
        rec["error"] = (proc.stderr or proc.stdout).strip()[:240]
        return rec

    rec["status"] = "ok"
    rec.update(_repo_stats(dest))
    return rec


def _extract_pdf_to_wp_txt(pdf_path: Path, wp_path: Path) -> tuple[int, int, int]:
    from pypdf import PdfReader  # optional helper dependency (never imported in prism/)

    reader = PdfReader(str(pdf_path))
    chunks: list[str] = []
    for idx, page in enumerate(reader.pages, start=1):
        try:
            txt = page.extract_text() or ""
        except Exception:
            txt = ""
        chunks.append(f"\n--- PAGE {idx} ---\n{txt.strip()}\n")
    full = "\n".join(chunks).strip() + "\n"
    wp_path.write_text(full, encoding="utf-8")
    return len(reader.pages), len(full.splitlines()), len(full)


def _fetch_arxiv_paper(
    out_dir: Path,
    vertex: str,
    slug: str,
    arxiv_id: str,
    title: str,
    timeout_s: int = 60,
) -> dict[str, Any]:
    url = f"https://arxiv.org/pdf/{arxiv_id}.pdf"
    papers_dir = out_dir / "papers" / vertex
    papers_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = papers_dir / f"{slug}.pdf"
    wp_path = papers_dir / f"{slug}.wp.txt"
    rec: dict[str, Any] = {
        "vertex": vertex,
        "slug": slug,
        "arxiv_id": arxiv_id,
        "title": title,
        "url": url,
        "pdf_path": str(pdf_path),
        "wp_txt_path": str(wp_path),
    }

    if wp_path.exists() and wp_path.stat().st_size > 200:
        txt = wp_path.read_text(encoding="utf-8", errors="replace")
        rec["status"] = "cached"
        rec["pdf_bytes"] = pdf_path.stat().st_size if pdf_path.exists() else 0
        rec["wp_lines"] = len(txt.splitlines())
        rec["wp_chars"] = len(txt)
        return rec

    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Prism-LLM-Corpus-Research/1.0 (open-access arXiv fetch)"},
    )
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = resp.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        rec["status"] = "skipped_unavailable"
        rec["error"] = str(exc)[:240]
        return rec

    rec["elapsed_s"] = round(time.monotonic() - t0, 2)
    if not data.startswith(b"%PDF-"):
        rec["status"] = "skipped_non_pdf"
        rec["error"] = f"origin returned non-PDF response ({len(data)} bytes)"
        return rec

    pdf_path.write_bytes(data)
    rec["pdf_bytes"] = len(data)
    try:
        pages, lines, chars = _extract_pdf_to_wp_txt(pdf_path, wp_path)
        rec["status"] = "ok"
        rec["pages"] = pages
        rec["wp_lines"] = lines
        rec["wp_chars"] = chars
    except Exception as exc:
        rec["status"] = "pdf_only_extract_error"
        rec["error"] = str(exc)[:240]
    return rec


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fetch open LLM / Dataset / Eval corpus for Prism.")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--skip-repos", action="store_true")
    ap.add_argument("--skip-papers", action="store_true")
    args = ap.parse_args(argv)

    out_dir: Path = args.out.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    repo_results: list[dict[str, Any]] = []
    if not args.skip_repos:
        print(f"[repos] fetching {len(REPOS)} open public repos into {out_dir / 'repos'} ...", flush=True)
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futs = {
                pool.submit(_clone_repo, out_dir, v, slug, gh): (v, slug)
                for v, slug, gh in REPOS
            }
            for fut in as_completed(futs):
                r = fut.result()
                repo_results.append(r)
                print(
                    f"  [repo:{r['vertex']}] {r['repo']} -> {r['status']} "
                    f"(files={r.get('total_files', 0)}, err={r.get('error', '')})",
                    flush=True,
                )
        order = {slug: i for i, (_, slug, _) in enumerate(REPOS)}
        repo_results.sort(key=lambda r: order.get(r["slug"], 999))

    paper_results: list[dict[str, Any]] = []
    if not args.skip_papers:
        print(f"[papers] fetching {len(ARXIV_PAPERS)} open arXiv PDFs -> .wp.txt ...", flush=True)
        for idx, (v, slug, aid, title) in enumerate(ARXIV_PAPERS):
            r = _fetch_arxiv_paper(out_dir, v, slug, aid, title)
            paper_results.append(r)
            print(
                f"  [paper:{r['vertex']}] {slug} ({aid}) -> {r['status']} "
                f"(pages={r.get('pages', '?')}, chars={r.get('wp_chars', 0)}, err={r.get('error', '')})",
                flush=True,
            )
            if r["status"] == "ok" and idx + 1 < len(ARXIV_PAPERS):
                time.sleep(0.5)

    manifest = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "corpus_root": str(out_dir),
        "summary": {
            "repos_requested": len(REPOS),
            "repos_ok": sum(1 for r in repo_results if r["status"] in ("ok", "cached")),
            "papers_requested": len(ARXIV_PAPERS),
            "papers_ok": sum(1 for r in paper_results if r["status"] in ("ok", "cached")),
            "by_vertex": {
                v: {
                    "repos": sum(1 for r in repo_results if r["vertex"] == v and r["status"] in ("ok", "cached")),
                    "papers": sum(1 for r in paper_results if r["vertex"] == v and r["status"] in ("ok", "cached")),
                }
                for v in ("model", "dataset", "eval")
            },
        },
        "repos": repo_results,
        "papers": paper_results,
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"[done] wrote {manifest_path}", flush=True)
    print(json.dumps(manifest["summary"], indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
