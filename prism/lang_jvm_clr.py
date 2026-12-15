"""Skeleton extractors for the JVM / CLR / Apple families: Java, C#, Kotlin and Swift (stdlib only).

All four share one engine:

1. `_mask` blanks comments to spaces and reduces every string/char literal to a `"   "` placeholder
   (same line count and columns), so any bracket, `;` or keyword left in the masked text is real code.
   It knows text blocks / raw strings (`\"\"\"...\"\"\"`), C# verbatim (`@"..."`), raw (`\"\"\"\"...`) and
   interpolated strings, Swift `#"..."#` strings and Kotlin/Swift *nested* block comments.
2. `_scan_item` finds where the declaration starting on a line ends (a `;` or closing `}` for
   Java/C#; the first balanced, non-continued line end for Kotlin/Swift) and where its body opens.
3. A per-language classifier names the declaration from its masked header.
4. `_extract` walks a body, attaches doc comments / annotations / attributes above each declaration,
   recurses into type bodies, and emits ordered, disjoint events. A type with members is emitted as
   a header event (`start..line before first member`) with `container_end_line` on its closing line.
"""
from __future__ import annotations

import re
from typing import Callable, Sequence

from prism.skeleton_types import SkeletonEvent, _clip, _make_event, infer_se_band, split_source_lines

__all__ = [
    "extract_java_skeleton",
    "extract_csharp_skeleton",
    "extract_kotlin_skeleton",
    "extract_swift_skeleton",
    "extract_scala_skeleton",
    "extract_dart_skeleton",
]

# --------------------------------------------------------------------------------------------- masking

_MASK_RX = {
    "java": re.compile(r'//|/\*|"""|"|\''),
    "kotlin": re.compile(r'//|/\*|"""|"|\''),
    "scala": re.compile(r'//|/\*|"""|"|\''),
    "cs": re.compile(r'//|/\*|(?:\$+@?|@\$?)?"+|\''),
    "swift": re.compile(r'//|/\*|#*"""|#*"'),
    "dart": re.compile(r"""//|/\*|r?'''|r?\"\"\"|r?'|r?\""""),
}
_NESTED_COMMENT_RX = re.compile(r"/\*|\*/")
_CHAR_LIT_RX = re.compile(r"'(?:\\.[^'\n]{0,8}|[^'\\\n])'")
_CS_STR_START_RX = re.compile(r'(?:\$+@?|@\$?)?"+')
_ESC_TRIPLE_END_RX = re.compile(r'(?:\\.|[^\\])*?"""', re.S)
_NON_NL_RX = re.compile(r"[^\n]")


def _cs_interp_hole_end(src: str, i: int, n: int, depth: int) -> int:
    """Index just past the `}` closing a C# `{...}` interpolation hole (supports C# 11 multi-line & nested strings)."""
    if depth >= 12:
        return _interp_end(src, i, n, "{", "}", "cs")
    bdepth = 1
    while i < n:
        c = src[i]
        if c == "/" and i + 1 < n:
            nxt = src[i + 1]
            if nxt == "/":
                nl = src.find("\n", i + 2)
                i = n if nl < 0 else nl + 1
                continue
            if nxt == "*":
                close = src.find("*/", i + 2)
                i = n if close < 0 else close + 2
                continue
        if c in '@$"':
            ms = _CS_STR_START_RX.match(src, i)
            if ms:
                i = _cs_str_end(src, ms.start(), ms.end(), ms.group(), n, depth + 1)
                continue
        if c == "'":
            mc = _CHAR_LIT_RX.match(src, i)
            if mc:
                i = mc.end()
                continue
        if c == "{":
            bdepth += 1
        elif c == "}":
            bdepth -= 1
            if bdepth == 0:
                return i + 1
        i += 1
    return n


def _cs_str_end(src: str, s: int, m_end: int, tok: str, n: int, depth: int = 0) -> int:
    """Index just past the closing quote(s) of a C# regular, verbatim (`@`), interpolated (`$`), or raw string."""
    quotes = len(tok) - len(tok.rstrip('"'))
    prefix = tok[: len(tok) - quotes]
    if "@" in prefix:  # verbatim (`@"..."`) or interpolated verbatim (`@$"..."` / `$@"..."`)
        e = s + len(prefix) + 1
        if "$" not in prefix:
            while True:
                q = src.find('"', e)
                if q < 0:
                    return n
                if src.startswith('"', q + 1):
                    e = q + 2
                    continue
                return q + 1
        while e < n:
            ch = src[e]
            if ch == '"':
                if e + 1 < n and src[e + 1] == '"':
                    e += 2
                    continue
                return e + 1
            if ch == "{":
                if e + 1 < n and src[e + 1] == "{":
                    e += 2
                    continue
                e = _cs_interp_hole_end(src, e + 1, n, depth)
                continue
            e += 1
        return n
    if quotes >= 3:  # raw string: closed by the same run of quotes
        q = src.find('"' * quotes, m_end)
        e = n if q < 0 else q + quotes
        while e < n and src[e] == '"':
            e += 1
        return e
    if quotes == 2:  # empty string (`""`, `$""`)
        return m_end
    return _str_end(src, m_end, n, "csi" if "$" in prefix else "", depth=depth)


def _interp_end(src: str, i: int, n: int, open_ch: str, close_ch: str, lang: str, depth: int = 0) -> int:
    """Index just past the `close_ch` matching an interpolation opened before `i`.

    Kotlin and Dart `${...}` interpolations may span multiple lines and contain
    comments, nested strings, and char literals; other single-line interpolations
    stop at a newline.
    """
    multiline = lang in ("kotlin", "dart") and depth < 12
    bdepth = 1
    while i < n:
        c = src[i]
        if c == "\n" and not multiline:
            return i
        if multiline and c == "/" and i + 1 < n:
            nxt = src[i + 1]
            if nxt == "/":
                nl = src.find("\n", i + 2)
                i = n if nl < 0 else nl + 1
                continue
            if nxt == "*":
                e = i + 2
                cd = 1
                while cd:
                    mc = _NESTED_COMMENT_RX.search(src, e)
                    if not mc:
                        return n
                    e = mc.end()
                    if mc.group() == "*/":
                        cd -= 1
                    elif lang == "kotlin":
                        cd += 1
                i = e
                continue
        if multiline and lang == "kotlin" and c == "'":
            mc = _CHAR_LIT_RX.match(src, i)
            if mc:
                i = mc.end()
                continue
        if multiline and lang == "kotlin" and src.startswith('"""', i):
            q = src.find('"""', i + 3)
            e = n if q < 0 else q + 3
            while e < n and src[e] == '"':
                e += 1
            i = e
            continue
        if multiline and lang == "dart" and src.startswith('"""', i):
            i = _dart_triple_end(src, i + 3, n, '"""', False)
            continue
        if c == '"':
            i = _str_end(src, i + 1, n, lang, depth=depth + 1)
            continue
        if multiline and lang == "dart" and c == "'":
            if src.startswith("'''", i):
                i = _dart_triple_end(src, i + 3, n, "'''", False)
            else:
                i = _str_end(src, i + 1, n, "dart", quote="'", depth=depth + 1)
            continue
        if c == open_ch:
            bdepth += 1
        elif c == close_ch:
            bdepth -= 1
            if bdepth == 0:
                return i + 1
        i += 1
    return n


