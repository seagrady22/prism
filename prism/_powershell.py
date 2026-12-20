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
_VARIABLE_SCOPES = frozenset({"", "script", "global", "using", "variable", "workflow"})
_LOCAL_SCOPES = frozenset({"local", "private"})
_PSD1_COMMAND_EXPORT_KEYS = frozenset({"functionstoexport", "cmdletstoexport", "aliasestoexport"})
_PSD1_TYPE_EXPORT_KEYS = frozenset({"dscresourcestoexport"})
_PSD1_VARIABLE_EXPORT_KEYS = frozenset({"variablestoexport"})


def _escaped(code: str, pos: int) -> bool:
    """Whether the token at ``pos`` is preceded by an odd run of PowerShell backtick escapes."""
    back = pos - 1
    while back >= 0 and code[back] == "`":
        back -= 1
    return (pos - 1 - back) % 2 == 1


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
        rf"|\[(?P<types>{types})\]|{_start}class[ \t]+(?P<declared_class>{word})(?:[ \t]*:(?P<bases>{types}))?|\bNew-Object[ \t]+(?:-TypeName[ \t]+)?(?P<made>[{ch}.]+)"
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
        is_psd1 = path.lower().endswith(".psd1")
        code = without_comments_and_strings(text, path, string=" ", keep_interpolated=not is_psd1) or ""
        marks = not code.isascii() and _mark_rx().search(code) is not None
        uses: set[tuple[int, str, str]] = set()  # line, name, and scope kind ("", "script", or "local")
        for line, name, _qualified in calls_in_one_case(code, "powershell"):
            uses |= {(line, f"&{name}", ""), (line, f"[{name}", "")}  # `Rates pay { }` is a resource of the class `Rates`
        for line, m in _with_lines(code, _use_rx(marks).finditer(code)):
            group = m.lastgroup or ""
            if group in ("braced", "variable", "splat"):
                if _escaped(code, m.start()):
                    continue
                scope, _, name = in_one_case(m[group]).rpartition(":")
                if scope == "function":
                    uses.add((line, f"&{name}", ""))
                elif scope in _VARIABLE_SCOPES:
                    uses.add((line, f"${name}", "script" if scope in ("script", "global") else ""))
                elif scope in _LOCAL_SCOPES:
                    uses.add((line, f"${name}", "local"))
            elif group == "declared_class":
                continue
            elif group in ("types", "bases", "made"):
                for name in re.split(r"[\[\], \t]+", m[group]):
                    name = name.rpartition(".")[2]
                    if name:
                        uses |= {(line, type_in_powershell(name), ""), (line, name, "")}  # the class may be in C#
            elif group == "method":
                uses |= {(line, f".{in_one_case(m[group])}", ""), (line, m[group], "")}
            elif group == "function":
                uses.add((line, f"&{in_one_case(m[group])}", ""))
            else:
                uses.add((line, f"={m[group]}", ""))
        psd1_words: list[tuple[int, str]] = []
        if is_psd1:  # FunctionsToExport = "Total" and DscResourcesToExport = "Rates"
            listed = without_comments_and_strings(text, path, string=None) or ""
            psd1_words = sorted({(line, m[0]) for line, m in _with_lines(listed, _QUOTED_WORD_RX.finditer(listed))})
        sets: set[tuple[int, str, bool]] = set()  # line, name, and whether explicitly script/global-scoped
        for matches in (_set_rx(marks).finditer(code), _parameters(code, marks)):
            for line, m in _with_lines(code, matches):
                group = m.lastgroup or ""
                if group == "function":
                    sets.add((line, f"&{in_one_case(m[group]).rpartition(':')[2]}", False))
                elif group in ("braced", "variable"):
                    if _escaped(code, m.start()):
                        continue
                    scope, _, name = in_one_case(m[group]).rpartition(":")
                    if scope in _VARIABLE_SCOPES or scope in _LOCAL_SCOPES:
                        sets.add((line, f"${name}", scope in ("script", "global")))
                else:
                    sets.add((line, f"${in_one_case(m[group]).rpartition(':')[2]}", False))
        self._uses, self._sets, self._psd1_words = sorted(uses), sorted(sets), psd1_words
        self.names_set = frozenset(name for _line, name, _file_scoped in sets)

    def file_names_set(self, scoped_spans: Iterable[tuple[int, int]] = ()) -> frozenset[str]:
        """Names set at script/global scope (not solely inside a function, method, or class body)."""
        spans = sorted(scoped_spans)
        if not spans:
            return self.names_set
        merged: list[tuple[int, int]] = []
        for start, end in spans:
            if merged and start <= merged[-1][1] + 1:
                if end > merged[-1][1]:
                    merged[-1] = (merged[-1][0], end)
            else:
                merged.append((start, end))
        result: set[str] = set()
        idx, n = 0, len(merged)
        for line, name, file_scoped in self._sets:
            if file_scoped:
                result.add(name)
                continue
            while idx < n and merged[idx][1] < line:
                idx += 1
            if idx == n or line < merged[idx][0]:
                result.add(name)
        return frozenset(result)

    def used_in(self, first: int, last: int, kind: str, *, key_name: str = "") -> set[str]:
        """What these lines use that stands elsewhere: not what they set themselves, and in a class only `$script:total` is outside."""
        uses = self._uses[bisect_left(self._uses, (first, "", "")) : bisect_left(self._uses, (last + 1, "", ""))]
        sets = self._sets[bisect_left(self._sets, (first, "", False)) : bisect_left(self._sets, (last + 1, "", False))]
        commands = {name for _line, name, _scoped in uses if name[:1] == "&"}
        own = {name for _line, name, _file_scoped in sets if kind != "block"}  # what a block sets is the script's
        own |= {name for _line, name, _scoped in uses if name[:1] == "=" and (f"&{in_one_case(name[1:])}" in commands)}
        in_class = kind in ("class", "method")
        in_scope = kind in ("func", "method", "class")
        out = {
            name
            for _line, name, scope_kind in uses
            if scope_kind == "script"
            or (scope_kind == "local" and not in_scope and name in self.names_set and name not in own)
            or (scope_kind == "" and not (name in own or (in_class and name[:1] == "$")))
        }
        if self._psd1_words and key_name:
            key = in_one_case(key_name.rpartition(":")[2])
            if key in _PSD1_COMMAND_EXPORT_KEYS or key in _PSD1_TYPE_EXPORT_KEYS or key in _PSD1_VARIABLE_EXPORT_KEYS:
                words = self._psd1_words[bisect_left(self._psd1_words, (first, "")) : bisect_left(self._psd1_words, (last + 1, ""))]
                for _line, word in words:
                    if key in _PSD1_COMMAND_EXPORT_KEYS:
                        out.add(f"&{in_one_case(word)}")
                    elif key in _PSD1_TYPE_EXPORT_KEYS:
                        out.add(type_in_powershell(word))
                    else:
                        out.add(f"${in_one_case(word)}")
        return out
