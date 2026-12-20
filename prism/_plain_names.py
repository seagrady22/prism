"""Names that are more than letters from A to Z, digits and `_`.

A language parser that knows only those finds `Überstunden` as `berstunden`, or not at all. So it gets the file
with plain letters in place of the others, and its entries get the real ones back. And to see which function
calls which, `names_in` finds such names whole, PowerShell's `Get-Total` too.
"""
from __future__ import annotations

import functools
import itertools
import re
from string import ascii_lowercase, digits
from typing import Any, Callable, Collection, Iterable, Iterator

from prism.skeleton_types import SkeletonEvent, _make_event, _script_mark_class, split_source_lines

# A stretch without plain spaces or signs that has other letters in it. Quick to find: `_other_word_rx` is slow at each plain space
_STRETCH_RX = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z0-9_]*[^\x00-\x7f][A-Za-z0-9_\x80-\U0010ffff]*")
_WORD_RX = re.compile(r"\w+")
_NAME_WITH_SIGN_RX = re.compile(r"(?<![\w-])\w+(?:(?:-+\w+)+(?:[?!](?![=?!]))?|[?!](?![=?!]))(?![\w-])")  # Get-Total, valid?, save!
_NO_SIGN_NAME_SUFFIXES = frozenset({
    ".py", ".pyi", ".pyw",
    ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts",
    ".java", ".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh", ".hxx",
    ".cs", ".go", ".php", ".vb", ".bas", ".cls", ".frm",
    ".swift", ".kt", ".kts", ".dart", ".lua", ".sql", ".scala", ".m", ".mm",
})
_JOINT_RX = re.compile(r"([\d_]+)")
_LINE_TAG_RX = re.compile(r"l\d+")  # avoid colliding with parser-generated @L2 / stmt_L5 suffixes
_ONLY_LETTERS = bytes(c if chr(c) in ascii_lowercase else 32 for c in range(256))  # the rest becomes a space
_ONLY_WORDS = bytes(c if chr(c) in ascii_lowercase + digits + "_" else 32 for c in range(256))
_STAND_INS = "qxzjkvwybpfghmducrtlnsiaoe"  # rare letters first, so that no keyword comes out
_RESERVED_WORDS: frozenset[bytes] = frozenset(
    w.encode()
    for w in (
        "abstract and async await begin break case catch class const continue create def default define "
        "delegate delete dim elif else end enum export extends extern external false final finally for "
        "friend from fun func function get global goto impl implements import inline insert int interface "
        "internal let local match mixin mod module namespace native new nil none not null object operator "
        "out override package pass private proc procedure protected protocol pub public raise readonly "
        "record ref return select self set sizeof static struct sub super switch synchronized table this "
        "throw throws trait true try type typeof union unit update use using val var view virtual void "
        "volatile where while with yield"
    ).split()
)


@functools.lru_cache(maxsize=1)
def _letters() -> str:
    """What a word is made of, for a character class: `\\w` and the Unicode combining marks (Mn/Mc)."""
    return rf"\w{_script_mark_class(0x0300, 0x30000)}"


@functools.lru_cache(maxsize=1)
def _any_word_rx() -> re.Pattern[str]:
    return re.compile(rf"[{_letters()}]+")


@functools.lru_cache(maxsize=1)
def _any_name_with_sign_rx() -> re.Pattern[str]:
    letter = _letters()
    return re.compile(rf"(?<![{letter}-])[{letter}]+(?:(?:-+[{letter}]+)+(?:[?!](?![=?!]))?|[?!](?![=?!]))(?![{letter}-])")


def has_signed_names(path: str) -> bool:
    """Whether ``path`` belongs to a language where `-`, `?` or `!` can appear in a function name."""
    dot = path.rfind(".")
    return dot < 0 or path[dot:].lower() not in _NO_SIGN_NAME_SUFFIXES


