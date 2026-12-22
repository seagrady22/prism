"""CLI contract with real Git trees and an offline SPL v2 host double."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess

import pytest

from prism._spl_git import Refactor
from prism.cli import main

TESTS = "refs/prism/refactor/demo"
EDIT = "refs/prism/candidate/demo"


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


@pytest.fixture()
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    git("init", "-q")
    git("config", "user.email", "test@example.invalid")
    git("config", "user.name", "Example")
    Path("app.py").write_text("def twice(x):\n    return x+x\n")
    Path("keep.py").write_text("from app import twice\nassert twice(2)==4\n")
    Path("unselected").write_text("other data")
    git("add", ".")
    git("commit", "-qm", "base")
    host = tmp_path / "spl-host" / "host.py"
    host.parent.mkdir()
    host.write_text(HOST)
    monkeypatch.delenv("SPL_WORKDIR", raising=False)
    plan = dict(task="simplify twice", sources=["app.py"], context=["keep.py"],
                tests=["test.py"], generate="generate", edit="edit", check="check", retained="retained")

    def invoke(*extra, mode="ok"):
        Path("mode").write_text(mode)
        Path("plan.json").write_text(json.dumps(plan))
        return main(["spl", "refactor", "plan.json", "--host", str(host), "--branch", "demo", *extra])

    return plan, invoke


def test_retry_pins_tests_and_publishes_only_product(project, capsys):
    plan, invoke = project
    plan["add"] = ["src/new.py"]
    base = git("rev-parse", "HEAD")
    Path("app.py").write_text("staged")
    git("add", "app.py")
    Path("app.py").write_text("dirty")
    assert invoke() == 0
    result = json.loads(capsys.readouterr().out)
    assert result["attempts"] == 2 and result["commit"] == git("rev-parse", "demo")
    assert git("rev-parse", "HEAD") == base == git("rev-parse", "demo^")
    assert git("diff", "--name-only", base, "demo").splitlines() == ["app.py", "src/new.py"]
    assert git("show", "demo:app.py").endswith("return 2*x")
    assert git("show", ":app.py") == "staged" and Path("app.py").read_text() == "dirty"
    assert not git("for-each-ref", "refs/prism")
    assert git("rev-list", "--count", "--all") == "2"
    assert not list(Path("spl-host/runs").glob("*/job_out/test.py"))
    assert invoke() != 0  # never replace an existing result


def test_failed_retained_gate_can_resume_without_replacing_tests(project):
    plan, invoke = project
    assert invoke("--attempts", "2", mode="retained-red") != 0
    pin = git("rev-parse", TESTS)
    assert git("diff", "--name-only", "HEAD", pin) == "current_refactor_tests/test.py"
    assert git("show", EDIT + ":app.py").endswith("return 2*x")
    assert not git("branch", "--list", "demo")
    assert invoke() != 0
    plan["task"] = "different"
    assert invoke("--resume") != 0
    plan["task"] = "simplify twice"
    assert git("rev-parse", TESTS) == pin
    assert invoke("--resume") == 0
    assert not git("for-each-ref", "refs/prism")
    assert Path("stages").read_text().splitlines() == [
        "generate", "check", "edit", "check", "edit", "check", "retained",
        "check", "check", "retained",
    ]


def test_competing_result_does_not_lose_private_refs(project, monkeypatch):
    _, invoke = project
    publish = Refactor.publish

    def race(self, files, task):
        git("branch", "demo", "HEAD")
        return publish(self, files, task)

    monkeypatch.setattr(Refactor, "publish", race)
    assert invoke() != 0
    assert git("rev-parse", "demo") == git("rev-parse", "HEAD")
    assert git("rev-parse", TESTS + "^") == git("rev-parse", EDIT + "^")
    assert git("show", EDIT + ":app.py").endswith("return 2*x")


def test_resume_rechecks_red_candidate_and_continues_counter(project):
    _, invoke = project
    assert invoke("--attempts", "1") != 0
    assert git("show", EDIT + ":app.py").endswith("return x+1")
    assert invoke("--attempts", "1", "--resume") == 0
    assert git("show", "demo:app.py").endswith("return 2*x")
    assert Path("stages").read_text().splitlines() == [
        "generate", "check", "edit", "check",
        "check", "check", "edit", "check", "retained",
    ]


def test_symlink_source_cannot_enter_shard(project):
    plan, invoke = project
    oid = subprocess.check_output(
        ["git", "hash-object", "-w", "--stdin"], input=b"app.py"
    ).decode().strip()
    git("update-index", "--add", "--cacheinfo", f"120000,{oid},link.py")
    git("commit", "-qm", "add link")
    plan["sources"] = ["link.py"]
    assert invoke() != 0
    assert not Path("stages").exists()


@pytest.mark.parametrize("mode", ["bad-input", "bad-command", "bad-output", "bad-size",
                                 "bad-ledger", "bad-gate", "extra-test", "empty-test", "no-receipt"])
def test_invalid_generation_cannot_reach_git_or_edit(project, mode):
    _, invoke = project
    assert invoke(mode=mode) != 0
    assert Path("stages").read_text().splitlines() == ["generate"]
    assert not git("for-each-ref", "refs/prism")


@pytest.mark.parametrize("mode", ["baseline-red", "rewrite-test", "lost-receipt", "bad-utf8-add"])
def test_stops_with_test_commit_before_candidate(project, mode):
    plan, invoke = project
    if mode == "bad-utf8-add":
        plan["add"] = ["src/new.py"]
    assert invoke(mode=mode) != 0
    assert git("rev-parse", TESTS + "^") == git("rev-parse", "HEAD")
    assert not git("for-each-ref", EDIT)
    assert not git("branch", "--list", "demo")


@pytest.mark.parametrize("field,paths", [
    ("sources", ["missing"]), ("sources", ["../app.py"]), ("tests", ["/escape"]),
    ("add", ["unselected"]), ("add", ["app.py/nested"]), ("add", ["Keep.py"]),
    ("add", ["NUL.txt"]), ("add", ["aux/file.py"]),
    ("context", ["app.py"]), ("tests", []), ("tests", [".git/config"]),
])
def test_reject_invalid_scope_before_launch(project, field, paths):
    plan, invoke = project
    plan[field] = paths
    assert invoke() != 0
    assert not Path("stages").exists()


# Implements the file/receipt protocol, never executes a guest command or boots a VM.
HOST = r'''
import hashlib, json, os, sys
from pathlib import Path

def sha(data):
    return hashlib.sha256(data).hexdigest()

def arg(name):
    return sys.argv[sys.argv.index(name)+1]

root = Path(arg("--root"))
work = Path(os.environ["SPL_WORKDIR"])
script = arg("--cmd")
stage = script.splitlines()[-1]
mode = (work/"mode").read_text()
with (work/"stages").open("a") as f:
    print(stage, file=f)
runs = Path(__file__).parent/"runs"
# The process that Prism started: in a virtual environment on Windows, python.exe starts Python as a second one.
pid = os.getppid() if os.name == "nt" and sys.prefix != sys.base_prefix else os.getpid()
# Count the runs in the time: Windows soon gives a new process an old one's id.
run = runs/("job_20260101T%06dZ_%d" % (len(list(runs.glob("*"))), pid))
out = run/"job_out"
out.mkdir(parents=True)
paths = sys.argv[sys.argv.index("--paths")+1:sys.argv.index("--cmd")]
inputs = {p:(root/p).read_bytes() for p in paths}
assert "unselected" not in inputs and "keep.py" in inputs
assert ("current_refactor_tests/test.py" in inputs) == (stage in ("edit","check"))
if stage in ("edit", "check"):
    assert inputs["current_refactor_tests/test.py"] == b"assert twice(2)==4"
assert ("prism_request.json" in inputs) == (stage in ("generate","edit"))
manifest = [(p,sha(b),len(b)) for p,b in sorted(inputs.items())]
files = {}
red = False
if stage in ("generate","edit"):
    data = json.loads(inputs["prism_request.json"])
    assert "twice" in data["skeleton"] and "return" in data["spans"][0]["source"]
    if stage == "generate":
        assert b"x+x" in inputs["app.py"]
        files["test.py"] = b"" if mode == "empty-test" else b"assert twice(2)==4"
        if mode == "extra-test":
            files["extra"] = b"x"
    else:
        if mode == "lost-receipt":
            sys.exit(1)
        if mode == "rewrite-test":
            files["current_refactor_tests/test.py"] = b"pass"
        if data["attempt"] == 1:
            files["app.py"] = b"def twice(x): return x+1"
        else:
            assert "wrong answer" in data["feedback"]["output"]
            files["app.py"] = b"def twice(x): return 2*x"
        for p in data["add"]:
            files[p] = b"\xff\xfe" if mode == "bad-utf8-add" else b"added"
elif stage == "check":
    red = b"x+1" in inputs["app.py"] or mode == "baseline-red"
else:
    red = mode == "retained-red"
records = []
for path,content in files.items():
    (out/path).parent.mkdir(parents=True,exist_ok=True)
    (out/path).write_bytes(content)
    records.append(dict(
        path=path,
        size=len(content) + 1 if mode == "bad-size" else len(content),
        sha256="bad" if mode=="bad-output" else sha(content),
    ))
shard = dict(input_manifest_sha256=sha(json.dumps(manifest,separators=(",",":")).encode()),
             job_cmd_sha256=sha(("#!/bin/sh\nset -eu\n"+script+"\n").encode()))
if mode == "bad-input":
    shard["input_manifest_sha256"] = "bad"
if mode == "bad-command":
    shard["job_cmd_sha256"] = "bad"
receipt = dict(run_id=run.name,security_gate="FAIL" if mode=="bad-gate" else "PASS",
               flavor={"name":arg("--flavor")},ledger_verification={"ok":mode!="bad-ledger"},
               input_shard=shard,extracted_outputs=records,child_exit=int(red),
               child_output=["wrong answer"] if red else [],workload_gate="FAIL" if red else "PASS")
(run/"job_receipt.json").write_text(json.dumps(receipt))
if mode != "no-receipt":
    print("  Receipt:",run/"job_receipt.json")
sys.exit(2 if red else 0)
'''
