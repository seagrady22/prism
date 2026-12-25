"""Zero-dependency leaf loader for optional Prism native shared libraries.

Strictly below `prism.skeleton_types` in the import DAG: imports ONLY Python
standard library modules. Dynamically honors `PRISM_DISABLE_NATIVE=1` and
`PRISM_REQUIRE_NATIVE=1` on every lookup, checks `PRISM_NATIVE_LIB` (absolute
path override), local dev checkout builds, and packaged wheel binaries, and
silently falls back to `None` (pure-Python path) when no compatible ABI v1
`.dylib` / `.so` / `.dll` is present.
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import sys
import threading
from typing import Optional

PRISM_ABI_VERSION = 1
PRISM_ABI_FLAG_WASM = 1 << 0
PRISM_ABI_FLAG_NO_EXCEPTIONS = 1 << 1
PRISM_ABI_FLAG_LIBC_ONLY = 1 << 2
PRISM_ABI_FLAG_HAS_KERNELS = 1 << 3
PRISM_ABI_FLAG_HAS_STAGE3 = 1 << 4
PRISM_ABI_FLAG_HAS_STAGE4 = 1 << 5

PRISM_OK = 0
PRISM_ERR_UNSUPPORTED = 8
PRISM_NONE_U32 = 0xFFFFFFFF

SE_BAND_NAMES: tuple[str, ...] = (
    "MODEL", "TYPES", "CONTROLLER", "CONTRACT",
    "VIEW", "INTERACTION", "INTEGRATION", "UNIT",
    "DOMAIN", "ARCH", "PROCESS", "DEVOPS",
)
SE_BAND_TO_ID: dict[str, int] = {name: i for i, name in enumerate(SE_BAND_NAMES)}

POLE_NAMES: tuple[str, ...] = (
    "ENT", "SET", "BND", "GEN", "TRN", "END",
    "LNK", "SEP", "ORD", "MAG", "TRU", "ERR",
)

RISK_TIER_NAMES: tuple[str, ...] = ("low", "elevated", "high")
PRESET_NAMES: tuple[str, ...] = ("lean-pocket", "seam-shield", "decompressed-focus")
PAIR_STATUS_NAMES: tuple[str, ...] = ("dark", "open_major_only", "minor_only", "closed")

# Node kinds (must match native/common/ast_tape.h)
AST_OTHER = 0
AST_MODULE = 1
AST_FUNCTION_DEF = 2
AST_ASYNC_FUNCTION_DEF = 3
AST_CLASS_DEF = 4
AST_RETURN = 5
AST_DELETE = 6
AST_ASSIGN = 7
AST_AUG_ASSIGN = 8
AST_ANN_ASSIGN = 9
AST_FOR = 10
AST_ASYNC_FOR = 11
AST_WHILE = 12
AST_IF = 13
AST_WITH = 14
AST_ASYNC_WITH = 15
AST_MATCH = 16
AST_RAISE = 17
AST_TRY = 18
AST_TRY_STAR = 19
AST_ASSERT = 20
AST_IMPORT = 21
AST_IMPORT_FROM = 22
AST_GLOBAL = 23
AST_NONLOCAL = 24
AST_EXPR = 25
AST_PASS = 26
AST_BREAK = 27
AST_CONTINUE = 28
AST_TYPE_ALIAS = 29

AST_BOOL_OP = 30
AST_NAMED_EXPR = 31
AST_BIN_OP = 32
AST_UNARY_OP = 33
AST_LAMBDA = 34
AST_IF_EXP = 35
AST_DICT = 36
AST_SET = 37
AST_LIST_COMP = 38
AST_SET_COMP = 39
AST_DICT_COMP = 40
AST_GENERATOR_EXP = 41
AST_AWAIT = 42
AST_YIELD = 43
AST_YIELD_FROM = 44
AST_COMPARE = 45
AST_CALL = 46
AST_FORMATTED_VALUE = 47
AST_JOINED_STR = 48
AST_TEMPLATE_STR = 49
AST_INTERPOLATION = 50
AST_CONSTANT = 51
AST_ATTRIBUTE = 52
AST_SUBSCRIPT = 53
AST_STARRED = 54
AST_NAME = 55
AST_LIST = 56
AST_TUPLE = 57
AST_SLICE = 58

AST_COMPREHENSION = 59
AST_EXCEPT_HANDLER = 60
AST_ARGUMENTS = 61
AST_ARG = 62
AST_KEYWORD = 63
AST_ALIAS = 64
AST_WITHITEM = 65
AST_MATCH_CASE = 66
AST_MATCH_VALUE = 67
AST_MATCH_SINGLETON = 68
AST_MATCH_SEQUENCE = 69
AST_MATCH_MAPPING = 70
AST_MATCH_CLASS = 71
AST_MATCH_STAR = 72
AST_MATCH_AS = 73
AST_MATCH_OR = 74
AST_TYPE_VAR = 75
AST_PARAM_SPEC = 76
AST_TYPE_VAR_TUPLE = 77

AST_IDENT_STR = 78
AST_NONE_SLOT = 79
AST_CMP_OP = 80

# Child roles (must match native/common/ast_tape.h)
ROLE_OTHER = 0
ROLE_BODY = 1
ROLE_ORELSE = 2
ROLE_FINALBODY = 3
ROLE_HANDLERS = 4
ROLE_TEST = 5
ROLE_VALUE = 6
ROLE_TARGET = 7
ROLE_TARGETS = 8
ROLE_FUNC = 9
ROLE_ARGS = 10
ROLE_KEYWORDS = 11
ROLE_LEFT = 12
ROLE_RIGHT = 13
ROLE_OPS = 14
ROLE_COMPARATORS = 15
ROLE_SLICE = 16
ROLE_ITER = 17
ROLE_DECORATORS = 18
ROLE_BASES = 19
ROLE_RETURNS = 20
ROLE_ANNOTATION = 21
ROLE_ITEMS = 22
ROLE_CONTEXT_EXPR = 23
ROLE_OPTIONAL_VARS = 24
ROLE_NAMES = 25
ROLE_POSONLYARGS = 26
ROLE_ARG_ARGS = 27
ROLE_KWONLYARGS = 28
ROLE_VARARG = 29
ROLE_KWARG = 30
ROLE_DEFAULTS = 31
ROLE_KW_DEFAULTS = 32
ROLE_TYPE_PARAMS = 33
ROLE_EXC = 34
ROLE_CAUSE = 35
ROLE_MSG = 36
ROLE_CASES = 37
ROLE_PATTERN = 38
ROLE_GUARD = 39
ROLE_SUBJECT = 40
ROLE_GENERATORS = 41
ROLE_IFS = 42
ROLE_ELT = 43
ROLE_KEY = 44
ROLE_KEYS = 45
ROLE_VALUES = 46
ROLE_ELTS = 47
ROLE_OPERAND = 48
ROLE_EXC_TYPE = 49
ROLE_KWD_ATTRS = 50
ROLE_EVAL_ANN = 51
ROLE_PARAM_ARGS = 52

# Node flags
NF_CTX_LOAD = 1 << 0
NF_CTX_STORE = 1 << 1
NF_CTX_DEL = 1 << 2
NF_CONST_NONE = 1 << 3
NF_CONST_BOOL_TRUE = 1 << 4
NF_CONST_BOOL_FALSE = 1 << 5
NF_CONST_INT = 1 << 6
NF_CONST_STR = 1 << 7
NF_CONST_BYTES = 1 << 8
NF_CONST_OTHER = 1 << 9
NF_COMP_IS_ASYNC = 1 << 10
NF_INT_FITS_I32 = 1 << 11
NF_EVAL_ANN_ERR = 1 << 12

# Operator codes
BOOLOP_AND = 1
BOOLOP_OR = 2
UNARYOP_NOT = 1
UNARYOP_USUB = 2
BINOP_BITOR = 1

CMPOP_EQ = 1
CMPOP_NOTEQ = 2
CMPOP_LT = 3
CMPOP_LTE = 4
CMPOP_GT = 5
CMPOP_GTE = 6
CMPOP_IS = 7
CMPOP_ISNOT = 8
CMPOP_IN = 9
CMPOP_NOTIN = 10

# Metadata side-table entry kinds
META_UNPARSE = 1
META_DUMP_TEST = 2
META_DUMP_BODY = 3
META_DOC_FIRST = 4
META_DEF_ARGS_UNP = 5
META_CLASS_KWS_UNP = 6

# Tape flags
TAPE_F_HAS_CODE_LINES = 1 << 0
TAPE_F_DISQ_DATA_FILTER_GUARD = 1 << 1
TAPE_F_DISQ_HAND_TAR_GUARD = 1 << 2
TAPE_F_DISQ_RUAMEL_SAFE_GUARD = 1 << 3
TAPE_F_DISQ_NOQA_S506_GUARD = 1 << 4
TAPE_F_HAS_EXPLICIT_BAND = 1 << 5
TAPE_F_NOT_IN_CORPUS = 1 << 6

SKEL_OPT_COMPUTE_TERMS = 1 << 0
SKEL_OPT_LLM_BAND = 1 << 1

# Stage 8c polyglot skeletonizer language IDs (must match native/common/ast_tape.h)
POLY_LANG_AUTO = 0
POLY_LANG_CPP = 1
POLY_LANG_RUST = 2
POLY_LANG_TS = 3
POLY_LANG_GO = 4
POLY_LANG_ZIG = 5
POLY_LANG_MD = 6

# Stage 8d polyglot graph import/reference constants (must match native/common/ast_tape.h)
GRAPH_LANG_AUTO = 0
GRAPH_LANG_JS = 1
GRAPH_LANG_CPP = 2
GRAPH_LANG_RUST = 3
GRAPH_LANG_SWIFT = 4
GRAPH_LANG_GO = 5
GRAPH_LANG_GENERIC = 6

GRAPH_F_SWIFT_DECLS = 1 << 0
GRAPH_F_SWIFT_REFS = 1 << 1
GRAPH_F_JS_SPLIT = 1 << 2
GRAPH_F_SYM_WORDS = 1 << 3
GRAPH_F_LEGACY_UNICODE = 1 << 13
GRAPH_F_FUTURE_UNICODE = 1 << 14

GRAPH_TOK_JS_RUNTIME_SPEC = 1
GRAPH_TOK_JS_TYPE_SPEC = 2
GRAPH_TOK_JS_TYPE_SYM = 3
GRAPH_TOK_JS_TYPE_SPAN = 4
GRAPH_TOK_CPP_INCLUDE = 5
GRAPH_TOK_RUST_MOD = 6
GRAPH_TOK_RUST_USE_TOP = 7
GRAPH_TOK_SWIFT_DECL = 8
GRAPH_TOK_SWIFT_REF = 9
GRAPH_TOK_GO_IMPORT = 10
GRAPH_TOK_SYM_WORD = 11
GRAPH_TOK_CPP_ANGLE_INCLUDE = 12

# Stage 4 raw-UTF-8 parse flags (must match native/common/ast_tape.h)
PARSE_FLAG_DEFECTS = 1 << 0
PARSE_FLAG_SKELETON = 1 << 1
PARSE_FLAG_DISQ_DATA_FILTER = 1 << 2
PARSE_FLAG_DISQ_HAND_TAR = 1 << 3
PARSE_FLAG_DISQ_RUAMEL_SAFE = 1 << 4
PARSE_FLAG_DISQ_NOQA_S506 = 1 << 5
PARSE_FLAG_HAS_EXPLICIT_BAND = 1 << 6
PARSE_FLAG_NOT_IN_CORPUS = 1 << 7
PARSE_FLAG_SKIP_PARSE = 1 << 8
PARSE_FLAG_PY310_UNPARSE = 1 << 9
PARSE_FLAG_MAX_PY310 = 1 << 10
PARSE_FLAG_MAX_PY311 = 1 << 11
PARSE_FLAG_MAX_PY312 = 1 << 12
PARSE_FLAG_LEGACY_UNICODE = 1 << 13
PARSE_FLAG_FUTURE_UNICODE = 1 << 14


def host_py_parse_flags() -> int:
    """Return Stage 4 grammar/unparse flags matching the running Python version."""
    v = sys.version_info[:2]
    if v < (3, 11):
        return PARSE_FLAG_PY310_UNPARSE | PARSE_FLAG_MAX_PY310
    if v < (3, 12):
        return PARSE_FLAG_MAX_PY311
    if v < (3, 13):
        return PARSE_FLAG_MAX_PY312
    return 0


_CACHED_POLY_UNI_FLAGS: Optional[int] = None


def host_poly_unicode_flags() -> int:
    """Return Stage 8c Unicode-version compatibility flags relative to embedded Unicode 17.0 tables."""
    global _CACHED_POLY_UNI_FLAGS
    if _CACHED_POLY_UNI_FLAGS is None:
        import unicodedata

        parts = unicodedata.unidata_version.split(".")
        try:
            ver = (int(parts[0]), int(parts[1])) if len(parts) >= 2 else (int(parts[0]), 0)
        except ValueError:
            ver = (0, 0)
        if ver == (17, 0):
            _CACHED_POLY_UNI_FLAGS = 0
        elif ver < (17, 0):
            _CACHED_POLY_UNI_FLAGS = PARSE_FLAG_LEGACY_UNICODE
        else:
            _CACHED_POLY_UNI_FLAGS = PARSE_FLAG_FUTURE_UNICODE
    return _CACHED_POLY_UNI_FLAGS


class PrismAbiInfo(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("abi_version", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
    ]


class PrismBytes(ctypes.Structure):
    _fields_ = [
        ("ptr", ctypes.c_void_p),
        ("len", ctypes.c_size_t),
    ]


class PrismChromaticPairResult(ctypes.Structure):
    _fields_ = [
        ("major_band", ctypes.c_uint8),
        ("minor_band", ctypes.c_uint8),
        ("status", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8),
        ("major_files", ctypes.c_uint32),
        ("minor_files", ctypes.c_uint32),
        ("defects", ctypes.c_uint32),
        ("major_token_pct", ctypes.c_double),
        ("minor_token_pct", ctypes.c_double),
        ("minor_share_of_pair_pct", ctypes.c_double),
        ("bnd_pct", ctypes.c_double),
        ("pressure_to_bnd_r", ctypes.c_double),
    ]


class PrismPostureHotspot(ctypes.Structure):
    _fields_ = [
        ("file_index", ctypes.c_uint32),
        ("semantic_tokens", ctypes.c_uint32),
        ("band", ctypes.c_uint8),
        ("is_trust_boundary", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8 * 6),
        ("risk_score", ctypes.c_double),
        ("pressure_to_bnd_r", ctypes.c_double),
        ("bnd_pct", ctypes.c_double),
        ("pressure_pct", ctypes.c_double),
    ]


class PrismPostureResult(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("white_light_score", ctypes.c_int32),
        ("trust_boundary_score", ctypes.c_int32),
        ("structural_integrity_score", ctypes.c_int32),
        ("white_light_grade", ctypes.c_uint8),
        ("trust_boundary_grade", ctypes.c_uint8),
        ("structural_integrity_grade", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8),
        ("trust_boundary_files", ctypes.c_uint32),
        ("prod_files", ctypes.c_uint32),
        ("dependency_cycles", ctypes.c_uint32),
        ("hotspot_count", ctypes.c_uint32),
        ("tb_hotspot_count", ctypes.c_uint32),
        ("trust_boundary_bnd_pct", ctypes.c_double),
        ("trust_boundary_r", ctypes.c_double),
        ("trust_boundary_tru_err_pct", ctypes.c_double),
        ("major_band_pct", ctypes.c_double),
        ("minor_band_pct", ctypes.c_double),
        ("shannon_entropy_h", ctypes.c_double),
        ("bnd_pct", ctypes.c_double),
        ("pressure_pct", ctypes.c_double),
        ("pressure_to_bnd_r", ctypes.c_double),
        ("tru_pct", ctypes.c_double),
        ("err_pct", ctypes.c_double),
        ("ord_pct", ctypes.c_double),
        ("mean_risk_score", ctypes.c_double),
        ("high_risk_file_pct", ctypes.c_double),
        ("elevated_risk_file_pct", ctypes.c_double),
        ("unit_band_pct", ctypes.c_double),
        ("se_band_pcts", ctypes.c_double * 12),
        ("poles_12_pct", ctypes.c_double * 12),
        ("chromatic_pairs", PrismChromaticPairResult * 6),
    ]


class PrismAstMetaEntry(ctypes.Structure):
    _fields_ = [
        ("node_id", ctypes.c_uint32),
        ("meta_kind", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8 * 3),
        ("str_id", ctypes.c_uint32),
    ]


class PrismAstTape(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("root_node", ctypes.c_uint32),
        ("explicit_band_id", ctypes.c_uint32),
        ("node_count", ctypes.c_size_t),
        ("kinds", ctypes.POINTER(ctypes.c_uint8)),
        ("node_flags", ctypes.POINTER(ctypes.c_uint16)),
        ("lineno", ctypes.POINTER(ctypes.c_uint32)),
        ("end_lineno", ctypes.POINTER(ctypes.c_uint32)),
        ("name_str", ctypes.POINTER(ctypes.c_uint32)),
        ("aux_str", ctypes.POINTER(ctypes.c_uint32)),
        ("extra_u32", ctypes.POINTER(ctypes.c_uint32)),
        ("first_child", ctypes.POINTER(ctypes.c_uint32)),
        ("child_count", ctypes.POINTER(ctypes.c_uint32)),
        ("edge_count", ctypes.c_size_t),
        ("edge_nodes", ctypes.POINTER(ctypes.c_uint32)),
        ("edge_roles", ctypes.POINTER(ctypes.c_uint8)),
        ("str_count", ctypes.c_size_t),
        ("str_offsets", ctypes.POINTER(ctypes.c_uint32)),
        ("str_bytes", ctypes.c_void_p),
        ("str_bytes_len", ctypes.c_size_t),
        ("meta_count", ctypes.c_size_t),
        ("meta", ctypes.POINTER(PrismAstMetaEntry)),
        ("path", PrismBytes),
        ("src", PrismBytes),
        ("code_no_comments", PrismBytes),
        ("noqa_s506_lines", ctypes.POINTER(ctypes.c_uint32)),
        ("noqa_s506_count", ctypes.c_size_t),
    ]


class PrismDefectItem(ctypes.Structure):
    _fields_ = [
        ("line", ctypes.c_uint32),
        ("scar_type_off", ctypes.c_uint32),
        ("scar_type_len", ctypes.c_uint32),
        ("severity_off", ctypes.c_uint32),
        ("severity_len", ctypes.c_uint32),
        ("detail_off", ctypes.c_uint32),
        ("detail_len", ctypes.c_uint32),
        ("recipe_off", ctypes.c_uint32),
        ("recipe_len", ctypes.c_uint32),
        ("snippet_off", ctypes.c_uint32),
        ("snippet_len", ctypes.c_uint32),
        ("file_index", ctypes.c_uint32),
    ]


class PrismDefectBatchOut(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
        ("items", ctypes.POINTER(PrismDefectItem)),
        ("count", ctypes.c_size_t),
        ("str_buf", ctypes.c_void_p),
        ("str_len", ctypes.c_size_t),
    ]


class PrismSkelItem(ctypes.Structure):
    _fields_ = [
        ("start_line", ctypes.c_uint32),
        ("end_line", ctypes.c_uint32),
        ("raw_tokens", ctypes.c_uint32),
        ("stub_tokens", ctypes.c_uint32),
        ("addr_tokens", ctypes.c_uint32),
        ("full_tokens", ctypes.c_uint32),
        ("band_id", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8 * 3),
        ("event_id_off", ctypes.c_uint32),
        ("event_id_len", ctypes.c_uint32),
        ("kind_off", ctypes.c_uint32),
        ("kind_len", ctypes.c_uint32),
        ("sig_off", ctypes.c_uint32),
        ("sig_len", ctypes.c_uint32),
        ("terms_off", ctypes.c_uint32),
        ("terms_len", ctypes.c_uint32),
        ("container_end_line", ctypes.c_uint32),
        ("novelty_crest", ctypes.c_double),
        ("section_progress", ctypes.c_double),
    ]


class PrismSkelBatchOut(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
        ("items", ctypes.POINTER(PrismSkelItem)),
        ("count", ctypes.c_size_t),
        ("str_buf", ctypes.c_void_p),
        ("str_len", ctypes.c_size_t),
    ]


class PrismSeamEventIn(ctypes.Structure):
    _fields_ = [
        ("file_index", ctypes.c_uint32),
        ("start_line", ctypes.c_uint32),
        ("end_line", ctypes.c_uint32),
        ("is_callable", ctypes.c_uint8),
        ("is_class", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8 * 2),
        ("event_id", PrismBytes),
        ("short_name", PrismBytes),
    ]


class PrismSeamEdgeOut(ctypes.Structure):
    _fields_ = [
        ("src_ev_idx", ctypes.c_uint32),
        ("dst_ev_idx", ctypes.c_uint32),
        ("reason_off", ctypes.c_uint32),
        ("reason_len", ctypes.c_uint32),
    ]


class PrismSeamEdgeBatchOut(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
        ("items", ctypes.POINTER(PrismSeamEdgeOut)),
        ("count", ctypes.c_size_t),
        ("str_buf", ctypes.c_void_p),
        ("str_len", ctypes.c_size_t),
    ]


class PrismPyImportItem(ctypes.Structure):
    _fields_ = [
        ("file_index", ctypes.c_uint32),
        ("base_off", ctypes.c_uint32),
        ("base_len", ctypes.c_uint32),
        ("subs_off", ctypes.c_uint32),
        ("subs_len", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
    ]


class PrismPyImportBatchOut(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
        ("items", ctypes.POINTER(PrismPyImportItem)),
        ("count", ctypes.c_size_t),
        ("str_buf", ctypes.c_void_p),
        ("str_len", ctypes.c_size_t),
    ]


class PrismRawPyFileIn(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("explicit_band_id", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
        ("path", PrismBytes),
        ("src", PrismBytes),
    ]


class PrismPolyFileIn(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("explicit_band_id", ctypes.c_uint32),
        ("lang_id", ctypes.c_uint32),
        ("path", PrismBytes),
        ("src", PrismBytes),
    ]


class PrismNonAtomicEventIn(ctypes.Structure):
    _fields_ = [
        ("file_index", ctypes.c_uint32),
        ("event_index", ctypes.c_uint32),
        ("start_line", ctypes.c_uint32),
        ("end_line", ctypes.c_uint32),
    ]


class PrismNonAtomicItem(ctypes.Structure):
    _fields_ = [
        ("file_index", ctypes.c_uint32),
        ("event_index", ctypes.c_uint32),
        ("write_calls", ctypes.c_uint32),
        ("is_cross_store", ctypes.c_uint32),
    ]


class PrismNonAtomicBatchOut(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
        ("items", ctypes.POINTER(PrismNonAtomicItem)),
        ("count", ctypes.c_size_t),
    ]


class PrismPolicyItem(ctypes.Structure):
    _fields_ = [
        ("file_index", ctypes.c_uint32),
        ("line", ctypes.c_uint32),
        ("kind", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8 * 3),
        ("sym_off", ctypes.c_uint32),
        ("sym_len", ctypes.c_uint32),
    ]


class PrismPolicyBatchOut(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
        ("items", ctypes.POINTER(PrismPolicyItem)),
        ("count", ctypes.c_size_t),
        ("str_buf", ctypes.c_void_p),
        ("str_len", ctypes.c_size_t),
    ]


class PrismDatasetItem(ctypes.Structure):
    _fields_ = [
        ("file_index", ctypes.c_uint32),
        ("line", ctypes.c_uint32),
        ("kind", ctypes.c_uint8),
        ("pii_present_mask", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8 * 2),
        ("ev_off", ctypes.c_uint32),
        ("ev_len", ctypes.c_uint32),
    ]


class PrismDatasetBatchOut(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("has_any_dedup", ctypes.c_uint8),
        ("has_any_decontam", ctypes.c_uint8),
        ("has_any_pii", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8),
        ("decontam_bench_mask", ctypes.c_uint16),
        ("reserved2", ctypes.c_uint16),
        ("first_pipeline_file_idx", ctypes.c_uint32),
        ("has_pipeline_file", ctypes.c_uint32),
        ("reserved3", ctypes.c_uint32),
        ("items", ctypes.POINTER(PrismDatasetItem)),
        ("count", ctypes.c_size_t),
        ("str_buf", ctypes.c_void_p),
        ("str_len", ctypes.c_size_t),
    ]


EVAL_F_ROBUST_TRUSTED = 1 << 0
EVAL_F_OS_SANDBOX_TRUSTED = 1 << 1

PII_CLASS_NAMES: tuple[str, ...] = (
    "email", "ip_address", "phone", "ssn_gov_id", "api_key_secret", "credit_card",
)
CANONICAL_BENCH_NAMES: tuple[str, ...] = (
    "HumanEval", "MBPP", "GSM8K", "MMLU", "SWE-bench", "LiveCodeBench",
    "HellaSwag", "ARC", "WinoGrande", "MATH", "GPQA", "BigBench",
)


class PrismEvalItem(ctypes.Structure):
    _fields_ = [
        ("file_index", ctypes.c_uint32),
        ("line", ctypes.c_uint32),
        ("kind", ctypes.c_uint8),
        ("note_flags", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8 * 2),
        ("ev_off", ctypes.c_uint32),
        ("ev_len", ctypes.c_uint32),
    ]


class PrismEvalBatchOut(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
        ("items", ctypes.POINTER(PrismEvalItem)),
        ("count", ctypes.c_size_t),
        ("str_buf", ctypes.c_void_p),
        ("str_len", ctypes.c_size_t),
    ]


class PrismGraphFileIn(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("lang_id", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
        ("path", PrismBytes),
        ("src", PrismBytes),
    ]


class PrismGraphImportItem(ctypes.Structure):
    _fields_ = [
        ("file_index", ctypes.c_uint32),
        ("kind", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8 * 3),
        ("str_off", ctypes.c_uint32),
        ("str_len", ctypes.c_uint32),
    ]


class PrismGraphImportBatchOut(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
        ("items", ctypes.POINTER(PrismGraphImportItem)),
        ("count", ctypes.c_size_t),
        ("str_buf", ctypes.c_void_p),
        ("str_len", ctypes.c_size_t),
    ]


_load_lock = threading.Lock()
_cached_attempted = False
_cached_kern_lib: Optional[ctypes.CDLL] = None
_cached_stage3_lib: Optional[ctypes.CDLL] = None
_cached_stage4_lib: Optional[ctypes.CDLL] = None


def _native_lib_filename() -> str:
    if sys.platform == "darwin":
        return "libprism_native.dylib"
    if sys.platform == "win32":
        return "prism_native.dll"
    return "libprism_native.so"


def _candidate_paths() -> list[Path]:
    libname = _native_lib_filename()
    pkg_dir = Path(__file__).resolve().parent
    repo_root = pkg_dir.parent
    paths: list[Path] = []
    env_lib = os.environ.get("PRISM_NATIVE_LIB", "").strip()
    if env_lib:
        # Reject Windows UNC paths (\\server\share or //server/share) and any relative path
        # so ctypes never searches untrusted cwd, loader search paths, or remote SMB shares.
        if not (sys.platform == "win32" and env_lib.startswith(("\\\\", "//"))):
            env_path = Path(env_lib)
            if env_path.is_absolute():
                try:
                    env_path = env_path.resolve()
                except OSError:
                    pass
                paths.append(env_path)
    # In a source checkout, prefer the local release build so `./native/build.sh`
    # rebuilds take immediate effect during dev. Guard on `native/CMakeLists.txt`
    # so wheel installs in `site-packages/prism/` never probe `site-packages/native/...`.
    if (repo_root / "native" / "CMakeLists.txt").is_file():
        dev_cand = repo_root / "native" / "build" / "release" / libname
        if dev_cand not in paths:
            paths.append(dev_cand)
    pkg_cand = pkg_dir / libname
    if pkg_cand not in paths:
        paths.append(pkg_cand)
    return paths


def _bind_signatures(lib: ctypes.CDLL, flags: int) -> None:
    lib.prism_abi_get_info.argtypes = [ctypes.POINTER(PrismAbiInfo)]
    lib.prism_abi_get_info.restype = ctypes.c_int

    if flags & PRISM_ABI_FLAG_HAS_KERNELS:
        lib.prism_assess_security_posture.argtypes = [
            ctypes.POINTER(PrismBytes),
            ctypes.POINTER(PrismBytes),
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_size_t,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.POINTER(PrismPostureResult),
            ctypes.POINTER(PrismPostureHotspot),
            ctypes.c_size_t,
            ctypes.POINTER(PrismPostureHotspot),
            ctypes.c_size_t,
        ]
        lib.prism_assess_security_posture.restype = ctypes.c_int

        lib.prism_infer_llm_band_batch.argtypes = [
            ctypes.POINTER(PrismBytes),
            ctypes.POINTER(PrismBytes),
            ctypes.POINTER(PrismBytes),
            ctypes.POINTER(PrismBytes),
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_uint8),
        ]
        lib.prism_infer_llm_band_batch.restype = ctypes.c_int

        lib.prism_eigh.argtypes = [
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_double),
            ctypes.POINTER(ctypes.c_double),
            ctypes.POINTER(ctypes.c_double),
        ]
        lib.prism_eigh.restype = ctypes.c_int

        if hasattr(lib, "prism_tridiag_ql_eigh"):
            lib.prism_tridiag_ql_eigh.argtypes = [
                ctypes.c_size_t,
                ctypes.POINTER(ctypes.c_double),
                ctypes.POINTER(ctypes.c_double),
                ctypes.POINTER(ctypes.c_double),
                ctypes.c_int32,
                ctypes.POINTER(ctypes.c_double),
                ctypes.POINTER(ctypes.c_double),
            ]
            lib.prism_tridiag_ql_eigh.restype = ctypes.c_int

        lib.prism_tarjan_sccs.argtypes = [
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_size_t),
        ]
        lib.prism_tarjan_sccs.restype = ctypes.c_int

    if flags & PRISM_ABI_FLAG_HAS_STAGE3:
        lib.prism_scan_python_defects_tape.argtypes = [
            ctypes.POINTER(PrismAstTape),
            ctypes.POINTER(PrismDefectBatchOut),
        ]
        lib.prism_scan_python_defects_tape.restype = ctypes.c_int

        lib.prism_scan_python_defects_tape_batch.argtypes = [
            ctypes.POINTER(PrismAstTape),
            ctypes.c_size_t,
            ctypes.c_size_t,
            ctypes.POINTER(PrismDefectBatchOut),
        ]
        lib.prism_scan_python_defects_tape_batch.restype = ctypes.c_int

        lib.prism_free_defect_batch.argtypes = [ctypes.POINTER(PrismDefectBatchOut)]
        lib.prism_free_defect_batch.restype = None

        lib.prism_extract_python_skeleton_tape.argtypes = [
            ctypes.POINTER(PrismAstTape),
            ctypes.c_uint32,
            ctypes.POINTER(PrismSkelBatchOut),
        ]
        lib.prism_extract_python_skeleton_tape.restype = ctypes.c_int

        lib.prism_free_skel_batch.argtypes = [ctypes.POINTER(PrismSkelBatchOut)]
        lib.prism_free_skel_batch.restype = None

        lib.prism_extract_ast_seam_edges_tape.argtypes = [
            ctypes.POINTER(PrismAstTape),
            ctypes.c_size_t,
            ctypes.POINTER(PrismSeamEventIn),
            ctypes.c_size_t,
            ctypes.POINTER(PrismBytes),
            ctypes.c_size_t,
            ctypes.POINTER(PrismSeamEdgeBatchOut),
        ]
        lib.prism_extract_ast_seam_edges_tape.restype = ctypes.c_int

        lib.prism_free_seam_batch.argtypes = [ctypes.POINTER(PrismSeamEdgeBatchOut)]
        lib.prism_free_seam_batch.restype = None

    if flags & PRISM_ABI_FLAG_HAS_STAGE4:
        lib.prism_parse_py_to_tape.argtypes = [
            PrismBytes,
            PrismBytes,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        lib.prism_parse_py_to_tape.restype = ctypes.c_int

        lib.prism_owned_tape_view.argtypes = [ctypes.c_void_p]
        lib.prism_owned_tape_view.restype = ctypes.POINTER(PrismAstTape)

        lib.prism_free_owned_tape.argtypes = [ctypes.c_void_p]
        lib.prism_free_owned_tape.restype = None

        lib.prism_scan_python_defects_raw_batch.argtypes = [
            ctypes.POINTER(PrismRawPyFileIn),
            ctypes.c_size_t,
            ctypes.c_size_t,
            ctypes.POINTER(PrismDefectBatchOut),
            ctypes.POINTER(ctypes.c_uint8),
        ]
        lib.prism_scan_python_defects_raw_batch.restype = ctypes.c_int

        lib.prism_extract_python_skeleton_raw.argtypes = [
            ctypes.POINTER(PrismRawPyFileIn),
            ctypes.c_uint32,
            ctypes.POINTER(PrismSkelBatchOut),
        ]
        lib.prism_extract_python_skeleton_raw.restype = ctypes.c_int

        lib.prism_extract_python_skeleton_raw_batch.argtypes = [
            ctypes.POINTER(PrismRawPyFileIn),
            ctypes.c_size_t,
            ctypes.c_uint32,
            ctypes.POINTER(PrismSkelBatchOut),
            ctypes.POINTER(ctypes.c_uint8),
        ]
        lib.prism_extract_python_skeleton_raw_batch.restype = ctypes.c_int

        lib.prism_free_skel_batches.argtypes = [ctypes.POINTER(PrismSkelBatchOut), ctypes.c_size_t]
        lib.prism_free_skel_batches.restype = None

        lib.prism_extract_ast_seam_edges_raw.argtypes = [
            ctypes.POINTER(PrismRawPyFileIn),
            ctypes.c_size_t,
            ctypes.POINTER(PrismSeamEventIn),
            ctypes.c_size_t,
            ctypes.POINTER(PrismBytes),
            ctypes.c_size_t,
            ctypes.POINTER(PrismSeamEdgeBatchOut),
            ctypes.POINTER(ctypes.c_uint8),
        ]
        lib.prism_extract_ast_seam_edges_raw.restype = ctypes.c_int

        if hasattr(lib, "prism_extract_py_imports_raw_batch") and hasattr(lib, "prism_free_py_import_batch"):
            lib.prism_extract_py_imports_raw_batch.argtypes = [
                ctypes.POINTER(PrismRawPyFileIn),
                ctypes.c_size_t,
                ctypes.POINTER(PrismPyImportBatchOut),
                ctypes.POINTER(ctypes.c_uint8),
            ]
            lib.prism_extract_py_imports_raw_batch.restype = ctypes.c_int

            lib.prism_free_py_import_batch.argtypes = [ctypes.POINTER(PrismPyImportBatchOut)]
            lib.prism_free_py_import_batch.restype = None

        if hasattr(lib, "prism_scan_non_atomic_writes_batch"):
            lib.prism_scan_non_atomic_writes_batch.argtypes = [
                ctypes.POINTER(PrismRawPyFileIn),
                ctypes.c_size_t,
                ctypes.POINTER(PrismNonAtomicEventIn),
                ctypes.c_size_t,
                ctypes.POINTER(PrismNonAtomicBatchOut),
                ctypes.POINTER(ctypes.c_uint8),
            ]
            lib.prism_scan_non_atomic_writes_batch.restype = ctypes.c_int
            lib.prism_free_non_atomic_batch.argtypes = [ctypes.POINTER(PrismNonAtomicBatchOut)]
            lib.prism_free_non_atomic_batch.restype = None

        if hasattr(lib, "prism_parse_py_batch_fused"):
            lib.prism_parse_py_batch_fused.argtypes = [
                ctypes.POINTER(PrismRawPyFileIn),
                ctypes.c_size_t,
                ctypes.POINTER(ctypes.c_void_p),
                ctypes.POINTER(ctypes.c_uint8),
            ]
            lib.prism_parse_py_batch_fused.restype = ctypes.c_int
            lib.prism_free_parsed_batch.argtypes = [ctypes.c_void_p]
            lib.prism_free_parsed_batch.restype = None
            lib.prism_batch_extract_skeleton.argtypes = [
                ctypes.c_void_p,
                ctypes.c_uint32,
                ctypes.POINTER(PrismSkelBatchOut),
                ctypes.POINTER(ctypes.c_uint8),
            ]
            lib.prism_batch_extract_skeleton.restype = ctypes.c_int
            lib.prism_batch_scan_defects.argtypes = [
                ctypes.c_void_p,
                ctypes.c_uint32,
                ctypes.c_size_t,
                ctypes.POINTER(PrismDefectBatchOut),
                ctypes.POINTER(ctypes.c_uint8),
            ]
            lib.prism_batch_scan_defects.restype = ctypes.c_int
            lib.prism_batch_extract_imports.argtypes = [
                ctypes.c_void_p,
                ctypes.POINTER(PrismPyImportBatchOut),
                ctypes.POINTER(ctypes.c_uint8),
            ]
            lib.prism_batch_extract_imports.restype = ctypes.c_int

        if hasattr(lib, "prism_scan_policy_scars_fused"):
            lib.prism_scan_policy_scars_fused.argtypes = [
                ctypes.POINTER(PrismRawPyFileIn),
                ctypes.c_size_t,
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_uint32),
                ctypes.POINTER(PrismPolicyBatchOut),
                ctypes.POINTER(ctypes.c_uint8),
            ]
            lib.prism_scan_policy_scars_fused.restype = ctypes.c_int
            lib.prism_free_policy_batch.argtypes = [ctypes.POINTER(PrismPolicyBatchOut)]
            lib.prism_free_policy_batch.restype = None

        if hasattr(lib, "prism_scan_dataset_scars_fused"):
            lib.prism_scan_dataset_scars_fused.argtypes = [
                ctypes.POINTER(PrismRawPyFileIn),
                ctypes.c_size_t,
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_uint32),
                ctypes.POINTER(PrismDatasetBatchOut),
                ctypes.POINTER(ctypes.c_uint8),
            ]
            lib.prism_scan_dataset_scars_fused.restype = ctypes.c_int
            lib.prism_free_dataset_batch.argtypes = [ctypes.POINTER(PrismDatasetBatchOut)]
            lib.prism_free_dataset_batch.restype = None

        if hasattr(lib, "prism_scan_eval_scars_fused"):
            lib.prism_scan_eval_scars_fused.argtypes = [
                ctypes.POINTER(PrismRawPyFileIn),
                ctypes.c_size_t,
                ctypes.c_uint32,
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_uint32),
                ctypes.POINTER(PrismEvalBatchOut),
                ctypes.POINTER(ctypes.c_uint8),
            ]
            lib.prism_scan_eval_scars_fused.restype = ctypes.c_int
            lib.prism_free_eval_batch.argtypes = [ctypes.POINTER(PrismEvalBatchOut)]
            lib.prism_free_eval_batch.restype = None

        if hasattr(lib, "prism_extract_poly_skeleton_raw"):
            lib.prism_extract_poly_skeleton_raw.argtypes = [
                ctypes.POINTER(PrismPolyFileIn),
                ctypes.c_uint32,
                ctypes.POINTER(PrismSkelBatchOut),
            ]
            lib.prism_extract_poly_skeleton_raw.restype = ctypes.c_int

        if hasattr(lib, "prism_extract_poly_skeleton_raw_batch"):
            lib.prism_extract_poly_skeleton_raw_batch.argtypes = [
                ctypes.POINTER(PrismPolyFileIn),
                ctypes.c_size_t,
                ctypes.c_uint32,
                ctypes.POINTER(PrismSkelBatchOut),
                ctypes.POINTER(ctypes.c_uint8),
            ]
            lib.prism_extract_poly_skeleton_raw_batch.restype = ctypes.c_int

        if hasattr(lib, "prism_extract_graph_imports_batch") and hasattr(lib, "prism_free_graph_import_batch"):
            lib.prism_extract_graph_imports_batch.argtypes = [
                ctypes.POINTER(PrismGraphFileIn),
                ctypes.c_size_t,
                ctypes.POINTER(PrismGraphImportBatchOut),
                ctypes.POINTER(ctypes.c_uint8),
            ]
            lib.prism_extract_graph_imports_batch.restype = ctypes.c_int
            lib.prism_free_graph_import_batch.argtypes = [ctypes.POINTER(PrismGraphImportBatchOut)]
            lib.prism_free_graph_import_batch.restype = None


def _load_once() -> tuple[Optional[ctypes.CDLL], Optional[ctypes.CDLL], Optional[ctypes.CDLL]]:
    global _cached_attempted, _cached_kern_lib, _cached_stage3_lib, _cached_stage4_lib
    if _cached_attempted:
        return _cached_kern_lib, _cached_stage3_lib, _cached_stage4_lib
    with _load_lock:
        if _cached_attempted:
            return _cached_kern_lib, _cached_stage3_lib, _cached_stage4_lib
        kern_lib: Optional[ctypes.CDLL] = None
        s3_lib: Optional[ctypes.CDLL] = None
        s4_lib: Optional[ctypes.CDLL] = None
        for cand in _candidate_paths():
            try:
                if not cand.is_file():
                    continue
                lib = ctypes.CDLL(str(cand))
                info = PrismAbiInfo(struct_size=ctypes.sizeof(PrismAbiInfo))
                st = lib.prism_abi_get_info(ctypes.byref(info))
                if st != PRISM_OK or info.abi_version != PRISM_ABI_VERSION:
                    continue
                flags = int(info.flags)
                _bind_signatures(lib, flags)
                if kern_lib is None and (flags & PRISM_ABI_FLAG_HAS_KERNELS):
                    kern_lib = lib
                if s3_lib is None and (flags & PRISM_ABI_FLAG_HAS_STAGE3):
                    s3_lib = lib
                if s4_lib is None and (flags & PRISM_ABI_FLAG_HAS_STAGE4):
                    s4_lib = lib
                if kern_lib is not None and s3_lib is not None and s4_lib is not None:
                    break
            except Exception:
                continue
        _cached_kern_lib = kern_lib
        _cached_stage3_lib = s3_lib
        _cached_stage4_lib = s4_lib
        _cached_attempted = True
        return _cached_kern_lib, _cached_stage3_lib, _cached_stage4_lib


def native_disabled() -> bool:
    return os.environ.get("PRISM_DISABLE_NATIVE", "") == "1"


def native_required() -> bool:
    """Return True when `PRISM_REQUIRE_NATIVE=1` is active (unless `PRISM_DISABLE_NATIVE=1`)."""
    return not native_disabled() and os.environ.get("PRISM_REQUIRE_NATIVE", "") == "1"


def stage3_tape_enabled() -> bool:
    """Return True when opt-in Stage 3 Python-tape callers are enabled."""
    return not native_disabled() and os.environ.get("PRISM_ENABLE_STAGE3_TAPE", "") == "1"


def get_native_lib() -> Optional[ctypes.CDLL]:
    """Return loaded Stage 2+ ABI v1 CDLL, or None if disabled/unavailable."""
    if native_disabled():
        return None
    kern_lib, _, _ = _load_once()
    if kern_lib is None and native_required():
        raise RuntimeError(
            "PRISM_REQUIRE_NATIVE=1 but no compatible Prism native library "
            f"(ABI v{PRISM_ABI_VERSION} kernels) could be loaded"
        )
    return kern_lib


def get_stage3_lib() -> Optional[ctypes.CDLL]:
    """Return loaded Stage 3 AST-tape ABI v1 CDLL, or None if disabled/unavailable."""
    if native_disabled():
        return None
    _, s3_lib, _ = _load_once()
    if s3_lib is None and native_required():
        raise RuntimeError(
            "PRISM_REQUIRE_NATIVE=1 but no compatible Prism native library "
            f"(ABI v{PRISM_ABI_VERSION} Stage 3) could be loaded"
        )
    return s3_lib


def get_stage4_lib() -> Optional[ctypes.CDLL]:
    """Return loaded Stage 4 raw-UTF-8 C++20 parser ABI v1 CDLL, or None if disabled/unavailable."""
    if native_disabled():
        return None
    _, _, s4_lib = _load_once()
    if s4_lib is None and native_required():
        raise RuntimeError(
            "PRISM_REQUIRE_NATIVE=1 but no compatible Prism native library "
            f"(ABI v{PRISM_ABI_VERSION} Stage 4) could be loaded"
        )
    return s4_lib


def make_prism_bytes(data: bytes) -> tuple[PrismBytes, Optional[ctypes.Array]]:
    """Return (PrismBytes, keepalive_buffer) for a Python `bytes` object."""
    if not data:
        return PrismBytes(ptr=None, len=0), None
    buf = ctypes.create_string_buffer(data, len(data))
    return PrismBytes(ptr=ctypes.addressof(buf), len=len(data)), buf


class PackedBytesArena:
    """Pack many UTF-8 slices into ONE ctypes buffer so callers avoid thousands of malloc/cast crossings."""

    __slots__ = ("_buf", "_spans", "_keep", "_base")

    def __init__(self) -> None:
        self._buf = bytearray()
        self._spans: list[tuple[int, int]] = []
        self._keep: Optional[ctypes.Array] = None
        self._base: int = 0

    def add(self, data: bytes) -> int:
        if not data:
            idx = len(self._spans)
            self._spans.append((0, 0))
            return idx
        off = len(self._buf)
        self._buf.extend(data)
        idx = len(self._spans)
        self._spans.append((off, len(data)))
        return idx

    def finalize(self) -> tuple[list[PrismBytes], Optional[ctypes.Array]]:
        if not self._buf:
            return [PrismBytes(None, 0) for _ in self._spans], None
        cbuf = (ctypes.c_char * len(self._buf)).from_buffer(self._buf)
        base = ctypes.addressof(cbuf)
        self._keep = cbuf
        self._base = base
        out = [PrismBytes(base + off, ln) if ln else PrismBytes(None, 0) for off, ln in self._spans]
        return out, cbuf


def pack_raw_py_files(
    items: list[tuple[str, str | bytes]],
    flags: int,
    explicit_band_id: int = 0,
) -> tuple[ctypes.Array, Optional[ctypes.Array], list[int], list[int]]:
    """Encode `(path, src)` pairs (`src` may be `str` or UTF-8 `bytes`) into a single-buffer `PrismRawPyFileIn[]` array.

    Returns `(files_arr, keepalive, ok_orig_indices, failed_orig_indices)`.
    """
    arena = PackedBytesArena()
    ok_idx: list[int] = []
    fail_idx: list[int] = []
    pairs: list[tuple[int, int]] = []
    for i, (p, s) in enumerate(items):
        try:
            pb = p.encode("utf-8")
            sb = s if isinstance(s, bytes) else s.encode("utf-8")
        except UnicodeEncodeError:
            fail_idx.append(i)
            continue
        pairs.append((arena.add(pb), arena.add(sb)))
        ok_idx.append(i)
    m = len(ok_idx)
    if m == 0:
        return (PrismRawPyFileIn * 0)(), None, ok_idx, fail_idx
    spans, keep = arena.finalize()
    arr = (PrismRawPyFileIn * m)()
    rsz = ctypes.sizeof(PrismRawPyFileIn)
    for k, (pi, si) in enumerate(pairs):
        arr[k] = PrismRawPyFileIn(
            struct_size=rsz,
            flags=flags,
            explicit_band_id=explicit_band_id,
            reserved=0,
            path=spans[pi],
            src=spans[si],
        )
    return arr, keep, ok_idx, fail_idx


def pack_graph_files(
    items: list[tuple[str, str | bytes, int, int]],
) -> tuple[ctypes.Array, Optional[ctypes.Array], list[int], list[int]]:
    """Encode `(path, src, lang_id, flags)` tuples into a single-buffer `PrismGraphFileIn[]` array."""
    arena = PackedBytesArena()
    uni_fl = host_poly_unicode_flags()
    ok_idx: list[int] = []
    fail_idx: list[int] = []
    entries: list[tuple[int, int, int, int]] = []
    for i, (p, s, lid, fl) in enumerate(items):
        if (
            isinstance(lid, bool) or not isinstance(lid, int) or lid < 0 or lid > 0xFFFFFFFF
            or isinstance(fl, bool) or not isinstance(fl, int) or fl < 0 or fl > 0xFFFFFFFF
        ):
            fail_idx.append(i)
            continue
        try:
            pb = p.encode("utf-8")
            sb = s if isinstance(s, bytes) else s.encode("utf-8")
        except UnicodeEncodeError:
            fail_idx.append(i)
            continue
        entries.append((arena.add(pb), arena.add(sb), lid, fl | uni_fl))
        ok_idx.append(i)
    m = len(ok_idx)
    if m == 0:
        return (PrismGraphFileIn * 0)(), None, ok_idx, fail_idx
    spans, keep = arena.finalize()
    arr = (PrismGraphFileIn * m)()
    rsz = ctypes.sizeof(PrismGraphFileIn)
    for k, (pi, si, lid, fl) in enumerate(entries):
        arr[k] = PrismGraphFileIn(
            struct_size=rsz,
            lang_id=lid,
            flags=fl,
            reserved=0,
            path=spans[pi],
            src=spans[si],
        )
    return arr, keep, ok_idx, fail_idx


def pack_poly_files(
    items: list[tuple[str, str, int]],
    flags: int = 0,
    explicit_band_id: int = 0,
) -> tuple[ctypes.Array, Optional[ctypes.Array], list[int], list[int]]:
    """Encode `(path, src, lang_id)` tuples into a single-buffer `PrismPolyFileIn[]` array."""
    arena = PackedBytesArena()
    ok_idx: list[int] = []
    fail_idx: list[int] = []
    entries: list[tuple[int, int, int]] = []
    for i, (p, s, lid) in enumerate(items):
        if isinstance(lid, bool) or not isinstance(lid, int) or lid < 0 or lid > 0xFFFFFFFF:
            fail_idx.append(i)
            continue
        try:
            pb = p.encode("utf-8")
            sb = s.encode("utf-8")
        except UnicodeEncodeError:
            fail_idx.append(i)
            continue
        entries.append((arena.add(pb), arena.add(sb), lid))
        ok_idx.append(i)
    m = len(ok_idx)
    if m == 0:
        return (PrismPolyFileIn * 0)(), None, ok_idx, fail_idx
    spans, keep = arena.finalize()
    arr = (PrismPolyFileIn * m)()
    rsz = ctypes.sizeof(PrismPolyFileIn)
    for k, (pi, si, lid) in enumerate(entries):
        arr[k] = PrismPolyFileIn(
            struct_size=rsz,
            flags=flags,
            explicit_band_id=explicit_band_id,
            lang_id=lid,
            path=spans[pi],
            src=spans[si],
        )
    return arr, keep, ok_idx, fail_idx
