"""Flat SoA Python AST Tape IR serializer for Stage 3 native kernels.

Imports only stdlib + `prism._native_loader` + `prism.skeleton_types.{split_source_lines, strip_py_comments}`.
Returns `None` cleanly if input contains lone UTF-16 surrogates or unencodable payloads so callers
fall back seamlessly to the pure-Python `P` implementation.
"""
from __future__ import annotations

from array import array
import ast
import ctypes
from dataclasses import dataclass
import io
import re
import time
import tokenize
from typing import Any, Optional

from prism._native_loader import (
    AST_ALIAS,
    AST_ANN_ASSIGN,
    AST_ARG,
    AST_ARGUMENTS,
    AST_ASSERT,
    AST_ASSIGN,
    AST_ASYNC_FOR,
    AST_ASYNC_FUNCTION_DEF,
    AST_ASYNC_WITH,
    AST_ATTRIBUTE,
    AST_AUG_ASSIGN,
    AST_AWAIT,
    AST_BIN_OP,
    AST_BOOL_OP,
    AST_BREAK,
    AST_CALL,
    AST_CLASS_DEF,
    AST_CMP_OP,
    AST_COMPARE,
    AST_COMPREHENSION,
    AST_CONSTANT,
    AST_CONTINUE,
    AST_DELETE,
    AST_DICT,
    AST_DICT_COMP,
    AST_EXCEPT_HANDLER,
    AST_EXPR,
    AST_FOR,
    AST_FORMATTED_VALUE,
    AST_FUNCTION_DEF,
    AST_GENERATOR_EXP,
    AST_GLOBAL,
    AST_IDENT_STR,
    AST_IF,
    AST_IF_EXP,
    AST_IMPORT,
    AST_IMPORT_FROM,
    AST_INTERPOLATION,
    AST_JOINED_STR,
    AST_KEYWORD,
    AST_LAMBDA,
    AST_LIST,
    AST_LIST_COMP,
    AST_MATCH,
    AST_MATCH_AS,
    AST_MATCH_CASE,
    AST_MATCH_CLASS,
    AST_MATCH_MAPPING,
    AST_MATCH_OR,
    AST_MATCH_SEQUENCE,
    AST_MATCH_SINGLETON,
    AST_MATCH_STAR,
    AST_MATCH_VALUE,
    AST_MODULE,
    AST_NAME,
    AST_NAMED_EXPR,
    AST_NONE_SLOT,
    AST_NONLOCAL,
    AST_OTHER,
    AST_PARAM_SPEC,
    AST_PASS,
    AST_RAISE,
    AST_RETURN,
    AST_SET,
    AST_SET_COMP,
    AST_SLICE,
    AST_STARRED,
    AST_SUBSCRIPT,
    AST_TEMPLATE_STR,
    AST_TRY,
    AST_TRY_STAR,
    AST_TUPLE,
    AST_TYPE_ALIAS,
    AST_TYPE_VAR,
    AST_TYPE_VAR_TUPLE,
    AST_UNARY_OP,
    AST_WHILE,
    AST_WITH,
    AST_WITHITEM,
    AST_YIELD,
    AST_YIELD_FROM,
    BINOP_BITOR,
    BOOLOP_AND,
    BOOLOP_OR,
    CMPOP_EQ,
    CMPOP_GT,
    CMPOP_GTE,
    CMPOP_IN,
    CMPOP_IS,
    CMPOP_ISNOT,
    CMPOP_LT,
    CMPOP_LTE,
    CMPOP_NOTEQ,
    CMPOP_NOTIN,
    META_DEF_ARGS_UNP,
    META_DOC_FIRST,
    META_DUMP_BODY,
    META_DUMP_TEST,
    META_UNPARSE,
    NF_COMP_IS_ASYNC,
    NF_CONST_BOOL_FALSE,
    NF_CONST_BOOL_TRUE,
    NF_CONST_BYTES,
    NF_CONST_INT,
    NF_CONST_NONE,
    NF_CONST_OTHER,
    NF_CONST_STR,
    NF_CTX_DEL,
    NF_CTX_LOAD,
    NF_CTX_STORE,
    NF_EVAL_ANN_ERR,
    NF_INT_FITS_I32,
    PRISM_NONE_U32,
    ROLE_ANNOTATION,
    ROLE_ARGS,
    ROLE_ARG_ARGS,
    ROLE_BASES,
    ROLE_BODY,
    ROLE_CASES,
    ROLE_CAUSE,
    ROLE_COMPARATORS,
    ROLE_CONTEXT_EXPR,
    ROLE_DECORATORS,
    ROLE_DEFAULTS,
    ROLE_ELT,
    ROLE_ELTS,
    ROLE_EVAL_ANN,
    ROLE_EXC,
    ROLE_EXC_TYPE,
    ROLE_FINALBODY,
    ROLE_FUNC,
    ROLE_GENERATORS,
    ROLE_GUARD,
    ROLE_HANDLERS,
    ROLE_IFS,
    ROLE_ITEMS,
    ROLE_ITER,
    ROLE_KEY,
    ROLE_KEYS,
    ROLE_KEYWORDS,
    ROLE_KWARG,
    ROLE_KWD_ATTRS,
    ROLE_KWONLYARGS,
    ROLE_KW_DEFAULTS,
    ROLE_LEFT,
    ROLE_MSG,
    ROLE_NAMES,
    ROLE_OPERAND,
    ROLE_OPS,
    ROLE_OPTIONAL_VARS,
    ROLE_ORELSE,
    ROLE_OTHER,
    ROLE_PARAM_ARGS,
    ROLE_PATTERN,
    ROLE_POSONLYARGS,
    ROLE_RETURNS,
    ROLE_RIGHT,
    ROLE_SLICE,
    ROLE_SUBJECT,
    ROLE_TARGET,
    ROLE_TARGETS,
    ROLE_TEST,
    ROLE_TYPE_PARAMS,
    ROLE_VALUE,
    ROLE_VALUES,
    ROLE_VARARG,
    SE_BAND_TO_ID,
    TAPE_F_DISQ_DATA_FILTER_GUARD,
    TAPE_F_DISQ_HAND_TAR_GUARD,
    TAPE_F_DISQ_NOQA_S506_GUARD,
    TAPE_F_DISQ_RUAMEL_SAFE_GUARD,
    TAPE_F_HAS_CODE_LINES,
    TAPE_F_HAS_EXPLICIT_BAND,
    UNARYOP_NOT,
    UNARYOP_USUB,
    PrismAstMetaEntry,
    PrismAstTape,
    make_prism_bytes,
)
from prism.skeleton_types import strip_py_comments

