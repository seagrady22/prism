"""Comments and strings of languages that don't write them like C, JavaScript, Python or Rust.

The commands that look inside a function leave out its comments and strings, each with a pattern of its own for
those four. This is the one home for the others: PowerShell, VB, batch, C#, shell, Ruby, Perl, SQL, Lua and more.
"""

from __future__ import annotations

import functools
import os
import re

_ESCAPED = r'"(?:\\.|[^"\\\n])*"' + r"|'(?:\\.|[^'\\\n])*'"
# The same where no string begins with the `"` of a `\"`. So a line full of them is read once, not once for each
_ESCAPED_ANYWHERE = r'(?<!\\)"(?:\\.|[^"\\\n])*"' + r"|(?<!\\)'(?:\\.|[^'\\\n])*'"
_DOUBLED = r'"(?:""|[^"\n])*"'
_BLOCK = r"/\*[\s\S]*?(?:\*/|\Z)"
# A PowerShell string may hold a command with strings of its own: "from $(Get-Date -Format "yyyy")". PowerShell finds its end by
# counting round brackets, whatever quotes and comments are between them. Without a closing `)` or quote it runs to the end of the file
_IN_BRACKETS = functools.reduce(lambda inside, _: rf"[^()]*(?:\({inside}\)[^()]*)*", range(24), "[^()]*")
_COMMAND = rf"\$\((?:{_IN_BRACKETS}\)|[\s\S]*\Z)"
# Without an end a here-string goes on to the end of the file, for PowerShell too
_HERE_STRING = (
    rf"""@"[ \t\r]*\n(?:(?!"@)[^\n$`]*(?:(?:{_COMMAND}|\$(?!\()|`(?:[^\n]|(?=\n|\Z)))[^\n$`]*)*(?:\n|\Z))*(?:"@|\Z)"""
    r"""|@'[ \t\r]*\n(?:(?!'@)[^\n]*(?:\n|\Z))*(?:'@|\Z)"""
)
_PS_OPEN_DQ = r'(?:(?<!`)|(?<=[^`]``)|(?<=\A``))"'
_PS_TOKEN_RX = re.compile(
    r"<#[\s\S]*?(?:#>|\Z)"
    r"|(?<![\w$`])(?<!\$\{)#[^\n]*"
    r"|@'[ \t\r]*\n(?:(?!'@)[^\n]*(?:\n|\Z))*(?:'@|\Z)"
    r"|'(?:''|[^'])*(?:'|\Z)"
    r'|@"[ \t\r]*\n'
    r'|"'
)
_PS_PAREN_RX = re.compile(r"[()]")
_PS_DQ_STEP_RX = re.compile(r'`[\s\S]|""|\$\(|"')
_PS_HS_STEP_RX = re.compile(r'(?m)^"@|\$\(|`[^\r\n]?')
# What PowerShell puts into a "...", and a command's name that is all of a string or the end of a path: 'Get-It', "$dir\Get-It.ps1"
_FILLED_IN_RX = re.compile(r"`[\s\S]|(?P<filled>\$\(|\$\{[^{}\n]*\}|\$[^\s!-/;-@\[-^`{-~]+)")
_COMMAND_NAME_RX = re.compile(r"(?:^|[\\/])([^\W\d]\w*(?:-\w+)+)(?:\.psm?1)?$")
_MAX_STRINGS_IN_STRINGS = 12

