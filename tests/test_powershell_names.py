"""PowerShell scripts: the map has what PowerShell's own parser sees, from the right first line to the right last one."""

from __future__ import annotations

import time

import pytest

from prism._comments import without_comments_and_strings
from prism.skeleton import extract_skeleton

NEXT = "function Get-Total {\n    5\n}\nclass Rates {\n    [int] Get() { return 5 }\n}"


def _entries(source: str) -> dict[str, tuple[str, int, int]]:
    found = extract_skeleton(source, "a.ps1")
    spans = [(e.start_line, e.end_line) for e in found]
    assert all(before[1] < after[0] for before, after in zip(spans, spans[1:])), spans
    return {e.event_id.split("::", 1)[1]: (e.kind, e.start_line, e.container_end_line or e.end_line) for e in found}


@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
@pytest.mark.parametrize(
    ("code", "kind", "name"),
    [
        ("$mode = 'Stop'", "const", "mode"),
        ("$open = '{'", "const", "open"),
        ('$text = "one\n{\ntwo"', "const", "text"),
        ("$text = 'one\n{ don''t\ntwo' + 'three'", "const", "text"),
        ('$code = @"\nclass X {\n    string s = "{";\n"@', "const", "code"),
        ('$code = @"\n$(if ($new) {\n@"\n{\n"@\n})\nclass X { }\n"@', "const", "code"),
        ('Add-Type @"\nclass X {\n"@ -Language CSharp', "block", "stmt_L1"),
        ("data Texts { ConvertFrom-StringData @'\nA = {0\n'@ }", "const", "Texts"),
        ("DATA Texts -SupportedCommand Get-It\n{\n    Get-It\n}", "const", "Texts"),
        ("configuration Site\n{\n    Node a { }\n}", "func", "Site"),
        ("[string]$script:Path = 'a'", "const", "Path"),
        ("[ValidateSet('a', 'b')] [string] $size = 'a'", "const", "size"),
        ("[Collections.Generic.Dictionary[string, int[]]]$table = $null", "const", "table"),
        ("${script:Total} = 5", "const", "Total"),
        ("$a, $b = 1, 2", "const", "a"),
        ("[Flags()] enum Bits {\n    One = 1\n}", "class", "Bits"),
        ("$list = Get-It |\n\n    # all of them\n    Sort-Object", "const", "list"),
        ("$both = $a -and\n    $b", "const", "both"),
        ("$piped = Get-It\n    | Sort-Object", "const", "piped"),
        ("$name = Join-It a`{", "const", "name"),
        ("$name = ${odd (one}", "const", "name"),
        ("function Get-It($by = { $_ }, ${Verbose})\n{\n    5\n}", "func", "Get-It"),
        (". .\\Rates.ps1\n. (Join-Path $PSScriptRoot 'Pay.ps1')", "imports", "imports"),
    ],
)
def test_nothing_hides_the_function_after_it(code: str, kind: str, name: str, newline: str) -> None:
    last = code.count("\n") + 1
    entries = _entries(f"{code}\n{NEXT}\n".replace("\n", newline))
    assert entries[name] == (kind, 1, last)
    assert entries["Get-Total"] == ("func", last + 1, last + 3)
    assert entries["Rates"] == ("class", last + 4, last + 6) and "Rates.Get" in entries


def test_a_function_in_a_block_is_an_entry() -> None:
    source = (
        "if (-not $old) {\n    $size = 1\n    # makes one\n    function New-It {\n        5\n    }\n    Set-It 2\n}\n"
        "else {\n    function Get-It { 6 }\n}\ntry {\n    Set-It 3\n}\ncatch { }\n"
    )
    entries = _entries(source)
    assert entries == {
        "stmt_L1": ("block", 1, 2),
        "New-It": ("func", 3, 6),
        "stmt_L7": ("block", 7, 7),
        "stmt_L9": ("block", 9, 9),
        "Get-It": ("func", 10, 10),
        "stmt_L12": ("block", 12, 14),
        "stmt_L15": ("block", 15, 15),
    }


def test_methods_and_properties_of_a_class() -> None:
    source = (
        "class Rates : Base {\n    [hashtable]$All = @{\n        foreach = 1\n    }\n    [scriptblock]$Do = {\n        foreach ($x in 1..5) { $x }\n    }\n"
        "    [int] Get(\n        [int]$a,\n        [int]$b,\n        [int]$c\n    )\n    {\n        return 5\n    }\n"
        "    static [Collections.Generic.List[string]]Names() { return $null }\n    Rates([int]$x) : base($x) { }\n}\n"
    )
    entries = _entries(source)
    assert entries["Rates"] == ("class", 1, 18)
    assert {name: span for name, (kind, *span) in entries.items() if kind == "method"} == {
        "Rates.Get": [8, 15], "Rates.Names": [16, 16], "Rates.Rates": [17, 17],
    }


@pytest.mark.parametrize("unfinished", ["function Get-It", "class It", "function Get-It($x)", "data Texts"])
def test_a_declaration_without_a_body_takes_no_other(unfinished: str) -> None:
    entries = _entries(f"{unfinished}\n{NEXT}\n")
    assert entries["Get-Total"] == ("func", 2, 4) and entries["Rates"] == ("class", 5, 7)