@functools.lru_cache(maxsize=1)
def _other_word_rx() -> re.Pattern[str]:
    """Match words containing any non-ASCII letter or Unicode combining mark (Mn/Mc)."""
    letter = _letters()
    return re.compile(rf"(?<![{letter}])[{letter}]*(?:[^\W\x00-\x7f]|[{letter[2:]}])[{letter}]*")


def name_in_code(ev: Any) -> str:
    """The name of an entry as code writes it: of `Function:GetTotal` only the end, if `Function` stands before it there too."""
    name = ev.event_id.rsplit("::", 1)[1].split("@", 1)[0] if "::" in ev.event_id else ""
    kind, _, rest = name.rpartition(":")
    if kind and f"{kind.replace('_', ' ')} {rest}".lower() in " ".join(getattr(ev, "signature", "").lower().split()):
        return rest
    return name


def names_with_signs(names: Iterable[str]) -> frozenset[str]:
    """Those of ``names`` that `names_in` finds only when it is told about them: elsewhere `a-b` is a subtraction."""
    return frozenset(name for name in names if (_NAME_WITH_SIGN_RX if name.isascii() else _any_name_with_sign_rx()).fullmatch(name))


def names_in(text: str, plain_rx: re.Pattern[str], with_signs: Collection[str] = ()) -> list[str]:
    """What ``plain_rx`` finds, and whole names that it would cut: with other letters, two are enough as in `合計`, and ``with_signs``."""
    found: list[str] = []
    if text.isascii():
        if with_signs:
            text = _NAME_WITH_SIGN_RX.sub(lambda m: found.append(m[0]) or " " if m[0] in with_signs else m[0], text)
        return found + plain_rx.findall(text)
    lines = text.splitlines()
    ascii_lines = "\n".join(line for line in lines if line.isascii())
    if with_signs and ascii_lines:
        ascii_lines = _NAME_WITH_SIGN_RX.sub(lambda m: found.append(m[0]) or " " if m[0] in with_signs else m[0], ascii_lines)
    found += plain_rx.findall(ascii_lines)
    sign_rx = _any_name_with_sign_rx() if with_signs else None
    for line in lines:
        if line.isascii():
            continue
        if sign_rx is not None:
            line = sign_rx.sub(lambda m: found.append(m[0]) or " " if m[0] in with_signs else m[0], line)
        found += plain_rx.findall(_STRETCH_RX.sub(" ", line))
        for stretch in _STRETCH_RX.findall(line):
            for word in _any_word_rx().findall(stretch):
                if word.isascii():
                    found += plain_rx.findall(word)
                elif len(word) > 1:
                    found.append(word)
    return found


def in_one_case(name: str) -> str:
    """``name`` as PowerShell and VB compare names: `GET-MÉTÉO` is `Get-Météo`, but `ＦＯＯ` is not `foo`, nor `MASSE` `Maße`."""
    if name.isascii():
        return name.lower()
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in name).replace("ς", "σ")


_VB_DECLARES = (
    r"(?:Function|Sub|Property(?:[ \t]+(?:Get|Let|Set))?|Operator|Event|Declare|Dim|ReDim|Preserve|As|New|Const|WithEvents"
    r"|Public|Private|Protected|Friend|Global|Shared|Static)"
)


@functools.lru_cache(maxsize=1)
def _mark_rx() -> re.Pattern[str]:
    return re.compile(f"[{_script_mark_class(0x0300, 0x30000)}]")


