"""Comments and strings of languages that don't write them like C, JavaScript, Python or Rust.

The commands that look inside a function leave out its comments and strings, each with a pattern of its own for
those four. This is the one home for the others: PowerShell, VB, batch, C#, shell, Ruby, Perl, SQL, Lua and more.
"""

from __future__ import annotations

import functools
import os
import re

_ESCAPED = r'"(?:\\.|[^"\\\n])*"' + r"|'(?:\\.|[^'\\\n])*'"
_DOUBLED = r'"(?:""|[^"\n])*"'
_BLOCK = r"/\*[\s\S]*?(?:\*/|\Z)"
# A PowerShell string may hold a command with strings of its own: "from $(Get-Date -Format "yyyy")"
_IN_COMMAND = r"""[^()"'`]|`[\s\S]|"[^"`]*"|'[^']*'"""
_COMMAND = rf"\$\((?:{_IN_COMMAND}|\((?:{_IN_COMMAND}|\((?:{_IN_COMMAND})*\))*\))*\)"

# Comment and string of each language. In PowerShell, VB, batch and SQL a backslash is a letter like any other: "C:\Temp\" ends there
_SYNTAX: dict[str, tuple[str, str]] = {
    "powershell": (
        r"<#[\s\S]*?(?:#>|\Z)|(?<![\w$`])(?<!\$\{)#[^\n]*",
        r"""@"[ \t\r]*\n(?:[\s\S]*?\n)??"@|@'[ \t\r]*\n(?:[\s\S]*?\n)??'@|'(?:''|[^'])*'"""
        rf"""|"(?:`[\s\S]|""|{_COMMAND}|\$(?!\()|[^"`$])*"|"(?:`[\s\S]|""|[^"`])*\"""",
    ),
    "vb": (r"'[^\n]*|(?<![^\s:])(?i:rem)\b[^\n]*", _DOUBLED),
    "batch": (r"(?im:^[ \t@]*(?:rem\b|::)[^\n]*)|(?<!\^[&|(])(?<=[&|(])[ \t]*(?i:rem)\b[^\n]*", r'"[^"\n]*"'),
    "cs": (rf"//[^\n]*|{_BLOCK}", r'\$?@\$?"(?:""|[^"])*"|\${0,3}(?P<q>"{3,})[\s\S]*?(?P=q)|\$?"(?:\\.|[^"\\\n])*"' + r"|'(?:\\[^\n']{1,9}|\\'|[^'\\\n])'"),
    "shell": (r"(?<![^\s;|&()])#[^\n]*", r'"(?:\\.|[^"\\\n])*"' + r"|'[^'\n]*'"),
    "hash": (r"(?<![^\s;|&(),}\]])#[^\n]*", rf'"""[\s\S]*?"""|{_ESCAPED}'),
    "sql": (rf"--[^\n]*|{_BLOCK}", r"'(?:''|[^'])*'|" + _DOUBLED),
    "lua": (r"--\[(?P<c>=*)\[[\s\S]*?\](?P=c)\]|--[^\n]*", rf"\[(?P<s>=*)\[[\s\S]*?\](?P=s)\]|{_ESCAPED}"),
    "semicolon": (rf"(?<!\S);[^\n]*|{_BLOCK}", _DOUBLED + r"|'(?:''|[^'\n])*'"),
}
_LANGUAGE: dict[str, str] = {
    suffix: language
    for language, suffixes in {
        "powershell": ".ps1 .psm1 .psd1",
        "vb": ".vb .vbs .bas .frm .ctl .vba .vbnet",
        "batch": ".bat .cmd",
        "cs": ".cs .csx",
        "shell": ".sh .bash .zsh .ksh .fish",
        "hash": ".rb .rake .gemspec .pl .pm .r .jl .ex .exs .cr .nim .gd .mk .yaml .yml .toml",
        "sql": ".sql .ddl .dml .plsql .pgsql .tsql .mysql .hql",
        "lua": ".lua",
        "semicolon": ".ahk .au3 .iss .nsi .nsh",
    }.items()
    for suffix in suffixes.split()
}
_VB_CLASS_RX = re.compile(r"(?im)^[ \t]*(?:Attribute VB_|End (?:Sub|Function|Property|If)\b)")
_NOT_VB_CLASS_RX = re.compile(
    r"(?im)^[ \t]*(?:\\(?:ProvidesClass|NeedsTeXFormat|LoadClass)\b"
    r"|(?:(?:public|global|private|virtual|abstract|with\s+sharing|without\s+sharing|inherited\s+sharing)\s+)+class\b)"
)


def comment_and_string(path: str, text: str) -> tuple[str, str] | None:
    """The patterns for a comment and for a string in the language of `path`, or None for languages like C, Python or Rust."""
    suffix = os.path.splitext(path)[1].lower()
    language = _LANGUAGE.get(suffix)
    if suffix == ".cls" and _VB_CLASS_RX.search(text) and not _NOT_VB_CLASS_RX.search(text):  # the ending also belongs to LaTeX and Salesforce
        language = "vb"
    return _SYNTAX[language] if language else None


@functools.lru_cache(maxsize=None)
def _either_rx(comment: str, string: str) -> re.Pattern[str]:
    return re.compile(rf"(?P<comment>{comment})|(?P<string>{string})")


@functools.lru_cache(maxsize=None)
def _comment_rx(comment: str) -> re.Pattern[str]:
    return re.compile(comment)


def is_comment_only(stripped_line: str, comment_pattern: str) -> bool:
    """Return True only when `stripped_line` consists entirely of comment(s) and whitespace."""
    return bool(stripped_line.strip()) and not _comment_rx(comment_pattern).sub("", stripped_line).strip()


def without_comments_and_strings(text: str, path: str, *, string: str = " ") -> str | None:
    """`text` with the same number of lines, without comments and with `string` for each string. None: see above."""
    found = comment_and_string(path, text)
    if found is None:
        return None

    def _repl(m: re.Match[str]) -> str:
        newlines = m.group().count("\n")
        if m.lastgroup == "comment":
            return "\n" * newlines if newlines else " "
        return string + "\n" * newlines

    return _either_rx(*found).sub(_repl, text)
