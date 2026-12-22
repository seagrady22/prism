"""Copyable offline example. Run from the checkout with python3 -m lab.helix_callback_demo.

Creates a temporary two-commit repository. This is a deterministic API fixture.
Model aliases are planned roles only. It makes zero model calls and runs no VM.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from prism.helix_recursive import run_recursive_helix


def scripted(request):
    """Return only the edits, objection or action for the current phase."""
    phase = request["phase"]
    if request["round"] > 1:
        return {"action": "QUIESCENT"}
    if phase == "forward_blind" and request["seat"] == "A_0deg":
        path = Path(request["branch_dir"]) / "identity.ac"
        more = "\nlaw one_more\n    given x = 3\n    expect out = 3\n"
        return {"action": "LOCAL_RESOLVE", "edits": {"identity.ac": path.read_text() + more}}
    if phase == "disagreement_pipe":
        return {"pipe_reply": "Keep all prior examples when adding the boundary."}
    if phase == "retrograde_skeptic":
        return {"action": "LOCAL_RESOLVE", "prefer_branch": "A"}
    return {"action": "QUIESCENT"}


def demo():
    with TemporaryDirectory(prefix="helix-demo-") as temp:
        work = Path(temp)
        repo = work / "repo"
        repo.mkdir()

        def git(*args):
            subprocess.run(
                ["git", "-C", str(repo), "-c", "user.name=Fixture",
                 "-c", "user.email=fixture@example.invalid", *args], check=True,
                env=dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull),
                capture_output=True,
            )

        git("init", "-q", "-b", "main")
        (repo / "identity.py").write_text("def identity(x):\n    return x\n")
        git("add", ".")
        git("commit", "-qm", "Start with the identity function")
        law = "domain identity\n\nlaw examples\n    for x in [0, 1, 2]\n    expect out = x\n"
        (repo / "identity.ac").write_text(law)
        git("add", ".")
        git("commit", "-qm", "Record three examples")
        common = dict(root=repo, seed=7, max_rounds=2, task="Extend identity examples")
        plan = run_recursive_helix(**common, state_dir=work / "plan", stats_path=work / "plan.jsonl")
        phases = []

        def executor(request):
            phases.append(request["phase"])
            return scripted(request)

        run = run_recursive_helix(
            **common, agent_executor=executor, state_dir=work / "scripted",
            stats_path=work / "scripted.jsonl",
        )
        shadow = Path(run["final_shadow_dir"]) / "identity.ac"
        assert (repo / "identity.ac").read_text() == law and run["main_untouched"]
        assert "law one_more" in shadow.read_text()
        return dict(
            planned=plan["status"], scripted=run["status"],
            models_called=0, spl_executed=False, phases=sorted(set(phases)),
            accepted=run["rounds"][0]["accepted_by_lyapunov"],
            declared_examples=run["final_energy"]["ac_verified"],
            source_unchanged=True,
        )


if __name__ == "__main__":
    print(json.dumps(demo(), indent=2))
