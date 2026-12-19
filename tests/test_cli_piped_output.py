"""Every command speaks UTF-8 on its pipes, whatever encoding the platform opens them in.

Windows opens pipes in its ANSI code page, which has no arrow: one in a report ended the command, and one in a
brief never reached the worker. These tests open the pipes the way Windows does, so they fail without the fix on
any platform.
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace
from typing import Any, Callable

import pytest

from prism import bio_primitives, cli, hub, log_filter, mcp_server, prompt_lint, replay, skeleton, tag_team, watchdog

PRISM_ROOT = Path(__file__).resolve().parents[1]

ODD = "Hours → pay “now” é ✓ ═ ❌ 日本語"  # cp1252 has the quotes and the é, and none of the rest
STORY = "".join(f"“Where → now?” she asked on night {n}. The café light went out — {n} doors closed.\n\n" for n in range(12))
LOOP = [{"role": "user", "content": ODD}] + [{"role": "assistant", "content": "Again."}, {"role": "tool", "content": "same"}] * 8


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The working folder: source, prose and a transcript, with characters cp1252 lacks in a file name too."""
    (tmp_path / "pay→.py").write_text(
        f'"""{ODD}"""\nRATE = 2\n\n\n'
        "def total_pay(values):\n    total = 0\n    for v in values:\n        if v > 0 and v < 100:\n"
        "            total += v\n    return total * RATE\n\n\n"
        "def total_tips(items):\n    acc = 0\n    for it in items:\n        if it > 0 and it < 100:\n"
        "            acc += it\n    return acc * RATE\n",
        encoding="utf-8",
    )
    (tmp_path / "story.txt").write_text(STORY, encoding="utf-8")
    (tmp_path / "trajectory.json").write_text(json.dumps(LOOP), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _run(
    monkeypatch: pytest.MonkeyPatch,
    main: Callable[..., int],
    argv: list[str],
    stdin: bytes = b"",
    *,
    encoding: str = "cp1252",
    errors: str = "surrogateescape",
) -> tuple[Any, bytes, bytes]:
    """Run a command's ``main`` on pipes opened the way Windows opens them: ``(exit code, stdout, stderr)``."""
    out, err = io.BytesIO(), io.BytesIO()
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(stdin), encoding=encoding, errors=errors))
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(out, encoding=encoding, errors=errors, newline="\n"))
    monkeypatch.setattr(sys, "stderr", io.TextIOWrapper(err, encoding=encoding, errors="backslashreplace", newline="\n"))
    try:
        code = main(argv)
    except SystemExit as exc:  # how argparse leaves
        code = exc.code
    sys.stdout.flush()
    sys.stderr.flush()
    return code, out.getvalue(), err.getvalue()


REPORTS: dict[str, tuple[Callable[..., int], list[str], str]] = {
    "help": (cli.main, ["--help"], "—"),
    "xray": (cli.main, ["xray", "."], "pay→.py"),
    "focus": (cli.main, ["focus", ".", "--task", "total pay", "--no-git"], "pay→.py"),
    "phase-delta": (cli.main, ["phase-delta", "."], "φ"),
    "chem": (cli.main, ["chem", "."], "∅"),
    "topo": (cli.main, ["topo", "."], "χ"),
    "thermo": (cli.main, ["thermo", "."], "pay→.py"),
    "isomers": (cli.main, ["isomers", ".", "--min-ops", "1"], "pay→.py"),
    "kinetics": (cli.main, ["kinetics", "."], "ρ"),
    "psycho": (cli.main, ["psycho", "."], "pay→.py"),
    "field": (cli.main, ["field", "."], "pay→.py"),
    "fluor": (cli.main, ["fluor", "."], "pay→.py"),
    "furnace": (cli.main, ["furnace", "."], "pay→.py"),
    "narrative": (cli.main, ["narrative", "story.txt", "--no-null", "--query", "night"], "“Where → now?”"),
    "fingerprint": (cli.main, ["fingerprint", "scan", "."], "·"),
    "skeleton": (cli.main, ["skeleton", "."], ODD),
    "path shortcut": (cli.main, ["."], ODD),
    "mcp-config": (cli.main, ["mcp-config", "--audit-log", "pay→"], "pay→"),
    "half a character": (cli.main, ["mcp-config", "--audit-log", "pay\udcff"], r"pay\udcff"),  # a path that is not UTF-8
    "prism-xray": (cli.xray_main, ["."], "pay→.py"),
    "prism-skeleton": (skeleton.main, ["."], ODD),
    "prism-hub": (hub.main, ["hyper", "--repo", "pay→"], "pay→"),
    "prism-tag-team": (tag_team.main, ["plan", "--root", ".", "--paths", "pay→.py", "--task", "Fix → ✓"], "Fix → ✓"),
    "watchdog": (watchdog.main, ["trajectory.json"], ODD),
    "prompt_lint": (prompt_lint.main, ["Fix `pay.py`. Do not touch tests."], "·"),
    "bio blind-poles": (bio_primitives.main, ["blind-poles", "pay→.py"], "日本語"),
}


