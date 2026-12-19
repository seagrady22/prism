"""Every command reads the files people really have: UTF-16 from PowerShell, a stray Ctrl-Z, one locked file."""
from __future__ import annotations

import codecs
import json
from pathlib import Path
import re
import subprocess
from typing import Any

import pytest

from prism import bio_primitives, hub, prompt_lint, watchdog
from prism._safe_io import decoded, read_text_file, safe_collect_source_files, text_of
from prism.cli import main
from prism.mcp_server import PrismMCPServer
from prism.py_to_cpp_tagger import tag_repo_for_py_to_cpp
from prism.replay import build_prism_context_block
from prism.timelapse import trace_commit_timelapses

CODE = "def greet(name):\n    # naïve → ok\n    return eval(name)\n"


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "utf-16-be", "utf-32", "utf-32-be"])
@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_the_encoding_is_read_from_the_file(tmp_path: Path, encoding: str, newline: str) -> None:
    mark = "\ufeff" if encoding in ("utf-16-be", "utf-32-be") else ""
    path = tmp_path / "app.py"
    path.write_bytes((mark + CODE.replace("\n", newline)).encode(encoding))
    assert read_text_file(path) == CODE
    sources, unreadable = safe_collect_source_files([str(path)], skip_dirs=frozenset(), allowed_suffixes={".py"})
    assert list(sources.values()) == [CODE]
    assert unreadable == []


OLDER = [
    ("cp1252", "def begrüßung():\r\n    return 'Grüße für Zoë'\r\n"),
    ("cp1251", "def счет():\r\n    return 'итого'\r\n"),
    ("cp932", "def 合計():\r\n    return '表示する'\r\n"),
]


@pytest.mark.parametrize(("charset", "text"), OLDER)
def test_a_file_in_this_computers_older_character_set_keeps_its_letters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, charset: str, text: str
) -> None:
    monkeypatch.setattr("prism._safe_io._own_charset", lambda: charset)
    raw = text.encode(charset)
    assert decoded(raw) == (text, charset)
    path = tmp_path / "old.py"
    path.write_bytes(raw)
    plain = text.replace("\r\n", "\n")
    sources, _ = safe_collect_source_files([str(path)], skip_dirs=frozenset(), allowed_suffixes={".py"})
    assert [read_text_file(path), text_of(raw), *sources.values()] == [plain] * 3


def test_a_file_in_a_foreign_character_set_is_read_as_it_says_or_as_the_usual_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("prism._safe_io._own_charset", lambda: "utf-8")  # Linux and macOS
    assert decoded("SELECT 'Aufträge' -- größer".encode("cp1252")) == ("SELECT 'Aufträge' -- größer", "cp1252")
    for head, name in [("#!/usr/bin/env python\n# -*- coding: windows-1251 -*-\n", "cp1251"), ("<?xml version='1.0' encoding='koi8-r'?>\n", "koi8-r")]:
        assert decoded((head + "итого").encode(name)) == (head + "итого", name)
        assert decoded(("\n\n" + head + "für").encode("cp1252"))[1] == "cp1252"  # only the first two lines count
    for wrong in ("no-such-set", "rot13", "undefined", "utf-8", "utf-16", "utf-16-le", "utf-32", "unicode-escape", "raw-unicode-escape", "utf-7", "idna", "cp037"):
        text = f"# coding: {wrong}\nname = 'für'\n "  # even byte length exercises UTF-16 decoding too
        assert decoded(text.encode("cp1252")) == (text, "cp1252")
    assert decoded(b"# coding: unicode-escape\n# \\xff\\ndef ghost(): pass\n\xe9") == (
        "# coding: unicode-escape\n# \\xff\\ndef ghost(): pass\né",
        "cp1252",
    )
    assert decoded(b'# coding: gbk\nx="\xc3\xa9"\n') == ('# coding: gbk\nx="茅"\n', "gbk")
    for non_header in (b'encoding="cp1251"\nf\xfcr\n', b"x='coding: cp1251'\nf\xfcr\n", b"# decoding=cp1251\nf\xfcr\n", b"#1\r#2\r# coding: cp1251\rf\xfcr\r"):
        assert decoded(non_header)[1] == "cp1252" and "für" in decoded(non_header)[0]
    assert decoded(b"name = 'f\xfcr \x81'\n") == ("name = 'für \ufffd'\n", "cp1252")  # 0x81 means nothing in cp1252


