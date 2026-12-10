"""Unit tests for Prism Pre-LLM Token Skeleton, Multiband Compression, Sidechain Ducking & Span Hydration."""
from __future__ import annotations

from pathlib import Path
from prism.skeleton import (
    FrozenPrefixSession,
    assign_relative_tiers,
    compress_skeleton,
    extract_call_edges,
    extract_file_skeleton,
    extract_markdown_skeleton,
    extract_python_skeleton,
    hydrate_spans,
    render_skeleton,
)


def test_python_and_markdown_skeleton_compression_and_exact_span_hydration():
    py_src = '''"""Example module."""
def parse_record(raw: str) -> dict:
    """Parse a raw record string into normalized fields."""
    parts = [p.strip() for p in raw.split("|")]
    return {"id": parts[0], "val": float(parts[1]) if len(parts) > 1 else 0.0}

def helper_boilerplate(x: int) -> int:
    a = x + 1
    b = a + 2
    c = b + 3
    d = c + 4
    e = d + 5
    return e
'''
    md_src = """# Architecture Notes

## Big Monolith Runbook
""" + ("Repeated operational checklist line about deployment and server restarts.\n" * 60) + """
## Core Invariant
Zero-net credits must resolve to neutral state before invoicing.
"""

    events = (
        extract_python_skeleton(py_src, "core/records.py")
        + extract_markdown_skeleton(md_src, "docs/infra_deploy.md")
    )
    ranked = assign_relative_tiers(events)
    assert {e.relative_tier for e in ranked} <= {"high", "mid", "low"}

    # Multiband compression hard-limits the bloated DEVOPS doc while preserving core code
    comp = compress_skeleton(ranked, focus_ids=("core/records.py::parse_record",))
    assert comp.compression_ratio > 2.0
    modes = {ce.event.event_id: ce.mode for ce in comp.events}
    assert modes["core/records.py::parse_record"] == "full"
    assert modes["docs/infra_deploy.md#big-monolith-runbook"] in ("stub", "addr")

    # On-demand exact span hydration recovers 100% lossless raw Python source
    sources = {"core/records.py": py_src, "docs/infra_deploy.md": md_src}
    hydrated = hydrate_spans(ranked, sources, ["core/records.py::helper_boilerplate"])
    assert len(hydrated) == 1
    assert "return e" in hydrated[0].source
    rendered = render_skeleton(comp, sources)
    assert "[MODEL:full] core/records.py::parse_record" in rendered


def test_sidechain_key_ducks_background_events_to_clear_headroom():
    prism_root = Path(__file__).resolve().parents[1]
    sources = {}
    all_events = []
    for rel in ("prism/spectrum.py", "prism/envelope.py", "notes/06-twelve-band-eq-and-enveloping.md"):
        txt = (prism_root / rel).read_text(encoding="utf-8")
        sources[rel] = txt
        if rel.endswith(".py"):
            all_events.extend(extract_python_skeleton(txt, rel))
        else:
            all_events.extend(extract_markdown_skeleton(txt, rel))

    normal = compress_skeleton(all_events)
    key_id = "prism/envelope.py::sidechain_compress_signal"
    ducked = compress_skeleton(all_events, sidechain_key_ids=(key_id,))

    assert ducked.sidechain_active is True
    assert ducked.compressed_total_tokens < normal.compressed_total_tokens
    assert ducked.compression_ratio >= 4.0
    by_id = {ce.event.event_id: ce for ce in ducked.events}
    assert by_id[key_id].mode == "full" and by_id[key_id].reason == "sidechain_key"
    # Non-key events ducked cleanly
    non_key_full = [ce for ce in ducked.events if ce.event.event_id != key_id and ce.mode == "full"]
    assert non_key_full == []


def test_python_preserves_decorators_registries_and_call_graph_neighbors():
    src = '''ALLOWED_ROLES = {
    "admin",
    "dispatcher",
    "auditor",
}

def compute_net(amount: float, fee: float) -> float:
    return amount - fee

@router.get("/net")
def handle_net(amount: float) -> dict:
    """Route handler calling compute_net."""
    return {"net": compute_net(amount, 1.5)}

def unrelated_logger(msg: str) -> str:
    return msg.strip()
'''
    events = extract_python_skeleton(src, "api/billing_router.py", include_registries=True)
    by_id = {e.event_id: e for e in events}
    # Module-level registry & decorated route span preserved
    assert "api/billing_router.py::ALLOWED_ROLES" in by_id
    assert by_id["api/billing_router.py::handle_net"].band == "CONTRACT"
    hyd = hydrate_spans(events, {"api/billing_router.py": src}, ["api/billing_router.py::handle_net"])
    assert '@router.get("/net")' in hyd[0].source

    # 1-hop call graph links compute_net <-> handle_net, not unrelated_logger
    edges = extract_call_edges(events, {"api/billing_router.py": src})
    assert "api/billing_router.py::handle_net" in edges["api/billing_router.py::compute_net"]
    assert "api/billing_router.py::unrelated_logger" not in edges["api/billing_router.py::compute_net"]

    # Sidechain ducking with neighbor protection keeps caller at [stub] instead of bare [addr]
    comp = compress_skeleton(
        events,
        sidechain_key_ids=("api/billing_router.py::compute_net",),
        neighbor_ids=edges["api/billing_router.py::compute_net"],
    )
    modes = {ce.event.event_id: (ce.mode, ce.reason) for ce in comp.events}
    assert modes["api/billing_router.py::compute_net"] == ("full", "sidechain_key")
    assert modes["api/billing_router.py::handle_net"] == ("stub", "neighbor_guard")


