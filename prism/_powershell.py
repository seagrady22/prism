"""What PowerShell code uses. There a name says by its form what it is.

`Get-Total` is a command, `$total` a variable, `.Get(` a method and `[Rates]` a type. Compared word by word, `Get-Total`
would call every method `Get`, and `-Debug` would read every `$debug`.
"""
from __future__ import annotations

import functools
import re
from bisect import bisect_left
from typing import Iterable, Iterator

from prism._comments import without_comments_and_strings
from prism._plain_names import _letters, _mark_rx, calls_in_one_case, in_one_case

# PowerShell sets these itself, and each script its own preferences: `$null = New-Item`, `$ErrorActionPreference = "Stop"`
_AUTOMATIC_RX = re.compile(
    r"_|args|error|event|eventargs|executioncontext|false|foreach|home|host|input|lastexitcode|matches|myinvocation|null|ofs|pid|profile"
    r"|psboundparameters|pscmdlet|pscommandpath|psitem|psscriptroot|psversiontable|pwd|sender|shellid|stacktrace|switch|this|true|\w+preference"
)
_QUOTED_WORD_RX = re.compile(r"""(?<=["'])[\w-]+(?=["'])""")
_VARIABLE_SCOPES = frozenset({"", "script", "global", "local", "private", "using", "variable", "workflow"})


def type_in_powershell(name: str) -> str:
    return f"[{in_one_case(name)}" if name else ""


def names_in_powershell(kind: str, name: str) -> tuple[str, ...]:
    """What stands for an entry in `PowerShellFile.used_in`. `=Get-Total` is the name in its own letter case, as in `'Get-Total'`
    or `Mock Get-Total`, and `Get-Total` is for other languages. To them a plain `Total` is a word like any other."""
    if len(name) < (3 if name.isascii() else 2):
        return ()
    folded = in_one_case(name)
    if kind == "func":
        return (f"&{folded}", f"={name}", name) if "-" in name else (f"&{folded}", f"={name}")
    if kind == "class":
        return (type_in_powershell(name),)
    if kind == "method":
        return (f".{folded}",)
    return () if folded == "param" or _AUTOMATIC_RX.fullmatch(folded) else (f"${folded}",)


def _parts(marks: bool) -> tuple[str, str, str, str]:
    """Patterns for a letter, a word, a variable and for where a keyword may begin: `-Function Get-It` declares nothing."""
    ch = _letters() if marks else r"\w"
    return ch, f"[{ch}]+", rf"\$\{{(?P<braced>[{ch}:]+)\}}|\$(?P<variable>(?:[{ch}]+:(?!:))?[{ch}]+)", rf"(?<![{ch}$.:-])"


@functools.lru_cache(maxsize=None)
def _use_rx(marks: bool) -> re.Pattern[str]:
    ch, word, variable, _start = _parts(marks)
    plain = rf"[{ch}., \t]"
    types = rf"(?:{plain}|\[(?:{plain}|\[{plain}{{0,200}}\]){{0,200}}\]){{1,200}}"  # List[int], Dictionary[string, List[int]]
    return re.compile(
        rf"{variable}|@(?P<splat>(?:{word}:)?{word})|(?:\.|::)(?P<method>{word})\("
        rf"|\[(?P<types>{types})\]|{_start}class[ \t]+{word}[ \t]*:(?P<bases>{types})|\bNew-Object[ \t]+(?:-TypeName[ \t]+)?(?P<made>[{ch}.]+)"
        rf"|\bfunction:\\?(?:(?:global|script|local|private):)?(?P<function>{word}(?:-{word})*)"
        rf"|(?<![{ch}$.:-])(?P<name>{word}(?:-{word})+)(?![{ch}!?-])(?!\.(?!ps[dm]?1\b)[{ch}])"
        rf"|(?<![{ch}$@.:\\/-])(?P<word>{word})(?![{ch}:.\\/(-])(?![ \t]*=(?!=))",
        re.IGNORECASE,
    )


@functools.lru_cache(maxsize=None)
def _set_rx(marks: bool) -> re.Pattern[str]:
    ch, word, variable, start = _parts(marks)
    return re.compile(
        rf"(?:{variable})(?=[ \t]*(?:,[ \t]*(?:\[[{ch}.\[\]]+\][ \t]*)?\$[{ch}:]+[ \t]*){{0,20}}=(?!=))"
        rf"|\bforeach(?:[ \t]+-parallel)?[ \t]*\([ \t]*\$(?P<each>{word})[ \t]+in\b"
        rf"|(?<=[ \t])-{word}Variable[ \t]+(?P<option>{word})|\bImport-LocalizedData[ \t]+(?P<texts>{word})"
        rf"|\b(?:Set|New)-Variable[ \t]+(?:-Name[ \t]+)?(?P<made>{word})|{start}data[ \t]+(?P<data>{word})"
        rf"|{start}(?:function|filter|workflow|configuration)[ \t]+(?:{word}:)?(?P<function>{word}(?:-{word})*)",
        re.IGNORECASE,
    )