@functools.lru_cache(maxsize=None)
def _call_rx(language: str, marks: bool) -> re.Pattern[str]:
    ch = _letters() if marks else r"\w"
    word = f"[{ch}]+"
    if language == "powershell":  # `get-total` is a command wherever it stands, and `total` where one can begin
        pattern = (
            rf"(?<![{ch}$.\\/:-])(?:[{ch}][{ch}.-]{{0,256}}\\)?(?P<sure>{word}(?:-{word})+)(?![{ch}.\\/!?-])"
            rf"|(?:^|[|;&(=]|(?<!\$)\{{|\bforeach(?:\s+-parallel)?\s*\(\s*\$(?:\{{[^\r\n}}]{{1,120}}\}}|[{ch}:]+)\s+in\b)"
            rf"[ \t]*(?:(?:return|\.)[ \t]+)?(?:[{ch}][{ch}.-]{{0,256}}\\)?(?!foreach\s*(?:-parallel\s*)?\()(?P<first>{word})(?![{ch}:.\\/-])(?![ \t]*[=:,])"
        )
    else:  # VB: `total(5)`, `Call total`, `total 5`, but not `Dim total(5)` or `total = 5`
        pattern = (
            rf"(?P<declared>\b{_VB_DECLARES}[ \t]+)?(?<![{ch}])(?P<sure>{word})[ \t]*\("
            rf"|(?:^|:|\b(?:Then|Else)\b)[ \t]*(?:Call[ \t]+)?(?!(?:{_VB_DECLARES}|Call)\b)(?P<first>{word})(?![{ch}.:=(])(?![ \t]*[=.:(])"
        )
    return re.compile(pattern, re.IGNORECASE | re.MULTILINE)


_VB_ME_DOT_RX = re.compile(r"(?i)\bme\.$")


def calls_in_one_case(code: str, language: str) -> Iterator[tuple[int, str, bool]]:
    """Line, folded name, and whether explicitly member-qualified for PowerShell or VB calls in ``code``."""
    line, at = 1, 0
    marks = not code.isascii() and _mark_rx().search(code) is not None  # only a mark of its own, `e` + U+0301, needs the slow pattern
    for m in _call_rx(language, marks).finditer(code):
        if language == "vb" and m["declared"]:
            continue
        group = "sure" if m["sure"] else "first"
        pos = m.start(group)
        line, at = line + code.count("\n", at, pos), pos
        qualified = (
            language == "vb"
            and group == "sure"
            and pos > 0
            and code[pos - 1] == "."
            and _VB_ME_DOT_RX.search(code, max(0, pos - 4), pos) is None
        )
        yield line, in_one_case(m[group]), qualified


def plain_names(source: str) -> dict[str, str]:
    """A word in plain letters for each word in ``source`` with others. Length and case stay, and no two are alike.

    Single letters are left out: a plain one could not be told from the `L` in a parser's own `stmt_L5`.
    """
    stretches = (part for line in source.splitlines() if not line.isascii() for part in _STRETCH_RX.findall(line))
    found = (word for stretch in stretches for word in _other_word_rx().findall(stretch))
    words = [word for word in dict.fromkeys(found) if len(word) > 1]
    if not words:
        return {}
    small = source.encode("ascii", "replace").lower()
    taken = {*_RESERVED_WORDS, *small.translate(_ONLY_WORDS).split(), *small.translate(_ONLY_LETTERS).split()}
    plain: dict[str, str] = {}
    used_exact: set[str] = set()
    lower: dict[str, str] = {}
    choices: dict[str, Iterator[tuple[str, ...]]] = {}
    for word in words:
        low = "".join(c.lower() if len(c.lower()) == 1 else c for c in word)
        base = lower.get(low)
        candidate = "".join(p.upper() if c.isupper() else p for c, p in zip(word, base)) if base is not None else ""
        if base is None or candidate in used_exact:
            shape = re.sub(r"[^\x00-\x7f]", "\0", low)
            some = choices.setdefault(shape, itertools.product(_STAND_INS, repeat=shape.count("\0")))
            fills = ("".join(next(f) if c == "\0" else c for c in shape) for f in map(iter, some))
            free = next(
                (name for name in fills if name.encode() not in taken and not _LINE_TAG_RX.fullmatch(name)),
                None,
            )
            if free is None:  # more words of one shape than there are letters
                continue
            taken.add(free.encode())
            lower.setdefault(low, free)
            candidate = "".join(p.upper() if c.isupper() else p for c, p in zip(word, free))
        plain[word] = candidate
        used_exact.add(candidate)
    return plain


