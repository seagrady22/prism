/* Pure-C versioned ABI v1 extension for Stage 3 Flat SoA Python AST Tape IR,
 * defect scanner (B), Python skeletonizer, and AST seam-edge extractor (Python A).
 *
 * Rules:
 *   - No C++ headers, no exceptions, no RTTI, no std::span across this seam.
 *   - Every top-level struct carries `struct_size` as its first field.
 *   - Flat pointer + length buffers; UINT32_MAX denotes null/absent node or string.
 *   - Output batches returned by *_tape() MUST be released by the paired prism_free_*().
 */
#ifndef PRISM_NATIVE_COMMON_AST_TAPE_H
#define PRISM_NATIVE_COMMON_AST_TAPE_H

#include "abi.h"

#ifdef __cplusplus
extern "C" {
#endif

#define PRISM_NONE_U32 0xFFFFFFFFu

enum PrismAstNodeKind {
    PRISM_AST_OTHER = 0,
    PRISM_AST_MODULE = 1,
    PRISM_AST_FUNCTION_DEF = 2,
    PRISM_AST_ASYNC_FUNCTION_DEF = 3,
    PRISM_AST_CLASS_DEF = 4,
    PRISM_AST_RETURN = 5,
    PRISM_AST_DELETE = 6,
    PRISM_AST_ASSIGN = 7,
    PRISM_AST_AUG_ASSIGN = 8,
    PRISM_AST_ANN_ASSIGN = 9,
    PRISM_AST_FOR = 10,
    PRISM_AST_ASYNC_FOR = 11,
    PRISM_AST_WHILE = 12,
    PRISM_AST_IF = 13,
    PRISM_AST_WITH = 14,
    PRISM_AST_ASYNC_WITH = 15,
    PRISM_AST_MATCH = 16,
    PRISM_AST_RAISE = 17,
    PRISM_AST_TRY = 18,
    PRISM_AST_TRY_STAR = 19,
    PRISM_AST_ASSERT = 20,
    PRISM_AST_IMPORT = 21,
    PRISM_AST_IMPORT_FROM = 22,
    PRISM_AST_GLOBAL = 23,
    PRISM_AST_NONLOCAL = 24,
    PRISM_AST_EXPR = 25,
    PRISM_AST_PASS = 26,
    PRISM_AST_BREAK = 27,
    PRISM_AST_CONTINUE = 28,
    PRISM_AST_TYPE_ALIAS = 29,

    PRISM_AST_BOOL_OP = 30,
    PRISM_AST_NAMED_EXPR = 31,
    PRISM_AST_BIN_OP = 32,
    PRISM_AST_UNARY_OP = 33,
    PRISM_AST_LAMBDA = 34,
    PRISM_AST_IF_EXP = 35,
    PRISM_AST_DICT = 36,
    PRISM_AST_SET = 37,
    PRISM_AST_LIST_COMP = 38,
    PRISM_AST_SET_COMP = 39,
    PRISM_AST_DICT_COMP = 40,
    PRISM_AST_GENERATOR_EXP = 41,
    PRISM_AST_AWAIT = 42,
    PRISM_AST_YIELD = 43,
    PRISM_AST_YIELD_FROM = 44,
    PRISM_AST_COMPARE = 45,
    PRISM_AST_CALL = 46,
    PRISM_AST_FORMATTED_VALUE = 47,
    PRISM_AST_JOINED_STR = 48,
    PRISM_AST_TEMPLATE_STR = 49,
    PRISM_AST_INTERPOLATION = 50,
    PRISM_AST_CONSTANT = 51,
    PRISM_AST_ATTRIBUTE = 52,
    PRISM_AST_SUBSCRIPT = 53,
    PRISM_AST_STARRED = 54,
    PRISM_AST_NAME = 55,
    PRISM_AST_LIST = 56,
    PRISM_AST_TUPLE = 57,
    PRISM_AST_SLICE = 58,

    PRISM_AST_COMPREHENSION = 59,
    PRISM_AST_EXCEPT_HANDLER = 60,
    PRISM_AST_ARGUMENTS = 61,
    PRISM_AST_ARG = 62,
    PRISM_AST_KEYWORD = 63,
    PRISM_AST_ALIAS = 64,
    PRISM_AST_WITHITEM = 65,
    PRISM_AST_MATCH_CASE = 66,
    PRISM_AST_MATCH_VALUE = 67,
    PRISM_AST_MATCH_SINGLETON = 68,
    PRISM_AST_MATCH_SEQUENCE = 69,
    PRISM_AST_MATCH_MAPPING = 70,
    PRISM_AST_MATCH_CLASS = 71,
    PRISM_AST_MATCH_STAR = 72,
    PRISM_AST_MATCH_AS = 73,
    PRISM_AST_MATCH_OR = 74,
    PRISM_AST_TYPE_VAR = 75,
    PRISM_AST_PARAM_SPEC = 76,
    PRISM_AST_TYPE_VAR_TUPLE = 77,

    PRISM_AST_IDENT_STR = 78,  /* Synthetic child carrying name_str (Global/Nonlocal/MatchClass.kwd_attrs) */
    PRISM_AST_NONE_SLOT = 79,  /* Placeholder for None in kw_defaults / Dict.keys */
    PRISM_AST_CMP_OP = 80,     /* Compare operator stored in extra_u32 */
    PRISM_AST_KIND_COUNT = 81
};

enum PrismChildRole {
    PRISM_ROLE_OTHER = 0,
    PRISM_ROLE_BODY = 1,
    PRISM_ROLE_ORELSE = 2,
    PRISM_ROLE_FINALBODY = 3,
    PRISM_ROLE_HANDLERS = 4,
    PRISM_ROLE_TEST = 5,
    PRISM_ROLE_VALUE = 6,
    PRISM_ROLE_TARGET = 7,
    PRISM_ROLE_TARGETS = 8,
    PRISM_ROLE_FUNC = 9,
    PRISM_ROLE_ARGS = 10,
    PRISM_ROLE_KEYWORDS = 11,
    PRISM_ROLE_LEFT = 12,
    PRISM_ROLE_RIGHT = 13,
    PRISM_ROLE_OPS = 14,
    PRISM_ROLE_COMPARATORS = 15,
    PRISM_ROLE_SLICE = 16,
    PRISM_ROLE_ITER = 17,
    PRISM_ROLE_DECORATORS = 18,
    PRISM_ROLE_BASES = 19,
    PRISM_ROLE_RETURNS = 20,
    PRISM_ROLE_ANNOTATION = 21,
    PRISM_ROLE_ITEMS = 22,
    PRISM_ROLE_CONTEXT_EXPR = 23,
    PRISM_ROLE_OPTIONAL_VARS = 24,
    PRISM_ROLE_NAMES = 25,
    PRISM_ROLE_POSONLYARGS = 26,
    PRISM_ROLE_ARG_ARGS = 27,
    PRISM_ROLE_KWONLYARGS = 28,
    PRISM_ROLE_VARARG = 29,
    PRISM_ROLE_KWARG = 30,
    PRISM_ROLE_DEFAULTS = 31,
    PRISM_ROLE_KW_DEFAULTS = 32,
    PRISM_ROLE_TYPE_PARAMS = 33,
    PRISM_ROLE_EXC = 34,
    PRISM_ROLE_CAUSE = 35,
    PRISM_ROLE_MSG = 36,
    PRISM_ROLE_CASES = 37,
    PRISM_ROLE_PATTERN = 38,
    PRISM_ROLE_GUARD = 39,
    PRISM_ROLE_SUBJECT = 40,
    PRISM_ROLE_GENERATORS = 41,
    PRISM_ROLE_IFS = 42,
    PRISM_ROLE_ELT = 43,
    PRISM_ROLE_KEY = 44,
    PRISM_ROLE_KEYS = 45,
    PRISM_ROLE_VALUES = 46,
    PRISM_ROLE_ELTS = 47,
    PRISM_ROLE_OPERAND = 48,
    PRISM_ROLE_EXC_TYPE = 49,
    PRISM_ROLE_KWD_ATTRS = 50,
    PRISM_ROLE_EVAL_ANN = 51,   /* Parsed forward-ref annotation from ast.parse(str, mode="eval") */
    PRISM_ROLE_PARAM_ARGS = 52  /* FunctionDef/AsyncFunctionDef/Lambda .args node */
};

/* Node flags (uint16_t) */
#define PRISM_NF_CTX_LOAD         (1u << 0)
#define PRISM_NF_CTX_STORE        (1u << 1)
#define PRISM_NF_CTX_DEL          (1u << 2)
#define PRISM_NF_CONST_NONE       (1u << 3)
#define PRISM_NF_CONST_BOOL_TRUE  (1u << 4)
#define PRISM_NF_CONST_BOOL_FALSE (1u << 5)
#define PRISM_NF_CONST_INT        (1u << 6)
#define PRISM_NF_CONST_STR        (1u << 7)
#define PRISM_NF_CONST_BYTES      (1u << 8)
#define PRISM_NF_CONST_OTHER      (1u << 9)
#define PRISM_NF_COMP_IS_ASYNC    (1u << 10)
#define PRISM_NF_INT_FITS_I32     (1u << 11)
#define PRISM_NF_EVAL_ANN_ERR     (1u << 12)
#define PRISM_NF_HAS_NON_STR_DOC  (1u << 13) /* spare */

/* Operator codes stored in extra_u32 */
#define PRISM_BOOLOP_AND   1u
#define PRISM_BOOLOP_OR    2u
#define PRISM_UNARYOP_NOT  1u
#define PRISM_UNARYOP_USUB 2u
#define PRISM_BINOP_BITOR  1u

#define PRISM_CMPOP_EQ     1u
#define PRISM_CMPOP_NOTEQ  2u
#define PRISM_CMPOP_LT     3u
#define PRISM_CMPOP_LTE    4u
#define PRISM_CMPOP_GT     5u
#define PRISM_CMPOP_GTE    6u
#define PRISM_CMPOP_IS     7u
#define PRISM_CMPOP_ISNOT  8u
#define PRISM_CMPOP_IN     9u
#define PRISM_CMPOP_NOTIN  10u

/* Metadata side-table entry kinds */
enum PrismAstMetaKind {
    PRISM_META_UNPARSE = 1,       /* ast.unparse(node) */
    PRISM_META_DUMP_TEST = 2,     /* ast.dump(if_node.test) */
    PRISM_META_DUMP_BODY = 3,     /* ast.dump(ast.Module(body=if_node.body, type_ignores=[])) */
    PRISM_META_DOC_FIRST = 4,     /* ast.get_docstring(node) stripped first line (full, unclipped or clipped) */
    PRISM_META_DEF_ARGS_UNP = 5,  /* ast.unparse(func.args) */
    PRISM_META_CLASS_KWS_UNP = 6  /* pre-unparsed keywords joined or individual via node_id=keyword */
};

typedef struct PrismAstMetaEntry {
    uint32_t node_id;
    uint8_t meta_kind;
    uint8_t reserved[3];
    uint32_t str_id;
} PrismAstMetaEntry;

/* Tape-level flags (uint32_t) */
#define PRISM_TAPE_F_HAS_CODE_LINES          (1u << 0)
#define PRISM_TAPE_F_DISQ_DATA_FILTER_GUARD  (1u << 1)
#define PRISM_TAPE_F_DISQ_HAND_TAR_GUARD     (1u << 2)
#define PRISM_TAPE_F_DISQ_RUAMEL_SAFE_GUARD  (1u << 3)
#define PRISM_TAPE_F_DISQ_NOQA_S506_GUARD    (1u << 4)
#define PRISM_TAPE_F_HAS_EXPLICIT_BAND       (1u << 5)
#define PRISM_TAPE_F_NOT_IN_CORPUS           (1u << 6)

/* Skeleton extraction option flags */
#define PRISM_SKEL_OPT_COMPUTE_TERMS (1u << 0)
#define PRISM_SKEL_OPT_LLM_BAND      (1u << 1) /* stores llm_band_id + 1 (1..12) in reserved[0], or 0 if deferred */

typedef struct PrismAstTape {
    uint32_t struct_size;
    uint32_t flags;
    uint32_t root_node;
    uint32_t explicit_band_id; /* valid only when PRISM_TAPE_F_HAS_EXPLICIT_BAND is set */

    /* Flat SoA node arrays (node_count elements) */
    size_t node_count;
    const uint8_t* kinds;
    const uint16_t* node_flags;
    const uint32_t* lineno;
    const uint32_t* end_lineno;
    const uint32_t* name_str;
    const uint32_t* aux_str;
    const uint32_t* extra_u32;
    const uint32_t* first_child;
    const uint32_t* child_count;

    /* Flat child edge arrays (edge_count elements) */
    size_t edge_count;
    const uint32_t* edge_nodes;
    const uint8_t* edge_roles;

    /* Flat string table (str_count strings, str_offsets has str_count + 1 entries) */
    size_t str_count;
    const uint32_t* str_offsets;
    const uint8_t* str_bytes;
    size_t str_bytes_len;

    /* Optional metadata side table (ast.unparse, ast.dump, docstrings) */
    size_t meta_count;
    const PrismAstMetaEntry* meta;

    /* File source & optional comment-stripped source (from strip_py_comments) */
    PrismBytes path;
    PrismBytes src;
    PrismBytes code_no_comments;

    /* Sorted 1-based line numbers with `# noqa: S506` inside a Python COMMENT token */
    const uint32_t* noqa_s506_lines;
    size_t noqa_s506_count;
} PrismAstTape;

/* ---------------- Defect scanner outputs ---------------- */

typedef struct PrismDefectItem {
    uint32_t line;
    uint32_t scar_type_off;
    uint32_t scar_type_len;
    uint32_t severity_off;
    uint32_t severity_len;
    uint32_t detail_off;
    uint32_t detail_len;
    uint32_t recipe_off;
    uint32_t recipe_len;
    uint32_t snippet_off;
    uint32_t snippet_len;
    uint32_t file_index;
} PrismDefectItem;

typedef struct PrismDefectBatchOut {
    uint32_t struct_size;
    uint32_t reserved;
    PrismDefectItem* items;
    size_t count;
    uint8_t* str_buf;
    size_t str_len;
} PrismDefectBatchOut;

/* ---------------- Python skeletonizer outputs ---------------- */

typedef struct PrismSkelItem {
    uint32_t start_line;
    uint32_t end_line;
    uint32_t raw_tokens;
    uint32_t stub_tokens;
    uint32_t addr_tokens;
    uint32_t full_tokens;
    uint8_t band_id;
    uint8_t reserved[3]; /* reserved[0]: llm_band_id + 1 (1..12) if PRISM_SKEL_OPT_LLM_BAND computed, else 0; reserved[1]: 1 if terms deferred (non-ASCII body) */
    uint32_t event_id_off;
    uint32_t event_id_len;
    uint32_t kind_off;
    uint32_t kind_len;
    uint32_t sig_off;
    uint32_t sig_len;
    uint32_t terms_off;
    uint32_t terms_len;
    uint32_t container_end_line; /* full closing line for split containers (0 if unsplit) */
    double novelty_crest;
    double section_progress;
} PrismSkelItem;

typedef struct PrismSkelBatchOut {
    uint32_t struct_size;
    uint32_t reserved;
    PrismSkelItem* items;
    size_t count;
    uint8_t* str_buf;
    size_t str_len;
} PrismSkelBatchOut;

/* ---------------- AST seam-edge extractor inputs/outputs ---------------- */

typedef struct PrismSeamEventIn {
    uint32_t file_index;
    uint32_t start_line;
    uint32_t end_line;
    uint8_t is_callable;
    uint8_t is_class;
    uint8_t reserved[2];
    PrismBytes event_id;
    PrismBytes short_name;
} PrismSeamEventIn;

typedef struct PrismSeamEdgeOut {
    uint32_t src_ev_idx;
    uint32_t dst_ev_idx;
    uint32_t reason_off;
    uint32_t reason_len;
} PrismSeamEdgeOut;

typedef struct PrismSeamEdgeBatchOut {
    uint32_t struct_size;
    uint32_t reserved;
    PrismSeamEdgeOut* items;
    size_t count;
    uint8_t* str_buf;
    size_t str_len;
} PrismSeamEdgeBatchOut;

/* ---------------- Stage 3 ABI entrypoints ---------------- */

PRISM_API PrismStatus prism_scan_python_defects_tape(
    const PrismAstTape* tape,
    PrismDefectBatchOut* out
);

PRISM_API PrismStatus prism_scan_python_defects_tape_batch(
    const PrismAstTape* tapes,
    size_t tape_count,
    size_t max_findings,
    PrismDefectBatchOut* out
);

PRISM_API void prism_free_defect_batch(PrismDefectBatchOut* out);

PRISM_API PrismStatus prism_extract_python_skeleton_tape(
    const PrismAstTape* tape,
    uint32_t options,
    PrismSkelBatchOut* out
);

PRISM_API void prism_free_skel_batch(PrismSkelBatchOut* out);

PRISM_API PrismStatus prism_extract_ast_seam_edges_tape(
    const PrismAstTape* tapes,
    size_t file_count,
    const PrismSeamEventIn* events,
    size_t event_count,
    const PrismBytes* stdlib_mod_names,
    size_t stdlib_count,
    PrismSeamEdgeBatchOut* out
);

PRISM_API void prism_free_seam_batch(PrismSeamEdgeBatchOut* out);

/* ---------------- Stage 4 ABI entrypoints (raw UTF-8 Python -> PrismAstTape directly) ---------------- */

#define PRISM_PARSE_FLAG_DEFECTS            (1u << 0)
#define PRISM_PARSE_FLAG_SKELETON           (1u << 1)
#define PRISM_PARSE_FLAG_DISQ_DATA_FILTER   (1u << 2)
#define PRISM_PARSE_FLAG_DISQ_HAND_TAR      (1u << 3)
#define PRISM_PARSE_FLAG_DISQ_RUAMEL_SAFE   (1u << 4)
#define PRISM_PARSE_FLAG_DISQ_NOQA_S506     (1u << 5)
#define PRISM_PARSE_FLAG_HAS_EXPLICIT_BAND  (1u << 6)
#define PRISM_PARSE_FLAG_NOT_IN_CORPUS      (1u << 7)
#define PRISM_PARSE_FLAG_SKIP_PARSE         (1u << 8)
#define PRISM_PARSE_FLAG_PY310_UNPARSE      (1u << 9)
#define PRISM_PARSE_FLAG_MAX_PY310          (1u << 10)
#define PRISM_PARSE_FLAG_MAX_PY311          (1u << 11)
#define PRISM_PARSE_FLAG_MAX_PY312          (1u << 12)
#define PRISM_PARSE_FLAG_LEGACY_UNICODE     (1u << 13) /* Host Python Unicode < 17.0 (Py3.10..Py3.14) */
#define PRISM_PARSE_FLAG_FUTURE_UNICODE     (1u << 14) /* Host Python Unicode > 17.0 (Py3.16+) */

typedef struct PrismRawPyFileIn {
    uint32_t struct_size;
    uint32_t flags;
    uint32_t explicit_band_id;
    uint32_t reserved;
    PrismBytes path;
    PrismBytes src;
} PrismRawPyFileIn;

typedef struct PrismOwnedTape PrismOwnedTape;

PRISM_API PrismStatus prism_parse_py_to_tape(
    PrismBytes path,
    PrismBytes src,
    uint32_t parse_flags,
    uint32_t explicit_band_id,
    PrismOwnedTape** out_tape
);

PRISM_API const PrismAstTape* prism_owned_tape_view(const PrismOwnedTape* t);
PRISM_API void prism_free_owned_tape(PrismOwnedTape* t);

PRISM_API PrismStatus prism_scan_python_defects_raw_batch(
    const PrismRawPyFileIn* files,
    size_t file_count,
    size_t max_findings,
    PrismDefectBatchOut* out,
    uint8_t* out_file_status
);

PRISM_API PrismStatus prism_extract_python_skeleton_raw(
    const PrismRawPyFileIn* file,
    uint32_t options,
    PrismSkelBatchOut* out
);

PRISM_API PrismStatus prism_extract_python_skeleton_raw_batch(
    const PrismRawPyFileIn* files,
    size_t file_count,
    uint32_t options,
    PrismSkelBatchOut* out_batches,
    uint8_t* out_file_status
);

PRISM_API void prism_free_skel_batches(PrismSkelBatchOut* batches, size_t count);

typedef struct PrismPyImportItem {
    uint32_t file_index;
    uint32_t base_off;
    uint32_t base_len;
    uint32_t subs_off; /* '\n'-joined candidate submodule names (may be empty) */
    uint32_t subs_len;
    uint32_t reserved;
} PrismPyImportItem;

typedef struct PrismPyImportBatchOut {
    uint32_t struct_size;
    uint32_t reserved;
    PrismPyImportItem* items;
    size_t count;
    uint8_t* str_buf;
    size_t str_len;
} PrismPyImportBatchOut;

PRISM_API PrismStatus prism_extract_py_imports_raw_batch(
    const PrismRawPyFileIn* files,
    size_t file_count,
    PrismPyImportBatchOut* out,
    uint8_t* out_file_status
);

PRISM_API void prism_free_py_import_batch(PrismPyImportBatchOut* out);

PRISM_API PrismStatus prism_extract_ast_seam_edges_raw(
    const PrismRawPyFileIn* files,
    size_t file_count,
    const PrismSeamEventIn* events,
    size_t event_count,
    const PrismBytes* stdlib_mod_names,
    size_t stdlib_count,
    PrismSeamEdgeBatchOut* out,
    uint8_t* out_file_status
);

/* --- Stage 6: Scar scanners (`na`, `pol`, `ds`, `eval`) + Fused Parse-Once --- */

typedef struct PrismNonAtomicEventIn {
    uint32_t file_index;
    uint32_t event_index;
    uint32_t start_line;
    uint32_t end_line;
} PrismNonAtomicEventIn;

typedef struct PrismNonAtomicItem {
    uint32_t file_index;
    uint32_t event_index;
    uint32_t write_calls;
    uint32_t is_cross_store;
} PrismNonAtomicItem;

typedef struct PrismNonAtomicBatchOut {
    uint32_t struct_size;
    uint32_t reserved;
    PrismNonAtomicItem* items;
    size_t count;
} PrismNonAtomicBatchOut;

PRISM_API PrismStatus prism_scan_non_atomic_writes_batch(
    const PrismRawPyFileIn* files,
    size_t file_count,
    const PrismNonAtomicEventIn* events,
    size_t event_count,
    PrismNonAtomicBatchOut* out,
    uint8_t* out_file_status
);
PRISM_API void prism_free_non_atomic_batch(PrismNonAtomicBatchOut* out);

typedef struct PrismPolicyItem {
    uint32_t file_index;
    uint32_t line;
    uint8_t kind; /* 0=deny_list, 1=anchored_remote, 2=unhalted_oversize_stream */
    uint8_t reserved[3];
    uint32_t sym_off;
    uint32_t sym_len;
} PrismPolicyItem;

typedef struct PrismPolicyBatchOut {
    uint32_t struct_size;
    uint32_t reserved;
    PrismPolicyItem* items;
    size_t count;
    uint8_t* str_buf;
    size_t str_len;
} PrismPolicyBatchOut;

typedef struct PrismDatasetItem {
    uint32_t file_index;
    uint32_t line;
    uint8_t kind; /* 0=pii_gap, 1=pii_backspace, 2=untracked_synth */
    uint8_t pii_present_mask;
    uint8_t reserved[2];
    uint32_t ev_off;
    uint32_t ev_len;
} PrismDatasetItem;

typedef struct PrismDatasetBatchOut {
    uint32_t struct_size;
    uint8_t has_any_dedup;
    uint8_t has_any_decontam;
    uint8_t has_any_pii;
    uint8_t reserved;
    uint16_t decontam_bench_mask;
    uint16_t reserved2;
    uint32_t first_pipeline_file_idx;
    uint32_t has_pipeline_file;
    uint32_t reserved3;
    PrismDatasetItem* items;
    size_t count;
    uint8_t* str_buf;
    size_t str_len;
} PrismDatasetBatchOut;

#define PRISM_EVAL_F_ROBUST_TRUSTED     (1u << 0)
#define PRISM_EVAL_F_OS_SANDBOX_TRUSTED (1u << 1)

typedef struct PrismEvalItem {
    uint32_t file_index;
    uint32_t line;
    uint8_t kind; /* 0=brittle, 1=inproc_monkeypatch, 2=unsandboxed_inproc, 3=unsandboxed_shell, 4=nondet, 5=format_trivia */
    uint8_t note_flags; /* bit0=robust_note, bit1=sandbox_note */
    uint8_t reserved[2];
    uint32_t ev_off;
    uint32_t ev_len;
} PrismEvalItem;

typedef struct PrismEvalBatchOut {
    uint32_t struct_size;
    uint32_t reserved;
    PrismEvalItem* items;
    size_t count;
    uint8_t* str_buf;
    size_t str_len;
} PrismEvalBatchOut;

typedef struct PrismParsedBatch PrismParsedBatch;

PRISM_API PrismStatus prism_parse_py_batch_fused(
    const PrismRawPyFileIn* files,
    size_t file_count,
    PrismParsedBatch** out_batch,
    uint8_t* out_file_status
);
PRISM_API void prism_free_parsed_batch(PrismParsedBatch* batch);

PRISM_API PrismStatus prism_batch_extract_skeleton(
    const PrismParsedBatch* batch,
    uint32_t options,
    PrismSkelBatchOut* out_batches,
    uint8_t* out_file_status
);
PRISM_API PrismStatus prism_batch_scan_defects(
    const PrismParsedBatch* batch,
    uint32_t disq_flags,
    size_t max_findings,
    PrismDefectBatchOut* out,
    uint8_t* out_file_status
);
PRISM_API PrismStatus prism_batch_extract_imports(
    const PrismParsedBatch* batch,
    PrismPyImportBatchOut* out,
    uint8_t* out_file_status
);

PRISM_API PrismStatus prism_scan_policy_scars_fused(
    const PrismRawPyFileIn* files,
    size_t file_count,
    const PrismParsedBatch* py_batch,
    const uint32_t* py_batch_idx,
    PrismPolicyBatchOut* out,
    uint8_t* out_file_status
);
PRISM_API void prism_free_policy_batch(PrismPolicyBatchOut* out);

PRISM_API PrismStatus prism_scan_dataset_scars_fused(
    const PrismRawPyFileIn* files,
    size_t file_count,
    const PrismParsedBatch* py_batch,
    const uint32_t* py_batch_idx,
    PrismDatasetBatchOut* out,
    uint8_t* out_file_status
);
PRISM_API void prism_free_dataset_batch(PrismDatasetBatchOut* out);

PRISM_API PrismStatus prism_scan_eval_scars_fused(
    const PrismRawPyFileIn* files,
    size_t file_count,
    uint32_t ledger_flags,
    const PrismParsedBatch* py_batch,
    const uint32_t* py_batch_idx,
    PrismEvalBatchOut* out,
    uint8_t* out_file_status
);
PRISM_API void prism_free_eval_batch(PrismEvalBatchOut* out);

/* --- Stage 8c: Polyglot skeletonizers (C++20, Rust, TS/JS, Go, Zig, Markdown) --- */

enum PrismPolyLang {
    PRISM_POLY_LANG_AUTO = 0,
    PRISM_POLY_LANG_CPP  = 1,
    PRISM_POLY_LANG_RUST = 2,
    PRISM_POLY_LANG_TS   = 3,
    PRISM_POLY_LANG_GO   = 4,
    PRISM_POLY_LANG_ZIG  = 5,
    PRISM_POLY_LANG_MD   = 6,
    PRISM_POLY_LANG_COUNT = 7
};

typedef struct PrismPolyFileIn {
    uint32_t struct_size;
    uint32_t flags;            /* PRISM_PARSE_FLAG_HAS_EXPLICIT_BAND if explicit_band_id is active */
    uint32_t explicit_band_id; /* 0..11 when PRISM_PARSE_FLAG_HAS_EXPLICIT_BAND is set */
    uint32_t lang_id;          /* PrismPolyLang (0=auto by suffix, 1..6 explicit) */
    PrismBytes path;
    PrismBytes src;
} PrismPolyFileIn;

PRISM_API PrismStatus prism_extract_poly_skeleton_raw(
    const PrismPolyFileIn* file,
    uint32_t options,
    PrismSkelBatchOut* out
);

PRISM_API PrismStatus prism_extract_poly_skeleton_raw_batch(
    const PrismPolyFileIn* files,
    size_t file_count,
    uint32_t options,
    PrismSkelBatchOut* out_batches,
    uint8_t* out_file_status
);

/* --- Stage 8d: Polyglot graph import & reference extraction (JS/TS, C/C++, Rust, Swift, Go) --- */

enum PrismGraphLang {
    PRISM_GRAPH_LANG_AUTO    = 0,
    PRISM_GRAPH_LANG_JS      = 1, /* .mjs .cjs .js .jsx .ts .tsx .mts .cts */
    PRISM_GRAPH_LANG_CPP     = 2, /* .c .cc .cpp .cxx .h .hh .hpp .hxx .inl */
    PRISM_GRAPH_LANG_RUST    = 3, /* .rs */
    PRISM_GRAPH_LANG_SWIFT   = 4, /* .swift */
    PRISM_GRAPH_LANG_GO      = 5, /* .go */
    PRISM_GRAPH_LANG_GENERIC = 6, /* symbol-word scan only when PRISM_GRAPH_F_SYM_WORDS is set */
    PRISM_GRAPH_LANG_COUNT   = 7
};

#define PRISM_GRAPH_F_SWIFT_DECLS     (1u << 0) /* emit SWIFT_DECL items (for source files) */
#define PRISM_GRAPH_F_SWIFT_REFS      (1u << 1) /* emit unique SWIFT_REF items */
#define PRISM_GRAPH_F_JS_SPLIT        (1u << 2) /* also emit JS_TYPE_SPEC, JS_TYPE_SYM, JS_TYPE_SPAN */
#define PRISM_GRAPH_F_SYM_WORDS       (1u << 3) /* also emit unique _SYM_WORD_RX words (post-TS-strip) */
#define PRISM_GRAPH_F_LEGACY_UNICODE  PRISM_PARSE_FLAG_LEGACY_UNICODE /* Host Python Unicode < 17.0 (Py3.10..Py3.14) */
#define PRISM_GRAPH_F_FUTURE_UNICODE  PRISM_PARSE_FLAG_FUTURE_UNICODE /* Host Python Unicode > 17.0 (Py3.16+) */

enum PrismGraphItemKind {
    PRISM_GRAPH_TOK_JS_RUNTIME_SPEC = 1,
    PRISM_GRAPH_TOK_JS_TYPE_SPEC    = 2,
    PRISM_GRAPH_TOK_JS_TYPE_SYM     = 3,
    PRISM_GRAPH_TOK_JS_TYPE_SPAN    = 4, /* str_off=byte_start, str_len=byte_len in input src */
    PRISM_GRAPH_TOK_CPP_INCLUDE     = 5,
    PRISM_GRAPH_TOK_RUST_MOD        = 6,
    PRISM_GRAPH_TOK_RUST_USE_TOP    = 7,
    PRISM_GRAPH_TOK_SWIFT_DECL      = 8,
    PRISM_GRAPH_TOK_SWIFT_REF       = 9,
    PRISM_GRAPH_TOK_GO_IMPORT       = 10,
    PRISM_GRAPH_TOK_SYM_WORD        = 11,
    PRISM_GRAPH_TOK_CPP_ANGLE_INCLUDE = 12
};

typedef struct PrismGraphFileIn {
    uint32_t struct_size;
    uint32_t lang_id; /* PrismGraphLang (0=auto by path suffix) */
    uint32_t flags;   /* PRISM_GRAPH_F_* bitmask */
    uint32_t reserved;
    PrismBytes path;
    PrismBytes src;
} PrismGraphFileIn;

typedef struct PrismGraphImportItem {
    uint32_t file_index;
    uint8_t kind;     /* PrismGraphItemKind */
    uint8_t reserved[3];
    uint32_t str_off; /* offset in str_buf (or byte start in input src for JS_TYPE_SPAN) */
    uint32_t str_len; /* length in str_buf (or byte len in input src for JS_TYPE_SPAN) */
} PrismGraphImportItem;

typedef struct PrismGraphImportBatchOut {
    uint32_t struct_size;
    uint32_t reserved;
    PrismGraphImportItem* items;
    size_t count;
    uint8_t* str_buf;
    size_t str_len;
} PrismGraphImportBatchOut;

PRISM_API PrismStatus prism_extract_graph_imports_batch(
    const PrismGraphFileIn* files,
    size_t file_count,
    PrismGraphImportBatchOut* out,
    uint8_t* out_file_status
);

PRISM_API void prism_free_graph_import_batch(PrismGraphImportBatchOut* out);

#ifdef __cplusplus
} /* extern "C" */
#endif

#endif /* PRISM_NATIVE_COMMON_AST_TAPE_H */