def test_polyglot_extractors_cover_tsx_rust_and_sql():
    tsx = '''export interface CreditProps {
  net: number;
  label: string;
}

export function CreditBadge({ net, label }: CreditProps) {
  const tone = net === 0 ? "neutral" : "active";
  return <span data-tone={tone}>{label}</span>;
}
'''
    rs = '''/// Broker node state.
#[derive(Debug)]
pub struct NodeState {
    pub id: String,
    pub tokens: usize,
}

pub async fn dispatch_node(id: &str) -> bool {
    !id.is_empty()
}
'''
    sql = '''CREATE TABLE invoices (
    id SERIAL PRIMARY KEY,
    total_cents BIGINT NOT NULL
);

CREATE INDEX idx_invoices_total ON invoices (total_cents);
'''
    ts_ev = extract_file_skeleton(tsx, "ui/components/CreditBadge.tsx")
    rs_ev = extract_file_skeleton(rs, "hub-rs/src/broker.rs")
    sql_ev = extract_file_skeleton(sql, "migrations/001_invoices.sql")

    ts_ids = {e.event_id: e.band for e in ts_ev}
    assert ts_ids["ui/components/CreditBadge.tsx::CreditProps"] == "TYPES"
    assert ts_ids["ui/components/CreditBadge.tsx::CreditBadge"] == "VIEW"

    rs_ids = {e.event_id: e.band for e in rs_ev}
    assert rs_ids["hub-rs/src/broker.rs::NodeState"] == "TYPES"
    assert "hub-rs/src/broker.rs::dispatch_node" in rs_ids
    hyd_rs = hydrate_spans(rs_ev, {"hub-rs/src/broker.rs": rs}, ["hub-rs/src/broker.rs::NodeState"])
    assert "#[derive(Debug)]" in hyd_rs[0].source

    sql_ids = {e.event_id: e.band for e in sql_ev}
    assert sql_ids["migrations/001_invoices.sql::invoices"] == "TYPES"
    assert sql_ids["migrations/001_invoices.sql::idx_invoices_total"] == "TYPES"


def test_frozen_prefix_session_preserves_kv_cache_and_beats_naive_rerender():
    prism_root = Path(__file__).resolve().parents[1]
    sources = {}
    events = []
    for rel in ("prism/spectrum.py", "prism/envelope.py", "notes/07-skeletons-sidechaining-and-multiband.md"):
        txt = (prism_root / rel).read_text(encoding="utf-8")
        sources[rel] = txt
        events.extend(extract_file_skeleton(txt, rel))

    fp = FrozenPrefixSession(events, sources)
    t1 = fp.turn_one()
    assert t1.turn_index == 1 and t1.prefix_intact is True

    t2 = fp.append_delta(hydrate_ids=["prism/envelope.py::sidechain_compress_signal"])
    assert t2.prefix_intact is True
    assert t2.prompt_text.startswith(t1.prompt_text)
    assert t2.effective_cached_cost < t2.naive_rerender_cost
    assert t2.cache_savings_ratio >= 2.0

    # Deduplication: re-requesting the same hydrated span adds zero duplicate source bytes
    t3 = fp.append_delta(
        hydrate_ids=["prism/envelope.py::sidechain_compress_signal"],
        focus_cue_ids=["prism/envelope.py::multiband_compress_bands"],
    )
    assert t3.prefix_intact is True
    assert t3.prompt_text.startswith(t2.prompt_text)
    assert t3.prompt_text.count("# +HYDRATE prism/envelope.py::sidechain_compress_signal") == 1
    assert fp.cache_hits == 2 and fp.prefix_busts == 0

    # Explicit reset across phase/model boundary increments prefix_busts cleanly
    t4 = fp.reset_prefix(sidechain_key_ids=["prism/envelope.py::sidechain_compress_signal"])
    assert t4.prefix_intact is False and fp.prefix_busts == 1