def extract_with_plain_names(
    extract: Callable[..., tuple[SkeletonEvent, ...]], source: str, path: str, band: str | None
) -> tuple[SkeletonEvent, ...]:
    """What ``extract`` finds in ``source``, with every name as it is written there."""
    plain = plain_names(source)
    if not plain:
        return extract(source, path, band=band)
    other_word_rx = _other_word_rx()
    plain_source = "".join(
        line if line.isascii() else _STRETCH_RX.sub(lambda m: other_word_rx.sub(lambda w: plain.get(w[0], w[0]), m[0]), line)
        for line in source.splitlines(keepends=True)
    )
    lines, plain_lines = split_source_lines(source), split_source_lines(plain_source)
    real = {p: word for word, p in plain.items()}
    any_case = {p.lower(): word for p, word in real.items()}
    hyphen_map = {p.replace("_", "-").lower(): word for p, word in real.items() if "_" in p}
    hyphen_rx = (
        re.compile(
            r"(?<!\w)(?:" + "|".join(re.escape(k) for k in sorted(hyphen_map, key=len, reverse=True)) + r")(?!\w)",
            re.IGNORECASE,
        )
        if hyphen_map
        else None
    )

    def put_back(word: str, own: str, own_plain: str) -> str:
        if word in real:
            return real[word]
        if word.lower() in any_case:  # the parser changed its case
            pairs = zip(word, any_case[word.lower()])
            return "".join(p if c.isascii() else c.upper() if p.isupper() else c.lower() for p, c in pairs)
        at = own_plain.find(word) if len(word) > 3 else -1
        if at >= 0:  # the beginning of a word that the parser cut short
            return own[at : at + len(word)]
        parts = _JOINT_RX.split(word)  # the parser joined it to something
        return "".join(part if i % 2 else put_back(part, own, own_plain) for i, part in enumerate(parts)) if parts[1:] else word

    def restored(text: str, own: str, own_plain: str) -> str:
        whole = text.removesuffix("...")
        at = own_plain.find(whole) if len(whole) > 40 else -1
        if at >= 0:
            return own[at : at + len(whole)] + text[len(whole) :]
        if hyphen_rx is None:
            return _WORD_RX.sub(lambda m: put_back(m[0], own, own_plain), text)
        out: list[str] = []
        pos = 0
        for m in hyphen_rx.finditer(text):
            if m.start() > pos:
                out.append(_WORD_RX.sub(lambda w: put_back(w[0], own, own_plain), text[pos : m.start()]))
            src = hyphen_map[m[0].lower()]
            out.append(
                "".join(
                    "-" if p == "-" else p if c.isascii() else c.upper() if p.isupper() else c.lower()
                    for p, c in zip(m[0], src)
                )
            )
            pos = m.end()
        if pos < len(text):
            out.append(_WORD_RX.sub(lambda w: put_back(w[0], own, own_plain), text[pos:]))
        return "".join(out)

    found = []
    for ev in extract(plain_source, path, band=band):
        mine, mine_plain = lines[ev.start_line - 1 : ev.end_line], plain_lines[ev.start_line - 1 : ev.end_line]
        own, own_plain = (" ".join(" ".join(part).split()) if mine != mine_plain else "" for part in (mine, mine_plain))
        name_at = len(path) if ev.event_id.startswith(path) else 0
        event_id = ev.event_id[:name_at] + restored(ev.event_id[name_at:], own, own_plain)
        signature = restored(ev.signature, own, own_plain)
        if mine != mine_plain or (event_id, signature) != (ev.event_id, ev.signature):
            ev = _make_event(
                ev.path, event_id, ev.kind, ev.start_line, ev.end_line, signature,
                lines, ev.band, container_end_line=ev.container_end_line,
            )
        found.append(ev)
    return tuple(found)