def _str_end(src: str, i: int, n: int, lang: str, quote: str = '"', depth: int = 0) -> int:
    """Index just past the closing quote of a single-line string whose body starts at `i`.

    `lang` selects the interpolation syntax to step over: Kotlin/Scala/Dart `${...}`, Swift `\\(...)`,
    C# `{...}` (only passed for `$"..."` strings); `""` for none.
    """
    while i < n:
        c = src[i]
        if c == "\\":
            if lang == "swift" and src.startswith("(", i + 1):
                i = _interp_end(src, i + 2, n, "(", ")", lang, depth=depth)
            else:
                i += 2
            continue
        if c == quote:
            return i + 1
        if c == "\n":
            return i
        if lang in ("kotlin", "scala", "dart") and c == "$" and src.startswith("{", i + 1):
            i = _interp_end(src, i + 2, n, "{", "}", lang, depth=depth)
            continue
        if lang == "csi" and c == "{":
            if src.startswith("{", i + 1):
                i += 2
            else:
                i = _cs_interp_hole_end(src, i + 1, n, depth)
            continue
        i += 1
    return n


def _dart_triple_end(src: str, i: int, n: int, delim: str, raw: bool) -> int:
    if raw:
        q = src.find(delim, i)
        return n if q < 0 else q + 3
    while i < n:
        c = src[i]
        if c == "\\":
            i += 2
            continue
        if src.startswith(delim, i):
            return i + 3
        i += 1
    return n


def _mask(lines: Sequence[str], lang: str) -> list[str]:
    """`lines` with comments blanked and string/char literals reduced to `"..."` placeholders of spaces."""
    src = "\n".join(lines)
    n = len(src)
    rx = _MASK_RX[lang]
    nested = lang in ("kotlin", "swift", "scala")
    out: list[str] = []
    pos = 0
    while pos < n:
        m = rx.search(src, pos)
        if not m:
            out.append(src[pos:])
            break
        s = m.start()
        out.append(src[pos:s])
        tok = m.group()
        is_str = True
        if tok == "//":
            e = src.find("\n", s)
            e = n if e < 0 else e
            is_str = False
        elif tok == "/*":
            is_str = False
            e = s + 2
            depth = 1
            while depth:
                mc = _NESTED_COMMENT_RX.search(src, e)
                if not mc:
                    e = n
                    break
                e = mc.end()
                if mc.group() == "*/":
                    depth -= 1
                elif nested:
                    depth += 1
        elif lang == "dart":
            raw_str = tok.startswith("r")
            qtok = tok[1:] if raw_str else tok
            if len(qtok) == 3:
                e = _dart_triple_end(src, m.end(), n, qtok, raw_str)
            elif raw_str:
                q = src.find(qtok, m.end())
                nl = src.find("\n", m.end())
                if q < 0 or (nl >= 0 and nl < q):
                    e = n if nl < 0 else nl
                else:
                    e = q + 1
            else:
                e = _str_end(src, m.end(), n, "dart", quote=qtok)
        elif tok == "'":
            mc = _CHAR_LIT_RX.match(src, s)
            e = mc.end() if mc else s + 1
            is_str = mc is not None
        elif lang == "cs":
            e = _cs_str_end(src, s, m.end(), tok, n)
        elif lang == "swift" and tok.startswith("#"):
            hashes = tok[: len(tok) - len(tok.lstrip("#"))]
            closer = tok[len(hashes):] + hashes
            q = src.find(closer, m.end())
            if q < 0 and len(closer) - len(hashes) == 1:
                q = src.find("\n", m.end()) - len(closer)
            e = n if q < 0 else q + len(closer)
        elif tok == '"""':
            if lang in ("kotlin", "scala"):  # raw string: no escapes; extra trailing quotes belong to it
                q = src.find('"""', m.end())
                e = n if q < 0 else q + 3
                while e < n and src[e] == '"':
                    e += 1
            else:
                mc = _ESC_TRIPLE_END_RX.match(src, m.end())
                e = mc.end() if mc else n
        else:
            e = _str_end(src, m.end(), n, lang if lang in ("kotlin", "swift", "scala") else "")
        e = max(e, s + 1)
        blank = _NON_NL_RX.sub(" ", src[s:e])
        if is_str and len(blank) >= 2 and blank[0] == " " and blank[-1] == " ":
            blank = '"' + blank[1:-1] + '"'
        out.append(blank)
        pos = e
    masked = "".join(out).split("\n")
    if lang in ("cs", "swift"):
        # If an #if/#else/#elif/#endif wraps a split brace header (e.g. `#if A\n bool P {\n#else\n virtual bool P {\n#endif`),
        # both branches open `{` without closing it, breaking brace depth for the rest of the file.
        # Blank only `#else`/`#elif` branches whose nonzero brace delta matches the `#if` branch's sign.
        stack: list[list[list[int]]] = []  # each frame: list of branches, each branch: list of line indices
        for idx, ml in enumerate(masked):
            st = ml.lstrip()
            if st.startswith("#if") and (len(st) == 3 or not st[3].isalnum()):
                stack.append([[idx]])
            elif stack and (
                (st.startswith("#else") and (len(st) == 5 or not st[5].isalnum()))
                or (st.startswith("#elif") and (len(st) == 5 or not st[5].isalnum()))
            ):
                stack[-1].append([idx])
            elif stack and st.startswith("#endif") and (len(st) == 6 or not st[6].isalnum()):
                branches = stack.pop()
                if len(branches) >= 2:
                    def _bdelta(idxs: list[int]) -> int:
                        d = 0
                        for k in idxs[1:]:
                            d += masked[k].count("{") - masked[k].count("}")
                        return d
                    d0 = _bdelta(branches[0])
                    if d0 != 0:
                        for br in branches[1:]:
                            db = _bdelta(br)
                            if (d0 > 0 and db > 0) or (d0 < 0 and db < 0):
                                for k in br[1:]:
                                    masked[k] = " " * len(masked[k])
            elif stack:
                stack[-1][-1].append(idx)
    return masked


