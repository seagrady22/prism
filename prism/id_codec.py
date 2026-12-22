"""Reversible, self-contained blocks of file paths and ordered Prism identifiers.

The text layer also reads the original @/!/* hydration index. P1 adds an
integrity check and optional compression. Decoding never opens a file.
"""
from __future__ import annotations

import base64
import binascii
import lzma
import re
import zlib
from collections.abc import Iterable, Iterator, Sequence

Record = tuple[str, tuple[str, ...]]
_NUMBER = re.compile(r"([1-9][0-9]{0,17})\Z")
_SEPARATOR = "\x1e"
_ESCAPE = "\x1b"
MAX_BLOCK_BYTES = 16 << 20
MAX_EXPANDED_BYTES = 128 << 20
MAX_IDS = 2_000_000


def _suffix(name: str) -> tuple[str, int] | None:
    match = _NUMBER.search(name)
    if match is None or (match.start() and name[match.start() - 1].isdigit()):
        return None
    return name[:match.start()], int(match[1])


def _common_prefix_len(left: str, right: str, start: int = 0) -> int:
    limit = min(len(left), len(right))
    for i in range(start, limit):
        if left[i] != right[i]:
            return i
    return limit


def _iter_split(text: str, sep: str, stop: int | None = None) -> Iterator[str]:
    limit = len(text) if stop is None else stop
    pos = 0
    while True:
        idx = text.find(sep, pos, limit)
        if idx < 0:
            yield text[pos:limit]
            return
        yield text[pos:idx]
        pos = idx + len(sep)


def _front(previous: str, value: str, *, escape: bool = False) -> str:
    literal = "=" + value if escape and value.startswith(("=", "^", "~")) else value
    if len(previous) < 4 or len(value) < 4 or previous[:4] != value[:4]:
        return literal
    size = _common_prefix_len(previous, value, 4)
    short = f"^{size},{value[size:]}"
    return short if len(short) < len(literal) else literal


def _encode_ids(ids: Sequence[str]) -> tuple[str, str]:
    plain = "\n".join(ids) + "\n"
    out: list[str] = []
    i = 0
    while i < len(ids):
        name = ids[i]
        first = _suffix(name) if i + 2 < len(ids) and name[-1].isdigit() else None
        if first:
            prefix, number = first
            second = _suffix(ids[i + 1])
            if second and prefix == second[0]:
                step = second[1] - number
                stop = i + 2
                while stop < len(ids) and ids[stop] == prefix + str(number + (stop - i) * step):
                    stop += 1
                if stop >= i + 3:
                    run = f"~{stop-i},{step},{name}"
                    if len(run) < sum(map(len, ids[i:stop])) + stop - i - 1:
                        out.append(run)
                        i = stop
                        continue
        out.append(_front(ids[i - 1] if i else "", name, escape=True))
        i += 1
    coded = "\n".join(out) + "\n"
    return ("!", coded) if len(coded.encode()) < len(plain.encode()) else ("@", plain)


def encode_records(records: Iterable[Record]) -> str:
    """Share path prefixes, symbol prefixes, numeric runs and whole name lists."""
    previous = ""
    seen: dict[tuple[str, ...], int] = {}
    chunks: list[str] = []
    for i, (path, names) in enumerate(records):
        ids = tuple(names)
        if not path or "\n" in path or not ids or any(not k or "\n" in k for k in ids):
            raise ValueError("Expected nonempty paths and identifiers without newlines")
        short = _front(previous, path)
        if short == path and path.startswith("^"):
            short = "^0," + path
        if ids in seen:
            tag, body = "*", f"{seen[ids]}\n"
        else:
            tag, body = _encode_ids(ids)
            seen[ids] = i
        row = tag + short + "\n" + body
        chunks.append(row.replace(_ESCAPE, _ESCAPE + "e").replace(_SEPARATOR, _ESCAPE + "r"))
        previous = path
    return _SEPARATOR.join(chunks)


def _number(raw: str) -> int:
    if not (0 < len(raw) <= 10 and raw.isascii() and raw.isdigit()):
        raise ValueError("Invalid identifier count")
    return int(raw)


def _expand(previous: str, encoded: str) -> str:
    if not encoded.startswith("^"):
        return encoded
    length, sep, tail = encoded[1:].partition(",")
    n = _number(length)
    if not sep or n > len(previous):
        raise ValueError("Invalid shared prefix")
    return previous[:n] + tail