_U16_TC = "H" if array("H").itemsize == 2 else "I"
_U32_TC = "I" if array("I").itemsize == 4 else "L"

_NOQA_S506_RX = re.compile(r"#\s*noqa\s*:\s*[^#\n]*\bS506\b", re.IGNORECASE)

_NODE_KIND_MAP: dict[type, int] = {
    ast.Module: AST_MODULE,
    ast.FunctionDef: AST_FUNCTION_DEF,
    ast.AsyncFunctionDef: AST_ASYNC_FUNCTION_DEF,
    ast.ClassDef: AST_CLASS_DEF,
    ast.Return: AST_RETURN,
    ast.Delete: AST_DELETE,
    ast.Assign: AST_ASSIGN,
    ast.AugAssign: AST_AUG_ASSIGN,
    ast.AnnAssign: AST_ANN_ASSIGN,
    ast.For: AST_FOR,
    ast.AsyncFor: AST_ASYNC_FOR,
    ast.While: AST_WHILE,
    ast.If: AST_IF,
    ast.With: AST_WITH,
    ast.AsyncWith: AST_ASYNC_WITH,
    ast.Match: AST_MATCH,
    ast.Raise: AST_RAISE,
    ast.Try: AST_TRY,
    ast.Assert: AST_ASSERT,
    ast.Import: AST_IMPORT,
    ast.ImportFrom: AST_IMPORT_FROM,
    ast.Global: AST_GLOBAL,
    ast.Nonlocal: AST_NONLOCAL,
    ast.Expr: AST_EXPR,
    ast.Pass: AST_PASS,
    ast.Break: AST_BREAK,
    ast.Continue: AST_CONTINUE,
    ast.BoolOp: AST_BOOL_OP,
    ast.NamedExpr: AST_NAMED_EXPR,
    ast.BinOp: AST_BIN_OP,
    ast.UnaryOp: AST_UNARY_OP,
    ast.Lambda: AST_LAMBDA,
    ast.IfExp: AST_IF_EXP,
    ast.Dict: AST_DICT,
    ast.Set: AST_SET,
    ast.ListComp: AST_LIST_COMP,
    ast.SetComp: AST_SET_COMP,
    ast.DictComp: AST_DICT_COMP,
    ast.GeneratorExp: AST_GENERATOR_EXP,
    ast.Await: AST_AWAIT,
    ast.Yield: AST_YIELD,
    ast.YieldFrom: AST_YIELD_FROM,
    ast.Compare: AST_COMPARE,
    ast.Call: AST_CALL,
    ast.FormattedValue: AST_FORMATTED_VALUE,
    ast.JoinedStr: AST_JOINED_STR,
    ast.Constant: AST_CONSTANT,
    ast.Attribute: AST_ATTRIBUTE,
    ast.Subscript: AST_SUBSCRIPT,
    ast.Starred: AST_STARRED,
    ast.Name: AST_NAME,
    ast.List: AST_LIST,
    ast.Tuple: AST_TUPLE,
    ast.Slice: AST_SLICE,
    ast.comprehension: AST_COMPREHENSION,
    ast.ExceptHandler: AST_EXCEPT_HANDLER,
    ast.arguments: AST_ARGUMENTS,
    ast.arg: AST_ARG,
    ast.keyword: AST_KEYWORD,
    ast.alias: AST_ALIAS,
    ast.withitem: AST_WITHITEM,
    ast.match_case: AST_MATCH_CASE,
    ast.MatchValue: AST_MATCH_VALUE,
    ast.MatchSingleton: AST_MATCH_SINGLETON,
    ast.MatchSequence: AST_MATCH_SEQUENCE,
    ast.MatchMapping: AST_MATCH_MAPPING,
    ast.MatchClass: AST_MATCH_CLASS,
    ast.MatchStar: AST_MATCH_STAR,
    ast.MatchAs: AST_MATCH_AS,
    ast.MatchOr: AST_MATCH_OR,
}