@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
@pytest.mark.parametrize(
    ("code", "kind"),
    [
        ("Text = 'one\n  } two\nthree'", "const"),
        ("Text = @'\n{ don't\n'@", "const"),
        ("Text = 'a{'", "const"),
        ("Text = 'Get-It',\n    'Set-It',\n\n    # this one too\n    'New-It'", "const"),
        ("Text =\n@{\n    Name = 'a'\n}", "class"),
        ("Text = @(\n    @{ Name = 'a' }\n)", "const"),
        ("'Text' = 'a' # {", "const"),
        ("<#\nOld = 5\n#>\nText = 'a'", "const"),
    ],
)
def test_a_key_of_a_data_file_has_its_whole_value(code: str, kind: str, newline: str) -> None:
    last = code.count("\n") + 2
    found = extract_skeleton(f"@{{\n{code}\n# the next one\nModuleVersion = '1.0'\n}}\n".replace("\n", newline), "a.psd1")
    assert [(e.event_id.split("::", 1)[1], e.kind, e.start_line, e.end_line) for e in found] == [
        ("psd1_manifest", "imports", 1, 1),
        ("key:Text", kind, 2, last),
        ("key:ModuleVersion", "const", last + 1, last + 2),
        ("psd1_close", "doc", last + 3, last + 3),
    ]


def test_a_here_string_ends_where_powershell_ends_it() -> None:
    def code(source: str) -> str | None:
        return without_comments_and_strings(source, "a.ps1", string="S")

    assert code('@"\n$(if ($x) { @"\n5\n"@ })\n"@\nGet-It\n') == "S\n\n\n\n\nGet-It\n"
    assert code('@"\n`$x = @"\n"@\nGet-It\n') == "S\n\n\nGet-It\n"  # no command, so no other one begins there
    assert code("@'\n$(@'\n'@\nGet-It\n") == "S\n\n\nGet-It\n"
    assert code('@"\n`\n"@\nGet-It\n') == "S\n\n\nGet-It\n"
    for never_closed in ('@"\na', "@'\na", '@"\n$(a'):
        assert code(never_closed + "\nGet-It\n") == "S\n\n\n"
    assert code('Write-It `"a # b') == 'Write-It `"a  '
    assert code('Write-It ``"a # b"') == 'Write-It ``S'
    assert code('@"\n$( # )\n@"\ninner\n"@\n)\nfunction Real {}\n') == "S\n\n\n\n\n)\nfunction Real {}\n"  # also the `)` of a comment counts


@pytest.mark.parametrize(
    "command",
    [
        "Get-It '\"'",
        'Get-It "b $(5)"',
        'Get-It "(" ")"',
        'Get-It "b" # c\n',
        'Get-It <# " #> 5',
        'Get-It # 5 " 6\n5',
        '1 # ( " )\n',
        '\n" "\n',
        'if ($x) { @"\nb "c" $(5)\n"@ }',
        '1 + (2 * (3 + (4 - (5 + (6 * (7)))))) + " "',
        'Write-Output "' + "(" * 20 + "#foo" + ")" * 20 + '"',
    ],
)
def test_a_command_in_a_string_ends_where_powershell_ends_it(command: str) -> None:
    """It counts round brackets, whatever quotes and comments are between them."""
    for string in (f'"a $({command}) b"', f'@"\na $({command}) b\n"@'):
        code = without_comments_and_strings(f"{string}; Get-It # d", "a.ps1", string="S")
        assert code == "S" + "\n" * string.count("\n") + "; Get-It  "
        kept = without_comments_and_strings(f"{string}; Get-It # d", "a.ps1", string="S", keep_interpolated=True)
        assert kept is not None and kept.startswith('"') and kept.endswith('"; Get-It  ') and kept.count("\n") == string.count("\n")
        kept_body = kept.rsplit(";", 1)[0]
        assert "$(" in kept_body
        if "Get-It" in command:
            assert "Get-It" in kept_body


def test_block_comment_imports_assigned_nested_functions_and_psd1_nesting() -> None:
    # Block comments must not emit phantom `requires` imports, and assignments with blocks must surface nested functions
    src = "<#\nImport-Module Fake\n#>\n$x = if ($true) {\n    function Nested-Fn {\n        1\n    }\n}\n"
    entries = _entries(src)
    assert "requires" not in entries and entries["Nested-Fn"] == ("func", 5, 7)

    # A comment between `=` and `@{` stays `class`, and an unmatched nested table (numeric key) must not leak or drop following keys
    psd = "@{\n    A =\n    # note\n    @{\n        K = 1\n    }\n    123 = @{\n        X = 1\n    }\n    B = 2\n}\n"
    found = [(e.event_id.split("::", 1)[1], e.kind, e.start_line, e.end_line) for e in extract_skeleton(psd, "a.psd1")]
    assert ("key:A", "class", 2, 6) in found
    assert not any(name == "key:X" for name, *_ in found)
    assert ("key:B", "const", 10, 10) in found


@pytest.mark.parametrize(
    ("start", "part"),
    [
        *(("", part) for part in ('@"\n', "@'\n", '`"', '@"\n`', '@"\n$', '@"\n$(@"\na\n"@)\n', '@"\n$(@"\na\n"@\n')),
        *(("", part) for part in ("function a\n", "class a\n", "data a\n", "if ($x) {\nfunction a { }\n")),
        ("${", "a"),
        ("$(", "`"),
        ('"$(', "()"),
        *(("", part) for part in ('"$(', '"$(()', '@"\n$(\n"@\n', '$("$("))', '@"\n$(\n"@\n)\n')),
    ],
)
def test_odd_code_is_read_once(start: str, part: str) -> None:
    """Some of these took four times as long for twice as much: over a minute for these 80,000 letters."""
    began = time.perf_counter()
    tail = "$(\n" if part == '@"\n$(\n"@\n)\n' else ""
    extract_skeleton(start + part * (80_000 // len(part)) + tail, "a.ps1")
    assert time.perf_counter() - began < 8
