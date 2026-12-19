"""Comments aren't code, and a path like "C:\\Temp\\" ends where it ends, in PowerShell, VB, batch, C#, SQL and others too."""

from __future__ import annotations

import time

import pytest

from prism._comments import comment_and_string, without_comments_and_strings
from prism.blind_prime import alpha_normalize_source
from prism.demand_cache import compute_node_ids
from prism.fluor import _extract_epitope_line_positions
from prism.isomers import fingerprint_function_structure
from prism.radiation import strip_comments_and_strings
from prism.skeleton import extract_skeleton

# Words that mean something in code, an apostrophe and an inch sign
NOTE = "if it's empty return, do not throw; for each one while we open and eval(it) in a 19\" rack"

POWERSHELL = "function Get-Total($Orders) {{\n{note}  foreach ($o in $Orders) {{ $sum += $o }}\n  return $sum\n}}\n"
VB = "Public Function GetTotal(orders As Integer) As Integer\n{note}    If orders > 1 Then\n        orders = orders * 2\n    End If\n    GetTotal = orders\nEnd Function\n"
BATCH = ":total\n{note}set /a n=%1*2\nif %n% gtr 1 echo %n%\nexit /b 0\n"
LANGUAGES = {
    "PowerShell": ("a.ps1", POWERSHELL, f"  # {NOTE}\n"),
    "PowerShell block": ("a.psm1", POWERSHELL, f"  <#\n  .SYNOPSIS\n    {NOTE}\n  #>\n"),
    "PowerShell after code": ("a.ps1", POWERSHELL.replace("return $sum\n", "return $sum{note}").replace("{{\n{note}", "{{\n"), f" # {NOTE}\n"),
    "VB": ("a.vb", VB, f"    ' {NOTE}\n"),
    "VBA": ("a.BAS", VB, f"    Rem {NOTE}\n"),
    "VBA class": ("a.cls", VB, f"    ' {NOTE}\n"),
    "VBScript": ("a.vbs", VB, f"    x = 1 : rem {NOTE}\n"),
    "batch": ("a.cmd", BATCH, f"rem {NOTE}\n"),
    "batch label": ("a.bat", BATCH, f"  :: {NOTE}\n"),
    "batch after code": ("a.bat", BATCH.replace("exit /b 0\n", "exit /b 0{note}").replace("total\n{note}", "total\n"), f" & rem {NOTE}\n"),
    "C#": ("a.cs", "int GetTotal(int[] orders) {{\n{note}  foreach (var o in orders) {{ n += o; }}\n  return n;\n}}\n", f"  // {NOTE}\n"),
    "shell": ("a.sh", "get_total() {{\n{note}  for o in $1; do n=$((n + o)); done\n  echo $n\n}}\n", f"  # {NOTE}\n"),
    "Ruby": ("a.rb", "def get_total(orders)\n{note}  orders.each {{ |o| n += o }}\n  return n\nend\n", f"  # {NOTE}\n"),
    "Perl": ("a.pl", "sub get_total {{\n{note}  for my $o (@_) {{ $n += $o; }}\n  return $n;\n}}\n", f"  # {NOTE}\n"),
    "R": ("a.R", "get_total <- function(orders) {{\n{note}  for (o in orders) {{ n <- n + o }}\n  return(n)\n}}\n", f"  # {NOTE}\n"),
    "SQL": ("a.sql", "CREATE FUNCTION get_total(x int) RETURNS int AS $$\nBEGIN\n{note}  RETURN x * 2;\nEND;\n$$ LANGUAGE plpgsql;\n", f"  -- {NOTE}\n"),
    "Lua": ("a.lua", "function get_total(orders)\n{note}  for _, o in ipairs(orders) do n = n + o end\n  return n\nend\n", f"  --[[ {NOTE}\n  ]]\n"),
    "AutoHotkey": ("a.ahk", "GetTotal(orders) {{\n{note}  for i, o in orders\n    n += o\n  return n\n}}\n", f"  ; {NOTE}\n"),
}


def _filled(language: str, *, note: bool) -> tuple[str, str]:
    path, source, text = LANGUAGES[language]
    return path, source.format(note=text if note else " &\n" if "batch after" in language else "\n" if "after" in language else "")