for _name, _kind in (
    ("TryStar", AST_TRY_STAR),
    ("TypeAlias", AST_TYPE_ALIAS),
    ("TypeVar", AST_TYPE_VAR),
    ("ParamSpec", AST_PARAM_SPEC),
    ("TypeVarTuple", AST_TYPE_VAR_TUPLE),
    ("TemplateStr", AST_TEMPLATE_STR),
    ("Interpolation", AST_INTERPOLATION),
):
    _cls = getattr(ast, _name, None)
    if _cls is not None:
        _NODE_KIND_MAP[_cls] = _kind

_CMPOP_MAP: dict[type, int] = {
    ast.Eq: CMPOP_EQ,
    ast.NotEq: CMPOP_NOTEQ,
    ast.Lt: CMPOP_LT,
    ast.LtE: CMPOP_LTE,
    ast.Gt: CMPOP_GT,
    ast.GtE: CMPOP_GTE,
    ast.Is: CMPOP_IS,
    ast.IsNot: CMPOP_ISNOT,
    ast.In: CMPOP_IN,
    ast.NotIn: CMPOP_NOTIN,
}

_TRY_STAR_CLS = getattr(ast, "TryStar", ())
_TYPE_ALIAS_CLS = getattr(ast, "TypeAlias", ())
_TYPE_VAR_CLS = getattr(ast, "TypeVar", ())
_PARAM_SPEC_CLS = getattr(ast, "ParamSpec", ())
_TYPE_VAR_TUPLE_CLS = getattr(ast, "TypeVarTuple", ())
_TEMPLATE_STR_CLS = getattr(ast, "TemplateStr", ())
_INTERPOLATION_CLS = getattr(ast, "Interpolation", ())

# Optional profiling accumulator toggled only by benchmark harness (zero overhead when None).
_LAST_TAPE_BUILD_MS: list[float] = []


def _comment_noqa_s506_lines(src: str) -> list[int]:
    if "506" not in src:
        return []
    lines: set[int] = set()
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.COMMENT and _NOQA_S506_RX.search(tok.string):
                lines.add(tok.start[0])
    except (tokenize.TokenError, IndentationError):
        pass
    return sorted(lines)


def _guard_disq_flags(guard_ledger: Any) -> int:
    if guard_ledger is None:
        return 0
    flags = 0
    if not guard_ledger.is_trusted("data_filter_guard"):
        flags |= TAPE_F_DISQ_DATA_FILTER_GUARD
    if not guard_ledger.is_trusted("hand_tar_guard"):
        flags |= TAPE_F_DISQ_HAND_TAR_GUARD
    if not guard_ledger.is_trusted("ruamel_safe_yaml_guard"):
        flags |= TAPE_F_DISQ_RUAMEL_SAFE_GUARD
    if not guard_ledger.is_trusted("noqa_s506_guard"):
        flags |= TAPE_F_DISQ_NOQA_S506_GUARD
    return flags


@dataclass
class TapeBundle:
    tape: PrismAstTape
    keepalive: tuple[Any, ...]
    build_ms: float


def _ptr_u8(buf: ctypes.Array | bytearray | None) -> Any:
    if buf is None or len(buf) == 0:
        return None
    if isinstance(buf, bytearray):
        return ctypes.cast((ctypes.c_char * len(buf)).from_buffer(buf), ctypes.c_void_p).value
    return ctypes.cast(buf, ctypes.c_void_p).value


def _safe_unparse(node: ast.AST) -> str:
    try:
        return ast.unparse(node)
    except (RecursionError, MemoryError):
        return "..."


def _is_main_guard(test: ast.expr) -> bool:
    return (
        isinstance(test, ast.Compare)
        and isinstance(test.left, ast.Name)
        and test.left.id == "__name__"
        and len(test.ops) == 1
        and isinstance(test.ops[0], ast.Eq)
        and len(test.comparators) == 1
        and isinstance(test.comparators[0], ast.Constant)
        and test.comparators[0].value == "__main__"
    )


def _arr_ptr(arr: array, ctype: Any) -> Any:
    if len(arr) == 0:
        return None
    return (ctype * len(arr)).from_buffer(arr)