# -------------------------------------------------------------------------------------------- scanning

_PUNCT_RX = re.compile(r"[()\[\]{};]")
_WS_RX = re.compile(r"\s*")
_ANNOT_NAME_RX = re.compile(r"@(?!\s*interface\b)[A-Za-z_][\w.:]*")
_ANNOT_RX = re.compile(r"@(?!\s*interface\b)[A-Za-z_][\w.:]*(?:\s*\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\))?")
_CS_ATTR_LEAD_RX = re.compile(r"^(?:\[(?:[^\[\]]|\[[^\[\]]*\])*\]\s*)+")
_GENERIC_RX = re.compile(r"<[^<>]*>")
_DOC_LEAD_RX = re.compile(r"^(?:/\*+|\*+(?!/)|//+!?)\s*")
_DOC_TAIL_RX = re.compile(r"\s*\*+/$")
_XML_TAG_RX = re.compile(r"</?[A-Za-z][^>]*>")
_TAIL_RX = re.compile(r"(?:[=,+\-.:&|<]|->|=>|\b(?:where|else|extends|with))$")
_KOTLIN_LEAD_RX = re.compile(
    r"\s*(?:\.|\?|:|=|\{|->|&&|\|\||(?:where|else|by)\b"
    r"|(?:(?:private|protected|internal|public)\s+)?(?:get|set)\b\s*(?:\(|$))"
)
_SWIFT_LEAD_RX = re.compile(r"\s*(?:,|\.|\?|:|=|\{|->|&&|\|\||(?:where|else|throws|rethrows)\b)")
_SCALA_LEAD_RX = re.compile(r"\s*(?:\.|\?|:|=|\{|=>|&&|\|\||(?:extends|with|derives|match|else|yield)\b)")
_IMPORT_NAME_RX = re.compile(r"^\s*(?:@\w+\s+)?(?:global\s+)?(package|import|using|export|part|library)\s+(.*?)\s*;?\s*$")


def _scan_item(
    ml: Sequence[str], i: int, hi: int, semi: bool, lead_rx: re.Pattern[str] | None
) -> tuple[int, tuple[int, int] | None]:
    """`(0-based last line, (line, col) of the body's opening brace or None)` of the item at line `i`."""
    pd = bd = 0
    in_ml_str = 0
    open_at: tuple[int, int] | None = None
    scala_indent_body = False
    base_indent = len(ml[i]) - len(ml[i].lstrip(" \t"))
    is_scala_member_start = (
        lead_rx is _SCALA_LEAD_RX
        and bool(_SCALA_DEF_RX.match(ml[i].lstrip()) or _SCALA_VAL_RX.match(ml[i].lstrip()))
    )
    is_scala_enum_start = (
        lead_rx is _SCALA_LEAD_RX
        and bool(re.match(r"^(?:(?:private|protected|sealed|final|open|transparent)\s+)*enum\b", ml[i].lstrip()))
    )
    for j in range(i, hi):
        line = ml[j]
        in_ml_str = (in_ml_str + line.count('"')) & 1
        for m in _PUNCT_RX.finditer(line):
            ch = m.group()
            if ch in "([":
                pd += 1
            elif ch in ")]":
                pd = max(0, pd - 1)
            elif ch == "{":
                if pd == 0 and bd == 0 and open_at is None:
                    open_at = (j, m.start())
                bd += 1
            elif ch == "}":
                bd -= 1
                if bd < 0:
                    return max(i, j - 1), open_at
                if semi and bd == 0 and pd == 0:
                    rest = line[m.end():].lstrip()
                    if not rest or rest[0] not in ";=,.)":
                        return j, open_at
            elif semi and bd == 0 and pd == 0:
                return j, open_at
        if semi or pd > 0 or bd > 0 or in_ml_str or not line.strip():
            continue
        if is_scala_member_start and not scala_indent_body and (
            line.rstrip().endswith("=")
            or bool(re.search(r"\bwith\s*$", line.rstrip()))
            or bool(re.search(r"(?<![=!<>])=(?![=>]).*\b(?:match|try|then|do|yield)\s*$", line))
        ):
            scala_indent_body = True
        if is_scala_enum_start and not scala_indent_body and line.rstrip().endswith(":"):
            scala_indent_body = True
        if _TAIL_RX.search(line.rstrip()):
            continue
        nxt = j + 1
        while nxt < hi and not ml[nxt].strip():
            nxt += 1
        if nxt < hi and lead_rx is not None and lead_rx.match(ml[nxt]):
            continue
        # Swift / Kotlin multi-line generic parameter list: `class Foo<\n  T: Bar\n>: Proto {`
        if (
            open_at is None
            and not semi
            and lead_rx is not _SCALA_LEAD_RX
            and nxt < hi
            and "<" in ml[i]
            and not _TOP_EQ_RX.search(ml[i])
        ):
            ang_clean = re.sub(r"->|<=|>=|<<|>>", "", "\n".join(ml[i : j + 1]))
            if ang_clean.count("<") > ang_clean.count(">"):
                continue
        # Scala 3 significant-indentation braceless def/val/given body (e.g. `def read(...) =\n  val ...`)
        if scala_indent_body and nxt < hi:
            nxt_stripped = ml[nxt].lstrip(" \t")
            nxt_indent = len(ml[nxt]) - len(nxt_stripped)
            if nxt_indent > base_indent and not nxt_stripped.startswith(("}", ")")):
                continue
        # Scala curried or next-line param-list header (`class Foo\n(x: Int) ... {`, `class Foo[T]\n(...)`, `class Foo(...)\n(implicit ...)`)
        if (
            open_at is None
            and lead_rx is _SCALA_LEAD_RX
            and nxt < hi
            and ml[nxt].lstrip().startswith("(")
            and (_SCALA_TYPE_RX.match(ml[i].lstrip()) or _SCALA_DEF_RX.match(ml[i].lstrip()))
            and (line.rstrip().endswith((")", "]")) or (j == i and "=" not in line))
        ):
            continue
        # Kotlin: `class Foo\n@Deprecated(\n  "...",\n)\n@RestrictTo(...) internal constructor(...) {`
        if open_at is None and lead_rx is _KOTLIN_LEAD_RX and nxt < hi and re.match(r"\s*(?:@[A-Za-z_]|(?:(?:private|protected|internal|public)\s+)?constructor\b)", ml[nxt]):
            if re.match(r"^\s*(?:(?:public|private|protected|internal|sealed|open|abstract|final|data|value|enum|inner|annotation|expect|actual)\s+)*class\b", ml[i]):
                k = nxt
                while k < hi:
                    if not ml[k].strip():
                        k += 1
                        continue
                    if re.search(r"\bconstructor\b", ml[k]):
                        break
                    if ml[k].lstrip().startswith("@"):
                        pe = _prefix_end(ml, k, hi, False)
                        k = (pe + 1) if pe >= 0 else (k + 1)
                        continue
                    break
                if k < hi and re.search(r"\bconstructor\b", ml[k]):
                    continue
        return j, open_at
    return hi - 1, open_at