@pytest.mark.parametrize(("main", "argv", "expected"), REPORTS.values(), ids=REPORTS)
def test_report_comes_out_as_utf8(
    project: Path, monkeypatch: pytest.MonkeyPatch, main: Callable[..., int], argv: list[str], expected: str
) -> None:
    code, out, err = _run(monkeypatch, main, argv)

    tripped = 2 if main is watchdog.main else 0  # the watchdog says so with its exit code
    assert (code, err) == (tripped, b"")
    assert expected in out.decode("utf-8")


ENTRY_POINTS: dict[str, tuple[Callable[..., int], list[str]]] = {
    "prism.cli:main": (cli.main, ["mcp-config", "--no-such-→"]),
    "prism.cli:xray_main": (cli.xray_main, ["--no-such-→"]),
    "prism.mcp_server:main": (mcp_server.main, ["--no-such-→"]),
    "prism.skeleton:main": (skeleton.main, ["no-such-→"]),
    "prism.hub:main": (hub.main, ["no-such-→"]),
    "prism.tag_team:main": (tag_team.main, ["no-such-→"]),
    "prism.replay:main": (replay.main, ["--spec", "spec.json", "--no-such-→"]),
    "prism.watchdog:main": (watchdog.main, ["trajectory.json", "--no-such-→"]),
    "prism.prompt_lint:main": (prompt_lint.main, ["Fix it.", "--no-such-→"]),
    "prism.bio_primitives:main": (bio_primitives.main, ["no-such-→"]),
    "prism.log_filter:main": (log_filter.main, ["--no-such-→"]),
}


@pytest.mark.parametrize(("main", "argv"), ENTRY_POINTS.values(), ids=ENTRY_POINTS)
def test_error_message_comes_out_as_utf8(monkeypatch: pytest.MonkeyPatch, main: Callable[..., int], argv: list[str]) -> None:
    code, out, err = _run(monkeypatch, main, argv)

    assert (code, out) == (2, b"")
    assert "no-such-→" in err.decode("utf-8")


def test_every_installed_script_is_checked() -> None:
    scripts = (PRISM_ROOT / "pyproject.toml").read_text(encoding="utf-8").split("[project.scripts]")[1].split("\n[")[0]
    targets = set(re.findall(r'= "([\w.]+:\w+)"', scripts))
    assert targets and targets <= set(ENTRY_POINTS)


# --------------------------------------------------------------------------- text read from stdin

PIPES = {"windows-pipe": ("cp1252", "surrogateescape"), "posix-pipe": ("utf-8", "strict")}
LOGS = {
    "utf-8": "❌ FAILED tests/a.py::t - “1 → 2”\n═══ 1 failed ═══\n".encode("utf-8"),
    "cp1252": "FAILED tests/a.py::t - “café”\n1 failed\n".encode("cp1252"),  # what Python itself pipes on Windows
}


@pytest.mark.parametrize(("encoding", "errors"), PIPES.values(), ids=PIPES)
@pytest.mark.parametrize("log", LOGS.values(), ids=LOGS)
def test_log_comes_out_byte_for_byte(monkeypatch: pytest.MonkeyPatch, log: bytes, encoding: str, errors: str) -> None:
    assert _run(monkeypatch, cli.main, ["log"], log, encoding=encoding, errors=errors) == (0, log, b"")


@pytest.mark.parametrize("line", ["FAILED tests/{}", "{}.cpp:1:2: error: no such rate"], ids=["tail", "lead"])
def test_log_cuts_a_long_line_without_losing_other_bytes(monkeypatch: pytest.MonkeyPatch, line: str) -> None:
    """A byte that is not UTF-8 counts as one byte against the budget and stays in what is kept."""
    log = line.format("é" * 4000).encode("cp1252") + b"\n"

    code, out, _ = _run(monkeypatch, log_filter.main, ["--max-tokens", "64"], log)

    assert code == 0
    assert len(out) <= 64 * 4 + 1
    assert b"\xe9" * 20 in out and b"..." in out


