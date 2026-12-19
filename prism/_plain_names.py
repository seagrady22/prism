"""Names with letters outside A to Z, for language parsers that know only A to Z.

Such a parser finds `Überstunden` as `berstunden`, or not at all. So it gets the file with plain letters in
place of the others, and its entries get the real ones back.
"""
from __future__ import annotations

import functools
import itertools
import re
from string import ascii_lowercase, digits
from typing import Callable, Iterator
import unicodedata

from prism.skeleton_types import SkeletonEvent, _make_event, split_source_lines

# A stretch without plain spaces or signs that has other letters in it. Quick to find: `_other_word_rx` is slow at each plain space
_STRETCH_RX = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z0-9_]*[^\x00-\x7f][A-Za-z0-9_\x80-\U0010ffff]*")
_WORD_RX = re.compile(r"\w+")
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
def _other_word_rx() -> re.Pattern[str]:
    """Match words containing any non-ASCII letter or Unicode combining mark (Mn/Mc)."""
    marks = [cp for cp in range(0x0300, 0x30000) if unicodedata.category(chr(cp)) in ("Mn", "Mc")]
    parts: list[str] = []
    start = prev = -2
    for cp in marks:
        if cp == prev + 1:
            prev = cp
        else:
            if start >= 0:
                parts.append(f"{chr(start)}-{chr(prev)}" if prev > start else chr(start))
            start = prev = cp
    if start >= 0:
        parts.append(f"{chr(start)}-{chr(prev)}" if prev > start else chr(start))
    mark_cls = "".join(parts)
    letter = rf"\w{mark_cls}"
    return re.compile(rf"(?<![{letter}])[{letter}]*(?:[^\W\x00-\x7f]|[{mark_cls}])[{letter}]*")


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