def test_a_damaged_place_does_not_turn_utf8_into_an_older_character_set() -> None:
    good = "name = 'für größere Aufträge'\n"
    assert decoded(good.encode() + b"cut = '\xc3'\n") == (good + "cut = '\ufffd'\n", "")
    assert decoded("mark = '\ufffd'\n".encode()) == ("mark = '\ufffd'\n", "")
    assert decoded(b"\xef\xbf\xbd\xff") == ("\ufffd\ufffd", "")
    assert decoded(codecs.BOM_UTF8 + b"x = '\xfc'\n") == ("x = '\ufffd'\n", "")


def test_the_map_and_the_server_read_an_older_character_set_and_say_which(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("prism._safe_io._own_charset", lambda: "cp1252")
    charset, text = OLDER[0]
    maps, spans, notes, packed_notes = [], [], [], []
    for encoding in ("utf-8", charset):
        folder = tmp_path / encoding
        folder.mkdir()
        (folder / "old.py").write_bytes(text.encode(encoding))
        (folder / "note.sql").write_bytes("SELECT 'Aufträge'\r\n".encode(encoding))
        monkeypatch.chdir(folder)
        assert main(["."]) == 0
        maps.append(capsys.readouterr().out + build_prism_context_block(folder, ["old.py"], task="")[0])
        server = PrismMCPServer(allowed_roots=[str(folder)])
        answer = server.tool_prism_hydrate({"path": "old.py", "event_ids": ["begrüßung"]})
        spans.append(answer["spans"])
        notes.append(answer.get("note", ""))
        packed = server.tool_prism_skeleton({"paths": ["old.py"], "pack": "lossless"})["packed_ids"]
        packed_answer = server.tool_prism_hydrate({"path": "old.py", "packed_ids": packed})
        assert packed_answer["ok"]
        packed_sql = server.tool_prism_skeleton({"paths": ["note.sql"], "pack": "lossless"})["packed_ids"]
        sql_answer = server.tool_prism_hydrate({"path": "note.sql", "packed_ids": packed_sql})
        assert sql_answer["ok"] and "Aufträge" in sql_answer["spans"][0]["source"]
        packed_notes.append((packed_answer.get("note", ""), sql_answer.get("note", "")))
    assert "begrüßung" in maps[0] and maps[0] == maps[1]
    assert "Grüße für Zoë" in spans[0][0]["source"] and spans[0] == spans[1]
    expected_note = "The file is in cp1252, not UTF-8. Keep that when you write it."
    assert notes == ["", expected_note]
    assert packed_notes == [("", ""), (expected_note, expected_note)]


def test_empty_and_short_files_decode_cleanly(tmp_path: Path) -> None:
    for name, raw, expected in [("empty.py", b"", ""), ("one.py", b"x", "x"), ("bom_only.py", codecs.BOM_UTF8, "")]:
        p = tmp_path / name
        p.write_bytes(raw)
        assert read_text_file(p) == expected


def test_a_ctrl_z_does_not_hide_the_rest_of_a_file(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_bytes(b"# note\x1a end of note\r\n" + CODE.encode())
    sources, _ = safe_collect_source_files([str(tmp_path)], skip_dirs=frozenset(), allowed_suffixes={".py"})
    assert "return eval(name)" in "".join(sources.values())


def test_a_utf16_file_is_mapped_like_any_other(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    seen = []
    for encoding in ("utf-8", "utf-16"):
        folder = tmp_path / encoding
        folder.mkdir()
        (folder / "app.py").write_bytes(CODE.encode(encoding))
        monkeypatch.chdir(folder)
        per_cmd = []
        for command, needle in (
            (["."], "greet"),
            (["chem", "."], "greet"),
            (["isomers", "."], "files=1"),
            (["xray", ".", "--json"], '"files_parsed": 1'),
        ):
            assert main(command) == 0
            out = capsys.readouterr().out
            assert needle in out, f"missing {needle!r} in {command}: {out!r}"
            per_cmd.append(out if command[0] != "xray" else json.loads(out)["compression"])
        seen.append(per_cmd)
    assert seen[0] == seen[1]


def test_a_diff_redirected_by_powershell_is_linted_like_any_other(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    task = tmp_path / "task.md"
    task.write_text("Goal: greet people by name in app.py. Verify: pytest -q.\n", encoding="utf-8")
    diff = "diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-def greet():\n+def greet(name):\n"
    seen = []
    for encoding in ("utf-8", "utf-16"):
        (tmp_path / "landed.diff").write_bytes(diff.replace("\n", "\r\n").encode(encoding))
        prompt_lint.main(["--file", str(task), "--diff", str(tmp_path / "landed.diff"), "--json"])
        seen.append(json.loads(capsys.readouterr().out))
    assert seen[0] == seen[1]


def test_the_hub_hands_a_worker_notes_written_by_powershell(tmp_path: Path) -> None:
    (tmp_path / "notes.md").write_bytes("# Naïve plan\r\n\r\nGreet → done\r\n".encode("utf-16"))
    sources, _ = hub._load_node_sources(tmp_path, ["notes.md"])
    assert sources == {"notes.md": "# Naïve plan\n\nGreet → done\n"}


def test_one_unreadable_file_does_not_stop_the_map(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "app.py").write_text(CODE, encoding="utf-8")
    (tmp_path / "held.py").write_text(CODE, encoding="utf-8")

    def locked(path: Path) -> str:
        if Path(path).name == "held.py":
            raise PermissionError(13, "Permission denied", str(path))
        return read_text_file(path)

    monkeypatch.setattr("prism.skeleton.read_text_file", locked)
    monkeypatch.setattr("prism.func_chem.read_text_file", locked)
    monkeypatch.chdir(tmp_path)
    assert main(["."]) == 0
    seen = capsys.readouterr()
    assert "greet" in seen.out
    assert seen.err == "Skipped held.py: Permission denied\n"
    assert main(["chem", "."]) == 1
    assert capsys.readouterr().err == "error: unreadable input path(s): held.py (PermissionError)\n"


def test_utf8_bom_works_in_json_and_ast_consumers_and_locked_cli_inputs_report_cleanly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    # UTF-8 BOM JSON (PowerShell Set-Content -Encoding UTF8) works in watchdog
    traj = tmp_path / "traj.json"
    traj.write_bytes(codecs.BOM_UTF8 + json.dumps([{"role": "assistant", "content": "ok"}]).encode("utf-8"))
    assert watchdog.main([str(traj), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["verdict"]["status"] == "ok"

    # UTF-8 BOM Python works in py_to_cpp_tagger and locked files are skipped rather than crashing
    (tmp_path / "mod.py").write_bytes(codecs.BOM_UTF8 + b"def hot(xs):\n    return sum(x * x for x in xs)\n")
    (tmp_path / "locked.py").write_text("def skip():\n    return 1\n", encoding="utf-8")
    real_read = read_text_file

    def deny_locked(path: Path | str) -> str:
        if Path(path).name == "locked.py":
            raise PermissionError("access denied")  # filename intentionally omitted
        return real_read(path)

    monkeypatch.setattr("prism.py_to_cpp_tagger.read_text_file", deny_locked)
    tagged = tag_repo_for_py_to_cpp("demo", tmp_path)
    assert tagged["functions_tagged"] >= 1

    # OSError with filename=None never prints "None" in chem, prompt_lint, watchdog, or bio_primitives
    monkeypatch.setattr("prism.func_chem.read_text_file", deny_locked)
    assert main(["chem", str(tmp_path / "locked.py")]) == 1
    err = capsys.readouterr().err
    assert "None" not in err and "locked.py" in err and "PermissionError" in err

    monkeypatch.setattr("prism.prompt_lint.read_text_file", deny_locked)
    assert prompt_lint.main(["--file", str(tmp_path / "locked.py")]) == 1
    err = capsys.readouterr().err
    assert "None" not in err and "locked.py" in err and "PermissionError" in err

    monkeypatch.setattr("prism.watchdog.read_text_file", deny_locked)
    assert watchdog.main([str(tmp_path / "locked.py")]) == 1
    err = capsys.readouterr().err
    assert "None" not in err and "locked.py" in err and "PermissionError" in err

    monkeypatch.setattr("prism.bio_primitives.read_text_file", deny_locked)
    assert bio_primitives.main(["blind-poles", str(tmp_path / "locked.py")]) == 1
    err = capsys.readouterr().err
    assert "None" not in err and "locked.py" in err and "PermissionError" in err

    monkeypatch.setattr("prism.cli.read_text_file", deny_locked)
    assert main(["narrative", str(tmp_path / "locked.py")]) == 1
    err = capsys.readouterr().err
    assert "None" not in err and "locked.py" in err and "PermissionError" in err

    # Overlong or OS-erroring paths fail cleanly without an unhandled OSError traceback across Python 3.10–3.15
    too_long = "x" * 5000
    for sub in ("chem", "narrative"):
        try:
            rc = main([sub, too_long])
        except SystemExit as exc:
            assert exc.code == 2  # Python 3.14+ returns False from exists()/is_file() on ENAMETOOLONG
        else:
            assert rc == 1 and "unreadable input path(s):" in capsys.readouterr().err

    # Discovery-time PermissionError in prism.skeleton._walk skips denied entries without crashing
    real_is_file = Path.is_file

    def fail_on_locked(self: Path) -> bool:
        if self.name == "locked.py":
            raise PermissionError("access denied")
        return real_is_file(self)

    monkeypatch.setattr(Path, "is_file", fail_on_locked)
    assert main(["narrative", str(tmp_path / "locked.py")]) == 1
    assert "unreadable input path(s):" in capsys.readouterr().err
    monkeypatch.chdir(tmp_path)
    assert main(["."]) == 0
    assert "hot" in capsys.readouterr().out


SHOP = {
    "billing.py": "import os\n\n\ndef open_total(invoices):\n    return sum(i.total - i.paid for i in invoices)\n\n\ndef export(path):\n    return open(os.path.join('out', path)).read()\n",
    "window.py": "from billing import open_total\n\n\ndef show(invoices):\n    return open_total(invoices)\n",
    "test_billing.py": "from billing import open_total\n\n\ndef test_open_total():\n    assert open_total([]) == 0\n",
}


@pytest.mark.parametrize(
    "options",
    [{"focus_top_k": 1}, {"mode": "mid_side"}, {"passthrough_below_tokens": 0}],
    ids=["which file comes first", "shared imports", "balance"],
)
def test_a_byte_order_mark_changes_no_answer_of_the_server(tmp_path: Path, options: dict[str, Any]) -> None:
    """Visual Studio and PowerShell 5.1 put one at the start of a UTF-8 file."""
    said = []
    for encoding in ("utf-8", "utf-8-sig"):
        for name, text in SHOP.items():
            (tmp_path / name).write_text(text, encoding=encoding)
        server = PrismMCPServer(allowed_roots=[str(tmp_path)])
        answer = server.tool_prism_packet({"paths": [str(tmp_path / name) for name in SHOP], "task": "open total", **options})
        said.append(re.sub(r"\b[0-9a-f]{8,}\b", "#", json.dumps(answer)))
    assert said[0] == said[1]


def test_timelapse_follows_a_function_in_a_file_with_a_byte_order_mark(tmp_path: Path) -> None:
    git = ("git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t.local", "-c", "commit.gpgsign=false")
    subprocess.run([*git, "init", "-q"], check=True)
    for message, amount in (("add", "i.total"), ("fix: paid invoices", "i.total - i.paid")):
        (tmp_path / "billing.py").write_text(f"def open_total(invoices):\n    return sum({amount} for i in invoices)\n", encoding="utf-8-sig")
        subprocess.run([*git, "add", "."], check=True)
        subprocess.run([*git, "commit", "-qm", message], check=True)
    fix = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    [report] = trace_commit_timelapses(tmp_path, [fix])
    assert (report["file"], report["symbol"], len(report["frames"])) == ("billing.py", "open_total", 2)
