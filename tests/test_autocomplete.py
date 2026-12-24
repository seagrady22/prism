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

    res = autocomplete_repo(
        "target_app",
        repo,
        prime_field,
        top_k_peers=4,
        peer_support_threshold=0.75,
        include_legacy_cap_lines=True,
    )
    assert res["blind_files_scanned"] == 1  # BACKLOG.md & BOARD.md excluded!
    missing_caps = {d["capability"] for d in res["capability_deficits"]}
    assert "negative_cache" in missing_caps
    assert "deadline_cancellation" in missing_caps
    assert len(res["intuit_lines"]) >= 2


def test_2stage_structural_scar_scanners_detect_real_scars_without_homonym_noise(tmp_path: Path) -> None:
    repo = tmp_path / "scar_app"
    repo.mkdir()
    (repo / "settle.py").write_text(
        "# TODO: decide whether settlement rollback notifies counterparty\n"
        "def record_settlement(db, offer_id, ref):\n"
        "    db.insert_offer_event(offer_id, 'PENDING')\n"
        "    db.update_offer(offer_id, 'SETTLED')\n"
        "    db.insert_settlement(offer_id, ref)\n"
        "    return True\n",
        encoding="utf-8",
    )
    (repo / "policy.mjs").write_text(
        "const FORBIDDEN_SIBLINGS = new Set(['private_sibling']);\n"
        "const RX = /github\\.com\\/acme\\/private-app(\\.git)?$/;\n"
        "export function check(req) {\n"
        "  req.on('data', (c) => { if (c.length > 64000) reject(new Error('payload too large')); });\n"
        "}\n",
        encoding="utf-8",
    )
    res = autocomplete_repo("scar_app", repo, {"repos": []}, include_legacy_cap_lines=False)
    assert res["architecture"] == "2-stage-structural-v2"
    scar_types = {s["scar_type"] for s in res["stage1_scars"]}
    assert "non_atomic_multi_write" in scar_types
    assert "deny_list_without_allow_list" in scar_types
    assert "anchored_remote_trailing_slash" in scar_types
    assert "unhalted_oversize_stream" in scar_types
    assert "open_decision" in scar_types
    assert res["py_to_cpp_primes"] is not None


def test_scanner_fp_hardening_ui_updates_tx_ctx_and_scalar_blocked_constants() -> None:
    """Regression test for multi-repo OSS false positives observed across inspect_ai, langgraph, pydantic-ai, litellm."""
    from prism.autocomplete import scan_non_atomic_writes, scan_policy_scars
    from prism.skeleton import extract_skeleton

    sources = {
        # 1. Textual/UI display update_* calls are NOT DB writes (inspect_ai FP)
        "ui/display.py": (
            "class TaskScreen:\n"
            "    def update_display(self):\n"
            "        self.update_title()\n"
            "        self.update_tasks()\n"
            "        self.update_samples()\n"
            "        self.update_footer()\n"
        ),
        # 2. SQLite/psycopg `with self._conn:` and `connection.commit()` ARE transaction boundaries (langgraph/pydantic-ai FP)
        "store/sqlite_saver.py": (
            "class SqliteSaver:\n"
            "    def delete_thread(self, tid):\n"
            "        with self._conn:\n"
            "            self._conn.execute('DELETE FROM checkpoints WHERE thread_id = ?', (tid,))\n"
            "            self._conn.execute('DELETE FROM writes WHERE thread_id = ?', (tid,))\n"
            "    def set_items(self, rows):\n"
            "        conn = self._connect()\n"
            "        conn.execute('DELETE FROM items WHERE session = ?', ('s',))\n"
            "        conn.executemany('INSERT INTO items VALUES (?)', rows)\n"
            "        conn.commit()\n"
            "    def save_tx(self, rows):\n"
            "        with self.transaction() as db:\n"
            "            db.execute('DELETE FROM items WHERE id = 1')\n"
            "            db.execute('INSERT INTO items VALUES (?)', rows)\n"
        ),
        # 3. Scalar JSON/string error constants named BLOCKED_* are NOT deny-lists (litellm/pydantic-ai FP)
        "proxy/guardrails.py": (
            "import json\n"
            "BLOCKED_TOOL_OUTPUT = json.dumps({'error': 'Tool output blocked by content policy'})\n"
            "BLOCKED_CALL_ARGS = 'blocked'\n"
        ),
    }
    events = {p: extract_skeleton(s, p) for p, s in sources.items()}
    assert scan_non_atomic_writes(sources, events) == []
    assert scan_policy_scars(sources) == []


