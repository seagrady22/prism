"""Prism: compress source files into token skeletons, and hand minimal packets to agents.

- `prism.skeleton`: extract, compress and render Python and Markdown skeletons; hydrate exact spans.
- `prism.bands`: the twelve bands and the per-band compressor the skeleton uses.
- `prism.hub`: a local broker that builds node packets and runs agent CLIs (imported on first use).

Research code (spectra, envelopes, the fluid view, WordNet experiments) lives in `lab/`.
"""
from prism.bands import (
    DEFAULT_MULTIBAND_RACK,
    SE_BIN_KEYS,
    SE_MAJOR_MINOR_PAIRS,
    SE_TWELVE_BINS,
    BandCompressorSpec,
    MultibandResult,
    multiband_compress_bands,
)
from prism.skeleton import (
    CompressedEvent,
    CompressedSkeleton,
    HydratedSpan,
    SkeletonEvent,
    assign_relative_tiers,
    compress_skeleton,
    estimate_tokens,
    extract_markdown_skeleton,
    extract_python_skeleton,
    extract_skeleton,
    hydrate_spans,
    infer_se_band,
    render_skeleton,
)

__all__ = [
    "SE_MAJOR_MINOR_PAIRS",
    "SE_TWELVE_BINS",
    "SE_BIN_KEYS",
    "BandCompressorSpec",
    "MultibandResult",
    "DEFAULT_MULTIBAND_RACK",
    "multiband_compress_bands",
    "SkeletonEvent",
    "CompressedEvent",
    "CompressedSkeleton",
    "HydratedSpan",
    "estimate_tokens",
    "infer_se_band",
    "extract_skeleton",
    "extract_python_skeleton",
    "extract_markdown_skeleton",
    "assign_relative_tiers",
    "compress_skeleton",
    "render_skeleton",
    "hydrate_spans",
    "NodeSpec",
    "AskItem",
    "AgentAdapter",
    "NodeBroker",
    "HubServer",
    "TOKEN_HEADER",
    "DEFAULT_ADAPTERS",
    "start_broker_process",
    "detect_installed_adapters",
    "build_minimal_node_packet",
    "render_hyper_workspace_script",
]

_HUB_EXPORTS = frozenset({
    "NodeSpec",
    "AskItem",
    "AgentAdapter",
    "NodeBroker",
    "HubServer",
    "TOKEN_HEADER",
    "DEFAULT_ADAPTERS",
    "start_broker_process",
    "detect_installed_adapters",
    "build_minimal_node_packet",
    "render_hyper_workspace_script",
})


def __getattr__(name: str):
    if name in _HUB_EXPORTS:
        from prism import hub
        return getattr(hub, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