def build_ast_tape(
    path: str,
    src: str,
    tree: ast.Module,
    *,
    include_defects: bool = False,
    include_skeleton: bool = False,
    guard_ledger: Any = None,
    band: Optional[str] = None,
) -> Optional[TapeBundle]:
    """Serialize `ast.Module` into a flat SoA `PrismAstTape` bundle.

    Returns `None` on lone UTF-16 surrogates or unserializable inputs so caller falls back cleanly.
    """
    t0 = time.perf_counter()
    try:
        path_b = path.encode("utf-8")
        src_b = src.encode("utf-8")
    except UnicodeEncodeError:
        return None

    # Flat SoA builders
    kinds = array("B")
    node_flags = array(_U16_TC)
    lineno = array(_U32_TC)
    end_lineno = array(_U32_TC)
    name_str = array(_U32_TC)
    aux_str = array(_U32_TC)
    extra_u32 = array(_U32_TC)
    first_child = array(_U32_TC)
    child_count = array(_U32_TC)

    edge_nodes = array(_U32_TC)
    edge_roles = array("B")

    # Flat string table with bytes-keyed interning
    str_map: dict[bytes, int] = {}
    str_offsets = array(_U32_TC, [0])
    str_chunks: list[bytes] = []
    str_total = 0

    meta_entries: list[tuple[int, int, int]] = []

    def intern_bytes(b: bytes) -> int:
        nonlocal str_total
        sid = str_map.get(b)
        if sid is not None:
            return sid
        sid = len(str_offsets) - 1
        str_map[b] = sid
        str_chunks.append(b)
        str_total += len(b)
        str_offsets.append(str_total)
        return sid

    def intern_str(s: Optional[str]) -> int:
        if s is None:
            return PRISM_NONE_U32
        return intern_bytes(s.encode("utf-8"))

    # Per-node edge staging (populated before committing contiguous edge slice).
    def alloc_node(
        kind: int,
        flags: int = 0,
        ln: int = 0,
        eln: int = 0,
        nstr: int = PRISM_NONE_U32,
        astr: int = PRISM_NONE_U32,
        ext: int = 0,
    ) -> int:
        nid = len(kinds)
        kinds.append(kind)
        node_flags.append(flags)
        lineno.append(ln)
        end_lineno.append(eln)
        name_str.append(nstr)
        aux_str.append(astr)
        extra_u32.append(ext)
        first_child.append(0)
        child_count.append(0)
        return nid

    def add_meta(nid: int, mkind: int, text: str) -> None:
        if not text:
            return
        meta_entries.append((nid, mkind, intern_str(text)))

    def ctx_flag(ctx: Any) -> int:
        if isinstance(ctx, ast.Load):
            return NF_CTX_LOAD
        if isinstance(ctx, ast.Store):
            return NF_CTX_STORE
        if isinstance(ctx, ast.Del):
            return NF_CTX_DEL
        return 0

    # Track `If` nodes participating in `elif` chains for lazy META_DUMP_TEST/BODY.
    elif_chain_ifs: set[int] = set()
    if include_defects:
        for _n in ast.walk(tree):
            if isinstance(_n, ast.If) and len(_n.orelse) == 1 and isinstance(_n.orelse[0], ast.If):
                elif_chain_ifs.add(id(_n))
                elif_chain_ifs.add(id(_n.orelse[0]))

    def emit_node(node: ast.AST, *, in_ann: bool = False, ann_depth: int = 0, skel_stmt: bool = False) -> int:
        cls = type(node)
        kind = _NODE_KIND_MAP.get(cls, AST_OTHER)
        ln = int(getattr(node, "lineno", 0) or 0)
        eln = int(getattr(node, "end_lineno", 0) or ln)
        flags = 0
        nstr = PRISM_NONE_U32
        astr = PRISM_NONE_U32
        ext = 0

        if cls is ast.Name:
            flags = ctx_flag(node.ctx)
            nstr = intern_str(node.id)
        elif cls is ast.Attribute:
            flags = ctx_flag(node.ctx)
            nstr = intern_str(node.attr)
        elif cls is ast.Constant:
            v = node.value
            if v is None:
                flags = NF_CONST_NONE
            elif isinstance(v, bool):
                flags = NF_CONST_BOOL_TRUE if v else NF_CONST_BOOL_FALSE
            elif isinstance(v, int):
                flags = NF_CONST_INT
                if -2147483648 <= v <= 2147483647:
                    flags |= NF_INT_FITS_I32
                    ext = v & 0xFFFFFFFF
            elif isinstance(v, str):
                flags = NF_CONST_STR
                astr = intern_str(v)
            elif isinstance(v, (bytes, bytearray)):
                flags = NF_CONST_BYTES
                astr = intern_bytes(bytes(v))
            else:
                flags = NF_CONST_OTHER
        elif cls is ast.FunctionDef or cls is ast.AsyncFunctionDef or cls is ast.ClassDef:
            nstr = intern_str(node.name)
        elif cls is ast.ImportFrom:
            nstr = intern_str(node.module) if node.module else PRISM_NONE_U32
            ext = int(node.level or 0)
        elif cls is ast.alias:
            nstr = intern_str(node.name)
            astr = intern_str(node.asname) if node.asname else PRISM_NONE_U32
        elif cls is ast.arg:
            nstr = intern_str(node.arg)
        elif cls is ast.keyword:
            nstr = intern_str(node.arg) if node.arg else PRISM_NONE_U32
        elif cls is ast.ExceptHandler:
            nstr = intern_str(node.name) if node.name else PRISM_NONE_U32
        elif cls is ast.BoolOp:
            ext = BOOLOP_AND if isinstance(node.op, ast.And) else (BOOLOP_OR if isinstance(node.op, ast.Or) else 0)
        elif cls is ast.UnaryOp:
            ext = UNARYOP_NOT if isinstance(node.op, ast.Not) else (UNARYOP_USUB if isinstance(node.op, ast.USub) else 0)
        elif cls is ast.BinOp:
            ext = BINOP_BITOR if isinstance(node.op, ast.BitOr) else 0
        elif cls is ast.comprehension:
            if node.is_async:
                flags |= NF_COMP_IS_ASYNC
        elif cls is ast.Subscript or cls is ast.Starred or cls is ast.List or cls is ast.Tuple:
            flags = ctx_flag(node.ctx)
        elif cls is ast.MatchAs or cls is ast.MatchStar:
            nstr = intern_str(node.name) if node.name else PRISM_NONE_U32
        elif cls is ast.MatchMapping:
            nstr = intern_str(node.rest) if node.rest else PRISM_NONE_U32
        elif _TYPE_VAR_CLS and cls is _TYPE_VAR_CLS:
            nstr = intern_str(node.name)
        elif _PARAM_SPEC_CLS and cls is _PARAM_SPEC_CLS:
            nstr = intern_str(node.name)
        elif _TYPE_VAR_TUPLE_CLS and cls is _TYPE_VAR_TUPLE_CLS:
            nstr = intern_str(node.name)

        nid = alloc_node(kind, flags, ln, eln, nstr, astr, ext)
        ch_pairs: list[tuple[int, int]] = []

        def add_child(
            child: Optional[ast.AST],
            role: int,
            *,
            child_in_ann: Optional[bool] = None,
            child_ann_depth: int = ann_depth,
            child_skel_stmt: bool = False,
        ) -> None:
            if child is not None:
                cia = in_ann if child_in_ann is None else child_in_ann
                ch_pairs.append((emit_node(child, in_ann=cia, ann_depth=child_ann_depth, skel_stmt=child_skel_stmt), role))

        def add_list(
            seq: Any,
            role: int,
            *,
            child_in_ann: Optional[bool] = None,
            allow_none_slot: bool = False,
            child_skel_stmt: bool = False,
        ) -> None:
            cia = in_ann if child_in_ann is None else child_in_ann
            for item in seq:
                if item is None:
                    if allow_none_slot:
                        ch_pairs.append((alloc_node(AST_NONE_SLOT, 0, ln, eln), role))
                else:
                    ch_pairs.append((emit_node(item, in_ann=cia, ann_depth=ann_depth, skel_stmt=child_skel_stmt), role))

        if cls is ast.Module:
            add_list(node.body, ROLE_BODY, child_in_ann=False, child_skel_stmt=include_skeleton)
        elif cls is ast.FunctionDef or cls is ast.AsyncFunctionDef:
            for d in node.decorator_list:
                did = emit_node(d, in_ann=False)
                ch_pairs.append((did, ROLE_DECORATORS))
                if include_skeleton and skel_stmt:
                    add_meta(did, META_UNPARSE, _safe_unparse(d))
            add_child(node.args, ROLE_PARAM_ARGS, child_in_ann=False)
            add_list(node.body, ROLE_BODY, child_in_ann=False)
            if node.returns is not None:
                rid = emit_node(node.returns, in_ann=include_defects, ann_depth=0)
                ch_pairs.append((rid, ROLE_RETURNS))
                if include_skeleton and skel_stmt:
                    add_meta(rid, META_UNPARSE, _safe_unparse(node.returns))
            if hasattr(node, "type_params"):
                add_list(node.type_params, ROLE_TYPE_PARAMS, child_in_ann=False)
            if include_skeleton and skel_stmt:
                add_meta(nid, META_DEF_ARGS_UNP, _safe_unparse(node.args))
                doc = ast.get_docstring(node)
                if doc and doc.strip():
                    add_meta(nid, META_DOC_FIRST, doc.strip().splitlines()[0].strip())
        elif cls is ast.ClassDef:
            for d in node.decorator_list:
                did = emit_node(d, in_ann=False)
                ch_pairs.append((did, ROLE_DECORATORS))
                if include_skeleton and skel_stmt:
                    add_meta(did, META_UNPARSE, _safe_unparse(d))
            for b in node.bases:
                bid = emit_node(b, in_ann=False)
                ch_pairs.append((bid, ROLE_BASES))
                if include_skeleton and skel_stmt:
                    add_meta(bid, META_UNPARSE, _safe_unparse(b))
            for kw in node.keywords:
                kid = emit_node(kw, in_ann=False)
                ch_pairs.append((kid, ROLE_KEYWORDS))
                if include_skeleton and skel_stmt:
                    add_meta(kid, META_UNPARSE, _safe_unparse(kw))
            add_list(node.body, ROLE_BODY, child_in_ann=False, child_skel_stmt=skel_stmt)
            if hasattr(node, "type_params"):
                add_list(node.type_params, ROLE_TYPE_PARAMS, child_in_ann=False)
            if include_skeleton and skel_stmt:
                doc = ast.get_docstring(node)
                if doc and doc.strip():
                    add_meta(nid, META_DOC_FIRST, doc.strip().splitlines()[0].strip())
        elif cls is ast.Return:
            add_child(node.value, ROLE_VALUE, child_in_ann=False)
        elif cls is ast.Delete:
            add_list(node.targets, ROLE_TARGETS, child_in_ann=False)
        elif cls is ast.Assign:
            for t in node.targets:
                tid = emit_node(t, in_ann=False)
                ch_pairs.append((tid, ROLE_TARGETS))
                if include_skeleton and skel_stmt:
                    add_meta(tid, META_UNPARSE, _safe_unparse(t))
            add_child(node.value, ROLE_VALUE, child_in_ann=False)
        elif cls is ast.AugAssign:
            tid = emit_node(node.target, in_ann=False)
            ch_pairs.append((tid, ROLE_TARGET))
            if include_skeleton and skel_stmt:
                add_meta(tid, META_UNPARSE, _safe_unparse(node.target))
            add_child(node.value, ROLE_VALUE, child_in_ann=False)
        elif cls is ast.AnnAssign:
            tid = emit_node(node.target, in_ann=False)
            ch_pairs.append((tid, ROLE_TARGET))
            if include_skeleton and skel_stmt:
                add_meta(tid, META_UNPARSE, _safe_unparse(node.target))
            add_child(node.annotation, ROLE_ANNOTATION, child_in_ann=include_defects, child_ann_depth=0)
            add_child(node.value, ROLE_VALUE, child_in_ann=False)
        elif cls is ast.For or cls is ast.AsyncFor:
            add_child(node.target, ROLE_TARGET, child_in_ann=False)
            add_child(node.iter, ROLE_ITER, child_in_ann=False)
            add_list(node.body, ROLE_BODY, child_in_ann=False)
            add_list(node.orelse, ROLE_ORELSE, child_in_ann=False)
        elif cls is ast.While:
            add_child(node.test, ROLE_TEST, child_in_ann=False)
            add_list(node.body, ROLE_BODY, child_in_ann=False)
            add_list(node.orelse, ROLE_ORELSE, child_in_ann=False)
        elif cls is ast.If:
            tid = emit_node(node.test, in_ann=False)
            ch_pairs.append((tid, ROLE_TEST))
            if include_skeleton and skel_stmt and _is_main_guard(node.test):
                add_meta(tid, META_UNPARSE, "__name__ == '__main__'")
            add_list(node.body, ROLE_BODY, child_in_ann=False)
            add_list(node.orelse, ROLE_ORELSE, child_in_ann=False)
            if include_defects and id(node) in elif_chain_ifs:
                add_meta(nid, META_DUMP_TEST, ast.dump(node.test))
                add_meta(nid, META_DUMP_BODY, ast.dump(ast.Module(body=node.body, type_ignores=[])))
        elif cls is ast.With or cls is ast.AsyncWith:
            add_list(node.items, ROLE_ITEMS)
            add_list(node.body, ROLE_BODY)
        elif cls is ast.withitem:
            add_child(node.context_expr, ROLE_CONTEXT_EXPR)
            add_child(node.optional_vars, ROLE_OPTIONAL_VARS)
        elif cls is ast.Match:
            add_child(node.subject, ROLE_SUBJECT)
            add_list(node.cases, ROLE_CASES)
        elif cls is ast.match_case:
            add_child(node.pattern, ROLE_PATTERN)
            add_child(node.guard, ROLE_GUARD)
            add_list(node.body, ROLE_BODY)
        elif cls is ast.Raise:
            add_child(node.exc, ROLE_EXC)
            add_child(node.cause, ROLE_CAUSE)
        elif cls is ast.Try or (_TRY_STAR_CLS and cls is _TRY_STAR_CLS):
            add_list(node.body, ROLE_BODY)
            add_list(node.handlers, ROLE_HANDLERS)
            add_list(node.orelse, ROLE_ORELSE)
            add_list(node.finalbody, ROLE_FINALBODY)
        elif cls is ast.ExceptHandler:
            add_child(node.type, ROLE_EXC_TYPE)
            add_list(node.body, ROLE_BODY)
        elif cls is ast.Assert:
            add_child(node.test, ROLE_TEST)
            add_child(node.msg, ROLE_MSG)
        elif cls is ast.Import or cls is ast.ImportFrom:
            add_list(node.names, ROLE_NAMES)
        elif cls is ast.Global or cls is ast.Nonlocal:
            for nm in node.names:
                ch_pairs.append((alloc_node(AST_IDENT_STR, 0, ln, eln, intern_str(nm)), ROLE_NAMES))
        elif cls is ast.Expr:
            add_child(node.value, ROLE_VALUE)
        elif cls is ast.BoolOp:
            add_list(node.values, ROLE_VALUES)
        elif cls is ast.NamedExpr:
            add_child(node.target, ROLE_TARGET)
            add_child(node.value, ROLE_VALUE)
        elif cls is ast.BinOp:
            add_child(node.left, ROLE_LEFT, child_in_ann=in_ann, child_ann_depth=ann_depth)
            add_child(node.right, ROLE_RIGHT, child_in_ann=in_ann, child_ann_depth=ann_depth)
        elif cls is ast.UnaryOp:
            add_child(node.operand, ROLE_OPERAND, child_in_ann=in_ann, child_ann_depth=ann_depth)
        elif cls is ast.Lambda:
            add_child(node.args, ROLE_PARAM_ARGS)
            add_child(node.body, ROLE_BODY)
        elif cls is ast.IfExp:
            add_child(node.test, ROLE_TEST)
            add_child(node.body, ROLE_BODY)
            add_child(node.orelse, ROLE_ORELSE)
        elif cls is ast.Dict:
            add_list(node.keys, ROLE_KEYS, allow_none_slot=True)
            add_list(node.values, ROLE_VALUES)
        elif cls is ast.Set or cls is ast.List or cls is ast.Tuple:
            add_list(node.elts, ROLE_ELTS, child_in_ann=in_ann)
        elif cls is ast.ListComp or cls is ast.SetComp or cls is ast.GeneratorExp:
            add_child(node.elt, ROLE_ELT)
            add_list(node.generators, ROLE_GENERATORS)
        elif cls is ast.DictComp:
            add_child(node.key, ROLE_KEY)
            add_child(node.value, ROLE_VALUE)
            add_list(node.generators, ROLE_GENERATORS)
        elif cls is ast.comprehension:
            add_child(node.target, ROLE_TARGET)
            add_child(node.iter, ROLE_ITER)
            add_list(node.ifs, ROLE_IFS)
        elif cls is ast.Await or cls is ast.Yield or cls is ast.YieldFrom:
            add_child(node.value, ROLE_VALUE)
        elif cls is ast.Compare:
            add_child(node.left, ROLE_LEFT)
            for op in node.ops:
                ch_pairs.append((alloc_node(AST_CMP_OP, 0, ln, eln, ext=_CMPOP_MAP.get(type(op), 0)), ROLE_OPS))
            add_list(node.comparators, ROLE_COMPARATORS)
        elif cls is ast.Call:
            add_child(node.func, ROLE_FUNC)
            add_list(node.args, ROLE_ARGS)
            add_list(node.keywords, ROLE_KEYWORDS)
        elif cls is ast.keyword:
            add_child(node.value, ROLE_VALUE)
        elif cls is ast.FormattedValue:
            add_child(node.value, ROLE_VALUE)
            add_child(node.format_spec, ROLE_OTHER)
        elif cls is ast.JoinedStr:
            add_list(node.values, ROLE_VALUES)
        elif _TEMPLATE_STR_CLS and cls is _TEMPLATE_STR_CLS:
            add_list(node.values, ROLE_VALUES)
        elif _INTERPOLATION_CLS and cls is _INTERPOLATION_CLS:
            add_child(node.value, ROLE_VALUE)
            add_child(node.format_spec, ROLE_OTHER)
        elif cls is ast.Constant:
            if in_ann and isinstance(node.value, str) and ann_depth <= 4:
                try:
                    parsed = ast.parse(node.value, mode="eval").body
                except SyntaxError:
                    node_flags[nid] |= NF_EVAL_ANN_ERR
                except ValueError:
                    raise UnicodeEncodeError("utf-8", "", 0, 1, "annotation value error")
                else:
                    ch_pairs.append((emit_node(parsed, in_ann=True, ann_depth=ann_depth + 1), ROLE_EVAL_ANN))
        elif cls is ast.Attribute:
            add_child(node.value, ROLE_VALUE, child_in_ann=in_ann, child_ann_depth=ann_depth)
        elif cls is ast.Subscript:
            add_child(node.value, ROLE_VALUE, child_in_ann=in_ann, child_ann_depth=ann_depth)
            add_child(node.slice, ROLE_SLICE, child_in_ann=in_ann, child_ann_depth=ann_depth)
        elif cls is ast.Starred:
            add_child(node.value, ROLE_VALUE)
        elif cls is ast.Slice:
            add_child(node.lower, ROLE_OTHER, child_in_ann=in_ann, child_ann_depth=ann_depth)
            add_child(node.upper, ROLE_OTHER, child_in_ann=in_ann, child_ann_depth=ann_depth)
            add_child(node.step, ROLE_OTHER, child_in_ann=in_ann, child_ann_depth=ann_depth)
        elif cls is ast.arguments:
            add_list(node.posonlyargs, ROLE_POSONLYARGS)
            add_list(node.args, ROLE_ARG_ARGS)
            add_child(node.vararg, ROLE_VARARG)
            add_list(node.kwonlyargs, ROLE_KWONLYARGS)
            add_list(node.kw_defaults, ROLE_KW_DEFAULTS, allow_none_slot=True)
            add_child(node.kwarg, ROLE_KWARG)
            add_list(node.defaults, ROLE_DEFAULTS)
        elif cls is ast.arg:
            add_child(node.annotation, ROLE_ANNOTATION, child_in_ann=include_defects, child_ann_depth=0)
        elif cls is ast.MatchValue:
            add_child(node.value, ROLE_VALUE)
        elif cls is ast.MatchSequence:
            add_list(node.patterns, ROLE_PATTERN)
        elif cls is ast.MatchMapping:
            add_list(node.keys, ROLE_KEYS)
            add_list(node.patterns, ROLE_PATTERN)
        elif cls is ast.MatchClass:
            add_child(node.cls, ROLE_OTHER)
            add_list(node.patterns, ROLE_PATTERN)
            for ka in node.kwd_attrs:
                ch_pairs.append((alloc_node(AST_IDENT_STR, 0, ln, eln, intern_str(ka)), ROLE_KWD_ATTRS))
            add_list(node.kwd_patterns, ROLE_PATTERN)
        elif cls is ast.MatchAs:
            add_child(node.pattern, ROLE_PATTERN)
        elif cls is ast.MatchOr:
            add_list(node.patterns, ROLE_PATTERN)
        elif _TYPE_ALIAS_CLS and cls is _TYPE_ALIAS_CLS:
            add_child(node.name, ROLE_TARGET)
            add_list(node.type_params, ROLE_TYPE_PARAMS)
            add_child(node.value, ROLE_VALUE)
        elif _TYPE_VAR_CLS and cls is _TYPE_VAR_CLS:
            add_child(node.bound, ROLE_OTHER)
            if hasattr(node, "default_value"):
                add_child(node.default_value, ROLE_OTHER)
        elif (_PARAM_SPEC_CLS and cls is _PARAM_SPEC_CLS) or (_TYPE_VAR_TUPLE_CLS and cls is _TYPE_VAR_TUPLE_CLS):
            if hasattr(node, "default_value"):
                add_child(node.default_value, ROLE_OTHER)
        else:
            for ch in ast.iter_child_nodes(node):
                ch_pairs.append((emit_node(ch, in_ann=in_ann, ann_depth=ann_depth), ROLE_OTHER))

        fc = len(edge_nodes)
        first_child[nid] = fc
        child_count[nid] = len(ch_pairs)
        for cid, role in ch_pairs:
            edge_nodes.append(cid)
            edge_roles.append(role)
        return nid

    # Populate root & module docstring metadata
    try:
        root_id = emit_node(tree)
        if (
            include_skeleton
            and tree.body
            and isinstance(tree.body[0], ast.Expr)
            and isinstance(tree.body[0].value, ast.Constant)
            and isinstance(tree.body[0].value.value, str)
        ):
            # First child of Module with ROLE_BODY is body[0]
            fc0 = first_child[root_id]
            doc0_id = edge_nodes[fc0]
            doc = ast.get_docstring(ast.Module(body=[tree.body[0]], type_ignores=[])) or ""
            first_doc = doc.strip().splitlines()[0] if doc.strip() else '"""'
            add_meta(doc0_id, META_DOC_FIRST, first_doc)
    except (UnicodeEncodeError, RecursionError, MemoryError, ValueError):
        return None

    # Optional lazy comment stripping + `# noqa: S506` token scan
    tape_flags = _guard_disq_flags(guard_ledger) if include_defects else 0
    explicit_band_id = 0
    if band is not None:
        bid = SE_BAND_TO_ID.get(band)
        if bid is None:
            return None
        tape_flags |= TAPE_F_HAS_EXPLICIT_BAND
        explicit_band_id = bid

    code_pb, code_keep = make_prism_bytes(b"")
    if include_defects and ("tarfile" in src or "extract" in src):
        try:
            code_b = strip_py_comments(src).encode("utf-8")
        except UnicodeEncodeError:
            return None
        code_pb, code_keep = make_prism_bytes(code_b)
        tape_flags |= TAPE_F_HAS_CODE_LINES

    noqa_arr = array(_U32_TC)
    if include_defects and "506" in src:
        noqa_lines = _comment_noqa_s506_lines(src)
        if noqa_lines:
            noqa_arr.extend(noqa_lines)

    # Materialize contiguous string bytes buffer
    str_blob = b"".join(str_chunks)
    str_pb, str_keep = make_prism_bytes(str_blob)
    path_pb, path_keep = make_prism_bytes(path_b)
    src_pb, src_keep = make_prism_bytes(src_b)

    # Materialize metadata array
    meta_count = len(meta_entries)
    if meta_count > 0:
        meta_arr = (PrismAstMetaEntry * meta_count)()
        for idx, (mnid, mkind, msid) in enumerate(meta_entries):
            me = meta_arr[idx]
            me.node_id = mnid
            me.meta_kind = mkind
            me.str_id = msid
        meta_ptr = meta_arr
    else:
        meta_arr = None
        meta_ptr = None

    kinds_p = _arr_ptr(kinds, ctypes.c_uint8)
    nflags_p = _arr_ptr(node_flags, ctypes.c_uint16)
    lineno_p = _arr_ptr(lineno, ctypes.c_uint32)
    end_lineno_p = _arr_ptr(end_lineno, ctypes.c_uint32)
    name_str_p = _arr_ptr(name_str, ctypes.c_uint32)
    aux_str_p = _arr_ptr(aux_str, ctypes.c_uint32)
    extra_u32_p = _arr_ptr(extra_u32, ctypes.c_uint32)
    first_child_p = _arr_ptr(first_child, ctypes.c_uint32)
    child_count_p = _arr_ptr(child_count, ctypes.c_uint32)
    edge_nodes_p = _arr_ptr(edge_nodes, ctypes.c_uint32)
    edge_roles_p = _arr_ptr(edge_roles, ctypes.c_uint8)
    str_offsets_p = _arr_ptr(str_offsets, ctypes.c_uint32)
    noqa_p = _arr_ptr(noqa_arr, ctypes.c_uint32)

    tape = PrismAstTape(
        struct_size=ctypes.sizeof(PrismAstTape),
        flags=tape_flags,
        root_node=root_id,
        explicit_band_id=explicit_band_id,
        node_count=len(kinds),
        kinds=kinds_p,
        node_flags=nflags_p,
        lineno=lineno_p,
        end_lineno=end_lineno_p,
        name_str=name_str_p,
        aux_str=aux_str_p,
        extra_u32=extra_u32_p,
        first_child=first_child_p,
        child_count=child_count_p,
        edge_count=len(edge_nodes),
        edge_nodes=edge_nodes_p,
        edge_roles=edge_roles_p,
        str_count=len(str_offsets) - 1,
        str_offsets=str_offsets_p,
        str_bytes=str_pb.ptr,
        str_bytes_len=str_pb.len,
        meta_count=meta_count,
        meta=meta_ptr,
        path=path_pb,
        src=src_pb,
        code_no_comments=code_pb,
        noqa_s506_lines=noqa_p,
        noqa_s506_count=len(noqa_arr),
    )

    keepalive = (
        kinds, node_flags, lineno, end_lineno, name_str, aux_str, extra_u32,
        first_child, child_count, edge_nodes, edge_roles, str_offsets, noqa_arr,
        meta_arr, str_keep, path_keep, src_keep, code_keep,
        kinds_p, nflags_p, lineno_p, end_lineno_p, name_str_p, aux_str_p,
        extra_u32_p, first_child_p, child_count_p, edge_nodes_p, edge_roles_p,
        str_offsets_p, noqa_p,
    )
    dt_ms = (time.perf_counter() - t0) * 1000.0
    return TapeBundle(tape=tape, keepalive=keepalive, build_ms=dt_ms)