def _prefix_end(ml: Sequence[str], i: int, hi: int, cs: bool) -> int:
    """Last 0-based line of the annotation/attribute-only run starting at line `i`, or -1 if code follows."""
    j = i
    line = ml[j]
    pos = 0
    while True:
        pos = _WS_RX.match(line, pos).end()  # type: ignore[union-attr]
        if pos >= len(line):
            return j
        if cs:
            if line[pos] != "[":
                return -1
        else:
            m = _ANNOT_NAME_RX.match(line, pos)
            if not m:
                return -1
            pos = _WS_RX.match(line, m.end()).end()  # type: ignore[union-attr]
            if pos >= len(line):
                return j
            if line[pos] != "(":
                continue
        depth = 0
        while True:
            close = -1
            for k in range(pos, len(line)):
                ch = line[k]
                if ch in "([":
                    depth += 1
                elif ch in ")]":
                    depth -= 1
                    if depth == 0:
                        close = k
                        break
            if close >= 0:
                pos = close + 1
                break
            j += 1
            if j >= hi:
                return -1
            line = ml[j]
            pos = 0


def _doc_line(lines: Sequence[str], first: int, decl: int) -> str:
    for k in range(first, decl):
        text = lines[k].strip()
        if text.startswith(("@", "[")):
            continue
        text = _XML_TAG_RX.sub("", _DOC_TAIL_RX.sub("", _DOC_LEAD_RX.sub("", text))).strip()
        if text:
            return text
    return ""


def _signature(lines: Sequence[str], first: int, i: int, end: int, open_at: tuple[int, int] | None) -> str:
    if open_at is not None:
        parts = list(lines[i:open_at[0]]) + [lines[open_at[0]][: open_at[1]]]
    else:
        parts = list(lines[i : end + 1])
    head = " ".join(p.strip() for p in parts[:6]).strip()
    doc = _doc_line(lines, first, i)
    return _clip(f"{head}  // {doc}" if doc else head)


# ----------------------------------------------------------------------------------------- classifiers
# A classifier maps (masked header, enclosing type's simple name, enclosing type keyword, has body)
# to (what, name, kind) with what in {"type", "ns", "member"}, or None to skip the statement.

_Classified = "tuple[str, str, str] | None"

_JAVA_TYPE_RX = re.compile(
    r"^(?:(?:public|protected|private|abstract|final|sealed|non-sealed|static|strictfp)\s+)*"
    r"(class|interface|enum|record|@\s*interface)\s+([A-Za-z_$][\w$]*)"
)
_CS_TYPE_RX = re.compile(
    r"^(?:(?:public|internal|private|protected|sealed|abstract|static|partial|readonly|ref|unsafe|new|file)\s+)*"
    r"(class|struct|interface|enum|record(?:\s+(?:struct|class))?|namespace)\s+([A-Za-z_@][\w.]*)"
)
# C# 14 extension blocks: `extension(ref Transform t) { ... }`, `extension<T>(IEnumerable<T> xs) where T : ... { ... }`
_CS_EXTENSION_RX = re.compile(
    r"^(?:(?:public|internal|private|protected)\s+)*extension\s*(?:<[^>]*>\s*)?\(\s*(?:(?:ref|in|out|scoped|readonly)\s+)*([A-Za-z_@][\w.]*)"
)
_TOP_EQ_RX = re.compile(r"(?<![=!<>])=(?!=)")
_NAME_TAIL_RX = re.compile(r"(~?[A-Za-z_$][\w$.]*)$")
_FIELD_NAME_RX = re.compile(r"([A-Za-z_$][\w$]*)\s*(?:\[\s*\]\s*)*$")
_PROP_NAME_RX = re.compile(r"([A-Za-z_][\w.]*)\s*(?:\[[^\]]*\])?\s*$")
_CTRL_KW = frozenset({
    "if", "for", "foreach", "while", "switch", "catch", "using", "lock", "return", "new", "throw", "await",
    "synchronized", "try", "else", "do", "fixed", "typeof", "when", "sizeof", "nameof", "default", "super", "this",
    "base",
})
_STMT_KW = frozenset({"return", "throw", "await", "new", "yield", "else", "case", "goto", "var", "package", "import"})


def _strip_trailing_generic(pre: str) -> str:
    pre = pre.rstrip()
    if not pre.endswith(">"):
        return pre
    depth = 0
    for k in range(len(pre) - 1, -1, -1):
        if pre[k] == ">":
            depth += 1
        elif pre[k] == "<":
            depth -= 1
            if depth == 0:
                return pre[:k].rstrip()
    return pre


def _semi_method_name(h: str, cls: str, cs: bool, *, strip_generic: bool = False) -> str:
    depth = 0
    for idx, ch in enumerate(h):
        if ch == "(":
            if depth == 0:
                pre = h[:idx].rstrip()
                if cs and "operator" in pre.split():
                    sym = pre.split("operator", 1)[1].replace(" ", "")
                    return f"operator_{sym}" if sym[:1].isalnum() or sym[:1] == "_" else f"operator{sym}"
                pre = _strip_trailing_generic(pre) if (cs or strip_generic) else pre
                m = _NAME_TAIL_RX.search(pre)
                if m:
                    name = m.group(1)
                    before = pre[: m.start()].strip()
                    if name in _CTRL_KW and not before:
                        return ""
                    ok = name not in _CTRL_KW and ((cs and bool(cls)) or "." not in name)
                    if ok and before:
                        first_tok = before.split()[0]
                        ok = (
                            (before[-1].isalnum() or before[-1] in "_>])?*$")
                            and first_tok not in _STMT_KW
                            and first_tok not in _CTRL_KW
                        )
                    elif ok:
                        ok = bool(cls) and name.lstrip("~") == cls
                    if ok:
                        return name
                if not cs:
                    return ""
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "=" and depth == 0:
            return ""
    return ""