@functools.lru_cache(maxsize=None)
def _parameter_rx(marks: bool) -> tuple[re.Pattern[str], re.Pattern[str]]:
    ch, _word, variable, start = _parts(marks)
    header = rf"{start}(?:param|(?:function|filter|workflow)[ \t]+[{ch}:-]+)\s*\("
    part = rf"(?P<header>{header})|(?P<open>[(\[{{])|(?P<close>[)\]}}])|(?P<comma>,)|{variable}"
    return re.compile(header, re.IGNORECASE), re.compile(part, re.IGNORECASE)


def _parameters(code: str, marks: bool) -> Iterator[re.Match[str]]:
    """The variables that `param(...)` and `function Get-It(...)` name, without the ones in their defaults."""
    header_rx, part_rx = _parameter_rx(marks)
    at = 0
    while (header := header_rx.search(code, at)) is not None:
        at = header.end()
        open_brackets: list[bool | None] = [True]  # whether a parameter comes next, and None in any other bracket
        for m in part_rx.finditer(code, at):
            at = m.end()
            if m["header"] or m["open"]:
                open_brackets.append(True if m["header"] else None)
            elif m["close"]:
                open_brackets.pop()
                if not open_brackets:
                    break
            elif open_brackets[-1] is not None:
                if open_brackets[-1] and not m["comma"]:
                    yield m
                open_brackets[-1] = m["comma"] is not None


def _with_lines(code: str, matches: Iterable[re.Match[str]]) -> Iterator[tuple[int, re.Match[str]]]:
    line, at = 1, 0
    for m in matches:
        line, at = line + code.count("\n", at, m.start()), m.start()
        yield line, m


class PowerShellFile:
    """What the code of one file uses and what it sets, each with its line."""

    def __init__(self, text: str, path: str) -> None:
        code = without_comments_and_strings(text, path, string=" ", keep_interpolated=True) or ""
        marks = not code.isascii() and _mark_rx().search(code) is not None
        uses: set[tuple[int, str, bool]] = set()  # line, name, and whether it says `$script:`
        for line, name, _qualified in calls_in_one_case(code, "powershell"):
            uses |= {(line, f"&{name}", False), (line, f"[{name}", False)}  # `Rates pay { }` is a resource of the class `Rates`
        for line, m in _with_lines(code, _use_rx(marks).finditer(code)):
            group = m.lastgroup or ""
            if group in ("braced", "variable", "splat"):
                scope, _, name = in_one_case(m[group]).rpartition(":")
                if scope == "function":
                    uses.add((line, f"&{name}", False))
                elif scope in _VARIABLE_SCOPES:
                    uses.add((line, f"${name}", scope in ("script", "global")))
            elif group in ("types", "bases", "made"):
                for name in re.split(r"[\[\], \t]+", m[group]):
                    name = name.rpartition(".")[2]
                    uses |= {(line, type_in_powershell(name), False), (line, name, False)}  # the class may be in C#
            elif group == "method":
                uses |= {(line, f".{in_one_case(m[group])}", False), (line, m[group], False)}
            elif group == "function":
                uses.add((line, f"&{in_one_case(m[group])}", False))
            else:
                uses.add((line, f"={m[group]}", False))
        if path.lower().endswith(".psd1"):  # FunctionsToExport = "Total" and DscResourcesToExport = "Rates"
            listed = without_comments_and_strings(text, path, string=None) or ""
            for line, m in _with_lines(listed, _QUOTED_WORD_RX.finditer(listed)):
                uses |= {(line, f"={m[0]}", False), (line, type_in_powershell(m[0]), False)}
        sets: set[tuple[int, str]] = set()
        for matches in (_set_rx(marks).finditer(code), _parameters(code, marks)):
            for line, m in _with_lines(code, matches):
                group = m.lastgroup or ""
                sets.add((line, ("&" if group == "function" else "$") + in_one_case(m[group]).rpartition(":")[2]))
        self._uses, self._sets = sorted(uses), sorted(sets)
        self.names_set = frozenset(name for _line, name in sets)

    def used_in(self, first: int, last: int, kind: str) -> set[str]:
        """What these lines use that stands elsewhere: not what they set themselves, and in a class only `$script:total` is outside."""
        uses = self._uses[bisect_left(self._uses, (first, "", False)) : bisect_left(self._uses, (last + 1, "", False))]
        sets = self._sets[bisect_left(self._sets, (first, "")) : bisect_left(self._sets, (last + 1, ""))]
        commands = {name for _line, name, _scoped in uses if name[:1] == "&"}
        own = {name for _line, name in sets if kind != "block"}  # what a block sets is the script's
        own |= {name for _line, name, _scoped in uses if name[:1] == "=" and (f"&{in_one_case(name[1:])}" in commands)}
        in_class = kind in ("class", "method")
        return {name for _line, name, scoped in uses if scoped or not (name in own or (in_class and name[:1] == "$"))}
