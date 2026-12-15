"""Backwards-compatible shim — canonical home is `prism.tag_team`."""
from __future__ import annotations

from prism.tag_team import (
    DEFAULT_CODEX_MODEL,
    SwarmPlan,
    SwarmWorkerPlan,
    TagTeamPlan,
    TagTeamWorkerPlan,
    build_claude_argv,
    build_codex_argv,
    build_prism_codex_mcp_toml,
    build_prism_mcp_config,
    build_relay_baton,
    discover_target_paths,
    inspect_tag_team_status,
    main,
    parse_claude_json_output,
    parse_codex_jsonl_output,
    plan_swarm,
    plan_tag_team,
    render_worker_brief,
    resolve_codex_model,
    run_swarm,
    run_tag_team,
    validate_worktree_base,
)

__all__ = [
    "DEFAULT_CODEX_MODEL",
    "resolve_codex_model",
    "TagTeamWorkerPlan",
    "TagTeamPlan",
    "SwarmWorkerPlan",
    "SwarmPlan",
    "build_prism_mcp_config",
    "build_prism_codex_mcp_toml",
    "build_claude_argv",
    "build_codex_argv",
    "parse_claude_json_output",
    "parse_codex_jsonl_output",
    "validate_worktree_base",
    "discover_target_paths",
    "plan_tag_team",
    "plan_swarm",
    "render_worker_brief",
    "run_tag_team",
    "run_swarm",
    "build_relay_baton",
    "inspect_tag_team_status",
    "main",
]

if __name__ == "__main__":
    raise SystemExit(main())