def _classify_semi(h: str, cls: str, ckind: str, has_body: bool, cs: bool):  # -> _Classified
    m = (_CS_TYPE_RX if cs else _JAVA_TYPE_RX).match(h)
    if m:
        kw = " ".join(m.group(1).split())
        if kw == "namespace":
            return ("ns", m.group(2), "") if has_body else None
        return ("type", m.group(2), "interface" if kw.startswith("@") else kw)
    if cs and has_body:
        m_ext = _CS_EXTENSION_RX.match(h)
        if m_ext:
            recv = m_ext.group(1).rsplit(".", 1)[-1].lstrip("@")
            return ("type", f"extension_{recv}", "extension")
    paren = h.find("(")
    m_eq = _TOP_EQ_RX.search(h, 0, paren if paren >= 0 else len(h))
    func_kind = "method" if cls else "func"

    def field(pre: str, initialized: bool):
        words = pre.split()
        if cs:
            is_const = (
                "const" in words
                or ("static" in words and ("readonly" in words or (initialized and has_body)))
                or ("readonly" in words and initialized and has_body)
            )
        else:
            is_const = (
                ("static" in words and ("final" in words or (initialized and has_body)))
                or ("final" in words and initialized and has_body)
                or (ckind == "interface" and initialized)
            )
        m_name = _FIELD_NAME_RX.search(pre.strip().rstrip(";").rstrip())
        if not (cls and is_const and m_name and len(words) >= 2):
            return None
        return ("member", m_name.group(1), "const")

    def prop(pre: str):
        m_name = _PROP_NAME_RX.search(pre.strip())
        if not (cs and cls and m_name):
            return None
        before = pre.strip()[: m_name.start()].strip()
        if not before or before.split()[0] in _STMT_KW or m_name.group(1) in _CTRL_KW - {"this"}:
            return None
        return ("member", m_name.group(1), "const")

    if m_eq:
        pre = h[: m_eq.start()]
        return prop(pre) if h.startswith("=>", m_eq.start()) else field(pre, True)
    if paren >= 0:
        name = _semi_method_name(h, cls, cs)
        return ("member", name, func_kind) if name else None
    if has_body:
        if cs:
            return prop(h)
        if cls and re.fullmatch(r"(?:(?:public|protected|private)\s+)?" + re.escape(cls), h.strip()):
            return ("member", cls, "method")  # record compact constructor
        return None
    return field(h, False)


def _classify_java(h: str, cls: str, ckind: str, has_body: bool):
    if cls and has_body and h.strip() == "static":
        return ("member", "static_init", "method")
    if not cls and has_body:
        m_mod = re.match(r"^(?:open\s+)?module\s+([A-Za-z_][\w.]*)$", h.strip())
        if m_mod:
            return ("type", m_mod.group(1), "module")
    return _classify_semi(h, cls, ckind, has_body, False)


def _classify_csharp(h: str, cls: str, ckind: str, has_body: bool):
    return _classify_semi(h, cls, ckind, has_body, True)


_KT_MODS = (
    r"(?:(?:public|private|protected|internal|open|abstract|final|sealed|data|enum|value|inner|annotation|inline"
    r"|expect|actual|external|override|suspend|operator|infix|tailrec|const|lateinit|companion|fun)\s+)*"
)
_KT_NAME = r"[A-Za-z_]\w*|`[^`]+`"
_KT_TYPE_RX = re.compile(r"^" + _KT_MODS + r"(class|interface|object)\b\s*(" + _KT_NAME + r")?")
_KT_FUN_RX = re.compile(r"^" + _KT_MODS + r"fun\b\s*([^(]*)\(")
_KT_PAREN_RECV_FUN_RX = re.compile(r"^" + _KT_MODS + r"fun\b[^=]*\)\s*\.\s*(" + _KT_NAME + r")\s*\(")
_KT_PROP_RX = re.compile(r"^" + _KT_MODS + r"(?:val|var)\b\s*([^:=({]*)")
_KT_CTOR_RX = re.compile(r"^" + _KT_MODS + r"constructor\s*\(")
_KT_ALIAS_RX = re.compile(r"^" + _KT_MODS + r"typealias\s+(" + _KT_NAME + r")")


def _strip_generics(text: str) -> str:
    prev = None
    while prev != text:
        prev = text
        text = _GENERIC_RX.sub("", text)
    return text


def _classify_kotlin(h: str, cls: str, ckind: str, has_body: bool):
    func_kind = "method" if cls else "func"
    m = _KT_TYPE_RX.match(h)
    if m:
        name = m.group(2)
        if not name or (name == "object" and m.group(1) == "object"):
            name = "Companion" if "companion" in h[: m.start(1)].split() else ""
        return ("type", name.strip("`"), m.group(1)) if name else None
    m = _KT_FUN_RX.match(h)
    if m:
        name = "".join(_strip_generics(m.group(1)).split()).replace("?", "").replace("`", "")
        if not name:
            m2 = _KT_PAREN_RECV_FUN_RX.match(h)
            name = m2.group(1).strip("`") if m2 else ""
        return ("member", name, func_kind) if name else None
    if cls and has_body and h.strip() == "init":
        return ("member", "init", "method")
    if cls and _KT_CTOR_RX.match(h):
        return ("member", "constructor", "method")
    m = _KT_PROP_RX.match(h)
    if m:
        seg = re.split(r"\bby\b", _strip_generics(m.group(1)))[0].split()
        return ("member", seg[0].replace("?", "").replace("`", ""), "const") if seg else None
    m = _KT_ALIAS_RX.match(h)
    if m:
        return ("member", m.group(1).strip("`"), "const")
    return None