def _blind(source: str, path: str) -> list[str]:
    return [line.strip() for line in alpha_normalize_source(source, path).blind_source.splitlines() if line.strip()]


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_comment_changes_no_result(language: str) -> None:
    path, without = _filled(language, note=False)
    _, with_note = _filled(language, note=True)
    assert NOTE in with_note
    if language == "VBScript":
        without = without.replace("As Integer\n", "As Integer\n    x = 1 :\n", 1)

    def atoms(source: str) -> tuple[str, ...]:
        return fingerprint_function_structure(source, path=path).op_sequence

    def marks(source: str) -> dict[str, int]:
        return {tag: len(lines) for tag, lines in _extract_epitope_line_positions(source, path).items()}

    assert atoms(with_note) == atoms(without)  # isomers
    assert marks(with_note) == marks(without)  # fluor
    assert strip_comments_and_strings(with_note, path).split() == strip_comments_and_strings(without, path).split()  # radiation, chem
    assert _blind(with_note, path) == _blind(without, path)  # blind map, phase-delta, primes


@pytest.mark.parametrize("language", ["PowerShell", "VB", "VBA", "batch", "shell", "SQL", "AutoHotkey"])
def test_a_new_comment_is_no_change_in_a_session(language: str) -> None:
    path, source, note = LANGUAGES[language]
    ids = []
    for text in (source.format(note=""), source.format(note=note)):
        event = max(extract_skeleton(text, path), key=lambda ev: ev.end_line - ev.start_line)
        ids.append(compute_node_ids([event], {path: text})[0][event.event_id])
    assert ids[0] == ids[1]


@pytest.mark.parametrize(
    ("path", "source", "kept"),
    [
        ("a.ps1", 'function Copy-It {\n  $to = "C:\\Temp\\"\n  $secretTotal = Get-It "x"\n}\n', '"C:\\Temp\\"'),
        ("a.ps1", "function Copy-It {\n  $to = 'C:\\Temp\\'\n  $secretTotal = Get-It 'x'\n}\n", "'C:\\Temp\\'"),
        ("a.ps1", 'function Copy-It {\n  $to = "$(Get-It "C:\\Temp" "it\'s")"\n  $secretTotal = Get-It "x"\n}\n', '"$(Get-It "C:\\Temp" "it\'s")"'),
        ("a.ps1", "function Copy-It {\n  $to = @'\nit's \"one\n'@\n  $secretTotal = Get-It 'x'\n}\n", "@'\nit's \"one\n'@"),
        ("a.vb", 'Sub CopyIt()\n  path = "C:\\Temp\\"\n  secretTotal = GetIt("x")\nEnd Sub\n', '"C:\\Temp\\"'),
        ("a.bas", 'Sub CopyIt()\n  path = "say ""it\'s"""\n  secretTotal = GetIt("x")\nEnd Sub\n', '"say ""it\'s"""'),
        ("a.cmd", 'set "to=C:\\Temp\\"\ncall :secretTotal "x"\n', '"to=C:\\Temp\\"'),
        ("a.cs", 'void CopyIt() {\n  var to = @"C:\\Temp\\";\n  var secretTotal = GetIt("x");\n}\n', '@"C:\\Temp\\"'),
        ("a.cs", 'void CopyIt() {\n  var to = $@"C:\\Temp\\";\n  var secretTotal = GetIt("say \\"x\\"");\n}\n', '"say \\"x\\""'),
        ("a.sql", "SELECT 'C:\\Temp\\', secretTotal FROM orders WHERE name = 'x'\n", "'C:\\Temp\\'"),
        ("a.ahk", 'CopyIt() {\n  to := "C:\\Temp\\"\n  secretTotal := GetIt("x")\n}\n', '"C:\\Temp\\"'),
    ],
)
def test_a_path_ends_at_its_quote(path: str, source: str, kept: str) -> None:
    blind = alpha_normalize_source(source, path).blind_source
    assert kept in blind  # strings stay as they are
    assert "secretTotal" not in blind and "GetIt" not in blind.replace(kept, "") and "Get-It" not in blind.replace(kept, "")
    assert "secretTotal" in without_comments_and_strings(source, path)  # type: ignore[operator]


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("a.sh", "echo $# ${#list} a#b"),
        ("a.ps1", "${#odd} = $x#y"),
        ("a.pl", "print $#list;"),
        ("a.vb", 'x = "it\'s" & remark'),
        ("a.cmd", "echo remove it"),
        ("a.cmd", "remote it"),
        ("a.cmd", "goto :eof"),
        ("a.ahk", "x := a;b"),
        ("a.yaml", "color: a#b"),
    ],
)
def test_a_sign_inside_a_word_is_no_comment(path: str, source: str) -> None:
    comment, _string = comment_and_string(path, source)  # type: ignore[misc]
    stripped = without_comments_and_strings(source, path, string='"it\'s"')
    assert stripped == source, comment


