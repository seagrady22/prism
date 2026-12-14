"""Tests for Prism's Whitepaper / Research Paper Language Extractor (`prism.lang_whitepaper`)."""
from __future__ import annotations

from pathlib import Path

from prism.lang_whitepaper import (
    analyze_whitepaper_corpus,
    extract_bibtex_skeleton,
    extract_latex_skeleton,
    extract_whitepaper_skeleton,
    infer_whitepaper_band,
)
from prism.skeleton import extract_skeleton


def _assert_disjoint_valid(events, total_lines: int) -> None:
    assert events, "expected at least one skeleton event"
    prev_end = 0
    for ev in events:
        assert 1 <= ev.start_line <= ev.end_line <= total_lines
        assert ev.start_line > prev_end, f"overlap: {ev.start_line} <= {prev_end}"
        assert ev.signature.strip()
        prev_end = ev.end_line


def test_latex_whitepaper_extraction_and_12_band_mapping() -> None:
    tex = r"""\documentclass{article}
\usepackage{amsmath}
\title{Offering: Deterministic Zero-Gas Smart Contracts}
\begin{document}
\begin{abstract}
A local-first deterministic barter protocol with zero gas fees.
\end{abstract}
\section{Introduction}
Smart contracts today require global VM consensus.
\begin{definition}[Inventory]
\label{def:inventory}
An inventory is an Ed25519 keypair holding physical and digital assets.
\end{definition}
\begin{theorem}[No Double-Settlement]
\label{thm:safety}
Atomic CAS revision guards prevent concurrent settlement.
\end{theorem}
\begin{proof}
Follows directly from SQLite BEGIN IMMEDIATE serialization.
\end{proof}
\begin{algorithm}[Deterministic State Machine]
ACCEPT, MFD, CO, NEHNEH, EXPIRE.
\end{algorithm}
\section{Empirical Benchmarks}
Binary size is 310 KB stripped.
\section{References}
[1] Nakamoto 2008.
\end{document}
"""
    evs = extract_skeleton(tex, "paper.tex")
    _assert_disjoint_valid(evs, len(tex.splitlines()))

    bands = {ev.event_id.split("::", 1)[1].split("@")[0]: ev.band for ev in evs}
    assert bands["preamble"] == "DEVOPS"
    assert bands["title"] == "DOMAIN"
    assert bands["abstract.a_local_first_deterministic_barter_protocol_with"] == "DOMAIN" or any(
        ev.kind == "doc" and ev.band == "DOMAIN" for ev in evs
    )
    assert any(ev.band == "TYPES" and "definition" in ev.event_id for ev in evs)
    assert any(ev.band == "MODEL" and "theorem" in ev.event_id for ev in evs)
    assert any(ev.band == "UNIT" and "proof" in ev.event_id for ev in evs)
    assert any(ev.band == "CONTROLLER" and "algorithm" in ev.event_id for ev in evs)
    assert any(ev.band == "INTEGRATION" and "empirical_benchmarks" in ev.event_id for ev in evs)
    assert any(ev.band == "DEVOPS" and "references" in ev.event_id for ev in evs)


def test_pdf_text_whitepaper_extraction_and_disjoint_spans() -> None:
    pdf_txt = """Offering: Deterministic Peer-to-Peer Resource Exchange
Sean Grady

Abstract
Offering is not a marketplace and not a cryptocurrency.

--- PAGE 1 ---

1. Introduction
Traditional chains enforce gas fees and global virtual machines.

2. Formal Model
Definition 1 (Offering Stub): A typed JSON barter contract.

Theorem 1 (Monotonic Revisions): Every valid transition strictly increases revision.
Proof: Trivial by induction on transition rules.

3. Security Analysis
Attack 1 (Stale Replay): Rejected via expectedRevision CAS.

4. Evaluation
Benchmarks show 0.28s full suite execution.

References
[1] S. Nakamoto, Bitcoin, 2008.
"""
    evs = extract_skeleton(pdf_txt, "offering.wp.txt")
    _assert_disjoint_valid(evs, len(pdf_txt.splitlines()))
    bands_present = {ev.band for ev in evs}
    assert {"DOMAIN", "TYPES", "MODEL", "UNIT", "INTEGRATION", "DEVOPS"}.issubset(bands_present)


def test_bibtex_extraction() -> None:
    bib = """@misc{nakamoto2008bitcoin,
  title = {Bitcoin: A Peer-to-Peer Electronic Cash System},
  author = {Satoshi Nakamoto},
  year = {2008}
}

@inproceedings{castro1999pbft,
  title = {Practical Byzantine Fault Tolerance},
  author = {Miguel Castro and Barbara Liskov},
  year = {1999}
}
"""
    evs = extract_bibtex_skeleton(bib, "refs.bib")
    _assert_disjoint_valid(evs, len(bib.splitlines()))
    assert len(evs) == 2
    assert all(ev.band == "DEVOPS" for ev in evs)
    assert "Bitcoin" in evs[0].signature


def test_corpus_analyzer_detects_crypto_primes_and_gaps(tmp_path: Path) -> None:
    p1 = tmp_path / "bitcoin.wp.txt"
    p1.write_text(
        "Bitcoin\n\nAbstract\nProof-of-work consensus using SHA-256 and transaction fee incentives.\n\n"
        "1. Security Analysis\nDouble-spend attack probability.\n",
        encoding="utf-8",
    )
    p2 = tmp_path / "offering.md"
    p2.write_text(
        "# Offering\n\n## Architecture\nNo-chat Missing Field Decline (MFD) with zero-PII tax-year CSV "
        "bookkeeping, Ed25519 signatures, and virtual SKU filtering on clearing price.\n",
        encoding="utf-8",
    )
    report = analyze_whitepaper_corpus([p1, p2])
    assert report["papers_parsed"] == 2
    assert report["concept_primes"]["consensus_bft_pow_pos"]["papers"] == 1
    assert report["concept_primes"]["no_chat_structured_mfd"]["papers"] == 1
    assert report["concept_primes"]["physical_retail_clearing_oracle"]["papers"] == 1
    assert report["overall_compression_ratio"] > 0.0
    assert report["total_events"] >= 4


def test_infer_whitepaper_band_rules() -> None:
    assert infer_whitepaper_band("heading", "3.2 Threat Model & MEV Attacks") == "UNIT"
    assert infer_whitepaper_band("heading", "ERC-721 Non-Fungible Token Specification") == "CONTRACT"
    assert infer_whitepaper_band("heading", "4. Throughput and Latency Benchmarks") == "INTEGRATION"
    assert infer_whitepaper_band("theorem", "Liveness") == "MODEL"