_SW_MODS = (
    r"(?:(?:public|private|fileprivate|internal|open|package|final|static|class|mutating|nonmutating|override"
    r"|required|convenience|indirect|lazy|weak|unowned|dynamic|nonisolated|isolated|distributed|consuming"
    r"|borrowing|prefix|postfix|infix)(?:\s*\(\s*\w+\s*\))?\s+)*"
)
_SW_NAME = r"[A-Za-z_]\w*|`[^`]+`"
_SW_FUNC_RX = re.compile(r"^" + _SW_MODS + r"(?:func|macro)\s+(" + _SW_NAME + r"|[^\s\w(]+)")
_SW_INIT_RX = re.compile(r"^" + _SW_MODS + r"(init|subscript)\s*[?!]?\s*(?:<[^>]*>)?\s*\(")
_SW_DEINIT_RX = re.compile(r"^deinit\b")
_SW_PROP_RX = re.compile(r"^" + _SW_MODS + r"(?:let|var)\s+(" + _SW_NAME + r")")
_SW_ALIAS_RX = re.compile(r"^" + _SW_MODS + r"(?:typealias|associatedtype)\s+(" + _SW_NAME + r")")
_SW_TYPE_RX = re.compile(
    r"^" + _SW_MODS + r"(class|struct|enum|protocol|actor|extension)\s+(\[[^\]]+\]|[A-Za-z_][\w.]*)"
)
_SW_MACRO_BLOCK_RX = re.compile(r"^#([A-Z][A-Za-z0-9_]*)\b")


def _classify_swift(h: str, cls: str, ckind: str, has_body: bool):
    func_kind = "method" if cls else "func"
    m = _SW_FUNC_RX.match(h)
    if m:
        return ("member", m.group(1).strip("`"), func_kind)
    m = _SW_INIT_RX.match(h)
    if m:
        return ("member", m.group(1), func_kind)
    if cls and _SW_DEINIT_RX.match(h):
        return ("member", "deinit", "method")
    m = _SW_PROP_RX.match(h)
    if m:
        if has_body and "=" not in h:
            return ("member", m.group(1).strip("`"), func_kind)
        return ("member", m.group(1).strip("`"), "const")
    m = _SW_ALIAS_RX.match(h)
    if m:
        return ("member", m.group(1).strip("`"), "const")
    m = _SW_TYPE_RX.match(h)
    if m:
        return ("type", re.sub(r"\s+", "", m.group(2)), m.group(1))
    if has_body:
        m = _SW_MACRO_BLOCK_RX.match(h)
        if m:
            return ("member", m.group(1), "block")
    return None


_SCALA_MODS = (
    r"(?:(?:(?:private|protected)(?:\s*\[\s*[^\]]*\s*\])?|public|override|abstract|final|sealed|implicit|lazy"
    r"|inline|open|opaque|transparent|infix|erased|case|package)\s+)*"
)
_SCALA_NAME = r"[A-Za-z_]\w*|`[^`]+`"
_SCALA_PKG_NS_RX = re.compile(r"^package\s+(?!object\b)([A-Za-z_][\w.]*)")
_SCALA_TYPE_RX = re.compile(r"^" + _SCALA_MODS + r"(class|trait|object|enum)\s+(" + _SCALA_NAME + r")")
_SCALA_DEF_RX = re.compile(r"^" + _SCALA_MODS + r"def\s+(" + _SCALA_NAME + r"|[^\s\w(\[]+)")
_SCALA_VAL_RX = re.compile(
    r"^" + _SCALA_MODS + r"(?:val|var|type|given)\s+(?:(" + _SCALA_NAME + r")|\(\s*(" + _SCALA_NAME + r"))"
)


def _classify_scala(h: str, cls: str, ckind: str, has_body: bool):
    func_kind = "method" if cls else "func"
    m = _SCALA_PKG_NS_RX.match(h)
    if m and has_body:
        return ("ns", m.group(1), "")
    m = _SCALA_TYPE_RX.match(h)
    if m:
        return ("type", m.group(2).strip("`"), m.group(1))
    m_ext = re.match(
        r"^extension\b(?:\s*\[(?:[^\[\]]|\[(?:[^\[\]]|\[[^\]]*\])*\])*\])?"
        r"(?:\s*\(\s*using\b[^()]*\))*"
        r"\s*\(\s*(?:[^:)]+:\s*)?([A-Za-z_][\w.]*)",
        h,
    )
    if m_ext and has_body:
        return ("type", f"ext_{m_ext.group(1)}", "extension")
    m = _SCALA_DEF_RX.match(h)
    if m:
        return ("member", m.group(1).strip("`"), func_kind)
    m = _SCALA_VAL_RX.match(h)
    if m:
        vname = (m.group(1) or m.group(2)).strip("`")
        if re.match(r"^" + _SCALA_MODS + r"given\b", h) and (has_body or re.search(r"\bwith\b", h)):
            return ("type", vname, "given")
        if has_body and re.search(
            r"\bnew\s+(?:[A-Za-z_]\w*\.)*[A-Z][\w.\[\]]*(?:\s*\([^)]*\))?(?:\s+with\s+[\w.\[\]]+)*\s*$",
            h,
        ):
            return ("type", vname, "anon")
        return ("member", vname, "const")
    if cls and has_body:
        m_dsl = re.match(r"^(test|it|ignore|scenario|feature|describe|property|suite|check|when)\s*\(", h)
        if m_dsl:
            return ("member", m_dsl.group(1), "method")
        m_spec = re.search(r"\b(should|must|can|when|which|in)\s*(?:forAll\b.*)?$", h)
        if m_spec:
            kw = m_spec.group(1)
            return ("member", kw, "method") if kw == "in" else ("type", kw, "spec")
    return None


_DART_MODS = r"(?:(?:abstract|base|interface|final|sealed|mixin|augment)\s+)*"
_DART_TYPE_RX = re.compile(
    r"^" + _DART_MODS + r"(class|mixin|enum|extension(?:\s+type)?)\s+([A-Za-z_$][\w$]*)"
)
_DART_ANON_EXT_RX = re.compile(r"^extension\s+on\s+([A-Za-z_$][\w$]*)")
_DART_TYPEDEF_RX = re.compile(r"^typedef\s+([A-Za-z_$][\w$]*)")
_DART_OP_RX = re.compile(r"\boperator\s+([^\s(]+)\s*\(")
_DART_ACCESSOR_RX = re.compile(
    r"^(?:(?:external|static|covariant)\s+)*(?:[\w$<>?,.\s]+\s+)?(get|set)\s+([A-Za-z_$][\w$]*)\b"
)
_DART_FIELD_KW_RX = re.compile(r"\b(?:const|final|late|static)\b")