@pytest.mark.parametrize(
    ("path", "source", "kept"),
    [
        ("a.sh", "awk '\n  # a \"sum\"\n  /pay/ { total += $2 }\n' \"$1\" | sort\nrun_it # all\n", "awk | sort run_it"),
        ("a.bash", "curl -d '{\n  \"a\": 1\n}' $url; run_it\n", "curl -d $url; run_it"),
        ("a.sh", "awk '{ print \"'\"$x\"'\"\n  }' $f; run_it\n", "awk $f; run_it"),
        ("a.sh", "echo 'don'\\''t\nstop'; run_it\n", "echo \\' ; run_it"),
        ("a.sh", "a=$'it\\'s' b=2\nrun_it 'x\ny'\n", "a= b=2 run_it"),
        ("a.zsh", "awk -F':' '{print $1}' $f\nrun_it\n", "awk -F $f run_it"),
        ("a.sh", "grep 'it$' $f\nrun_it 'x'\n", "grep $f run_it"),
        ("a.fish", "echo 'don\\'t'; run_it\necho '\n  don\\'t\n'; run_it\n", "echo ; run_it echo ; run_it"),
        # Text between commands may hold a single apostrophe
        ("a.sh", "cat <<EOF\nDon't stop\nEOF\nrun_it\ncat <<EOF\nIt's done\nEOF\n", "cat <<EOF Don't stop EOF run_it cat <<EOF It's done EOF"),
        ("a.sh", "cat <<EOF\n'tis so\nEOF\nrun_it\necho don't\n", "cat <<EOF 'tis so EOF run_it echo don't"),
        ("a.sh", "echo \\'\nrun_it\necho \\'\n", "echo \\' run_it echo \\'"),
        ("a.sh", "set a {' ''}\nrun_it\nset b {' ''}\n", "set a { '} run_it set b { '}"),
    ],
)
def test_a_shell_string_may_take_several_lines(path: str, source: str, kept: str) -> None:
    for text in (without_comments_and_strings(source, path), strip_comments_and_strings(source, path)):
        assert text is not None and text.split() == kept.split()
        assert text.count("\n") == source.count("\n")
        assert [i for i, line in enumerate(text.split("\n")) if "run_it" in line] == [i for i, line in enumerate(source.split("\n")) if "run_it" in line]


@pytest.mark.parametrize(
    ("path", "source", "kept"),
    [
        ("a.rb", "total=42# draft\n", "total=42"),
        ("a.rb", 'name = "a#{b}"# draft\n', "name ="),
        ("a.rb", "total =# draft\n  5\n", "total = 5"),
        ("a.r", "total <- 5# draft\n", "total <- 5"),
        ("a.toml", "total=5# draft\n", "total=5"),
        # A pattern, a letter and a string over several lines hold a `#` too
        ("a.rb", "a = [/\\A#/, /\\s#/, /[#,]/, /#/, ?#]\n", "a = [/\\A#/, /\\s#/, /[#,]/, /#/, ?#]"),
        ("a.rb", 'a = "x#{b}\n  y#{c}"\n', 'a = "x#{b} y#{c}"'),
        # Elsewhere it needs a space before it
        ("a.pl", "$n = $#list; s#a#b#;\n", "$n = $#list; s#a#b#;"),
        ("a.yml", "total: 5#draft\n", "total: 5#draft"),
        ("a.sh", "git show a#b\n", "git show a#b"),
    ],
)
def test_a_comment_right_after_a_value(path: str, source: str, kept: str) -> None:
    for text in (without_comments_and_strings(source, path), strip_comments_and_strings(source, path)):
        assert text is not None and text.split() == kept.split()


@pytest.mark.parametrize("path", ["a.sh", "a.fish", "a.rb", "a.r", "a.toml"])
@pytest.mark.parametrize("quote", ["'", '"'])
def test_a_line_of_escaped_quotes_is_read_once(path: str, quote: str) -> None:
    """It used to take four times as long for twice as many: 11 seconds for these."""
    line = f"x\\{quote}" * 20_000
    began = time.perf_counter()
    assert without_comments_and_strings(line + "\nrun_it\n", path) == line + "\nrun_it\n"
    assert time.perf_counter() - began < 3


