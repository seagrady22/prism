"""Tests for Prism Cross-Corpus Prime-Field Autocomplete & Gut-Feeling Intuit Line-Drawing."""
from __future__ import annotations

from pathlib import Path

from prism.autocomplete import (
    BLIND_EXCLUDE_NAMES,
    autocomplete_repo,
    build_oss_prime_field,
    compute_repo_fingerprint,
)
from prism.skeleton import extract_skeleton


def test_mjs_and_cjs_routing_works_natively() -> None:
    src = (
        "import { readFileSync } from 'node:fs';\n\n"
        "export function reconcileLedger(entries) {\n"
        "  return entries.reduce((acc, row) => acc + row.amount, 0);\n"
        "}\n"
    )
    evs = extract_skeleton(src, "core/reconcile.mjs")
    ids = [e.event_id for e in evs]
    assert "core/reconcile.mjs::reconcileLedger" in ids


def test_prime_field_and_blind_autocomplete_detects_missing_peer_primes(tmp_path: Path) -> None:
    # Synthetic OSS Prime Field of 4 mature peers that all share negative_cache & deadline_cancellation
    peer_src = (
        "def lookup_symbol(key):\n"
        "    if negative_cache_hit(key): return None\n"
        "    if deadline_expired() or cancel_token.is_set(): raise TimeoutError()\n"
        "    if not validate_schema(key): raise ValueError()\n"
        "    record_negative_cache(key)\n"
        "    return fetch_row(key)\n"
    ) * 40
    prime_field = build_oss_prime_field(
        [
            (f"peer_{i}", "systems", {f"src/core_{i}.py": peer_src})
            for i in range(4)
        ]
    )
    assert prime_field["repo_count"] == 4
    assert prime_field["capability_prevalence"]["negative_cache"]["pct"] == 100.0
    assert prime_field["capability_prevalence"]["deadline_cancellation"]["pct"] == 100.0

    # Target repo with a real BACKLOG.md that MUST be ignored during blind scan!
    repo = tmp_path / "target_app"
    repo.mkdir()
    (repo / "BACKLOG.md").write_text("# Secret backlog: add negative_cache and deadline_cancellation!\n", encoding="utf-8")
    (repo / "BOARD.md").write_text("# Secret board\n", encoding="utf-8")
    (repo / "app.py").write_text(
        "def fetch_row(key):\n    assert key\n    return {'k': key}\n\n"
        "def handle_request(key):\n    if not key: raise ValueError('bad')\n    return fetch_row(key)\n\n"
        "def run_batch(keys):\n    return [handle_request(k) for k in keys]\n",
        encoding="utf-8",
    )

    res = autocomplete_repo("target_app", repo, prime_field, top_k_peers=4, peer_support_threshold=0.75)
    assert res["blind_files_scanned"] == 1  # BACKLOG.md & BOARD.md excluded!
    missing_caps = {d["capability"] for d in res["capability_deficits"]}
    assert "negative_cache" in missing_caps
    assert "deadline_cancellation" in missing_caps
    assert len(res["intuit_lines"]) >= 2