def _classify_dart(h: str, cls: str, ckind: str, has_body: bool):
    func_kind = "method" if cls else "func"
    m = _DART_TYPE_RX.match(h)
    if m:
        kw = " ".join(m.group(1).split())
        if kw == "extension" and m.group(2) == "on":
            m_anon = _DART_ANON_EXT_RX.match(h)
            return ("type", f"ext_{m_anon.group(1)}", "extension") if m_anon else None
        return ("type", m.group(2), kw)
    m = _DART_TYPEDEF_RX.match(h)
    if m:
        return ("member", m.group(1), "const")
    m = _DART_OP_RX.search(h)
    if m:
        return ("member", f"operator{m.group(1)}", func_kind)
    if cls:
        m_ctor = re.match(
            r"^(?:(?:const|factory|external)\s+)*" + re.escape(cls) + r"(?:\.([A-Za-z_$][\w$]*))?\s*\(",
            h,
        )
        if m_ctor:
            sub = m_ctor.group(1)
            return ("member", f"{cls}.{sub}" if sub else cls, "method")
    paren = h.find("(")
    head_pre = h[:paren] if paren >= 0 else h
    m_acc = _DART_ACCESSOR_RX.match(head_pre.split("=>", 1)[0].strip())
    if m_acc:
        # Ensure `get`/`set` isn't a variable named get/set followed by `=`
        after_acc = head_pre[m_acc.end():].lstrip()
        if not after_acc.startswith("=") or after_acc.startswith("=>"):
            return ("member", m_acc.group(2), func_kind)
    m_eq = _TOP_EQ_RX.search(h, 0, paren if paren >= 0 else len(h))
    if m_eq:
        pre = h[: m_eq.start()].strip()
        if h.startswith("=>", m_eq.start()):
            m_name = _FIELD_NAME_RX.search(pre)
            if m_name and m_name.group(1) not in _CTRL_KW:
                return ("member", m_name.group(1), func_kind)
            return None
        if _DART_FIELD_KW_RX.search(pre):
            m_name = _FIELD_NAME_RX.search(pre)
            if m_name and m_name.group(1) not in _CTRL_KW:
                return ("member", m_name.group(1), "const")
        return None
    if paren >= 0:
        name = _semi_method_name(h, cls, False, strip_generic=True)
        return ("member", name, func_kind) if name else None
    if not has_body and _DART_FIELD_KW_RX.search(h):
        m_name = _FIELD_NAME_RX.search(h.strip().rstrip(";").strip())
        if m_name and m_name.group(1) not in _CTRL_KW:
            return ("member", m_name.group(1), "const")
    return None


# ---------------------------------------------------------------------------------------------- engine

_IMPORT_RX = {
    "java": re.compile(r"(?:package|import)\b"),
    "kotlin": re.compile(r"(?:package|import)\b"),
    "scala": re.compile(r"(?:package(?!\s+object\b)(?![^{]*\{)|import)\b"),
    "cs": re.compile(r"(?:global\s+)?using\s+(?:static\s+)?[A-Za-z_][\w.]*\s*(?:=[^;]*)?;"),
    "swift": re.compile(r"(?:@\w+\s+)?import\b"),
    "dart": re.compile(r"(?:import|export|part|library)\b"),
}
_CLASSIFY: dict[str, Callable[[str, str, str, bool], "tuple[str, str, str] | None"]] = {
    "java": _classify_java,
    "cs": _classify_csharp,
    "kotlin": _classify_kotlin,
    "swift": _classify_swift,
    "scala": _classify_scala,
    "dart": _classify_dart,
}
_LEAD_RX = {"kotlin": _KOTLIN_LEAD_RX, "swift": _SWIFT_LEAD_RX, "scala": _SCALA_LEAD_RX}