DIFF = f"--- a/pay.py\n+++ b/pay.py\n@@ -1,2 +1,2 @@\n-    if hours < 0:  # {ODD}\n+    if hours <= 0:  # {ODD}\n     return 1\n"


@pytest.mark.parametrize(
    ("main", "piped", "named", "text"),
    [
        (prompt_lint.main, ["--stdin"], ["--file", "in.txt"], f"Fix `pay.py`. Do not touch tests. {ODD}\n"),
        (bio_primitives.main, ["diff-blast"], ["diff-blast", "in.txt"], DIFF),
    ],
    ids=["prompt_lint", "diff-blast"],
)
def test_text_on_stdin_reads_like_the_same_file(
    project: Path, monkeypatch: pytest.MonkeyPatch, main: Callable[..., int], piped: list[str], named: list[str], text: str
) -> None:
    (project / "in.txt").write_bytes(text.encode("utf-8"))

    code, out, err = _run(monkeypatch, main, piped, text.encode("utf-8"))

    assert (code, err) == (0, b"")
    assert (code, out, err) == _run(monkeypatch, main, named)


def test_hub_deck_sends_on_what_was_typed(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[Any] = []

    def _api(port: int, method: str, path: str, payload: Any = None, *, token: str) -> dict[str, Any]:
        sent.append(payload)
        return {"ask_id": "ASK-001", "node_id": "N1"}

    monkeypatch.setattr(hub, "_api", _api)
    monkeypatch.setenv(hub.TOKEN_ENV_VAR, "t")

    code, out, _ = _run(monkeypatch, hub.main, ["deck"], f"answer N1 {ODD}\nquit\n".encode("utf-8"))

    assert code == 0
    assert "Control Deck —" in out.decode("utf-8")
    assert sent == [{"target": "N1", "answer": ODD}]


def test_hub_sdk_worker_reads_its_brief_and_answers_in_utf8(monkeypatch: pytest.MonkeyPatch) -> None:
    heard: list[str] = []

    class Agent:
        def __init__(self, config: Any) -> None: ...

        async def __aenter__(self) -> Agent:
            return self

        async def __aexit__(self, *exc: object) -> None: ...

        async def chat(self, prompt: str) -> Any:
            heard.append(prompt)

            async def tokens() -> Any:
                yield f"ASK: {ODD}"

            return tokens()

    sdk = SimpleNamespace(Agent=Agent, CapabilitiesConfig=lambda: None, LocalAgentConfig=lambda **_: None)
    monkeypatch.setitem(sys.modules, "google", SimpleNamespace(antigravity=sdk))
    monkeypatch.setitem(sys.modules, "google.antigravity", sdk)

    code, out, _ = _run(monkeypatch, hub.main, ["_run-ag-sdk"], ODD.encode("utf-8"))

    assert (code, heard) == (0, [ODD])
    assert out.decode("utf-8") == f"ASK: {ODD}\n"


# --------------------------------------------------------------------------- text read from another program

# A worker that reports what reached it, and answers in UTF-8 as the agent CLIs do, but for one stray byte.
WORKER = (
    "import sys\n"
    "brief = sys.stdin.buffer.read().decode('utf-8')\n"
    "heard = 'whole' if 'Hours \\u2192 pay' in brief else 'garbled'\n"
    "sys.stdout.buffer.write(f'brief {heard}, caf\\u00e9 \\u2192 \\u274c '.encode('utf-8') + b'\\xff\\n')\n"
)
HEARD = "brief whole, café → ❌ \N{REPLACEMENT CHARACTER}"


def _spawn(cwd: Path, *argv: str) -> tuple[int, str, str]:
    """Run Python with Windows' pipes. Elsewhere, the C locale stands in for a code page that is not UTF-8."""
    windows = {"PYTHONIOENCODING": "cp1252:surrogateescape", "PYTHONUTF8": "0", "LC_ALL": "C", "PYTHONCOERCECLOCALE": "0"}
    env = {**os.environ, **windows, "PYTHONPATH": str(PRISM_ROOT)}
    proc = subprocess.run([sys.executable, *argv], cwd=cwd, env=env, capture_output=True, timeout=120)
    return proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8")


def test_the_imitated_pipes_bite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """On every platform, a command without the fix must fail these tests: an arrow neither gets out nor gets in."""
    with pytest.raises(UnicodeEncodeError):
        _run(monkeypatch, lambda argv: print("→"), [])
    code, _, err = _spawn(tmp_path, "-c", "print('\\u2192')")
    assert code == 1 and "UnicodeEncodeError" in err

    (tmp_path / "arrow.py").write_text("open(1, 'wb').write(b'\\xe2\\x86\\x92')\n", encoding="utf-8")
    read = "import subprocess, sys; print(ascii(subprocess.run([sys.executable, 'arrow.py'], stdout=-1, text=True, errors='replace').stdout))"
    code, out, _ = _spawn(tmp_path, "-c", read)
    assert code == 0 and out.strip() not in ("", ascii(""), ascii("→"))


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, str, str]:
    """A repo whose last commit has characters cp1252 lacks in its subject and, printed raw, in a file name."""
    root = tmp_path / "repo"
    root.mkdir()

    def git(*args: str) -> str:
        identity = ["-c", "user.name=T", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
        return subprocess.run(
            ["git", "-C", str(root), *identity, *args], check=True, capture_output=True, encoding="utf-8"
        ).stdout.strip()

    git("init", "-q")
    git("config", "core.quotepath", "false")
    (root / "pay.py").write_text("def pay(hours):\n    return hours\n", encoding="utf-8")
    (root / "verify.py").write_text("print_utf8 = open(1, 'wb').write\nprint_utf8('● 1 passed\\n'.encode('utf-8'))\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-q", "-m", "Add pay")
    base = git("rev-parse", "HEAD")
    (root / "pay.py").write_text("def pay(hours):\n    if hours < 0:\n        raise ValueError\n    return hours\n", encoding="utf-8")
    (root / "Ángel.py").write_text("def tip(x):\n    return x\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-q", "-m", "Refuse → “negative” hours ❌")
    return root, base, git("rev-parse", "HEAD")


def test_timelapse_prints_the_commit_subject(repo: tuple[Path, str, str]) -> None:
    root, _, fix = repo

    code, out, err = _spawn(root, "-m", "prism", "timelapse", ".", "--file", "pay.py", "--symbol", "pay", "--fix", fix)

    assert (code, err) == (0, "")
    assert "Refuse → “negative” hours ❌" in out


@pytest.mark.parametrize(("window", "commits"), [("80", 2), ("1", 1)], ids=["whole-history", "last-commit"])
def test_git_evo_reads_raw_file_names(repo: tuple[Path, str, str], window: str, commits: int) -> None:
    root, _, _ = repo

    code, out, err = _spawn(root, "-m", "prism.bio_primitives", "git-evo", ".", "pay.py", "Ángel.py", "--commits", window)

    assert (code, err) == (0, "")
    assert json.loads(out)["files"]["pay.py"]["commits"] == commits


def test_replay_names_the_missed_file_and_reads_any_verify_output(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    root, base, gold = repo
    spec = {
        "repo": str(root),
        "base_commit": base,
        "gold_commit": gold,
        "verify_cmd": f'"{sys.executable}" verify.py',
        "arms": [{"name": "plain", "prompt": "Refuse negative hours."}],
        "output_sets": [{"name": "O0", "verify_cmd": f'"{sys.executable}" verify.py'}],
    }
    (tmp_path / "spec.json").write_text(json.dumps(spec), encoding="utf-8")

    code, out, err = _spawn(tmp_path, "-m", "prism.replay", "--spec", "spec.json", "--dry-run")

    assert (code, err) == (0, "")
    assert "missed_files=['pay.py', 'Ángel.py']" in out
    assert out.count("PASS") == 2


def test_replay_reads_every_list_of_files_alike(repo: tuple[Path, str, str]) -> None:
    """It compares them by name, so one read in another encoding would never match."""
    root, _, gold = repo
    (root / "Ángel.py").write_text("def tip(x):\n    return x + 1\n", encoding="utf-8")
    (root / "ñu.py").write_text("", encoding="utf-8")
    read = (
        "import json, sys\nfrom pathlib import Path\nfrom prism.replay import _git_diff_stats, _gold_files\n"
        "print(json.dumps([_git_diff_stats(Path('.'))[1], sorted(_gold_files(Path('.'), sys.argv[1]))]))\n"
    )

    code, out, err = _spawn(root, "-c", read, gold)

    assert (code, err) == (0, "")
    assert json.loads(out) == [["Ángel.py", "ñu.py"], ["pay.py", "Ángel.py"]]


def test_hub_worker_gets_the_brief_and_is_heard(tmp_path: Path) -> None:
    (tmp_path / "worker.py").write_text(WORKER, encoding="utf-8")
    dispatch = (
        "import sys\nfrom pathlib import Path\nfrom prism.hub import NodeBroker\n"
        "broker = NodeBroker(Path('.'), state_dir=Path('state'))\n"
        "broker.add_node('N1', 'Hours \\u2192 pay')\n"
        "print(ascii(broker.dispatch_node('N1', cmd_override=[sys.executable, 'worker.py'], timeout=20)['found']))\n"
    )

    code, out, err = _spawn(tmp_path, "-c", dispatch)

    assert (code, err) == (0, "")
    assert out.strip() == ascii(HEARD)


def _tag_team_run(tmp_path: Path, root: str, *options: str, work: str = WORKER) -> tuple[int, str, str]:
    """`tag_team run` with a real worker. It keeps worktrees out of the temp folder, where tests live: let it."""
    (tmp_path / "worker.py").write_text(work, encoding="utf-8")
    worker = f'"{Path(sys.executable).as_posix()}" "{(tmp_path / "worker.py").as_posix()}"'
    run = (
        "import sys\nfrom pathlib import Path\nfrom prism import tag_team\n"
        "tag_team.validate_worktree_base = lambda base, **_: Path(base).resolve()\n"
        "sys.exit(tag_team.main(sys.argv[1:]))\n"
    )
    return _spawn(
        tmp_path, "-c", run, "run", "--root", root, "--paths", "pay.py", "--task", "Check pay",
        "--runner", "cmd", "--cmd-template", worker, "--exec", "--timeout", "20", "--state-dir", "state", *options,
    )


def test_tag_team_worker_gets_the_brief_and_is_heard(tmp_path: Path) -> None:
    (tmp_path / "pay.py").write_text('def pay(hours):\n    """Hours → pay."""\n    return hours\n', encoding="utf-8")

    code, _, err = _tag_team_run(tmp_path, ".")

    assert (code, err) == (0, "")
    (log,) = (tmp_path / "state").rglob("*.raw.log")
    assert log.read_text(encoding="utf-8").strip() == HEARD


def test_tag_team_says_who_changed_what_was_not_theirs(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    """Each worker did its part, and still the run as a whole has failed: both changed the file of the first."""
    work = "from pathlib import Path\nPath('pay.py').write_text('pay = 1\\n')\n"

    code, out, err = _tag_team_run(tmp_path, "repo", "--worktree-base", "trees", "--paths", "pay.py", "verify.py", "--workers", "2", work=work)

    assert (code, err) == (1, "")
    first, second, *why = (line.strip() for line in out.splitlines()[1:])
    assert "ok=True" in first and "ok=True" in second
    done = [json.loads(line) for line in (tmp_path / "state" / "board.jsonl").read_text(encoding="utf-8").splitlines()]
    [outsider] = [ev["worker_id"] for ev in done if ev.get("event") == "worker_done" and "pay.py" not in ev["owned_paths"]]
    assert why == [
        f"{outsider} changed files that were not its own: pay.py",
        "pay.py was changed by w1-core-domain and w2-parity-siblings",
    ]


def test_tag_team_starts_in_the_same_folder_of_a_worktree(tmp_path: Path) -> None:
    """The plan is for a folder of a larger repository, and a worktree always holds the whole repository."""
    top = tmp_path / "repo"
    folder = top / "services" / "pay"
    folder.mkdir(parents=True)
    git = ("git", "-C", str(top), "-c", "user.name=t", "-c", "user.email=t@t.local", "-c", "commit.gpgsign=false")
    subprocess.run([*git, "init", "-q"], check=True)
    for file in (folder / "pay.py", top / "other.py"):
        file.write_text("pay = 0\n", encoding="utf-8")
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "pay"], check=True)
    work = "from pathlib import Path\nPath('pay.py').open('r+').write('pay = 1')\n"

    code, out, err = _tag_team_run(tmp_path, str(folder), "--worktree-base", "trees", work=work)
    assert (code, err) == (0, ""), out

    code, out, err = _tag_team_run(tmp_path, str(folder), "--worktree-base", "trees", work=work + "Path('../../other.py').write_text('')\n")
    assert (code, err) == (1, "")
    assert "changed files that were not its own: ../../other.py" in out

    new = top / "services" / "new"
    new.mkdir()
    (new / "pay.py").write_text("pay = 0\n", encoding="utf-8")
    trees = len(list((tmp_path / "trees").iterdir()))
    worktrees_before = subprocess.run([*git, "worktree", "list", "--porcelain"], capture_output=True, text=True, check=True).stdout
    branches_before = subprocess.run([*git, "branch", "--list"], capture_output=True, text=True, check=True).stdout
    code, out, err = _tag_team_run(tmp_path, str(new), "--worktree-base", "trees", work=work)
    assert (code, err) == (1, "")
    assert "services/new/ is not in the last commit" in out and len(list((tmp_path / "trees").iterdir())) == trees
    assert subprocess.run([*git, "worktree", "list", "--porcelain"], capture_output=True, text=True, check=True).stdout == worktrees_before
    assert subprocess.run([*git, "branch", "--list"], capture_output=True, text=True, check=True).stdout == branches_before


def test_tag_team_makes_a_worktree_whatever_the_last_commit_is_called(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    """Making one, git prints that commit's subject."""
    code, _, err = _tag_team_run(tmp_path, "repo", "--worktree-base", "trees")

    assert (code, err) == (0, "")
    assert len(list((tmp_path / "trees").glob("*/pay.py"))) == 1


def test_tag_team_leaves_nothing_of_a_worktree_that_failed_and_says_why(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    """A hook that fails makes ``git worktree add`` fail after all is done. Git then keeps the files and the branch."""
    root, _, _ = repo
    hook = root / ".git" / "hooks" / "post-checkout"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\necho 'the hook says no' >&2\nexit 3\n", encoding="utf-8", newline="\n")
    hook.chmod(0o755)
    subprocess.run(["git", "-C", str(root), "config", "core.hooksPath", str(hook.parent)], check=True)
    before_wt = subprocess.run(["git", "-C", str(root), "worktree", "list", "--porcelain"], capture_output=True, text=True, check=True).stdout

    code, out, err = _tag_team_run(tmp_path, "repo", "--worktree-base", "trees")

    assert (code, err) == (1, "")
    assert "the hook says no" in out
    assert not list((tmp_path / "trees").iterdir())
    branches = subprocess.run(["git", "-C", str(root), "branch", "--list", "tag-team/*"], capture_output=True, text=True, check=True)
    assert branches.stdout == ""
    after_wt = subprocess.run(["git", "-C", str(root), "worktree", "list", "--porcelain"], capture_output=True, text=True, check=True).stdout
    assert after_wt == before_wt


@pytest.mark.skipif(os.name != "nt", reason="only git on Windows stops at 260 characters")
def test_tag_team_says_what_helps_when_a_path_is_too_long(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    root, _, _ = repo
    git = ("git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t.local", "-c", "commit.gpgsign=false")
    blob = subprocess.run([*git, "rev-parse", "HEAD:pay.py"], capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run([*git, "config", "core.longpaths", "false"], check=True)
    subprocess.run([*git, "update-index", "--add", "--cacheinfo", f"100644,{blob},{'d' * 120}/{'f' * 120}.py"], check=True)
    subprocess.run([*git, "commit", "-qm", "a long path"], check=True)
    before_wt = subprocess.run(["git", "-C", str(root), "worktree", "list", "--porcelain"], capture_output=True, text=True, check=True).stdout

    code, out, err = _tag_team_run(tmp_path, "repo", "--worktree-base", "trees")

    assert (code, err) == (1, "")
    assert "Filename too long" in out and "core.longpaths true" in out
    assert not list((tmp_path / "trees").iterdir())
    branches = subprocess.run(["git", "-C", str(root), "branch", "--list", "tag-team/*"], capture_output=True, text=True, check=True)
    assert branches.stdout == ""
    after_wt = subprocess.run(["git", "-C", str(root), "worktree", "list", "--porcelain"], capture_output=True, text=True, check=True).stdout
    assert after_wt == before_wt


def test_replay_injects_utf8_files_losslessly(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    """Injected git-show files must keep exact UTF-8 bytes even when the host locale is not UTF-8."""
    root, _, _ = repo
    expected_bytes = "MSG = 'Hours → pay · café ❌'\n".encode("utf-8")
    subprocess.run(["git", "-C", str(root), "config", "core.autocrlf", "false"], check=True, capture_output=True)
    (root / "held_out.py").write_bytes(expected_bytes)
    subprocess.run(
        ["git", "-C", str(root), "add", "held_out.py"], check=True, capture_output=True
    )
    subprocess.run(
        [
            "git", "-C", str(root),
            "-c", "user.name=T", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
            "commit", "-q", "-m", "Add held-out utf8 file",
        ],
        check=True,
        capture_output=True,
    )
    commit = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], encoding="utf-8").strip()
    wt = tmp_path / "wt"
    wt.mkdir()
    check_py = tmp_path / "check_bytes.py"
    check_py.write_text(
        "from pathlib import Path\n"
        f"assert Path('held_out.py').read_bytes() == {expected_bytes!r}\n"
        "print('1 passed')\n",
        encoding="utf-8",
    )
    script = (
        "import os, sys\n"
        "from pathlib import Path\n"
        "from prism.replay import OutputSetSpec, _evaluate_output_set\n"
        f"spec = OutputSetSpec(name='O0', verify_cmd='\"' + sys.executable + '\" \"{check_py.as_posix()}\"', "
        f"commit={commit!r}, inject_files=('held_out.py',))\n"
        f"res = _evaluate_output_set(Path({str(root)!r}), Path({str(wt)!r}), spec, os.environ)\n"
        "assert res['passed'], res\n"
        "print('INJECT_OK')\n"
    )

    code, out, err = _spawn(tmp_path, "-c", script)

    assert (code, err) == (0, "")
    assert "INJECT_OK" in out


def test_eidophone_reads_utf8_git_history(repo: tuple[Path, str, str]) -> None:
    """`analyze_modal_mismatch` must decode raw UTF-8 filenames from `git log --name-only`."""
    root, _, _ = repo
    script = (
        "import json\n"
        "from types import SimpleNamespace\n"
        "from prism.eidophone import analyze_modal_mismatch\n"
        "g = SimpleNamespace(nodes=['pay.py', '\\u00c1ngel.py'], undirected_adj=[[], []])\n"
        "res = analyze_modal_mismatch('.', g, min_cochanges=1)\n"
        "print(json.dumps({'commits': res['commits_scanned'], 'err': res.get('error')}))\n"
    )

    code, out, err = _spawn(root, "-c", script)

    assert (code, err) == (0, "")
    data = json.loads(out)
    assert data["err"] is None and data["commits"] >= 1


def test_worker_text_stdio_matches_parent_utf8_pipe(tmp_path: Path) -> None:
    """A plain text-mode Python worker must agree on UTF-8 with hub and tag_team pipes."""
    (tmp_path / "pay.py").write_text('def pay(hours):\n    """Hours → pay."""\n    return hours\n', encoding="utf-8")
    (tmp_path / "text_worker.py").write_text(
        "import sys\n"
        "brief = sys.stdin.read()\n"
        "heard = 'whole' if 'Hours → pay' in brief else 'garbled'\n"
        "print(f'text {heard} café → ✓')\n",
        encoding="utf-8",
    )
    expected = "text whole café → ✓"

    dispatch = (
        "import sys\nfrom pathlib import Path\nfrom prism.hub import NodeBroker\n"
        "broker = NodeBroker(Path('.'), state_dir=Path('hub_state'))\n"
        "broker.add_node('N1', 'Hours \\u2192 pay')\n"
        "print(ascii(broker.dispatch_node('N1', cmd_override=[sys.executable, 'text_worker.py'], timeout=20)['found']))\n"
    )
    code, out, err = _spawn(tmp_path, "-c", dispatch)
    assert (code, err) == (0, "")
    assert out.strip() == ascii(expected)

    worker = f'"{Path(sys.executable).as_posix()}" "{(tmp_path / "text_worker.py").as_posix()}"'
    code2, _, err2 = _spawn(
        tmp_path, "-m", "prism.tag_team", "run", "--root", ".", "--paths", "pay.py", "--task", "Check pay",
        "--runner", "cmd", "--cmd-template", worker, "--exec", "--timeout", "20", "--state-dir", "tt_state",
    )
    assert (code2, err2) == (0, "")
    (log,) = (tmp_path / "tt_state").rglob("*.raw.log")
    assert log.read_text(encoding="utf-8").strip() == expected


# --------------------------------------------------------------------------- ended early


def _read_only(lines: int, cwd: Path, *argv: str) -> tuple[int, bytes]:
    """Run Python, read some lines and leave, as ``head`` does: ``(exit code, stderr)``."""
    env = {**os.environ, "PYTHONPATH": str(PRISM_ROOT)}
    if lines == 0:
        r_fd, w_fd = os.pipe()
        os.close(r_fd)
        try:
            with subprocess.Popen([sys.executable, *argv], cwd=cwd, env=env, stdout=w_fd, stderr=subprocess.PIPE) as proc:
                os.close(w_fd)
                w_fd = -1
                assert proc.stderr is not None
                err = proc.stderr.read()
            return proc.returncode, err
        finally:
            if w_fd >= 0:
                os.close(w_fd)
    # bufsize=0: take these lines and no more. Python 3.14 reads 128 KB ahead otherwise.
    with subprocess.Popen([sys.executable, *argv], cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0) as proc:
        assert proc.stdout is not None and proc.stderr is not None
        assert all(proc.stdout.readline() for _ in range(lines))
        proc.stdout.close()
        err = proc.stderr.read()
    return proc.returncode, err


@pytest.mark.parametrize("lines", [0, 1], ids=["already gone", "after one line"])
def test_a_reader_may_leave_before_the_end(tmp_path: Path, lines: int) -> None:
    """``prism . | head`` is how people look at a large map."""
    functions = "".join(f"def function_{n}(value):\n    return value\n" for n in range(4000))
    (tmp_path / "large.py").write_text(functions, encoding="utf-8")

    assert _read_only(lines, tmp_path, "-m", "prism", ".") == (1, b"")


@pytest.mark.parametrize("result, ends_with", [(0, 1), (2, 2)], ids=["success", "a finding"])
def test_output_still_in_the_buffer_that_nobody_reads_is_no_success(tmp_path: Path, result: int, ends_with: int) -> None:
    """The command is done, and its last lines are in Python's buffer: up to 8 KB, and 128 KB since 3.14."""
    command = f"from prism._safe_io import ends_quietly\n@ends_quietly\ndef main():\n    print('done')\n    return {result}\nraise SystemExit(main())\n"
    assert _read_only(0, tmp_path, "-c", command) == (ends_with, b"")


def test_a_check_keeps_its_result_though_nobody_reads_the_report(project: Path) -> None:
    assert _read_only(0, project, "-m", "prism.watchdog", "trajectory.json") == (2, b"")


@pytest.mark.parametrize("entry", ENTRY_POINTS)
def test_ctrl_c_shows_no_traceback(tmp_path: Path, entry: str) -> None:
    module, main = entry.split(":")
    script = (
        f"import sys\nimport {module} as command\n"
        "def ctrl_c():\n    raise KeyboardInterrupt\n"
        f"command._utf8_output = ctrl_c\nsys.exit(command.{main}([]))\n"
    )

    code, out, err = _spawn(tmp_path, "-c", script)

    assert (out, err) == ("", "")
    assert code in (-2, 0xC000013A)  # how POSIX and Windows mark a program that Ctrl+C ended


@pytest.mark.skipif(not os.access("/dev/full", os.W_OK), reason="needs writable Linux /dev/full")
def test_a_full_disk_is_still_an_error(tmp_path: Path) -> None:
    env = {**os.environ, "PYTHONPATH": str(PRISM_ROOT)}
    with open("/dev/full", "w") as full:
        proc = subprocess.run([sys.executable, "-m", "prism", "--help"], cwd=tmp_path, env=env, stdout=full, stderr=subprocess.PIPE)

    assert proc.returncode != 0 and b"No space left" in proc.stderr


def test_ends_quietly_preserves_unrelated_oserror_and_interrupts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unrelated OSErrors must never emit stray stdout or be swallowed, and Ctrl+C must not be masked."""
    import io
    from prism._safe_io import ends_quietly

    buf = io.StringIO()
    monkeypatch.setattr(sys, "stdout", buf)

    @ends_quietly
    def missing_file() -> int:
        raise FileNotFoundError("no such file")

    with pytest.raises(FileNotFoundError):
        missing_file()
    assert buf.getvalue() == ""

    r_fd, w_fd = os.pipe()
    os.close(r_fd)
    broken = os.fdopen(w_fd, "w", buffering=8192)
    monkeypatch.setattr(sys, "stdout", broken)
    try:
        @ends_quietly
        def missing_while_piped() -> int:
            raise FileNotFoundError("still missing")

        with pytest.raises(FileNotFoundError):
            missing_while_piped()

        @ends_quietly
        def ctrl_c_buffered() -> int:
            print("buffered output", end="")
            raise KeyboardInterrupt

        with pytest.raises(KeyboardInterrupt):
            ctrl_c_buffered()

        @ends_quietly
        def exit_two_buffered() -> int:
            print("buffered output", end="")
            raise SystemExit(2)

        with pytest.raises(SystemExit) as exc_info:
            exit_two_buffered()
        assert exc_info.value.code == 2
    finally:
        monkeypatch.undo()
        try:
            broken.close()
        except OSError:
            pass
