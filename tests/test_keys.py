"""Unit tests for Multi-Key Prism Transposition: Process/Contract Key & Ledger/Ops Key."""
from __future__ import annotations

import json
from pathlib import Path

from prism.keys import (
    extract_ledger_skeleton,
    extract_process_skeleton,
    is_process_or_contract_doc,
)
from prism.mcp_server import PrismMCPServer


def test_process_key_extracts_rules_defers_scars_and_supports_seat_ducking(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    scar_pad = (
        "On 2026-08-24 two sessions collided in the main checkout and had to recover uncommitted edits. "
        "That afternoon we documented every detail of the recovery so future sessions remember why.\n"
    ) * 4
    agents_md = (
        "# Working Agreement\n\n"
        "## 1. Every agent that changes a file\n\n"
        f"**Get your own worktree.** Always run `bin/agent-worktree.sh new <name>` before editing. {scar_pad}\n"
        f"**Claim it before you type.** Put an in-flight entry in `docs/BACKLOG.md` before your first code change. {scar_pad}\n"
        f"**One home per concept.** Never copy a rule or parser into a second module; import the first. {scar_pad}\n"
        f"**Run against real data.** Always run against real inputs before trusting synthetic unit fixtures. {scar_pad}\n\n"
        "## 2. Deploys and deletes\n\n"
        f"**Maintainer sign-off for deletes.** Never delete shared rows, cloud archives, or object buckets without explicit OK. {scar_pad}\n"
        f"**Stage Fly secrets carefully.** Run `fly secrets list` before setting any production secret. {scar_pad}\n"
    )
    p = repo / "AGENTS.md"
    p.write_text(agents_md, encoding="utf-8")

    assert is_process_or_contract_doc(agents_md, "AGENTS.md") is True
    evs = extract_process_skeleton(agents_md, "AGENTS.md")
    rule_evs = [e for e in evs if "::rule." in e.event_id]
    assert len(rule_evs) == 6
    assert all(e.band == "PROCESS" for e in rule_evs)

    srv = PrismMCPServer(allowed_roots=[str(repo)])
    # Default Process-Key skeleton compresses narrative scars while keeping all 6 rule invariants + tools visible
    sk = srv.tool_prism_skeleton({"paths": ["AGENTS.md"]})
    assert sk["ok"] is True
    assert sk["compression_ratio"] > 2.5
    assert "bin/agent-worktree.sh new <name>" in sk["skeleton"]
    assert "fly secrets list" in sk["skeleton"]
    assert "On 2026-08-24 two sessions collided" not in sk["skeleton"]

    # Task-scoped query hydrates the matching rule [full] (including its scar) while ducking others
    sk_task = srv.tool_prism_skeleton({"paths": ["AGENTS.md"], "task": "fly secrets production deploy"})
    assert sk_task["ok"] is True
    assert "## AGENTS.md" in sk_task["skeleton"]
    assert "[PROCESS:full] ::rule.stage-fly-secrets-carefully" in sk_task["skeleton"]
    assert "On 2026-08-24 two sessions collided" in sk_task["skeleton"]

    # Exact byte-lossless hydration of a single rule by short name
    hyd = srv.tool_prism_hydrate({"path": "AGENTS.md", "event_ids": ["rule.get-your-own-worktree"]})
    assert hyd["ok"] is True and len(hyd["spans"]) == 1
    assert "bin/agent-worktree.sh new <name>" in hyd["spans"][0]["source"]
    assert "On 2026-08-24" in hyd["spans"][0]["source"]


def test_contract_key_classifies_commercial_clauses_in_contract_band(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "contracts").mkdir(parents=True)
    recital = "Whereas the parties hereby acknowledge prior commercial correspondence and recitals. " * 12
    contract_md = (
        "# Subcontractor Master Service Agreement\n\n"
        f"Section 1.1 Scope of Work. Subcontractor SHALL perform grading per drawings. {recital}\n\n"
        f"Section 2.1 Payment Terms. Contractor SHALL pay undisputed invoices within 30 days. {recital}\n\n"
        f"Section 3.1 Index Escalation Clause. Price SHALL adjust when benchmark index exceeds baseline by 10%. {recital}\n\n"
        f"Section 4.1 Indemnification. Subcontractor SHALL indemnify Contractor against third-party claims. {recital}\n\n"
        f"Section 5.1 Termination. Either party MUST give 14 days written notice before termination. {recital}\n"
    )
    p = repo / "contracts" / "service_msa.md"
    p.write_text(contract_md, encoding="utf-8")

    evs = extract_process_skeleton(contract_md, "contracts/service_msa.md")
    rules = [e for e in evs if "::rule." in e.event_id]
    assert len(rules) == 5
    assert all(e.band == "CONTRACT" for e in rules)
    assert any("Index Escalation" in r.signature for r in rules)


def test_ledger_key_jsonl_preserves_anomalies_and_compresses_balanced_fiber(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "ledger").mkdir(parents=True)
    rows: list[dict[str, object]] = []
    # 120 routine balanced AP rows + 4 distinct anomaly types (duplicate, unbalanced, outlier, error status)
    for i in range(1, 121):
        rows.append(
            {
                "date": f"2026-11-{(i % 28) + 1:02d}",
                "vendor": f"Aggregate Co {i % 7}",
                "invoice_no": f"INV-{1000 + i}",
                "job": f"20{i % 5:02d}",
                "debit": 1250.00 + (i % 10) * 15.0,
                "credit": 1250.00 + (i % 10) * 15.0,
                "amount": 1250.00 + (i % 10) * 15.0,
                "status": "paid",
            }
        )
    # Inject 4 anomalies at distinct positions
    rows.insert(20, {**rows[5], "status": "open"})  # exact duplicate vendor+invoice_no!
    rows.insert(55, {"date": "2026-11-12", "vendor": "Northwind Freight", "invoice_no": "8820", "job": "J-405", "debit": 18400.00, "credit": 1400.00, "amount": 18400.00, "status": "open"})  # unbalanced + outlier!
    rows.insert(90, {"date": "2026-11-18", "vendor": "Summit Materials", "invoice_no": "9910", "job": "", "debit": 480.0, "credit": 480.0, "amount": 480.0, "status": "disputed"})  # missing job + disputed!
    rows.insert(110, {"date": "2026-11-22", "vendor": "Utility Co", "invoice_no": "U-88", "job": "J-401", "debit": -320.0, "credit": -320.0, "amount": -320.0, "status": "paid"})  # negative reversal!

    jsonl_path = repo / "ledger" / "ap_reconcile.jsonl"
    jsonl_path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    evs = extract_ledger_skeleton(jsonl_path.read_text(encoding="utf-8"), "ledger/ap_reconcile.jsonl")
    anomalies = [e for e in evs if "::anomaly." in e.event_id]
    balanced = [e for e in evs if "::balanced." in e.event_id]
    assert len(anomalies) == 5  # original + duplicate (2) + Northwind (1) + Summit (1) + Utility negative (1)
    assert len(balanced) >= 4
    assert any("UNBALANCED" in a.signature and "OUTLIER" in a.signature for a in anomalies)
    assert any("DUPLICATE" in a.signature for a in anomalies)
    assert any("MISSING(job)" in a.signature and "STATUS=disputed" in a.signature for a in anomalies)
    assert any("NEGATIVE" in a.signature for a in anomalies)

    srv = PrismMCPServer(allowed_roots=[str(repo)])
    sk = srv.tool_prism_skeleton({"paths": ["ledger/ap_reconcile.jsonl"]})
    assert sk["ok"] is True
    assert sk["compression_ratio"] >= 4.0
    assert "# LEDGER CONSERVATION:" in sk["skeleton"]
    assert "NET_IMBALANCE=+17,000.00" in sk["skeleton"]
    assert "Northwind Freight" in sk["skeleton"]
    assert "[BALANCED]" in sk["skeleton"]

    # Lossless hydration of a balanced chunk still returns exact raw JSONL rows
    first_bal = balanced[0].event_id
    hyd = srv.tool_prism_hydrate({"path": "ledger/ap_reconcile.jsonl", "event_ids": [first_bal]})
    assert hyd["ok"] is True and '"Aggregate Co' in hyd["spans"][0]["source"]


def test_ledger_key_plain_text_double_entry_and_json_array(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    lines = []
    for i in range(1, 31):
        lines.append(
            f"2026-11-{i:02d} * Routine Cloud #{i}\n"
            f"    Expenses:Compute           $450.00\n"
            f"    Assets:Checking           $-450.00\n"
        )
    lines.append(
        "2026-11-30 ! Broken Double Entry\n"
        "    Expenses:Shipping         $1200.00\n"
        "    Assets:Checking           $-900.00\n"
    )
    ledger_p = repo / "books.ledger"
    ledger_p.write_text("\n".join(lines), encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(repo)])
    sk = srv.tool_prism_skeleton({"paths": ["books.ledger"]})
    assert sk["ok"] is True
    assert "anomaly.UNBALANCED" in sk["skeleton"]
    assert "NET_IMBALANCE=+300.00" in sk["skeleton"]
    assert "Broken Double Entry" in sk["skeleton"]
    assert "[BALANCED] 30 routine rows" in sk["skeleton"]
    assert sk["compression_ratio"] >= 2.0

    # Even with a task query matching `ledger conservation balance` in BOTH single-file and multi-file
    # sidechain/focus mode, synthetic const summary stays a stub (never overwritten by raw line 1)!
    sk_task = srv.tool_prism_skeleton({"paths": ["books.ledger"], "task": "check ledger conservation balance"})
    assert sk_task["ok"] is True
    assert "NET_IMBALANCE=+300.00" in sk_task["skeleton"]
    assert "# LEDGER CONSERVATION:" in sk_task["skeleton"]
    assert "[BALANCED] 30 routine rows" in sk_task["skeleton"]

    (repo / "notes.py").write_text("def reconcile():\n    return 'ok'\n", encoding="utf-8")
    sk_multi = srv.tool_prism_skeleton({
        "paths": ["books.ledger", "notes.py"],
        "task": "check ledger conservation balance",
    })
    assert sk_multi["ok"] is True
    assert "NET_IMBALANCE=+300.00" in sk_multi["skeleton"]
    assert "# LEDGER CONSERVATION:" in sk_multi["skeleton"]

    # Wrapper JSON object with `invoices` array
    arr_p = repo / "invoices.json"
    arr = [{"vendor": "V1", "invoice_no": f"I{i}", "amount": 100.0, "status": "paid"} for i in range(25)]
    arr.append({"vendor": "V1", "invoice_no": "I3", "amount": 9500.0, "status": "failed"})
    arr_p.write_text(json.dumps({"invoices": arr}, indent=2), encoding="utf-8")
    sk_json = srv.tool_prism_skeleton({"paths": ["invoices.json"]})
    assert sk_json["ok"] is True
    assert "anomaly.DUPLICATE" in sk_json["skeleton"]
    assert "OUTLIER" in sk_json["skeleton"] or "STATUS" in sk_json["skeleton"]
    assert "[BALANCED]" in sk_json["skeleton"]


def test_ledger_key_beancount_wide_padding_linear_time_no_redos() -> None:
    """Wave 121 real-OSS heal (fava_beancount): wide-padded Beancount lines with trailing currency must not backtrack."""
    import time

    rows = []
    for i in range(1, 201):
        rows.append(
            f'2026-01-{(i % 28) + 1:02d} * "Coffee Shop #{i}"\n'
            f"  Expenses:Food:Restaurant{' ' * 60}39.17 USD\n"
            f"  Assets:US:BofA:Checking{' ' * 61}-39.17 USD\n"
        )
    src = "\n".join(rows)
    t0 = time.monotonic()
    evs = extract_ledger_skeleton(src, "books.beancount")
    dt = time.monotonic() - t0
    assert dt < 0.5, f"Beancount ledger parse took {dt:.3f}s (expected <0.5s)"
    assert evs and any("BALANCED" in e.signature for e in evs)