def test_members_are_still_seen() -> None:
    assert "->count" in alpha_normalize_source("sub f {\n  return $orders->count;\n}\n", "a.pl").blind_source
    assert "::count" in alpha_normalize_source("def f\n  Orders::count\nend\n", "a.rb").blind_source


def test_the_lines_keep_their_numbers() -> None:
    source = "<#\n one\n two\n#>\n$a = @\"\nthree\nfour\n\"@\nGet-Total # five\r\nGet-More\n"
    for text in (without_comments_and_strings(source, "a.ps1"), strip_comments_and_strings(source, "a.ps1")):
        assert text is not None and text.count("\n") == source.count("\n")
        assert [i for i, line in enumerate(text.split("\n")) if line.strip()] == [4, 8, 9]


def test_the_ending_cls_belongs_to_three_languages() -> None:
    assert comment_and_string("a.cls", "Public Sub Go()\nEnd Sub\n") is not None
    assert comment_and_string("a.cls", "public class Go {\n  String a = 'x';\n}\n") is None  # Salesforce
    assert comment_and_string("a.cls", "\\ProvidesClass{go}\n") is None  # LaTeX


def test_languages_like_c_and_python_are_left_to_their_own_patterns() -> None:
    for name in ("a.py", "a.js", "a.ts", "a.rs", "a.c", "a.go", "a.java", "a.md", "Makefile", ""):
        assert comment_and_string(name, "x") is None


def test_empty_powershell_here_strings_and_inline_block_comments() -> None:
    from prism.skeleton_types import is_comment_line

    for sep in ("\n", "\r\n"):
        ps = f'function F {{\n  $a = @"{sep}"@\n  if ($secretTotal) {{ return 1 }}\n  $b = @"{sep}ok{sep}"@\n}}\n'
        cleaned = without_comments_and_strings(ps, "a.ps1")
        assert cleaned is not None and "secretTotal" in cleaned and "return 1" in cleaned
        assert "secretTotal" not in alpha_normalize_source(ps, "a.ps1").blind_source

    assert not is_comment_line("/* doc */ x = 1;", "a.cs")
    assert not is_comment_line("<# doc #> Get-Total", "a.ps1")
    assert not is_comment_line("--[[ doc ]] return x", "a.lua")
    assert not is_comment_line("/* doc */ SELECT 1;", "a.sql")
    assert is_comment_line("/* doc */   ", "a.cs")
    assert is_comment_line("<# unclosed", "a.ps1")

    # Inline block comments keep adjacent tokens separated and multiline comments preserve line breaks
    assert "return" in (without_comments_and_strings("return--[[x]]eval()", "a.lua") or "").split()
    assert "SELECT" in (without_comments_and_strings("SELECT/*c*/id", "a.sql") or "").split()
    cs_blind = alpha_normalize_source("int/* a\n */value;\n", "a.cs").blind_source
    assert "int\n" in cs_blind and "intv" not in cs_blind
    cs_inline = alpha_normalize_source("int/* a */value;\n", "a.cs").blind_source
    assert "int " in cs_inline and "intv" not in cs_inline

    # Lua long bracket strings, C# 4-quote raw strings, batch escaped ^&, and VB/Apex .cls context
    lua_src = "s = [[hello -- note]]; secretCall(x)\n"
    lua_blind = alpha_normalize_source(lua_src, "a.lua").blind_source
    assert "[[hello -- note]]" in lua_blind and "secretCall" not in lua_blind

    cs_raw = 'var s = """"a """ eval(x) b""""; secretCall();\n'
    assert not any(_extract_epitope_line_positions(cs_raw, "a.cs").values())
    assert '""""a """ eval(x) b""""' in alpha_normalize_source(cs_raw, "a.cs").blind_source

    assert "rem text" in (without_comments_and_strings("echo a ^& rem text\n", "a.cmd") or "")

    apex_cls = "public class Foo {\n  /*\n  End If\n  */\n  String x = 'ok';\n}\n"
    assert comment_and_string("Foo.cls", apex_cls) is None

    cls_without = VB.format(note="")
    cls_with = VB.format(note=f"    ' {NOTE}\n")
    ids = []
    for text in (cls_without, cls_with):
        ev = max(extract_skeleton(text, "Orders.cls"), key=lambda e: e.end_line - e.start_line)
        ids.append(compute_node_ids([ev], {"Orders.cls": text})[0][ev.event_id])
    assert ids[0] == ids[1]