def _extract(source: str, path: str, band: str | None, lang: str) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ml = _mask(lines, lang)
    cs = lang == "cs"
    semi = lang in ("java", "cs", "dart")
    hash_lines = lang in ("cs", "swift")  # `#if` / `#region` / `#endif` directive lines
    lead_rx = _LEAD_RX.get(lang)
    import_rx = _IMPORT_RX[lang]
    classify = _CLASSIFY[lang]
    events: list[SkeletonEvent | None] = []
    seen: set[str] = set()
    import_spans: list[tuple[int, int]] = []  # (0-based first line, 1-based end line)
    package_name = ""
    import_names: list[str] = []

    def unique(name: str, start: int) -> str:
        eid = f"{path}::{name}"
        if eid in seen:
            eid = f"{eid}@L{start}"
        seen.add(eid)
        return eid

    def make(eid: str, kind: str, start: int, end: int, sig: str, cel: int = 0) -> SkeletonEvent:
        ev_band = band or infer_se_band(path, kind=kind, signature=sig)
        return _make_event(path, eid, kind, start, end, sig, lines, ev_band, container_end_line=cel)

    def walk(lo: int, hi: int, prefix: str, ckind: str, top: bool) -> None:
        nonlocal package_name
        cls = prefix.rstrip(".").rsplit(".", 1)[-1]
        i = lo
        run = -1  # first line of the comment / annotation run directly above the next declaration
        while i < hi:
            stripped = ml[i].strip()
            if not stripped:
                if lines[i].strip():
                    run = i if run < 0 else run
                else:
                    run = -1
                i += 1
                continue
            if stripped[0] in "})":
                run = -1
                i += 1
                continue
            if hash_lines and stripped[0] == "#" and not stripped.startswith('#"') and not (lang == "swift" and _SW_MACRO_BLOCK_RX.match(stripped)):
                # Keep `run` intact across `#if`/`#else`/`#endif` so Swift/C# doc comments above `#if` stay attached
                i += 1
                continue
            if stripped[0] == ("[" if cs else "@"):
                p_end = _prefix_end(ml, i, hi, cs)
                if p_end >= 0:
                    run = i if run < 0 else run
                    i = p_end + 1
                    continue
            if lang == "kotlin" and re.match(r"^context\s*\(", stripped):
                # Kotlin 1.9/2.0 context receivers `context(A, B)` sit between KDoc and `fun`/`class`
                c_end, c_depth = i, 0
                c_ok = False
                while c_end < hi:
                    for ch in ml[c_end]:
                        if ch == "(":
                            c_depth += 1
                        elif ch == ")":
                            c_depth -= 1
                    if c_depth <= 0:
                        tail = ml[c_end].rsplit(")", 1)[-1].strip()
                        c_ok = not tail
                        break
                    c_end += 1
                if c_ok:
                    run = i if run < 0 else run
                    i = c_end + 1
                    continue
            first = i if run < 0 else run
            run = -1
            if top and import_rx.match(stripped):
                end = _scan_item(ml, i, hi, True, None)[0] if semi else i
                import_spans.append((first if not import_spans else i, end + 1))
                for k in range(i, end + 1):
                    m_imp = _IMPORT_NAME_RX.match(ml[k])
                    if m_imp and m_imp.group(1) == "package":
                        package_name = package_name or m_imp.group(2)
                    elif m_imp:
                        import_names.append(m_imp.group(2))
                i = end + 1
                continue
            end, open_at = _scan_item(ml, i, hi, semi, lead_rx)
            if open_at is not None:
                parts = list(ml[i:open_at[0]]) + [ml[open_at[0]][: open_at[1]]]
            else:
                parts = list(ml[i : end + 1])
            if hash_lines:
                parts = [
                    p
                    for p in parts
                    if not p.lstrip().startswith("#")
                    or p.lstrip().startswith('#"')
                    or (lang == "swift" and bool(_SW_MACRO_BLOCK_RX.match(p.lstrip())))
                ]
            header = " ".join(" ".join(parts).split())
            header = _CS_ATTR_LEAD_RX.sub("", header) if cs else " ".join(_ANNOT_RX.sub(" ", header).split())
            res = classify(header.rstrip(";").strip(), cls, ckind, open_at is not None)
            if (
                res is None
                and lang == "scala"
                and not top
                and (end - first + 1) >= 4
                and (open_at is not None or (cls and not import_rx.match(stripped)))
            ):
                # Scala primary-constructor imperative blocks (`for (...) { ... }`, Chisel `when (...) { ... }`)
                # and multi-line fluent/DSL statements (`node.addOutEdge(...)...`) inside a class/object/trait body
                res = ("member", f"init_L{first + 1}", "block")
            if res is None:
                i = end + 1
                continue
            what, name, kind = res
            if what == "ns":
                walk(open_at[0] + 1, end, prefix, "", False)  # type: ignore[index]
                i = end + 1
                continue
            scala_braceless_type = (
                lang == "scala"
                and what == "type"
                and kind == "given"
                and open_at is None
                and end > i
            )
            hdr_end_i = i
            if scala_braceless_type:
                for k in range(i, min(end, i + 12) + 1):
                    if re.search(r"(?:\bwith|:\s*)$", ml[k].rstrip()):
                        hdr_end_i = k
                        break
            sig = _signature(lines, first, i, hdr_end_i if scala_braceless_type else end, open_at)
            eid = unique(prefix + name, first + 1)
            if what == "type" and kind == "anon" and (end - first + 1) < 60:
                events.append(make(eid, "block", first + 1, end + 1, sig))
            elif what == "type":
                slot = len(events)
                events.append(None)
                if open_at is not None and end > open_at[0]:
                    walk(open_at[0] + 1, end, f"{prefix}{name}.", kind, False)
                elif scala_braceless_type and end > hdr_end_i:
                    walk(hdr_end_i + 1, end + 1, f"{prefix}{name}.", kind, False)
                child = events[slot + 1] if len(events) > slot + 1 else None
                head_end = child.start_line - 1 if child is not None else end + 1
                events[slot] = make(eid, "class", first + 1, max(first + 1, head_end), sig, end + 1)
            else:
                events.append(make(eid, kind, first + 1, end + 1, sig))
            i = end + 1

    walk(0, len(lines), "", "", True)
    out = [ev for ev in events if ev is not None]
    if (cs and not out) or (lang == "swift" and not any(ev.kind in ("class", "func", "method") for ev in out)):
        after_imp = import_spans[-1][1] if import_spans else 0
        after_ev = max((ev.end_line for ev in out), default=0)
        start_tl = max(after_imp, after_ev)
        code_lines = [idx for idx in range(start_tl, len(lines)) if ml[idx].strip()]
        if code_lines and (cs or len(code_lines) >= 10):
            cur = code_lines[0]
            last_code = code_lines[-1]
            chunk_idx = 0
            while cur <= last_code:
                hi_c = min(last_code, cur + 119)
                while cur <= hi_c and not lines[cur].strip():
                    cur += 1
                while hi_c >= cur and not lines[hi_c].strip():
                    hi_c -= 1
                if cur <= hi_c:
                    chunk_idx += 1
                    lbl = "top_level" if chunk_idx == 1 else f"top_level_L{cur + 1}"
                    out.append(make(unique(lbl, cur + 1), "block", cur + 1, hi_c + 1, _clip(lines[cur].strip())))
                cur = hi_c + 1
    if import_spans:
        start = import_spans[0][0]
        end = import_spans[-1][1]
        if out and end >= out[0].start_line:  # an import after the first declaration: keep spans disjoint
            before = [e for _, e in import_spans if e < out[0].start_line]
            end = before[-1] if before else 0
        if end > start:
            kw = "using" if cs else "import"
            shown = ", ".join(import_names[:8]) + (f", +{len(import_names) - 8}" if len(import_names) > 8 else "")
            sig = f"package {package_name}" if package_name else ""
            if shown:
                sig = f"{sig}; {kw} {shown}" if sig else f"{kw} {shown}"
            out.insert(0, make(f"{path}::imports", "imports", start + 1, end, _clip(sig)))
    out.sort(key=lambda ev: ev.start_line)
    if not out:
        non_empty = [idx for idx, ln in enumerate(lines) if ln.strip()]
        if non_empty:
            st0, en0 = non_empty[0], non_empty[-1]
            out.append(make(f"{path}::comment_only", "block", st0 + 1, en0 + 1, _clip(lines[st0].strip())))
    return tuple(out)


def extract_java_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Java: package/imports, classes/interfaces/enums/records/@interfaces, methods, constructors, static finals."""
    return _extract(source, path, band, "java")


def extract_csharp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """C#: usings, (transparent) namespaces, types, methods, constructors, properties, const/static readonly."""
    return _extract(source, path, band, "cs")


def extract_kotlin_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Kotlin: package/imports, classes/objects/interfaces with members, top-level funs and properties."""
    return _extract(source, path, band, "kotlin")


def extract_swift_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Swift: imports, classes/structs/enums/protocols/actors/extensions with members, top-level funcs/lets."""
    return _extract(source, path, band, "swift")


def extract_scala_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Scala: package/imports, classes/traits/objects/enums with members, defs, vals/vars/types/givens."""
    return _extract(source, path, band, "scala")


def extract_dart_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Dart: imports/exports/parts, classes/mixins/enums/extensions with members, getters/setters/methods/consts."""
    return _extract(source, path, band, "dart")
