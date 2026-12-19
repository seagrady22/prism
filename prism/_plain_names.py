"""Names with letters outside A to Z, for language parsers that know only A to Z.

Such a parser finds `Überstunden` as `berstunden`, or not at all. So it gets the file with plain letters in
place of the others, and its entries get the real ones back.
"""
from __future__ import annotations

import itertools
import re
from string import ascii_lowercase, digits
from typing import Callable, Iterator

from prism.skeleton_types import SkeletonEvent, _make_event, split_source_lines

_LETTER = r"\w\u0300-\u036f"  # the second part: accents written as characters of their own
_OTHER_WORD_RX = re.compile(rf"(?<![{_LETTER}])[{_LETTER}]*(?:[^\W\x00-\x7f]|[\u0300-\u036f])[{_LETTER}]*")
_WORD_RX = re.compile(r"\w+")
_JOINT_RX = re.compile(r"([\d_]+)")
_ONLY_LETTERS = bytes(c if chr(c) in ascii_lowercase else 32 for c in range(256))  # the rest becomes a space
_ONLY_WORDS = bytes(c if chr(c) in ascii_lowercase + digits + "_" else 32 for c in range(256))
_STAND_INS = "qxzjkvwybpfghmducrtlnsiaoe"  # rare letters first, so that no keyword comes out


def plain_names(source: str) -> dict[str, str]:
    """A word in plain letters for each word in ``source`` with others. Length and case stay, and no two are alike.

    Single letters are left out: a plain one could not be told from the `L` in a parser's own `stmt_L5`.
    """
    found = (word for line in source.splitlines() if not line.isascii() for word in _OTHER_WORD_RX.findall(line))
    words = [word for word in dict.fromkeys(found) if len(word) > 1]
    if not words:
        return {}
    small = source.encode("ascii", "replace").lower()
    taken = {*small.translate(_ONLY_WORDS).split(), *small.translate(_ONLY_LETTERS).split()}
    plain: dict[str, str] = {}
    lower: dict[str, str] = {}
    choices: dict[str, Iterator[tuple[str, ...]]] = {}
    for word in words:
        low = "".join(c.lower() if len(c.lower()) == 1 else c for c in word)
        if low not in lower:
            shape = re.sub(r"[^\x00-\x7f]", "\0", low)
            some = choices.setdefault(shape, itertools.product(_STAND_INS, repeat=shape.count("\0")))
            fills = ("".join(next(f) if c == "\0" else c for c in shape) for f in map(iter, some))
            free = next((name for name in fills if name.encode() not in taken), None)
            if free is None:  # more words of one shape than there are letters
                continue
            taken.add(free.encode())
            lower[low] = free
        plain[word] = "".join(p.upper() if c.isupper() else p for c, p in zip(word, lower[low]))
    return plain


def extract_with_plain_names(
    extract: Callable[..., tuple[SkeletonEvent, ...]], source: str, path: str, band: str | None
) -> tuple[SkeletonEvent, ...]:
    """What ``extract`` finds in ``source``, with every name as it is written there."""
    plain = plain_names(source)
    if not plain:
        return extract(source, path, band=band)
    plain_source = "".join(
        line if line.isascii() else _OTHER_WORD_RX.sub(lambda m: plain.get(m[0], m[0]), line)
        for line in source.splitlines(keepends=True)
    )
    lines, plain_lines = split_source_lines(source), split_source_lines(plain_source)
    real = {p: word for word, p in plain.items()}
    any_case = {p.lower(): word for p, word in real.items()}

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
        return _WORD_RX.sub(lambda m: put_back(m[0], own, own_plain), text)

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