def decode_records(text: str, *, max_bytes: int = MAX_EXPANDED_BYTES,
                   max_ids: int = MAX_IDS) -> Iterator[Record]:
    """Decode a bounded text block, charging every expanded name and reference."""
    previous = ""
    lists: list[tuple[tuple[str, ...], int]] = []
    if not text:
        return
    for raw in _iter_split(text, _SEPARATOR):
        row = raw.replace(_ESCAPE + "r", _SEPARATOR).replace(_ESCAPE + "e", _ESCAPE)
        header, sep, body = row.partition("\n")
        if not header or not sep or not body.endswith("\n"):
            raise ValueError("Truncated identifier record")
        tag, path = header[0], _expand(previous, header[1:])
        if not path:
            raise ValueError("Missing identifier path")
        max_bytes -= len(path.encode()) + 1
        if max_bytes < 0:
            raise ValueError("Expanded identifier limit exceeded")
        if tag == "*":
            ref = _number(body[:-1])
            if ref >= len(lists):
                raise ValueError("Invalid identifier list reference")
            ids, cost = lists[ref]
            max_ids -= len(ids)
            max_bytes -= cost
        elif tag in ("!", "@"):
            names: list[str] = []
            start = max_bytes
            for line in _iter_split(body, "\n", len(body) - 1):
                count, step, name = 1, 0, line
                if tag == "!":
                    if line.startswith("~"):
                        length, delta, name = line[1:].split(",", 2)
                        count = _number(length)
                        if count < 3 or not re.fullmatch(r"-?[0-9]{1,19}", delta):
                            raise ValueError("Invalid numeric run")
                        step = int(delta)
                    elif line.startswith("="):
                        name = line[1:]
                    else:
                        name = _expand(names[-1] if names else "", line)
                max_ids -= count
                if not name or max_ids < 0:
                    raise ValueError("Invalid or excessive identifier count")
                if count > 1:
                    first = _suffix(name)
                    if first is None:
                        raise ValueError("Invalid numeric run start")
                    prefix, number = first
                    # Bound the allocation before expanding a long prefix or a large run.
                    if (len(prefix.encode()) + 2) * count > max_bytes:
                        raise ValueError("Expanded identifier limit exceeded")
                    for j in range(count):
                        value = prefix + str(number + j * step)
                        max_bytes -= len(value.encode()) + 1
                        if max_bytes < 0:
                            raise ValueError("Expanded identifier limit exceeded")
                        names.append(value)
                else:
                    max_bytes -= len(name.encode()) + 1
                    if max_bytes < 0:
                        raise ValueError("Expanded identifier limit exceeded")
                    names.append(name)
            ids, cost = tuple(names), start - max_bytes
        else:
            raise ValueError("Unknown identifier record")
        if max_ids < 0 or max_bytes < 0:
            raise ValueError("Expanded identifier limit exceeded")
        lists.append((ids, cost))
        yield path, ids
        previous = path


def pack_text(text: str, *, dense: bool = False, optimize: bool = False) -> str:
    """Wrap an encoded text block. Dense mode trades more CPU for smaller archives."""
    raw = text.encode()
    if not raw or len(raw) > MAX_BLOCK_BYTES:
        raise ValueError("Empty or oversized identifier block")
    # Include the framing and checksum in the representation being measured.
    header = f"P1{zlib.crc32(raw):08x}"
    best = header + "t" + text
    candidates = [("z", zlib.compress(raw, 9 if dense else 6))]
    if (dense or optimize) and len(raw) > 512:
        candidates.append(("x", lzma.compress(raw, preset=6)))
    if optimize and len(raw) > 512:
        # Text blocks have little byte-position alignment. Compare against
        # standard LZMA, since binary-looking identifiers sometimes prefer it.
        filters = [{"id": lzma.FILTER_LZMA2, "preset": 6 | lzma.PRESET_EXTREME,
                    "lc": 4, "pb": 0}]
        candidates.append(("x", lzma.compress(raw, filters=filters)))
    mode, data = min(candidates, key=lambda item: len(item[1]))
    if (len(data) * 5 + 3) // 4 < len(raw):
        best = header + mode + base64.b85encode(data).decode("ascii")
    return best


def unpack_text(packet: str, *, max_size: int = MAX_BLOCK_BYTES) -> str:
    """Bound decompression before parsing, including LZMA dictionary memory."""
    if not isinstance(packet, str) or len(packet) > max_size + 11 or not re.match(
        r"P1[0-9a-f]{8}[tzx]", packet
    ):
        raise ValueError("Invalid or oversized P1 identifier block")
    mode, data = packet[10], packet[11:]
    try:
        if mode == "t":
            raw = data.encode()
        else:
            binary = base64.b85decode(data)
            if mode == "z":
                decoder = zlib.decompressobj()
                raw = decoder.decompress(binary, max_size + 1)
            else:
                decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=32 << 20)
                raw = decoder.decompress(binary, max_size + 1)
            if not decoder.eof or decoder.unused_data:
                raise ValueError("Incomplete or trailing identifier data")
        if not raw or len(raw) > max_size or zlib.crc32(raw) != int(packet[2:10], 16):
            raise ValueError("Invalid identifier size or checksum")
        return raw.decode()
    except (binascii.Error, zlib.error, lzma.LZMAError, UnicodeError) as exc:
        raise ValueError("Invalid compressed identifier data") from exc