# Comment and string of each language. In PowerShell, VB, batch and SQL a backslash is a letter like any other: "C:\Temp\" ends there
_SYNTAX: dict[str, tuple[str, str]] = {
    "powershell": (
        r"<#[\s\S]*?(?:#>|\Z)|(?<![\w$`])(?<!\$\{)#[^\n]*",
        rf"""{_HERE_STRING}|'(?:''|[^'])*(?:'|\Z)|{_PS_OPEN_DQ}(?:`(?:[\s\S]|(?=\Z))|""|{_COMMAND}|\$(?!\()|[^"`$])*(?:"|\Z)""",
    ),
    "vb": (r"'[^\n]*|(?<![^\s:])(?i:rem)\b[^\n]*", _DOUBLED),
    "batch": (r"(?im:^[ \t@]*(?:rem\b|::)[^\n]*)|(?<!\^[&|(])(?<=[&|(])[ \t]*(?i:rem)\b[^\n]*", r'"[^"\n]*"'),
    "cs": (rf"//[^\n]*|{_BLOCK}", r'\$?@\$?"(?:""|[^"])*"|\${0,3}(?P<q>"{3,})[\s\S]*?(?P=q)|\$?"(?:\\.|[^"\\\n])*"' + r"|'(?:\\[^\n']{1,9}|\\'|[^'\\\n])'"),
    # An awk program in '...' takes several lines. There the first quote stands at the start of a word, not as in `don't`
    "shell": (
        r"(?<![^\s;|&()])#[^\n]*",
        r'(?<!\\)"(?:\\.|[^"\\\n])*"' + r"|\$'(?:\\.|[^'\\\n])*'|(?<!\\)'[^'\n]*'|(?:(?<=\\')|(?<![\w\\']))'[^']*'(?!\w)",
    ),
    "fish": (r"(?<![^\s;|&()])#[^\n]*", _ESCAPED_ANYWHERE + r"|(?<![\w\\'])'(?:\\[\s\S]|[^'\\])*'(?!\w)"),
    "hash": (r"(?<![^\s;|&(),}\]])#[^\n]*", rf'"""[\s\S]*?"""|{_ESCAPED}'),
    # Here a `#` needs no space before it: `total=42# draft`. `\s#` is a pattern, and `#{` belongs to a string over several lines
    "tight hash": (
        r"""(?<![^\s;|&(),}\]])#[^\n]*|(?<=[\w"'`=])(?<!\\\w)#(?!\{)[^\n]*""",
        rf'"""[\s\S]*?"""|{_ESCAPED_ANYWHERE}',
    ),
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
        "shell": ".sh .bash .zsh .ksh",
        "fish": ".fish",
        "hash": ".pl .pm .mk .yaml .yml",
        "tight hash": ".rb .rake .gemspec .r .jl .ex .exs .cr .nim .gd .toml",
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


def language_of(path: str, text: str) -> str | None:
    """The name in `_SYNTAX` of the language of `path`, or None for languages like C, Python or Rust."""
    suffix = os.path.splitext(path)[1].lower()
    if suffix == ".cls" and _VB_CLASS_RX.search(text) and not _NOT_VB_CLASS_RX.search(text):  # the ending also belongs to LaTeX and Salesforce
        return "vb"
    return _LANGUAGE.get(suffix)


def comment_and_string(path: str, text: str) -> tuple[str, str] | None:
    """The patterns for a comment and for a string in the language of `path`, or None for languages like C, Python or Rust."""
    language = language_of(path, text)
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


def _scan_ps_subexpr(text: str, pos: int) -> int:
    depth = 1
    for m in _PS_PAREN_RX.finditer(text, pos):
        depth += 1 if m.group() == "(" else -1
        if depth == 0:
            return m.end()
    return len(text)


def _scan_ps_dq(text: str, pos: int) -> int:
    n = len(text)
    while pos < n:
        m = _PS_DQ_STEP_RX.search(text, pos)
        if m is None:
            return n
        tok = m.group()
        if tok == '"':
            return m.end()
        pos = _scan_ps_subexpr(text, m.end()) if tok == "$(" else m.end()
    return n


def _scan_ps_here_string(text: str, pos: int) -> int:
    n = len(text)
    while pos < n:
        m = _PS_HS_STEP_RX.search(text, pos)
        if m is None:
            return n
        tok = m.group()
        if tok == '"@':
            return m.end()
        pos = _scan_ps_subexpr(text, m.end()) if tok == "$(" else m.end()
    return n


def _used_in_string(string: str, depth: int) -> str:
    kept, at, pos = [], 0, 0
    while string.startswith(('"', '@"')) and depth and (m := _FILLED_IN_RX.search(string, pos)) is not None:
        pos = m.end()
        if m["filled"] is None:
            continue
        code = m[0]
        if code == "$(":
            pos = _scan_ps_subexpr(string, pos)
            code = _without_powershell_comments_and_strings(string[m.start() : pos], keep_interpolated=depth - 1)
        kept += ["\n" * string.count("\n", at, m.start()), code, " "]
        at = pos
    name = _COMMAND_NAME_RX.search(string.strip("@\"'")) if len(string) < 300 else None
    tail = "\n" * string.count("\n", at)
    if name:
        hit = string.rfind(name[1], at)
        if hit >= 0:
            tail = "\n" * string.count("\n", at, hit) + f"\\{name[1]}" + "\n" * string.count("\n", hit)
        else:
            tail = f"\\{name[1]}" + tail
    return '"' + "".join(kept) + tail + '"'


def _without_powershell_comments_and_strings(text: str, *, string: str | None = " ", keep_interpolated: int = 0) -> str:
    """`keep_interpolated` is how many strings in one another are looked into for what they use, and 0 for none of them."""

    def instead_of(raw: str) -> str:
        if string is None:
            return raw
        return _used_in_string(raw, keep_interpolated) if keep_interpolated else string + "\n" * raw.count("\n")

    out: list[str] = []
    pos = 0
    n = len(text)
    while pos < n:
        m = _PS_TOKEN_RX.search(text, pos)
        if m is None:
            out.append(text[pos:])
            break
        start, end = m.span()
        if start > pos:
            out.append(text[pos:start])
        tok = m.group()
        if tok[0] in ("<", "#"):
            nl = tok.count("\n")
            out.append("\n" * nl if nl else " ")
            pos = end
        elif tok[0] == "'" or tok.startswith("@'"):
            out.append(instead_of(tok))
            pos = end
        elif tok.startswith('@"'):
            pos = _scan_ps_here_string(text, end)
            out.append(instead_of(text[start:pos]))
        else:
            k = start - 1
            while k >= 0 and text[k] == "`":
                k -= 1
            if (start - 1 - k) % 2:
                out.append('"')
                pos = end
            else:
                pos = _scan_ps_dq(text, end)
                out.append(instead_of(text[start:pos]))
    return "".join(out)


def without_comments_and_strings(
    text: str,
    path: str,
    *,
    string: str | None = " ",
    keep_interpolated: bool = False,
) -> str | None:
    """`text` with the same number of lines, without comments and with `string` for each string, or with the strings
    as they are if that is None. With `keep_interpolated`, `$total` and `$(Get-It)` in a PowerShell string are kept, and
    `'Get-It'` becomes `"\\Get-It"`. The result is None for a language like C, Python or Rust."""
    language = language_of(path, text)
    if language is None:
        return None
    if language == "powershell":
        return _without_powershell_comments_and_strings(text, string=string, keep_interpolated=_MAX_STRINGS_IN_STRINGS if keep_interpolated else 0)

    def _repl(m: re.Match[str]) -> str:
        newlines = m.group().count("\n")
        if m.lastgroup == "comment":
            return "\n" * newlines if newlines else " "
        if string is None:
            return m.group()
        return string + "\n" * newlines

    return _either_rx(*_SYNTAX[language]).sub(_repl, text)
