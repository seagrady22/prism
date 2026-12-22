"""Mine positional abbreviations from AC, then charge for their whole encoded form.

The compressor is given only ordered strings. It uses no task labels or earlier
implementation code. The decoder performs single-pass substitution, never eval.
"""
from __future__ import annotations

import ast
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
import io
import json
import re
import tokenize
import zlib

CLAUSE = re.compile(r"^[ \t]*(?:(?:for|given|default|expect) +[a-z][a-z0-9_]* +(?:in|=) +|where +)")
SLOT = re.compile(r"\$\$|\$(\d+)")
CALL = re.compile(r"@@|@(\d+)\(([a-z0-9_,]*)\)")


@dataclass(frozen=True)
class Use:
    doc: int
    start: int
    end: int
    args: tuple[str, ...]
    kind: str


def template(body, tokens):
    """Alpha-rename repeated parameters to the same position, preserving exact spacing."""
    parts, args, offset = [], {}, 0
    for start, end in tokens:
        parts.append(body[offset:start].replace("$", "$$"))
        arg = body[start:end]
        parts.append("$" + str(args.setdefault(arg, len(args))))
        offset = end
    parts.append(body[offset:].replace("$", "$$"))
    return "".join(parts), tuple(args)


def spans(line):
    """Locate possible anonymous calls without touching quoted string values."""
    match = CLAUSE.match(line)
    if not match:
        return
    rhs = line[match.end():].rstrip()
    nodes = ast.walk(ast.parse(rhs, mode="eval"))
    encoded = rhs.encode()
    for node in nodes:
        if isinstance(node, (ast.BinOp, ast.BoolOp, ast.Compare, ast.IfExp, ast.List)):
            # Python expresses AST columns in UTF-8 bytes.
            yield (match.end()+len(encoded[:node.col_offset].decode()),
                   match.end()+len(encoded[:node.end_col_offset].decode()),
                   "list" if isinstance(node, ast.List) else "expression")


def occurrences(source, index):
    tokens, candidates, block = [], [], []
    offset = 0
    for line in source.splitlines(keepends=True):
        end = offset+len(line.rstrip("\r\n"))
        clause = CLAUSE.match(line)
        if clause:
            block.append(offset)
            for start in block[-6:]:
                candidates.append((start, end, "block" if start != offset else "clause"))
            for lo, hi, kind in spans(line):
                candidates.append((offset+lo, offset+hi, kind))
            for t in tokenize.generate_tokens(io.StringIO(line).readline):
                if t.type in (tokenize.NAME, tokenize.NUMBER) and re.fullmatch("[a-z0-9_]+", t.string):
                    if t.start[1] < clause.end() and t.string in {"for","in","given","expect","where","default"}:
                        continue
                    if t.string not in {"and","or","not","true","false","null","if","else"}:
                        tokens.append((offset+t.start[1], offset+t.end[1], t.type))
        else:
            block = []
        offset += len(line)
    for lo, hi, kind in candidates:
        pieces = [(a-lo, b-lo, k) for a,b,k in tokens if lo <= a and b <= hi]
        for mask in ((tokenize.NAME,), (tokenize.NUMBER,), (tokenize.NAME, tokenize.NUMBER)):
            fields = [(a,b) for a,b,k in pieces if k in mask]
            if fields:
                pattern, args = template(source[lo:hi], fields)
                yield pattern, Use(index, lo, hi, args, kind)


def collect(sources):
    found = defaultdict(set)
    for i, source in enumerate(sources):
        for pattern, use in occurrences(source, i):
            found[pattern].add(use)
    return {p: sorted(v, key=lambda u:(u.doc, u.start, u.end)) for p,v in found.items()}


def render(sources, library, chosen):
    """Longer spans own overlaps. Literal '@' is doubled in encoded documents."""
    if not chosen:
        return list(sources), []
    uses = defaultdict(list)
    for k, pattern in enumerate(chosen):
        for u in library.get(pattern, ()):
            uses[u.doc].append((u.start, -u.end, k, u))
    bodies, live = [], []
    for i, source in enumerate(sources):
        offset, parts = 0, []
        for start, _, k, use in sorted(uses[i]):
            if start < offset:
                continue
            parts.append(source[offset:start].replace("@","@@"))
            parts.append(f"@{k}({','.join(use.args)})")
            offset = use.end
            live.append((chosen[k],use))
        parts.append(source[offset:].replace("@","@@"))
        bodies.append("".join(parts))
    return bodies, live


def expand(definitions, source):
    """A call can only insert positional tokens into one static template."""
    if not definitions:
        return source

    def call(m):
        if m[0] == "@@":
            return "@"
        i = int(m[1])
        if i >= len(definitions):
            raise ValueError("undefined abbreviation")
        args = m[2].split(",") if m[2] else []
        slots = {int(s[1]) for s in SLOT.finditer(definitions[i]) if s[1]}
        if slots != set(range(len(args))) or not all(args):
            raise ValueError("invalid argument list")
        return SLOT.sub(lambda s: "$" if s[0]=="$$" else args[int(s[1])], definitions[i])

    return CALL.sub(call, source)


def wire(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()


def pack(defs, bodies):
    # A plain archive is a list of sources. A factored one starts with its dictionary.
    return zlib.compress(wire([list(defs), *bodies] if defs else bodies), 9)


def unpack(packet):
    frame = json.loads(zlib.decompress(packet))
    if frame and isinstance(frame[0], list):
        return [expand(frame[0], source) for source in frame[1:]]
    return frame


def cost(defs, bodies, mode):
    if mode == "archive":
        return len(pack(defs, bodies))
    if mode == "text":
        return len(wire([list(defs), *bodies] if defs else bodies))
    if mode == "files":
        # A standalone directory, one independent compressed stream per source.
        return sum(len(zlib.compress(s.encode(),9)) for s in bodies) + (
            len(zlib.compress(wire(defs),9)) if defs else 0)
    raise ValueError(mode)


def eligible(uses):
    # No literal-only dictionary entries. Require actual parameter variation.
    return len({u.args for u in uses}) >= 2


def learn(sources, mode="archive", library=None):
    """Greedy refit, including deletion. Never keep a rule with no measured gain."""
    if library is None:
        library = collect(sources)
    pool = sorted(p for p, uses in library.items() if eligible(uses))

    @lru_cache(None)
    def size(defs):
        bodies, live = render(sources, library, defs)
        active = defaultdict(set)
        for p, u in live:
            active[p].add(u.args)
        if any(len(active[p]) < 2 for p in defs):
            return float('inf')
        return cost(defs, bodies, mode)

    chosen = ()
    while True:
        steps = [chosen+(p,) for p in pool if p not in chosen]
        steps.extend(chosen[:j]+chosen[j+1:] for j in range(len(chosen)))
        best = min(steps, key=lambda x:(size(x),x), default=chosen)
        if size(best) >= size(chosen):
            break
        chosen = best
    bodies, live = render(sources, library, chosen)
    packet = pack(chosen, bodies)
    if unpack(packet) != list(sources):
        raise ValueError("archive did not reconstruct the exact AC sources")
    details = []
    for j,p in enumerate(chosen):
        uses = [u for pattern,u in live if pattern==p]
        details.append(dict(template=p, kind=uses[0].kind, uses=len(uses),
                            documents=sorted({u.doc for u in uses}),
                            marginal=size(chosen[:j]+chosen[j+1:])-size(chosen)))
    return dict(raw=size(()), bytes=size(chosen), candidates=len(pool), rules=details), packet