def pack_ids(records: Iterable[Record], *, dense: bool = False) -> str:
    """Pack one or more ordered (path, identifiers) pairs."""
    return pack_text(encode_records(records), dense=dense)


def unpack_ids(packet: str, *, max_size: int = MAX_BLOCK_BYTES,
               max_bytes: int = MAX_EXPANDED_BYTES, max_ids: int = MAX_IDS) -> Iterator[Record]:
    """Yield the ordered records from a P1 packet."""
    yield from decode_records(unpack_text(packet, max_size=max_size), max_bytes=max_bytes, max_ids=max_ids)


def pack_fallback(pieces: Iterable[str], *, optimize: bool = False) -> str:
    """Frame arbitrary source strings by Unicode length. Preserve CRLF and empty pieces."""
    chunks = []
    size = 0
    for text in pieces:
        if not isinstance(text, str):
            raise ValueError("Expected fallback text")
        head = f"{len(text)}\n"
        size += len(head) + len(text.encode())
        if size > MAX_BLOCK_BYTES or len(chunks) >= MAX_IDS:
            raise ValueError("Fallback block too large")
        chunks.append(head + text)
    if not chunks:
        raise ValueError("Empty fallback block")
    return "PF" + pack_text("".join(chunks), dense=True, optimize=optimize)[2:]


def unpack_fallback(packet: str, *, max_size: int = MAX_BLOCK_BYTES,
                    max_pieces: int = MAX_IDS) -> tuple[str, ...]:
    """Validate the whole block before returning any source."""
    if not isinstance(packet, str) or not packet.startswith("PF"):
        raise ValueError("Expected a PF fallback block")
    data = unpack_text("P1" + packet[2:], max_size=max_size)
    result: list[str] = []
    pos = 0
    while pos < len(data):
        end = data.find("\n", pos, pos + 11)
        if end < 0 or len(result) >= max_pieces:
            raise ValueError("Invalid fallback frame")
        size = _number(data[pos:end])
        pos = end + 1 + size
        if pos > len(data):
            raise ValueError("Truncated fallback frame")
        result.append(data[end + 1:pos])
    return tuple(result)


# A source record carries either the ordered short identifiers or exact text.
# The first frame holds every path and digest, followed by the fallback texts
# in that same order. A digest with no following identifier marks a text record.
FileRecord = tuple[str, str, tuple[str, ...] | str]


def pack_files(files: Iterable[FileRecord]) -> str:
    """Pack a mixed index without reserving any identifier as a special name."""
    records: list[Record] = []
    pieces: list[str] = []
    seen: set[str] = set()
    for path, digest, value in files:
        if path in seen or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Duplicate path or invalid digest in packed files")
        seen.add(path)
        if isinstance(value, str):
            records.append((path, (digest,)))
            pieces.append(value)
        elif value:
            records.append((path, (digest, *value)))
        else:
            raise ValueError("Empty identifier record")
    if not records:
        raise ValueError("No files to pack")
    return pack_fallback([encode_records(records), *pieces], optimize=True)


def unpack_files(packet: str, *, max_files: int = 64, max_size: int = 8_000_000,
                 max_bytes: int = 16_000_000, max_ids: int = 500_000) -> dict[str, tuple[str, tuple[str, ...] | str]]:
    """Decode a PF file bundle or legacy P1 file packet, without opening paths."""
    if not isinstance(packet, str):
        raise ValueError("Expected a file packet")
    if packet.startswith("PF"):
        header, *texts = unpack_fallback(packet, max_size=max_size, max_pieces=max_files + 1)
    else:
        header = unpack_text(packet, max_size=max_size)
        texts = []
    index = 0
    result: dict[str, tuple[str, tuple[str, ...] | str]] = {}
    for path, values in decode_records(header, max_bytes=max_bytes, max_ids=max_ids):
        if path in result or len(result) >= max_files or not re.fullmatch(r"[0-9a-f]{64}", values[0]):
            raise ValueError("Invalid packed file set")
        if len(values) > 1:
            result[path] = (values[0], values[1:])
        else:
            if index >= len(texts):
                raise ValueError("Missing fallback text")
            result[path] = (values[0], texts[index])
            index += 1
    if not result or index != len(texts):
        raise ValueError("Invalid fallback file count")
    return result