def test_scanner_fp_hardening_run_transaction_on_commit_and_ml_config_updates() -> None:
    """Regression test for multi-repo OSS false positives across GameSentenceMiner, AudioMuse-AI, FastVideo, sglang-omni, LoongForge."""
    from prism.autocomplete import scan_non_atomic_writes
    from prism.skeleton import extract_skeleton

    sources = {
        # 1. `db.run_transaction(apply)` wraps multi-statement SQLite mutations (GameSentenceMiner FP)
        "sync/store.py": (
            "class RelayStore:\n"
            "    def accept(self, rows):\n"
            "        def apply(conn):\n"
            "            conn.execute('DELETE FROM items WHERE id = 1')\n"
            "            conn.execute('INSERT INTO items VALUES (?)', rows)\n"
            "        return self.db.run_transaction(apply)\n"
        ),
        # 2. PostgreSQL `ON COMMIT DROP` temp tables are transaction-scoped (AudioMuse-AI FP)
        "tasks/merge.py": (
            "def _merge_duplicate_rows(cur):\n"
            "    cur.execute('CREATE TEMP TABLE dup_map (old_id TEXT) ON COMMIT DROP')\n"
            "    cur.execute('DELETE FROM track_map WHERE item_id IN (SELECT old_id FROM dup_map)')\n"
            "    cur.execute('INSERT INTO track_map VALUES (1)')\n"
        ),
        # 3. Non-DB ML/config/UI update_* calls (FastVideo, sglang-omni, LoongForge, modal-client FPs)
        "engine/runner.py": (
            "class Runner:\n"
            "    def configure(self):\n"
            "        self.update_config()\n"
            "        self.update_pipeline_config()\n"
            "        self.update_running_batch()\n"
            "        self.update_teacher_ema()\n"
            "        self.update_autoscaler()\n"
        ),
    }
    events = {p: extract_skeleton(s, p) for p, s in sources.items()}
    assert scan_non_atomic_writes(sources, events) == []

    # True positive guard: genuine unguarded multi-write DB mutation must still be flagged
    tp_src = {
        "billing/ledger.py": (
            "def transfer(cur, src, dst, amt):\n"
            "    cur.execute('UPDATE accounts SET balance = balance - ? WHERE id = ?', (amt, src))\n"
            "    cur.execute('INSERT INTO transfers VALUES (?, ?, ?)', (src, dst, amt))\n"
        )
    }
    tp_events = {p: extract_skeleton(s, p) for p, s in tp_src.items()}
    tp_findings = scan_non_atomic_writes(tp_src, tp_events)
    assert len(tp_findings) == 1
    assert tp_findings[0]["scar_type"] == "non_atomic_multi_write"


def test_policy_and_open_decision_scanners_skip_unit_and_integration_tests() -> None:
    """`infer_se_band` returns UNIT/INTEGRATION (not TEST), so test fixtures must be skipped cleanly."""
    from prism.autocomplete import scan_open_decisions, scan_policy_scars

    test_only = {
        "tests/test_security_fixture.py": (
            "# TODO: synthetic fixture\n"
            "FORBIDDEN_SIBLINGS = {'evil'}\n"
            "def f(req):\n"
            "    req.on('data', lambda c: reject(Error('too large')))\n"
        ),
        "tests/integration/test_smoke.py": (
            "# FIXME: smoke fixture\n"
            "BLOCKED_HOSTS = ['127.0.0.1']\n"
        ),
    }
    assert scan_policy_scars(test_only) == []
    assert scan_open_decisions(test_only) == []


def test_non_atomic_write_calibration_excludes_pymupdf_draws_and_classifies_unlink_db_commit() -> None:
    """Bug 2e: PyMuPDF `insert_text`/doc draws return 0 scars; file-unlink + DB-commit stays classified."""
    from prism.autocomplete import scan_non_atomic_writes
    from prism.skeleton import extract_skeleton

    sources = {
        "pdf/builder.py": (
            "def render_invoice_pdf(doc, page, rect, lines):\n"
            "    page.insert_text((72, 72), 'INVOICE')\n"
            "    page.insert_textbox(rect, '\\n'.join(lines))\n"
            "    doc.insert_page(0)\n"
            "    return doc\n"
        ),
        "api/routers/payroll_cleanup.py": (
            "def upload_staged(staged, session):\n"
            "    staged.unlink(missing_ok=True)\n"
            "    session.commit()\n"
            "def delete_sgh(p, session):\n"
            "    p.unlink()\n"
            "    session.commit()\n"
        ),
    }
    events = {p: extract_skeleton(s, p) for p, s in sources.items()}
    findings = scan_non_atomic_writes(sources, events)
    assert len(findings) == 1
    assert findings[0]["file"] == "api/routers/payroll_cleanup.py"
    assert "delete_sgh" in findings[0]["event_id"]
    assert findings[0]["classification"] == "cross_store_unlink_db_commit"



