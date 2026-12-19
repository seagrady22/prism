// Stage 3: Single-pass Flat SoA AST Tape defect scanner (full port of B:
// prism/_defects_flow.py + prism/_defects_calls.py + prism/defects.py dedup/sort).
// Zero-STL, zero-exception, libc-only C++20 + 0-import WASM safe.
#ifndef PRISM_NATIVE_KERNELS_AST_DEFECTS_HPP
#define PRISM_NATIVE_KERNELS_AST_DEFECTS_HPP

#include "ast_regex.hpp"
#include "ast_sys_exc.hpp"
#include "ast_tarfile.hpp"

namespace prism::ast_def {

using namespace prism::ast_ir;

inline bool is_in_list(ByteSpan s, const char* const* arr, size_t n) noexcept {
    for (size_t i = 0; i < n; ++i) if (span_eq_cstr(s, arr[i])) return true;
    return false;
}

inline bool is_base_safe_yaml_loader(ByteSpan s) noexcept {
    static const char* const k[] = {"SafeLoader", "CSafeLoader", "BaseLoader", "CBaseLoader"};
    return is_in_list(s, k, 4);
}

inline bool is_emit_call_attr(ByteSpan s) noexcept {
    if (is_re_func_name(s)) return true;
    static const char* const k[] = {"lstrip", "rstrip", "extract", "extractall", "load", "unsafe_load"};
    return is_in_list(s, k, 6);
}

inline bool is_pure_call_name(ByteSpan s) noexcept {
    static const char* const k[] = {"isinstance", "issubclass", "hasattr", "len", "type", "bool", "int", "str", "abs"};
    return is_in_list(s, k, 9);
}

inline bool is_stdlib_logging_handler(ByteSpan s) noexcept {
    static const char* const k[] = {
        "Handler", "StreamHandler", "FileHandler", "NullHandler", "WatchedFileHandler",
        "BaseRotatingHandler", "RotatingFileHandler", "TimedRotatingFileHandler",
        "SocketHandler", "DatagramHandler", "SysLogHandler", "NTEventLogHandler",
        "SMTPHandler", "MemoryHandler", "HTTPHandler", "BufferingHandler", "QueueHandler"
    };
    return is_in_list(s, k, 17);
}

inline bool is_stdlib_socketserver_class(ByteSpan s) noexcept {
    static const char* const k[] = {
        "BaseServer", "TCPServer", "UDPServer", "UnixStreamServer", "UnixDatagramServer",
        "ThreadingTCPServer", "ThreadingUDPServer", "ThreadingUnixStreamServer",
        "ThreadingUnixDatagramServer", "ForkingTCPServer", "ForkingUDPServer",
        "ForkingUnixStreamServer", "ForkingUnixDatagramServer"
    };
    return is_in_list(s, k, 13);
}

inline bool is_stdlib_http_server_class(ByteSpan s) noexcept {
    return span_eq_cstr(s, "HTTPServer") || span_eq_cstr(s, "ThreadingHTTPServer");
}

inline bool is_stdlib_wsgi_server_class(ByteSpan s) noexcept {
    return span_eq_cstr(s, "WSGIServer");
}

inline bool is_dunder_file_reflect_name(ByteSpan s) noexcept {
    static const char* const k[] = {
        "__file__", "globals", "locals", "vars", "exec", "eval", "setattr", "delattr",
        "__setattr__", "__delattr__", "__getattribute__", "__getattr__", "__subclasses__",
        "modules", "__dict__", "__globals__", "f_globals", "f_locals", "_getframe",
        "_current_frames", "__builtins__", "builtins", "__import__", "import_module",
        "importlib", "inspect", "ctypes", "gc", "operator", "attrgetter", "methodcaller",
        "unittest", "mock", "patch", "monkeypatch", "__main__"
    };
    return is_in_list(s, k, sizeof(k) / sizeof(k[0]));
}

inline bool is_path_prefix_hint_ci(ByteSpan arg_s, bool* out_oom = nullptr) noexcept {
    static const char* const kHints[] = {
        "/", "\\", ".", "models", "http", "https", "file:", "v1", "api", "data", "src", "tmp"
    };
    for (size_t i = 0; i < sizeof(kHints) / sizeof(kHints[0]); ++i) {
        if (span_contains_ci_ascii(arg_s, kHints[i], out_oom)) return true;
        if (out_oom && *out_oom) return false;
    }
    return false;
}

inline bool is_non_pyyaml_import_from(const TapeView& tv, uint32_t nd) noexcept {
    if (tv.extra(nd) > 0) return true;
    ByteSpan mod = tv.name(nd);
    if (mod.len == 0) return false;
    return !span_eq_cstr(mod, "yaml") && !span_eq_cstr(mod, "ruamel") &&
           !mod.starts_with("yaml.", 5) && !mod.starts_with("ruamel.", 7);
}

inline bool is_tarfile_open_call_simple(const TapeView& tv, uint32_t expr) noexcept {
    if (expr == PRISM_NONE_U32 || tv.kind(expr) != PRISM_AST_CALL) return false;
    uint32_t fn = tv.first_role(expr, PRISM_ROLE_FUNC);
    if (fn == PRISM_NONE_U32) return false;
    if (tv.kind(fn) == PRISM_AST_ATTRIBUTE) {
        uint32_t rv = tv.first_role(fn, PRISM_ROLE_VALUE);
        return rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME &&
               span_eq_cstr(tv.name(rv), "tarfile") &&
               (span_eq_cstr(tv.name(fn), "open") || span_eq_cstr(tv.name(fn), "TarFile"));
    }
    if (tv.kind(fn) == PRISM_AST_NAME) return span_eq_cstr(tv.name(fn), "TarFile");
    return false;
}

inline bool ends_with_safe_or_base_loader(ByteSpan s) noexcept {
    return s.ends_with("SafeLoader", 10) || s.ends_with("BaseLoader", 10);
}

// Helper for std::pair<recv, attr> monkeypatch set using slab-allocated key `recv + '\0' + attr`.
struct PairKeySet {
    struct Slab { Slab* next; size_t cap; size_t used; uint8_t data[1]; };
    Slab* slabs = nullptr;
    StrSet set;
    ~PairKeySet() noexcept {
        Slab* s = slabs;
        while (s) { Slab* nx = s->next; prism::rt::free_bytes(s); s = nx; }
    }
    ByteSpan make_key(ByteSpan recv, ByteSpan attr) noexcept {
        size_t need = recv.len + 1u + attr.len;
        if (!slabs || slabs->cap - slabs->used < need) {
            size_t cap = need > 4096u ? need : 4096u;
            Slab* ns = static_cast<Slab*>(prism::rt::alloc_bytes(sizeof(Slab) + cap));
            if (!ns) return ByteSpan{nullptr, 0};
            ns->next = slabs; ns->cap = cap; ns->used = 0; slabs = ns;
        }
        uint8_t* dst = slabs->data + slabs->used;
        if (recv.len) prism::rt::mem_copy(dst, recv.ptr, recv.len);
        dst[recv.len] = 0u;
        if (attr.len) prism::rt::mem_copy(dst + recv.len + 1u, attr.ptr, attr.len);
        slabs->used += need;
        return ByteSpan{dst, need};
    }
    bool insert(ByteSpan recv, ByteSpan attr) noexcept {
        ByteSpan k = make_key(recv, attr);
        return k.ptr && set.insert(k);
    }
    bool contains(ByteSpan recv, ByteSpan attr, bool* out_oom = nullptr) const noexcept {
        if (recv.len > size_t(-1) - 1u || recv.len + 1u > size_t(-1) - attr.len) {
            if (out_oom) *out_oom = true;
            return false;
        }
        const size_t need = recv.len + 1u + attr.len;
        if (need <= 256u) {
            uint8_t stk[256];
            if (recv.len) prism::rt::mem_copy(stk, recv.ptr, recv.len);
            stk[recv.len] = 0u;
            if (attr.len) prism::rt::mem_copy(stk + recv.len + 1u, attr.ptr, attr.len);
            return set.contains(ByteSpan{stk, need});
        }
        Buf<uint8_t> k;
        if (!str_append_span(k, recv) || !k.push(0) || !str_append_span(k, attr)) {
            if (out_oom) *out_oom = true;
            return false;
        }
        return set.contains(ByteSpan{k.data, k.len});
    }
};

struct StrMapSlab {
    struct Slab { Slab* next; size_t cap; size_t used; uint8_t data[1]; };
    Slab* slabs = nullptr;
    SpanMap<ByteSpan> map;
    ~StrMapSlab() noexcept {
        Slab* s = slabs;
        while (s) { Slab* nx = s->next; prism::rt::free_bytes(s); s = nx; }
    }
    void clear() noexcept {
        if (map.table && map.cap) prism::rt::mem_set(map.table, 0, map.cap * sizeof(SpanMap<ByteSpan>::Entry));
        map.count = 0;
    }
    bool set(ByteSpan k, ByteSpan v) noexcept {
        ByteSpan* slot = map.upsert(k.ptr, k.len);
        if (!slot) return false;
        *slot = v;
        return true;
    }
    bool get(ByteSpan k, ByteSpan* out = nullptr) const noexcept {
        const ByteSpan* v = map.find(k.ptr, k.len);
        if (!v || !v->ptr) return false;
        if (out) *out = *v;
        return true;
    }
    bool copy_from(const StrMapSlab& o) noexcept {
        clear();
        for (size_t i = 0; i < o.map.cap; ++i) {
            const auto& e = o.map.table[i];
            if (e.used && e.val.ptr) {
                if (!set(ByteSpan{e.ptr, e.len}, e.val)) return false;
            }
        }
        return true;
    }
};

// Call-scope snapshot stored per AST Call node (allocated in CallScopeArena so pointers stay valid).
struct CallScopeEntry {
    StrSet safe;
    StrSet unsafe;
    StrSet yaml_aliases;
    StrMapSlab yaml_direct;
    StrSet comp_bound;
};

struct DefectFindingRec {
    uint32_t line;
    uint32_t file_index;
    uint8_t sev_rank;
    uint32_t scar_off, scar_len;
    uint32_t sev_off, sev_len;
    uint32_t detail_off, detail_len;
    uint32_t recipe_off, recipe_len;
    uint32_t snip_off, snip_len;
    uint32_t seq;
};

inline uint8_t sev_to_rank(ByteSpan sev) noexcept {
    if (span_eq_cstr(sev, "critical")) return 0;
    if (span_eq_cstr(sev, "high")) return 1;
    if (span_eq_cstr(sev, "medium")) return 2;
    if (span_eq_cstr(sev, "low")) return 3;
    return 9;
}

inline ByteSpan utf8_cp_truncate_140(ByteSpan s) noexcept {
    size_t p = 0, cp = 0;
    while (p < s.len && cp < 140u) {
        prism::ds::utf8_next(s.ptr, s.len, p);
        ++cp;
    }
    return ByteSpan{s.ptr, p};
}

// Compute Python slice `src[max(0, idx - back_cp) : idx + fwd_cp]` where `idx` is byte offset of first match.
inline bool src_find_window_contains_zip_ci(ByteSpan src, ByteSpan needle, bool* out_oom = nullptr) noexcept {
    if (needle.len == 0) {
        size_t fwd = 0, cp = 0;
        while (fwd < src.len && cp < 50u) { prism::ds::utf8_next(src.ptr, src.len, fwd); ++cp; }
        return span_contains_ci_ascii(ByteSpan{src.ptr, fwd}, "zip", out_oom);
    }
    if (needle.len > src.len) {
        return false; // Python str.find returns -1 -> slice src[0 : -1+50 = 49]
    }
    size_t idx = src.len;
    for (size_t i = 0; i + needle.len <= src.len; ++i) {
        if (src.ptr[i] == needle.ptr[0] && prism::rt::mem_cmp(src.ptr + i, needle.ptr, needle.len) == 0) {
            idx = i;
            break;
        }
    }
    if (idx == src.len) {
        // Python find() returned -1 -> src[max(0, -201) : 49]
        size_t fwd = 0, cp = 0;
        while (fwd < src.len && cp < 49u) { prism::ds::utf8_next(src.ptr, src.len, fwd); ++cp; }
        return span_contains_ci_ascii(ByteSpan{src.ptr, fwd}, "zip", out_oom);
    }
    size_t lo = idx;
    size_t back = 0;
    while (lo > 0 && back < 200u) {
        --lo;
        while (lo > 0 && (src.ptr[lo] & 0xC0u) == 0x80u) --lo;
        ++back;
    }
    size_t hi = idx;
    size_t fwd = 0;
    while (hi < src.len && fwd < 50u) {
        prism::ds::utf8_next(src.ptr, src.len, hi);
        ++fwd;
    }
    return span_contains_ci_ascii(ByteSpan{src.ptr + lo, hi - lo}, "zip", out_oom);
}

struct DefectFlow {
    const TapeView& tv;
    uint32_t file_index = 0;
    Buf<uint32_t> all_nodes;
    Buf<uint32_t> body_stmts;

    Buf<DefectFindingRec>& findings;
    Buf<uint8_t>& pool;

    // Prescan sets
    U32Set except_lines;
    U32Set except_helper_lines;
    StrSet safe_yaml_loaders;
    StrSet safe_yaml_loader_funcs;
    PairKeySet monkeypatched_yaml_attrs;
    StrSet yaml_module_aliases;
    StrMapSlab yaml_direct_load_funcs;
    StrSet safe_ruamel_vars;
    StrSet unsafe_ruamel_vars;
    bool has_ruamel_import = false;
    StrSet local_class_names;
    StrSet tarfile_vars;
    struct ClassBaseRec { ByteSpan name; Buf<uint32_t> bases; };
    ObjBuf<ClassBaseRec> class_bases;
    Buf<uint32_t> func_defs;
    Buf<uint32_t> module_assign_nodes;
    StrSet module_unsafe_names;
    StrSet module_func_def_names;
    StrSet module_rebound_yaml_names;
    bool has_any_module_wildcard_import = false;

    // Stdlib callbacks / sys.exc_info
    StrSet logging_mod_aliases;
    StrSet logging_handlers_aliases;
    StrMapSlab logging_handler_classes;
    StrSet socketserver_mod_aliases;
    StrSet http_pkg_aliases;
    StrSet http_server_aliases;
    StrSet wsgiref_pkg_aliases;
    StrSet wsgiref_simple_aliases;
    StrSet sys_mod_aliases;
    StrSet sys_exc_info_aliases;
    StrSet sys_exception_aliases;
    struct SrvSpec { ByteSpan mod; ByteSpan attr; uint8_t valid = 0; };
    SpanMap<SrvSpec> stdlib_server_classes;
    StrSet stdlib_cb_rebound_names;
    SpanMap<ByteSpan> stdlib_cb_bound_roles;
    StrSet stdlib_cb_mutated_attrs;
    bool has_module_wildcard_import = false;
    StrSet nullable_type_names;

    U32Set sys_guarded_bare_raise_lines;
    U32Set exact_tarfile_extract_ids;
    U32Set exact_tarfile_extractall_ids;
    U32Set pep706_filtered_extract_ids;
    StrSet rebound_top_level_names;
    U32Set unreachable_bare_raise_lines;

    // Per-call YAML scopes (stored by Call node_id when needs_yaml_flow)
    CallScopeEntry** call_scopes = nullptr;
    size_t call_scopes_len = 0;

    Buf<uint32_t> emit_candidates;
    bool use_emit_candidates = true;
    bool needs_bare_raise_flow = false;
    bool needs_tarfile_flow = false;
    bool needs_tarfile_check = false;
    bool needs_yaml_flow = false;
    bool can_hit_realpath = false;
    bool can_hit_zip_nul = false;
    bool dunder_tainted_cached = false;
    bool dunder_tainted_val = false;
    mutable bool oom = false;
    mutable bool depth_exceeded = false;
    bool oom_ok(bool ok) const noexcept {
        if (!ok) oom = true;
        return ok;
    }
    template <typename T>
    T* oom_ptr(T* p) const noexcept {
        if (!p) oom = true;
        return p;
    }

    // Slab pool for synthesized role keys
    struct Slab { Slab* next; size_t cap; size_t used; uint8_t data[1]; };
    Slab* role_slabs = nullptr;

    DefectFlow(const TapeView& view, uint32_t fi, Buf<DefectFindingRec>& out_f, Buf<uint8_t>& out_p) noexcept
        : tv(view), file_index(fi), findings(out_f), pool(out_p) {}

    ~DefectFlow() noexcept {
        if (call_scopes) {
            for (size_t i = 0; i < call_scopes_len; ++i) {
                if (call_scopes[i]) {
                    call_scopes[i]->~CallScopeEntry();
                    prism::rt::free_bytes(call_scopes[i]);
                }
            }
            prism::rt::free_bytes(call_scopes);
        }
        Slab* s = role_slabs;
        while (s) { Slab* nx = s->next; prism::rt::free_bytes(s); s = nx; }
    }

    ByteSpan intern_role(const char* a, ByteSpan b, const char* c = "") noexcept {
        size_t al = prism::rt::c_strlen(a), cl = prism::rt::c_strlen(c);
        size_t need = al + 1u + b.len + 1u + cl;
        if (!role_slabs || role_slabs->cap - role_slabs->used < need) {
            size_t cap = need > 4096u ? need : 4096u;
            Slab* ns = static_cast<Slab*>(prism::rt::alloc_bytes(sizeof(Slab) + cap));
            if (!ns) { oom = true; return ByteSpan{nullptr, 0}; }
            ns->next = role_slabs; ns->cap = cap; ns->used = 0; role_slabs = ns;
        }
        uint8_t* d = role_slabs->data + role_slabs->used;
        prism::rt::mem_copy(d, a, al); d[al] = '|';
        if (b.len) prism::rt::mem_copy(d + al + 1u, b.ptr, b.len);
        d[al + 1u + b.len] = '|';
        if (cl) prism::rt::mem_copy(d + al + 2u + b.len, c, cl);
        role_slabs->used += need;
        return ByteSpan{d, need};
    }

    bool guard_trusted(uint32_t disq_flag) const noexcept {
        return (tv.t->flags & disq_flag) == 0u;
    }

    bool add(const char* scar_type, const char* sev, uint32_t lineno, ByteSpan detail, const char* recipe_id) noexcept {
        DefectFindingRec rec{};
        rec.line = lineno;
        rec.file_index = file_index;
        rec.sev_rank = sev_to_rank(prism::ds::cspan(sev));
        if (!str_append_str_pool(pool, prism::ds::cspan(scar_type), &rec.scar_off, &rec.scar_len) ||
            !str_append_str_pool(pool, prism::ds::cspan(sev), &rec.sev_off, &rec.sev_len) ||
            !str_append_str_pool(pool, detail, &rec.detail_off, &rec.detail_len) ||
            !str_append_str_pool(pool, prism::ds::cspan(recipe_id), &rec.recipe_off, &rec.recipe_len)) {
            oom = true;
            return false;
        }
        ByteSpan snip = utf8_cp_truncate_140(tv.line_text(lineno));
        if (!str_append_str_pool(pool, snip, &rec.snip_off, &rec.snip_len) || !findings.push(rec)) {
            oom = true;
            return false;
        }
        return true;
    }

    bool add_cstr(const char* scar_type, const char* sev, uint32_t lineno, const char* detail, const char* recipe_id) noexcept {
        return add(scar_type, sev, lineno, prism::ds::cspan(detail), recipe_id);
    }

    bool is_attr_monkeypatched(ByteSpan recv, ByteSpan attr) const noexcept {
        bool m_oom = false;
        if (monkeypatched_yaml_attrs.contains(recv, attr, &m_oom)) return true;
        if (m_oom) { oom = true; return false; }
        if (monkeypatched_yaml_attrs.contains(ByteSpan{nullptr, 0}, attr, &m_oom)) return true;
        if (m_oom) oom = true;
        return false;
    }

    bool is_yaml_receiver(uint32_t expr, const StrSet& aliases) const noexcept {
        ByteSpan root = tv.attr_root_name(expr);
        if (root.len == 0 || local_class_names.contains(root)) return false;
        if (aliases.contains(root)) return true;
        if (tv.kind(expr) == PRISM_AST_ATTRIBUTE) {
            ByteSpan at = tv.name(expr);
            if (span_eq_cstr(at, "yaml") || span_eq_cstr(at, "cyaml")) return true;
        }
        return false;
    }

    bool is_safe_loader_value(
        uint32_t v,
        const StrSet& safe_names,
        bool allow_ext_suffix,
        const StrSet& yaml_aliases,
        bool allow_none_default = true,
        uint32_t depth = 0
    ) const noexcept {
        if (v == PRISM_NONE_U32 || depth > 64u) return false;
        uint8_t k = tv.kind(v);
        if (k == PRISM_AST_ATTRIBUTE) {
            uint32_t vv = tv.first_role(v, PRISM_ROLE_VALUE);
            ByteSpan recv = (vv != PRISM_NONE_U32 && tv.kind(vv) == PRISM_AST_NAME) ? tv.name(vv) : ByteSpan{nullptr, 0};
            ByteSpan root = tv.attr_root_name(vv);
            ByteSpan attr = tv.name(v);
            if (is_attr_monkeypatched(recv, attr) || (root.len > 0 && is_attr_monkeypatched(root, attr))) return false;
            if (root.len > 0 && local_class_names.contains(root)) return false;
            if (is_base_safe_yaml_loader(attr)) return is_yaml_receiver(vv, yaml_aliases);
            return allow_ext_suffix && ends_with_safe_or_base_loader(attr);
        }
        if (k == PRISM_AST_NAME) {
            ByteSpan id = tv.name(v);
            if (safe_names.contains(id)) return true;
            return allow_ext_suffix && !module_unsafe_names.contains(id) && ends_with_safe_or_base_loader(id);
        }
        if (k == PRISM_AST_IF_EXP) {
            return is_safe_loader_value(tv.first_role(v, PRISM_ROLE_BODY), safe_names, allow_ext_suffix, yaml_aliases, allow_none_default, depth + 1u) &&
                   is_safe_loader_value(tv.first_role(v, PRISM_ROLE_ORELSE), safe_names, allow_ext_suffix, yaml_aliases, allow_none_default, depth + 1u);
        }
        if (k == PRISM_AST_CALL && tv.is_name_eq(tv.first_role(v, PRISM_ROLE_FUNC), "getattr") &&
            tv.count_role(v, PRISM_ROLE_KEYWORDS) == 0u) {
            Buf<uint32_t> args;
            oom_ok(tv.role_children(v, PRISM_ROLE_ARGS, args));
            ByteSpan s1{};
            if ((args.len == 2u || args.len == 3u) && tv.is_const_str(args.data[1], &s1) &&
                is_yaml_receiver(args.data[0], yaml_aliases) &&
                !is_attr_monkeypatched(tv.attr_root_name(args.data[0]), s1) &&
                is_base_safe_yaml_loader(s1)) {
                if (args.len == 2u) return true;
                uint32_t def = args.data[2];
                if (allow_none_default && tv.is_const_none(def)) return true;
                return is_safe_loader_value(def, safe_names, allow_ext_suffix, yaml_aliases, allow_none_default, depth + 1u);
            }
        }
        return false;
    }

    bool always_returns_or_raises(const TapeView& tv, const Buf<uint32_t>& stmts, uint32_t depth = 0) const noexcept {
        if (depth > 256u) return false;
        Buf<uint32_t> b, o, f, hs;
        for (size_t i = 0; i < stmts.len; ++i) {
            uint32_t st = stmts.data[i];
            uint8_t k = tv.kind(st);
            if (k == PRISM_AST_RETURN || k == PRISM_AST_RAISE) return true;
            if (k == PRISM_AST_IF) {
                oom_ok(tv.role_children(st, PRISM_ROLE_BODY, b));
                oom_ok(tv.role_children(st, PRISM_ROLE_ORELSE, o));
                if (b.len > 0 && o.len > 0 && always_returns_or_raises(tv, b, depth + 1u) && always_returns_or_raises(tv, o, depth + 1u)) {
                    return true;
                }
            } else if (k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH) {
                oom_ok(tv.role_children(st, PRISM_ROLE_BODY, b));
                if (always_returns_or_raises(tv, b, depth + 1u)) return true;
            } else if (k == PRISM_AST_TRY) {
                // Trap 3 parity: ast.Try only!
                oom_ok(tv.role_children(st, PRISM_ROLE_FINALBODY, f));
                if (f.len > 0 && always_returns_or_raises(tv, f, depth + 1u)) return true;
                oom_ok(tv.role_children(st, PRISM_ROLE_BODY, b));
                oom_ok(tv.role_children(st, PRISM_ROLE_HANDLERS, hs));
                oom_ok(tv.role_children(st, PRISM_ROLE_ORELSE, o));
                bool all_h = hs.len > 0;
                for (size_t hi = 0; hi < hs.len && all_h; ++hi) {
                    Buf<uint32_t> hb; oom_ok(tv.role_children(hs.data[hi], PRISM_ROLE_BODY, hb));
                    if (!always_returns_or_raises(tv, hb, depth + 1u)) all_h = false;
                }
                if (b.len > 0 && always_returns_or_raises(tv, b, depth + 1u) && all_h &&
                    (o.len == 0 || always_returns_or_raises(tv, o, depth + 1u))) {
                    return true;
                }
            }
        }
        return false;
    }

    bool has_control_escape(const TapeView& tv, const Buf<uint32_t>& stmts) const noexcept {
        Buf<uint32_t> sub;
        if (!tv.iter_func_body_nodes(stmts, false, sub)) { oom = true; return true; }
        for (size_t i = 0; i < sub.len; ++i) {
            uint8_t k = tv.kind(sub.data[i]);
            if (k == PRISM_AST_RETURN || k == PRISM_AST_BREAK || k == PRISM_AST_CONTINUE) return true;
        }
        return false;
    }

    bool has_return_escape(const TapeView& tv, const Buf<uint32_t>& stmts) const noexcept {
        Buf<uint32_t> sub;
        if (!tv.iter_func_body_nodes(stmts, false, sub)) { oom = true; return true; }
        for (size_t i = 0; i < sub.len; ++i) {
            if (tv.kind(sub.data[i]) == PRISM_AST_RETURN) return true;
        }
        return false;
    }

    bool contains_yield_in_frame(const TapeView& tv, uint32_t fdef) const noexcept {
        Buf<uint32_t> stk;
        Buf<uint8_t> seen;
        if (!seen.resize_zero(tv.t->node_count)) { oom = true; return true; }
        tv.each_role(fdef, PRISM_ROLE_BODY, [&](uint32_t s) noexcept { oom_ok(stk.push(s)); });
        while (stk.len > 0) {
            uint32_t cur = stk.data[--stk.len];
            if (cur == PRISM_NONE_U32 || cur >= tv.t->node_count || seen.data[cur]) continue;
            seen.data[cur] = 1u;
            uint8_t k = tv.kind(cur);
            if (k == PRISM_AST_YIELD || k == PRISM_AST_YIELD_FROM) return true;
            if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF) {
                tv.each_role(cur, PRISM_ROLE_DECORATORS, [&](uint32_t d) noexcept { oom_ok(stk.push(d)); });
                uint32_t r = tv.first_role(cur, PRISM_ROLE_RETURNS);
                if (r != PRISM_NONE_U32) oom_ok(stk.push(r));
                uint32_t args = tv.func_args_node(cur);
                if (args != PRISM_NONE_U32) {
                    tv.each_role(args, PRISM_ROLE_DEFAULTS, [&](uint32_t d) noexcept { oom_ok(stk.push(d)); });
                    tv.each_role(args, PRISM_ROLE_KW_DEFAULTS, [&](uint32_t d) noexcept {
                        if (tv.kind(d) != PRISM_AST_NONE_SLOT) oom_ok(stk.push(d));
                    });
                    static const uint8_t kAR[5] = {
                        PRISM_ROLE_POSONLYARGS, PRISM_ROLE_ARG_ARGS, PRISM_ROLE_KWONLYARGS,
                        PRISM_ROLE_VARARG, PRISM_ROLE_KWARG
                    };
                    for (int ri = 0; ri < 5; ++ri) {
                        tv.each_role(args, kAR[ri], [&](uint32_t a) noexcept {
                            uint32_t an = tv.first_role(a, PRISM_ROLE_ANNOTATION);
                            if (an != PRISM_NONE_U32) oom_ok(stk.push(an));
                        });
                    }
                }
                continue;
            }
            if (k == PRISM_AST_CLASS_DEF) {
                tv.each_role(cur, PRISM_ROLE_DECORATORS, [&](uint32_t d) noexcept { oom_ok(stk.push(d)); });
                tv.each_role(cur, PRISM_ROLE_BASES, [&](uint32_t b) noexcept { oom_ok(stk.push(b)); });
                tv.each_role(cur, PRISM_ROLE_KEYWORDS, [&](uint32_t kw) noexcept { oom_ok(stk.push(tv.first_role(kw, PRISM_ROLE_VALUE))); });
                continue;
            }
            if (k == PRISM_AST_LAMBDA) {
                uint32_t args = tv.func_args_node(cur);
                if (args != PRISM_NONE_U32) {
                    tv.each_role(args, PRISM_ROLE_DEFAULTS, [&](uint32_t d) noexcept { oom_ok(stk.push(d)); });
                    tv.each_role(args, PRISM_ROLE_KW_DEFAULTS, [&](uint32_t d) noexcept {
                        if (tv.kind(d) != PRISM_AST_NONE_SLOT) oom_ok(stk.push(d));
                    });
                }
                continue;
            }
            tv.each_child(cur, [&](uint32_t ch, uint8_t) noexcept {
                uint8_t ck = tv.kind(ch);
                if (ck != PRISM_AST_IDENT_STR && ck != PRISM_AST_NONE_SLOT && ck != PRISM_AST_CMP_OP) oom_ok(stk.push(ch));
            });
        }
        return false;
    }

    bool always_raises(const TapeView& tv, const Buf<uint32_t>& stmts, uint32_t depth = 0) const noexcept {
        if (depth > 256u || has_return_escape(tv, stmts)) return false;
        Buf<uint32_t> b, o, f, hs;
        for (size_t i = 0; i < stmts.len; ++i) {
            uint32_t st = stmts.data[i];
            uint8_t k = tv.kind(st);
            if (k == PRISM_AST_RETURN || k == PRISM_AST_BREAK || k == PRISM_AST_CONTINUE) return false;
            if (k == PRISM_AST_RAISE && tv.first_role(st, PRISM_ROLE_EXC) != PRISM_NONE_U32) return true;
            if (k == PRISM_AST_IF) {
                oom_ok(tv.role_children(st, PRISM_ROLE_BODY, b));
                oom_ok(tv.role_children(st, PRISM_ROLE_ORELSE, o));
                if (b.len > 0 && o.len > 0 && always_raises(tv, b, depth + 1u) && always_raises(tv, o, depth + 1u)) return true;
            } else if (k == PRISM_AST_TRY) {
                // Trap 3 parity: ast.Try only!
                oom_ok(tv.role_children(st, PRISM_ROLE_FINALBODY, f));
                if (f.len > 0 && always_raises(tv, f, depth + 1u)) return true;
                oom_ok(tv.role_children(st, PRISM_ROLE_BODY, b));
                oom_ok(tv.role_children(st, PRISM_ROLE_HANDLERS, hs));
                oom_ok(tv.role_children(st, PRISM_ROLE_ORELSE, o));
                bool all_h = true;
                for (size_t hi = 0; hi < hs.len && all_h; ++hi) {
                    Buf<uint32_t> hb; oom_ok(tv.role_children(hs.data[hi], PRISM_ROLE_BODY, hb));
                    if (!always_raises(tv, hb, depth + 1u)) all_h = false;
                }
                if (b.len > 0 && always_raises(tv, b, depth + 1u) && all_h &&
                    (o.len == 0 || always_raises(tv, o, depth + 1u)) && !has_control_escape(tv, f)) {
                    return true;
                }
            }
        }
        return false;
    }

    bool collect_module_scope_stmts(const TapeView& tv, const Buf<uint32_t>& stmts, Buf<uint32_t>& out, uint32_t depth = 0) const noexcept {
        if (depth > 256u) return false;
        Buf<uint32_t> tmp;
        for (size_t i = 0; i < stmts.len; ++i) {
            uint32_t st = stmts.data[i];
            uint8_t k = tv.kind(st);
            if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) continue;
            if (!out.push(st)) return false;
            if (k == PRISM_AST_IF || k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH ||
                k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR || k == PRISM_AST_WHILE) {
                if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) || !collect_module_scope_stmts(tv, tmp, out, depth + 1u)) return false;
                if (!tv.role_children(st, PRISM_ROLE_ORELSE, tmp)) return false;
                if (tmp.len > 0 && !collect_module_scope_stmts(tv, tmp, out, depth + 1u)) return false;
            } else if (tv.is_try_node(st)) {
                if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) || !collect_module_scope_stmts(tv, tmp, out, depth + 1u)) return false;
                Buf<uint32_t> hs; oom_ok(tv.role_children(st, PRISM_ROLE_HANDLERS, hs));
                for (size_t hi = 0; hi < hs.len; ++hi) {
                    if (!tv.role_children(hs.data[hi], PRISM_ROLE_BODY, tmp) || !collect_module_scope_stmts(tv, tmp, out, depth + 1u)) return false;
                }
                if (!tv.role_children(st, PRISM_ROLE_ORELSE, tmp) || !collect_module_scope_stmts(tv, tmp, out, depth + 1u)) return false;
                if (!tv.role_children(st, PRISM_ROLE_FINALBODY, tmp) || !collect_module_scope_stmts(tv, tmp, out, depth + 1u)) return false;
            } else if (k == PRISM_AST_MATCH) {
                Buf<uint32_t> cs; oom_ok(tv.role_children(st, PRISM_ROLE_CASES, cs));
                for (size_t ci = 0; ci < cs.len; ++ci) {
                    if (!tv.role_children(cs.data[ci], PRISM_ROLE_BODY, tmp) || !collect_module_scope_stmts(tv, tmp, out, depth + 1u)) return false;
                }
            }
        }
        return true;
    }

    // Matches live uncommitted edit in prism/_defects_flow.py:224 (_collect_module_scope_classes)
    bool collect_module_scope_classes(const TapeView& tv, const Buf<uint32_t>& stmts, Buf<uint32_t>& out, uint32_t depth = 0) const noexcept {
        if (depth > 256u) return false;
        Buf<uint32_t> tmp;
        for (size_t i = 0; i < stmts.len; ++i) {
            uint32_t st = stmts.data[i];
            uint8_t k = tv.kind(st);
            if (k == PRISM_AST_CLASS_DEF) { if (!out.push(st)) return false; continue; }
            if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF) continue;
            if (k == PRISM_AST_IF || k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH ||
                k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR || k == PRISM_AST_WHILE) {
                if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) || !collect_module_scope_classes(tv, tmp, out, depth + 1u)) return false;
                if (!tv.role_children(st, PRISM_ROLE_ORELSE, tmp)) return false;
                if (tmp.len > 0 && !collect_module_scope_classes(tv, tmp, out, depth + 1u)) return false;
            } else if (tv.is_try_node(st)) {
                if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) || !collect_module_scope_classes(tv, tmp, out, depth + 1u)) return false;
                Buf<uint32_t> hs; oom_ok(tv.role_children(st, PRISM_ROLE_HANDLERS, hs));
                for (size_t hi = 0; hi < hs.len; ++hi) {
                    if (!tv.role_children(hs.data[hi], PRISM_ROLE_BODY, tmp) || !collect_module_scope_classes(tv, tmp, out, depth + 1u)) return false;
                }
                if (!tv.role_children(st, PRISM_ROLE_ORELSE, tmp) || !collect_module_scope_classes(tv, tmp, out, depth + 1u)) return false;
                if (!tv.role_children(st, PRISM_ROLE_FINALBODY, tmp) || !collect_module_scope_classes(tv, tmp, out, depth + 1u)) return false;
            } else if (k == PRISM_AST_MATCH) {
                Buf<uint32_t> cs; oom_ok(tv.role_children(st, PRISM_ROLE_CASES, cs));
                for (size_t ci = 0; ci < cs.len; ++ci) {
                    if (!tv.role_children(cs.data[ci], PRISM_ROLE_BODY, tmp) || !collect_module_scope_classes(tv, tmp, out, depth + 1u)) return false;
                }
            }
        }
        return true;
    }

    struct ClsStmtRec { uint32_t node; uint8_t direct; };
    bool collect_cls_body_stmts(const TapeView& tv, const Buf<uint32_t>& stmts, bool direct, Buf<ClsStmtRec>& out, uint32_t depth = 0) const noexcept {
        if (depth > 256u) return false;
        Buf<uint32_t> tmp;
        for (size_t i = 0; i < stmts.len; ++i) {
            uint32_t st = stmts.data[i];
            uint8_t k = tv.kind(st);
            if (!out.push(ClsStmtRec{st, static_cast<uint8_t>(direct ? 1 : 0)})) return false;
            if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) continue;
            if (k == PRISM_AST_IF || k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH ||
                k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR || k == PRISM_AST_WHILE) {
                if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) || !collect_cls_body_stmts(tv, tmp, false, out, depth + 1u)) return false;
                if (!tv.role_children(st, PRISM_ROLE_ORELSE, tmp)) return false;
                if (tmp.len > 0 && !collect_cls_body_stmts(tv, tmp, false, out, depth + 1u)) return false;
            } else if (tv.is_try_node(st)) {
                if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) || !collect_cls_body_stmts(tv, tmp, false, out, depth + 1u)) return false;
                Buf<uint32_t> hs; oom_ok(tv.role_children(st, PRISM_ROLE_HANDLERS, hs));
                for (size_t hi = 0; hi < hs.len; ++hi) {
                    if (!tv.role_children(hs.data[hi], PRISM_ROLE_BODY, tmp) || !collect_cls_body_stmts(tv, tmp, false, out, depth + 1u)) return false;
                }
                if (!tv.role_children(st, PRISM_ROLE_ORELSE, tmp) || !collect_cls_body_stmts(tv, tmp, false, out, depth + 1u)) return false;
                if (!tv.role_children(st, PRISM_ROLE_FINALBODY, tmp) || !collect_cls_body_stmts(tv, tmp, false, out, depth + 1u)) return false;
            } else if (k == PRISM_AST_MATCH) {
                Buf<uint32_t> cs; oom_ok(tv.role_children(st, PRISM_ROLE_CASES, cs));
                for (size_t ci = 0; ci < cs.len; ++ci) {
                    if (!tv.role_children(cs.data[ci], PRISM_ROLE_BODY, tmp) || !collect_cls_body_stmts(tv, tmp, false, out, depth + 1u)) return false;
                }
            }
        }
        return true;
    }

    bool collect_ast_facts() noexcept {
        Buf<uint8_t> vis;
        if (!tv.walk_bfs_safe(tv.t->root_node, all_nodes, vis)) return false;
        if (!tv.role_children(tv.t->root_node, PRISM_ROLE_BODY, body_stmts)) return false;

        U32Set bare_raise_lines;
        Buf<uint32_t> except_handlers;
        bool has_tarfile_imp = false, has_extract_call = false;
        bool has_yaml_imp = false, has_yaml_from_load = false, has_ruamel_ctor = false;
        bool has_yaml_dot_load = false, has_any_load_attr = false;
        bool has_nul_cmp = false, has_zip_imp = false, has_zip_str = false;
        bool has_os_or_path_imp = false, has_rp_or_res = false, has_imp_rp = false;
        bool has_ab_or_norm = false, has_imp_norm = false;

        for (size_t i = 0; i < all_nodes.len; ++i) {
            uint32_t nd = all_nodes.data[i];
            uint8_t k = tv.kind(nd);
            if (k == PRISM_AST_CALL) {
                uint32_t fn = tv.first_role(nd, PRISM_ROLE_FUNC);
                if (fn != PRISM_NONE_U32) {
                    if (tv.kind(fn) == PRISM_AST_ATTRIBUTE) {
                        ByteSpan attr = tv.name(fn);
                        if (is_emit_call_attr(attr)) oom_ok(emit_candidates.push(nd));
                        if (span_eq_cstr(attr, "extract") || span_eq_cstr(attr, "extractall")) {
                            has_extract_call = true;
                        } else if (span_eq_cstr(attr, "load") || span_eq_cstr(attr, "unsafe_load")) {
                            uint32_t rv = tv.first_role(fn, PRISM_ROLE_VALUE);
                            if (rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME) {
                                has_any_load_attr = true;
                                if (span_eq_cstr(tv.name(rv), "yaml")) has_yaml_dot_load = true;
                            }
                        } else if (span_eq_cstr(attr, "YAML")) {
                            has_ruamel_ctor = true;
                        } else if (span_eq_cstr(attr, "realpath") || span_eq_cstr(attr, "resolve")) {
                            has_rp_or_res = true;
                        } else if (span_eq_cstr(attr, "abspath") || span_eq_cstr(attr, "normpath")) {
                            has_ab_or_norm = true;
                        }
                    } else if (tv.kind(fn) == PRISM_AST_NAME && span_eq_cstr(tv.name(fn), "YAML")) {
                        has_ruamel_ctor = true;
                    }
                }
            } else if (k == PRISM_AST_IF || k == PRISM_AST_TRY || k == PRISM_AST_FOR || k == PRISM_AST_ASSERT) {
                oom_ok(emit_candidates.push(nd));
            } else if (k == PRISM_AST_COMPARE) {
                if (tv.count_role(nd, PRISM_ROLE_OPS) == 1u && tv.count_role(nd, PRISM_ROLE_COMPARATORS) == 1u) {
                    uint32_t op = tv.extra(tv.first_role(nd, PRISM_ROLE_OPS));
                    if (op == PRISM_CMPOP_IN || op == PRISM_CMPOP_NOTIN) {
                        uint32_t comp = tv.first_role(nd, PRISM_ROLE_COMPARATORS);
                        ByteSpan cs{};
                        if (tv.is_const_str(comp, &cs) && prism::ds::utf8_codepoint_len(cs.ptr, cs.len) >= 2u) {
                            oom_ok(emit_candidates.push(nd));
                        }
                        uint32_t left = tv.first_role(nd, PRISM_ROLE_LEFT);
                        ByteSpan ls{};
                        if (tv.is_const_str(left, &ls) && ls.len == 1u && ls.ptr[0] == 0u) {
                            has_nul_cmp = true;
                        }
                    }
                }
            } else if (k == PRISM_AST_RAISE) {
                if (tv.first_role(nd, PRISM_ROLE_EXC) == PRISM_NONE_U32) {
                    oom_ok(bare_raise_lines.insert(tv.line(nd)));
                    oom_ok(emit_candidates.push(nd));
                }
            } else if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF) {
                oom_ok(func_defs.push(nd));
            } else if (k == PRISM_AST_EXCEPT_HANDLER) {
                oom_ok(except_handlers.push(nd));
            } else if (k == PRISM_AST_CONSTANT) {
                ByteSpan sv{};
                if (tv.is_const_str(nd, &sv) && sv.ends_with("ZipFile", 7)) has_zip_str = true;
            } else if (k == PRISM_AST_IMPORT) {
                tv.each_role(nd, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                    ByteSpan an = tv.name(al);
                    if (span_eq_cstr(an, "tarfile")) has_tarfile_imp = true;
                    else if (span_eq_cstr(an, "zipfile")) has_zip_imp = true;
                    else if (span_eq_cstr(an, "os") || span_eq_cstr(an, "os.path") ||
                             span_eq_cstr(an, "posixpath") || span_eq_cstr(an, "ntpath")) has_os_or_path_imp = true;
                    else if (span_eq_cstr(an, "yaml") || an.starts_with("yaml.", 5) || an.starts_with("ruamel.", 7)) {
                        has_yaml_imp = true;
                        if (span_eq_cstr(an, "ruamel.yaml") || an.starts_with("ruamel.yaml.", 12)) has_ruamel_import = true;
                    }
                });
            } else if (k == PRISM_AST_IMPORT_FROM) {
                if (tv.importfrom_has_star(nd)) has_any_module_wildcard_import = true;
                if (tv.extra(nd) == 0) {
                    ByteSpan mod = tv.name(nd);
                    if (span_eq_cstr(mod, "tarfile")) has_tarfile_imp = true;
                    else if (span_eq_cstr(mod, "zipfile")) has_zip_imp = true;
                    else if (span_eq_cstr(mod, "os")) {
                        tv.each_role(nd, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                            if (span_eq_cstr(tv.name(al), "path")) has_os_or_path_imp = true;
                        });
                    } else if (span_eq_cstr(mod, "os.path") || span_eq_cstr(mod, "posixpath") || span_eq_cstr(mod, "ntpath")) {
                        has_os_or_path_imp = true;
                        tv.each_role(nd, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                            ByteSpan an = tv.name(al);
                            if (span_eq_cstr(an, "realpath")) has_imp_rp = true;
                            else if (span_eq_cstr(an, "abspath") || span_eq_cstr(an, "normpath")) has_imp_norm = true;
                        });
                    } else if (mod.len > 0 && (span_eq_cstr(mod, "yaml") || span_eq_cstr(mod, "ruamel") ||
                                               span_eq_cstr(mod, "ruamel.yaml") || mod.starts_with("yaml.", 5) ||
                                               mod.starts_with("ruamel.", 7))) {
                        has_yaml_imp = true;
                        if (span_eq_cstr(mod, "ruamel.yaml") || mod.starts_with("ruamel.yaml.", 12)) has_ruamel_import = true;
                        if (span_eq_cstr(mod, "yaml") || span_eq_cstr(mod, "ruamel.yaml")) {
                            tv.each_role(nd, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                                ByteSpan an = tv.name(al);
                                if (span_eq_cstr(an, "load") || span_eq_cstr(an, "unsafe_load") || span_eq_cstr(an, "*")) {
                                    has_yaml_from_load = true;
                                }
                            });
                        }
                    }
                }
            }
        }

        if (!bare_raise_lines.empty()) {
            for (size_t hi = 0; hi < except_handlers.len; ++hi) {
                Buf<uint32_t> subs; Buf<uint8_t> hv;
                oom_ok(tv.walk_bfs_safe(except_handlers.data[hi], subs, hv));
                for (size_t si = 0; si < subs.len; ++si) {
                    uint32_t ln = tv.line(subs.data[si]);
                    if (ln > 0) oom_ok(except_lines.insert(ln));
                }
            }
            bool any_outside = false;
            for (size_t i = 0; i < all_nodes.len; ++i) {
                uint32_t nd = all_nodes.data[i];
                if (tv.kind(nd) == PRISM_AST_RAISE && tv.first_role(nd, PRISM_ROLE_EXC) == PRISM_NONE_U32) {
                    if (!except_lines.contains(tv.line(nd))) { any_outside = true; break; }
                }
            }
            needs_bare_raise_flow = any_outside;
        }
        needs_tarfile_flow = has_tarfile_imp && has_extract_call;
        needs_tarfile_check = has_extract_call;
        needs_yaml_flow = has_yaml_dot_load || has_yaml_from_load || ((has_yaml_imp || has_ruamel_ctor) && has_any_load_attr);
        can_hit_realpath = has_os_or_path_imp && (has_rp_or_res || has_imp_rp) && (has_ab_or_norm || has_imp_norm);
        can_hit_zip_nul = has_nul_cmp && (has_zip_imp || has_zip_str);
        use_emit_candidates = !has_yaml_from_load;
        return !oom;
    }

    bool collect_detailed_ast_facts() noexcept {
        for (size_t i = 0; i < all_nodes.len; ++i) {
            uint32_t nd = all_nodes.data[i];
            uint8_t k = tv.kind(nd);
            if (k == PRISM_AST_EXCEPT_HANDLER) {
                if (tv.name(nd).len > 0) oom_ok(module_unsafe_names.insert(tv.name(nd)));
            } else if (k == PRISM_AST_CLASS_DEF) {
                oom_ok(local_class_names.insert(tv.name(nd)));
            } else if (k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH) {
                tv.each_role(nd, PRISM_ROLE_ITEMS, [&](uint32_t wi) noexcept {
                    uint32_t ov = tv.first_role(wi, PRISM_ROLE_OPTIONAL_VARS);
                    if (ov == PRISM_NONE_U32) return;
                    if (tv.kind(ov) == PRISM_AST_NAME && is_tarfile_open_call_simple(tv, tv.first_role(wi, PRISM_ROLE_CONTEXT_EXPR))) {
                        oom_ok(tarfile_vars.insert(tv.name(ov)));
                    } else {
                        oom_ok(tv.collect_store_or_del_names(ov, false, false, module_unsafe_names));
                    }
                });
            } else if (k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR || k == PRISM_AST_AUG_ASSIGN || k == PRISM_AST_NAMED_EXPR) {
                oom_ok(tv.collect_store_or_del_names(tv.first_role(nd, PRISM_ROLE_TARGET), false, false, module_unsafe_names));
            } else if (k == PRISM_AST_MATCH_AS || k == PRISM_AST_MATCH_STAR || k == PRISM_AST_MATCH_MAPPING) {
                if (tv.name(nd).len > 0) oom_ok(module_unsafe_names.insert(tv.name(nd)));
            } else if (k == PRISM_AST_ASSIGN) {
                tv.each_role(nd, PRISM_ROLE_TARGETS, [&](uint32_t tgt) noexcept {
                    if (tv.kind(tgt) == PRISM_AST_ATTRIBUTE) {
                        uint32_t vv = tv.first_role(tgt, PRISM_ROLE_VALUE);
                        ByteSpan recv = (vv != PRISM_NONE_U32 && tv.kind(vv) == PRISM_AST_NAME) ? tv.name(vv) : ByteSpan{nullptr, 0};
                        oom_ok(monkeypatched_yaml_attrs.insert(recv, tv.name(tgt)));
                    }
                });
                uint32_t val = tv.first_role(nd, PRISM_ROLE_VALUE);
                uint8_t rs = ruamel_yaml_ctor_safety(tv, val, has_ruamel_import);
                if (rs != 0) {
                    tv.each_role(nd, PRISM_ROLE_TARGETS, [&](uint32_t tgt) noexcept {
                        if (tv.kind(tgt) == PRISM_AST_NAME) {
                            if (rs == 1) oom_ok(safe_ruamel_vars.insert(tv.name(tgt)));
                            else oom_ok(unsafe_ruamel_vars.insert(tv.name(tgt)));
                        }
                    });
                }
                if (is_tarfile_open_call_simple(tv, val)) {
                    tv.each_role(nd, PRISM_ROLE_TARGETS, [&](uint32_t tgt) noexcept {
                        if (tv.kind(tgt) == PRISM_AST_NAME) oom_ok(tarfile_vars.insert(tv.name(tgt)));
                    });
                }
            } else if (k == PRISM_AST_ANN_ASSIGN) {
                uint32_t tgt = tv.first_role(nd, PRISM_ROLE_TARGET);
                uint32_t val = tv.first_role(nd, PRISM_ROLE_VALUE);
                if (tgt != PRISM_NONE_U32 && tv.kind(tgt) == PRISM_AST_ATTRIBUTE) {
                    uint32_t vv = tv.first_role(tgt, PRISM_ROLE_VALUE);
                    ByteSpan recv = (vv != PRISM_NONE_U32 && tv.kind(vv) == PRISM_AST_NAME) ? tv.name(vv) : ByteSpan{nullptr, 0};
                    oom_ok(monkeypatched_yaml_attrs.insert(recv, tv.name(tgt)));
                }
                uint8_t rs = ruamel_yaml_ctor_safety(tv, val, has_ruamel_import);
                if (rs != 0 && tgt != PRISM_NONE_U32 && tv.kind(tgt) == PRISM_AST_NAME) {
                    if (rs == 1) oom_ok(safe_ruamel_vars.insert(tv.name(tgt)));
                    else oom_ok(unsafe_ruamel_vars.insert(tv.name(tgt)));
                }
            } else if (k == PRISM_AST_CALL && tv.is_name_eq(tv.first_role(nd, PRISM_ROLE_FUNC), "setattr")) {
                Buf<uint32_t> args; oom_ok(tv.role_children(nd, PRISM_ROLE_ARGS, args));
                ByteSpan s1{};
                if (args.len >= 2u && tv.is_const_str(args.data[1], &s1)) {
                    ByteSpan recv = tv.kind(args.data[0]) == PRISM_AST_NAME ? tv.name(args.data[0]) : ByteSpan{nullptr, 0};
                    oom_ok(monkeypatched_yaml_attrs.insert(recv, s1));
                }
            }
        }
        safe_ruamel_vars.sub_all(unsafe_ruamel_vars);
        Buf<uint32_t> mclasses;
        if (!collect_module_scope_classes(tv, body_stmts, mclasses)) return false;
        for (size_t i = 0; i < mclasses.len; ++i) {
            uint32_t cls = mclasses.data[i];
            if (tv.count_role(cls, PRISM_ROLE_BASES) > 0 &&
                tv.count_role(cls, PRISM_ROLE_DECORATORS) == 0 &&
                tv.count_role(cls, PRISM_ROLE_KEYWORDS) == 0) {
                ClassBaseRec rec;
                rec.name = tv.name(cls);
                oom_ok(tv.role_children(cls, PRISM_ROLE_BASES, rec.bases));
                if (!class_bases.push_move(rec)) return false;
            } else {
                oom_ok(module_unsafe_names.insert(tv.name(cls)));
            }
        }
        return !oom;
    }

    bool collect_module_yaml_imports() noexcept {
        StrSet explicit_pyyaml;
        Buf<uint32_t> mod_stmts;
        if (!collect_module_scope_stmts(tv, body_stmts, mod_stmts)) return false;
        for (size_t i = 0; i < mod_stmts.len; ++i) {
            uint32_t mst = mod_stmts.data[i];
            uint8_t k = tv.kind(mst);
            if (k == PRISM_AST_ASSIGN || k == PRISM_AST_ANN_ASSIGN) {
                oom_ok(module_assign_nodes.push(mst));
            } else if (k == PRISM_AST_IMPORT_FROM) {
                uint32_t lvl = tv.extra(mst);
                ByteSpan mod = tv.name(mst);
                if (lvl == 0 && span_eq_cstr(mod, "yaml")) {
                    tv.each_role(mst, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        ByteSpan an = tv.name(al);
                        if (span_eq_cstr(an, "*")) {
                            oom_ok(yaml_direct_load_funcs.set(prism::ds::cspan("load"), prism::ds::cspan("load")));
                            oom_ok(yaml_direct_load_funcs.set(prism::ds::cspan("unsafe_load"), prism::ds::cspan("unsafe_load")));
                            return;
                        }
                        ByteSpan b = TapeView::alias_bound_name(an, tv.aux(al), false);
                        if (is_base_safe_yaml_loader(an)) oom_ok(safe_yaml_loaders.insert(b));
                        else oom_ok(module_unsafe_names.insert(b));
                        if (span_eq_cstr(an, "load") || span_eq_cstr(an, "unsafe_load")) {
                            oom_ok(yaml_direct_load_funcs.set(b, an));
                        }
                    });
                } else if (lvl == 0 && span_eq_cstr(mod, "ruamel.yaml")) {
                    tv.each_role(mst, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        ByteSpan an = tv.name(al);
                        if (span_eq_cstr(an, "*")) {
                            oom_ok(yaml_direct_load_funcs.set(prism::ds::cspan("load"), prism::ds::cspan("load")));
                            oom_ok(yaml_direct_load_funcs.set(prism::ds::cspan("unsafe_load"), prism::ds::cspan("unsafe_load")));
                            return;
                        }
                        ByteSpan b = TapeView::alias_bound_name(an, tv.aux(al), false);
                        oom_ok(module_unsafe_names.insert(b));
                        if (span_eq_cstr(an, "load") || span_eq_cstr(an, "unsafe_load")) {
                            oom_ok(yaml_direct_load_funcs.set(b, an));
                        }
                    });
                } else if (lvl == 0 && span_eq_cstr(mod, "ruamel")) {
                    tv.each_role(mst, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        ByteSpan an = tv.name(al);
                        ByteSpan b = TapeView::alias_bound_name(an, tv.aux(al), false);
                        oom_ok(module_unsafe_names.insert(b));
                        if (span_eq_cstr(an, "yaml")) oom_ok(explicit_pyyaml.insert(b));
                    });
                } else {
                    tv.each_role(mst, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        ByteSpan an = tv.name(al);
                        ByteSpan b = TapeView::alias_bound_name(an, tv.aux(al), false);
                        if (ends_with_safe_or_base_loader(an)) oom_ok(safe_yaml_loaders.insert(b));
                        else oom_ok(module_unsafe_names.insert(b));
                    });
                }
            } else if (k == PRISM_AST_IMPORT) {
                tv.each_role(mst, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                    ByteSpan an = tv.name(al);
                    ByteSpan aas = tv.aux(al);
                    ByteSpan b = TapeView::alias_bound_name(an, aas, true);
                    oom_ok(module_unsafe_names.insert(b));
                    if (span_eq_cstr(an, "yaml") || (span_eq_cstr(an, "ruamel.yaml") && aas.len > 0)) {
                        oom_ok(explicit_pyyaml.insert(b));
                    }
                });
            }
        }

        for (size_t fi = 0; fi < func_defs.len; ++fi) {
            Buf<uint32_t> fb, fsubs;
            oom_ok(tv.role_children(func_defs.data[fi], PRISM_ROLE_BODY, fb));
            oom_ok(tv.iter_func_body_nodes(fb, false, fsubs));
            StrSet fg, fpy;
            StrMapSlab fdir;
            for (size_t si = 0; si < fsubs.len; ++si) {
                uint32_t s = fsubs.data[si];
                uint8_t k = tv.kind(s);
                if (k == PRISM_AST_GLOBAL) {
                    tv.each_role(s, PRISM_ROLE_NAMES, [&](uint32_t idn) noexcept { oom_ok(fg.insert(tv.name(idn))); });
                } else if (k == PRISM_AST_IMPORT) {
                    tv.each_role(s, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        ByteSpan an = tv.name(al); ByteSpan aas = tv.aux(al);
                        if (span_eq_cstr(an, "yaml") || (span_eq_cstr(an, "ruamel.yaml") && aas.len > 0)) {
                            oom_ok(fpy.insert(TapeView::alias_bound_name(an, aas, true)));
                        }
                    });
                } else if (k == PRISM_AST_IMPORT_FROM && tv.extra(s) == 0) {
                    ByteSpan mod = tv.name(s);
                    if (span_eq_cstr(mod, "ruamel")) {
                        tv.each_role(s, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                            if (span_eq_cstr(tv.name(al), "yaml")) oom_ok(fpy.insert(TapeView::alias_bound_name(tv.name(al), tv.aux(al), false)));
                        });
                    } else if (span_eq_cstr(mod, "yaml") || span_eq_cstr(mod, "ruamel.yaml")) {
                        tv.each_role(s, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                            ByteSpan an = tv.name(al);
                            if (span_eq_cstr(an, "load") || span_eq_cstr(an, "unsafe_load")) {
                                oom_ok(fdir.set(TapeView::alias_bound_name(an, tv.aux(al), false), an));
                            }
                        });
                    }
                }
            }
            fg.for_each([&](ByteSpan nm) noexcept {
                if (fpy.contains(nm)) oom_ok(explicit_pyyaml.insert(nm));
                ByteSpan dk;
                if (fdir.get(nm, &dk)) oom_ok(yaml_direct_load_funcs.set(nm, dk));
            });
        }

        for (size_t i = 0; i < mod_stmts.len; ++i) {
            uint32_t mst = mod_stmts.data[i];
            uint8_t k = tv.kind(mst);
            if (k == PRISM_AST_ASSIGN) {
                tv.each_role(mst, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept {
                    oom_ok(tv.collect_store_or_del_names(t, false, false, module_rebound_yaml_names));
                });
            } else if (k == PRISM_AST_ANN_ASSIGN || k == PRISM_AST_AUG_ASSIGN || k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR) {
                oom_ok(tv.collect_store_or_del_names(tv.first_role(mst, PRISM_ROLE_TARGET), false, false, module_rebound_yaml_names));
            } else if (k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH) {
                tv.each_role(mst, PRISM_ROLE_ITEMS, [&](uint32_t wi) noexcept {
                    uint32_t ov = tv.first_role(wi, PRISM_ROLE_OPTIONAL_VARS);
                    if (ov != PRISM_NONE_U32) oom_ok(tv.collect_store_or_del_names(ov, false, false, module_rebound_yaml_names));
                });
            } else if (tv.is_try_node(mst)) {
                tv.each_role(mst, PRISM_ROLE_HANDLERS, [&](uint32_t h) noexcept {
                    if (tv.name(h).len > 0) oom_ok(module_rebound_yaml_names.insert(tv.name(h)));
                });
            }
        }
        for (size_t i = 0; i < body_stmts.len; ++i) {
            uint32_t st = body_stmts.data[i];
            uint8_t k = tv.kind(st);
            if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) {
                oom_ok(module_rebound_yaml_names.insert(tv.name(st)));
            }
        }
        for (size_t fi = 0; fi < func_defs.len; ++fi) {
            Buf<uint32_t> fb, fsubs;
            oom_ok(tv.role_children(func_defs.data[fi], PRISM_ROLE_BODY, fb));
            oom_ok(tv.iter_func_body_nodes(fb, false, fsubs));
            for (size_t si = 0; si < fsubs.len; ++si) {
                if (tv.kind(fsubs.data[si]) == PRISM_AST_GLOBAL) {
                    tv.each_role(fsubs.data[si], PRISM_ROLE_NAMES, [&](uint32_t idn) noexcept {
                        oom_ok(module_rebound_yaml_names.insert(tv.name(idn)));
                    });
                }
            }
        }
        for (size_t i = 0; i < mod_stmts.len; ++i) {
            Buf<uint32_t> ns; Buf<uint8_t> vis;
            oom_ok(tv.walk_bfs_safe(mod_stmts.data[i], ns, vis));
            for (size_t j = 0; j < ns.len; ++j) {
                uint32_t inn = ns.data[j];
                uint8_t ik = tv.kind(inn);
                if (ik == PRISM_AST_NAMED_EXPR) {
                    uint32_t nt = tv.first_role(inn, PRISM_ROLE_TARGET);
                    if (nt != PRISM_NONE_U32 && tv.kind(nt) == PRISM_AST_NAME) oom_ok(module_rebound_yaml_names.insert(tv.name(nt)));
                } else if (ik == PRISM_AST_MATCH_AS || ik == PRISM_AST_MATCH_STAR || ik == PRISM_AST_MATCH_MAPPING) {
                    if (tv.name(inn).len > 0) oom_ok(module_rebound_yaml_names.insert(tv.name(inn)));
                }
            }
        }

        bool has_any_yaml = has_ruamel_import || !explicit_pyyaml.empty();
        for (size_t i = 0; i < all_nodes.len; ++i) {
            uint32_t n = all_nodes.data[i];
            uint8_t k = tv.kind(n);
            if (k == PRISM_AST_IMPORT) {
                tv.each_role(n, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                    ByteSpan an = tv.name(al);
                    if (span_eq_cstr(an, "yaml") || an.starts_with("yaml.", 5) || an.starts_with("ruamel.", 7)) has_any_yaml = true;
                });
            } else if (k == PRISM_AST_IMPORT_FROM) {
                if (tv.importfrom_has_star(n)) has_any_module_wildcard_import = true;
                if (tv.extra(n) == 0) {
                    ByteSpan m = tv.name(n);
                    if (span_eq_cstr(m, "yaml") || span_eq_cstr(m, "ruamel") || span_eq_cstr(m, "ruamel.yaml") ||
                        m.starts_with("yaml.", 5) || m.starts_with("ruamel.", 7)) has_any_yaml = true;
                }
            }
        }

        StrSet mod_uncond_non_pyyaml;
        if (!has_any_module_wildcard_import) {
            for (size_t i = 0; i < body_stmts.len; ++i) {
                uint32_t st = body_stmts.data[i];
                uint8_t k = tv.kind(st);
                if (k == PRISM_AST_IMPORT_FROM && is_non_pyyaml_import_from(tv, st)) {
                    tv.each_role(st, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        ByteSpan b = TapeView::alias_bound_name(tv.name(al), tv.aux(al), false);
                        if (!module_rebound_yaml_names.contains(b)) oom_ok(mod_uncond_non_pyyaml.insert(b));
                    });
                } else if (k == PRISM_AST_IMPORT) {
                    tv.each_role(st, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        ByteSpan an = tv.name(al);
                        if (!span_eq_cstr(an, "yaml") && !an.starts_with("yaml.", 5) && !an.starts_with("ruamel.", 7)) {
                            ByteSpan b = TapeView::alias_bound_name(an, tv.aux(al), true);
                            if (!module_rebound_yaml_names.contains(b)) oom_ok(mod_uncond_non_pyyaml.insert(b));
                        }
                    });
                }
            }
        }

        bool yaml_top_ctor_safe = is_sole_non_pyyaml_ctor_binding(has_any_yaml, mod_uncond_non_pyyaml, mod_stmts);
        oom_ok(yaml_module_aliases.copy_from(explicit_pyyaml));
        if (!mod_uncond_non_pyyaml.contains_cstr("yaml") && !yaml_top_ctor_safe) {
            oom_ok(yaml_module_aliases.insert_cstr("yaml"));
        }
        return !oom;
    }

    bool is_sole_non_pyyaml_ctor_binding(bool has_any_yaml, const StrSet& mod_uncond, const Buf<uint32_t>& mod_stmts) const noexcept {
        if (has_any_yaml || has_any_module_wildcard_import ||
            monkeypatched_yaml_attrs.contains(prism::ds::cspan("yaml"), prism::ds::cspan("load")) ||
            monkeypatched_yaml_attrs.contains(ByteSpan{nullptr, 0}, prism::ds::cspan("load"))) {
            return false;
        }
        uint32_t sole_node = PRISM_NONE_U32;
        uint32_t count = 0;
        for (size_t i = 0; i < body_stmts.len; ++i) {
            uint32_t st = body_stmts.data[i];
            uint8_t k = tv.kind(st);
            bool match = false;
            if (k == PRISM_AST_ASSIGN && tv.count_role(st, PRISM_ROLE_TARGETS) == 1u) {
                uint32_t t0 = tv.first_role(st, PRISM_ROLE_TARGETS);
                uint32_t val = tv.first_role(st, PRISM_ROLE_VALUE);
                if (tv.is_name_eq(t0, "yaml") && val != PRISM_NONE_U32 && tv.kind(val) == PRISM_AST_CALL) {
                    uint32_t fn = tv.first_role(val, PRISM_ROLE_FUNC);
                    if (fn != PRISM_NONE_U32 && tv.kind(fn) == PRISM_AST_NAME && mod_uncond.contains(tv.name(fn))) match = true;
                }
            } else if (k == PRISM_AST_ANN_ASSIGN) {
                uint32_t tg = tv.first_role(st, PRISM_ROLE_TARGET);
                uint32_t val = tv.first_role(st, PRISM_ROLE_VALUE);
                if (tv.is_name_eq(tg, "yaml") && val != PRISM_NONE_U32 && tv.kind(val) == PRISM_AST_CALL) {
                    uint32_t fn = tv.first_role(val, PRISM_ROLE_FUNC);
                    if (fn != PRISM_NONE_U32 && tv.kind(fn) == PRISM_AST_NAME && mod_uncond.contains(tv.name(fn))) match = true;
                }
            }
            if (match) { sole_node = st; ++count; }
        }
        if (count != 1u) return false;
        for (size_t i = 0; i < mod_stmts.len; ++i) {
            uint32_t mst = mod_stmts.data[i];
            if (mst == sole_node) continue;
            Buf<uint32_t> ns; Buf<uint8_t> vis;
            oom_ok(tv.walk_bfs_safe(mst, ns, vis));
            for (size_t j = 0; j < ns.len; ++j) {
                uint32_t inn = ns.data[j];
                uint8_t ik = tv.kind(inn);
                if (ik == PRISM_AST_NAME && span_eq_cstr(tv.name(inn), "yaml") && (tv.has_ctx_store(inn) || tv.has_ctx_del(inn))) return false;
                if (ik == PRISM_AST_IMPORT) {
                    bool bad = false;
                    tv.each_role(inn, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        if (span_eq_cstr(TapeView::alias_bound_name(tv.name(al), tv.aux(al), true), "yaml")) bad = true;
                    });
                    if (bad) return false;
                } else if (ik == PRISM_AST_IMPORT_FROM) {
                    bool bad = false;
                    tv.each_role(inn, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        if (span_eq_cstr(TapeView::alias_bound_name(tv.name(al), tv.aux(al), false), "yaml")) bad = true;
                    });
                    if (bad) return false;
                } else if ((ik == PRISM_AST_EXCEPT_HANDLER || ik == PRISM_AST_MATCH_AS ||
                            ik == PRISM_AST_MATCH_STAR || ik == PRISM_AST_MATCH_MAPPING) &&
                           span_eq_cstr(tv.name(inn), "yaml")) {
                    return false;
                }
            }
        }
        for (size_t i = 0; i < body_stmts.len; ++i) {
            uint32_t st = body_stmts.data[i];
            uint8_t k = tv.kind(st);
            if ((k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) &&
                span_eq_cstr(tv.name(st), "yaml")) return false;
        }
        for (size_t fi = 0; fi < func_defs.len; ++fi) {
            uint32_t fd = func_defs.data[fi];
            StrSet ps; oom_ok(tv.collect_fn_params(fd, ps));
            if (ps.contains_cstr("yaml")) return false;
            Buf<uint32_t> fb, fsubs;
            oom_ok(tv.role_children(fd, PRISM_ROLE_BODY, fb));
            oom_ok(tv.iter_func_body_nodes(fb, false, fsubs));
            for (size_t si = 0; si < fsubs.len; ++si) {
                uint32_t s = fsubs.data[si];
                if (tv.kind(s) == PRISM_AST_GLOBAL) {
                    bool bad = false;
                    tv.each_role(s, PRISM_ROLE_NAMES, [&](uint32_t idn) noexcept {
                        if (span_eq_cstr(tv.name(idn), "yaml")) bad = true;
                    });
                    if (bad) return false;
                } else if (tv.kind(s) == PRISM_AST_NAME && span_eq_cstr(tv.name(s), "yaml") &&
                           (tv.has_ctx_store(s) || tv.has_ctx_del(s))) {
                    return false;
                }
            }
        }
        return true;
    }

    bool analyze_func_local_loaders(
        uint32_t fdef,
        const StrSet& enclosing_safe,
        const StrSet& enclosing_unsafe,
        const StrSet& yaml_aliases,
        StrSet& out_local_safe,
        StrSet& out_tainted,
        Buf<uint32_t>& out_returns
    ) const noexcept {
        StrSet unsafe_locals, local_imp_safe;
        oom_ok(unsafe_locals.copy_from(enclosing_unsafe));
        oom_ok(tv.collect_fn_params(fdef, unsafe_locals));
        struct SimpleAssign { Buf<ByteSpan> names; uint32_t val; };
        ObjBuf<SimpleAssign> assigns;
        Buf<uint32_t> fb, subs;
        oom_ok(tv.role_children(fdef, PRISM_ROLE_BODY, fb));
        oom_ok(tv.iter_func_body_nodes(fb, true, subs));
        out_returns.clear();
        for (size_t si = 0; si < subs.len; ++si) {
            uint32_t sub = subs.data[si];
            uint8_t k = tv.kind(sub);
            if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF) {
                oom_ok(unsafe_locals.insert(tv.name(sub)));
            } else if (k == PRISM_AST_CLASS_DEF) {
                bool all_safe = tv.count_role(sub, PRISM_ROLE_BASES) > 0 &&
                                tv.count_role(sub, PRISM_ROLE_DECORATORS) == 0 &&
                                tv.count_role(sub, PRISM_ROLE_KEYWORDS) == 0;
                if (all_safe) {
                    StrSet enc_minus;
                    oom_ok(enc_minus.copy_from(enclosing_safe));
                    enc_minus.sub_all(unsafe_locals);
                    tv.each_role(sub, PRISM_ROLE_BASES, [&](uint32_t b) noexcept {
                        if (all_safe && !is_safe_loader_value(b, enc_minus, false, yaml_aliases, false)) all_safe = false;
                    });
                }
                if (all_safe) oom_ok(local_imp_safe.insert(tv.name(sub)));
                else oom_ok(unsafe_locals.insert(tv.name(sub)));
            } else if (k == PRISM_AST_RETURN) {
                oom_ok(out_returns.push(sub));
            } else if (k == PRISM_AST_ASSIGN) {
                bool all_nm = true;
                tv.each_role(sub, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept {
                    if (tv.kind(t) != PRISM_AST_NAME) all_nm = false;
                });
                if (all_nm) {
                    SimpleAssign sa; sa.val = tv.first_role(sub, PRISM_ROLE_VALUE);
                    tv.each_role(sub, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept { oom_ok(sa.names.push(tv.name(t))); });
                    oom_ok(assigns.push_move(sa));
                } else {
                    tv.each_role(sub, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept {
                        oom_ok(tv.collect_store_or_del_names(t, false, false, unsafe_locals));
                    });
                }
            } else if (k == PRISM_AST_ANN_ASSIGN) {
                uint32_t tg = tv.first_role(sub, PRISM_ROLE_TARGET);
                uint32_t val = tv.first_role(sub, PRISM_ROLE_VALUE);
                if (tg != PRISM_NONE_U32 && tv.kind(tg) == PRISM_AST_NAME && val != PRISM_NONE_U32) {
                    SimpleAssign sa; sa.val = val; oom_ok(sa.names.push(tv.name(tg)));
                    oom_ok(assigns.push_move(sa));
                } else if (tg != PRISM_NONE_U32) {
                    oom_ok(tv.collect_store_or_del_names(tg, false, false, unsafe_locals));
                }
            } else if (k == PRISM_AST_AUG_ASSIGN || k == PRISM_AST_NAMED_EXPR ||
                       k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR || k == PRISM_AST_COMPREHENSION) {
                oom_ok(tv.collect_store_or_del_names(tv.first_role(sub, PRISM_ROLE_TARGET), false, false, unsafe_locals));
            } else if (k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH) {
                tv.each_role(sub, PRISM_ROLE_ITEMS, [&](uint32_t wi) noexcept {
                    uint32_t ov = tv.first_role(wi, PRISM_ROLE_OPTIONAL_VARS);
                    if (ov != PRISM_NONE_U32) oom_ok(tv.collect_store_or_del_names(ov, false, false, unsafe_locals));
                });
            } else if (k == PRISM_AST_EXCEPT_HANDLER || k == PRISM_AST_MATCH_AS ||
                       k == PRISM_AST_MATCH_STAR || k == PRISM_AST_MATCH_MAPPING) {
                if (tv.name(sub).len > 0) oom_ok(unsafe_locals.insert(tv.name(sub)));
            } else if (k == PRISM_AST_GLOBAL || k == PRISM_AST_NONLOCAL) {
                tv.each_role(sub, PRISM_ROLE_NAMES, [&](uint32_t idn) noexcept { oom_ok(unsafe_locals.insert(tv.name(idn))); });
            } else if (k == PRISM_AST_IMPORT_FROM) {
                ByteSpan mod = tv.name(sub);
                tv.each_role(sub, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                    ByteSpan an = tv.name(al);
                    ByteSpan b = TapeView::alias_bound_name(an, tv.aux(al), false);
                    if ((span_eq_cstr(mod, "yaml") && is_base_safe_yaml_loader(an)) ||
                        (!span_eq_cstr(mod, "yaml") && ends_with_safe_or_base_loader(an))) {
                        oom_ok(local_imp_safe.insert(b));
                    } else {
                        oom_ok(unsafe_locals.insert(b));
                    }
                });
            } else if (k == PRISM_AST_IMPORT) {
                tv.each_role(sub, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                    oom_ok(unsafe_locals.insert(TapeView::alias_bound_name(tv.name(al), tv.aux(al), true)));
                });
            }
        }
        oom_ok(out_local_safe.copy_from(local_imp_safe));
        out_local_safe.sub_all(unsafe_locals);
        oom_ok(out_tainted.copy_from(unsafe_locals));
        size_t max_it = assigns.len + 2u; if (max_it < 8u) max_it = 8u;
        for (size_t it = 0; it < max_it; ++it) {
            StrSet known, ns, nt;
            oom_ok(known.copy_from(enclosing_safe)); known.sub_all(out_tainted); oom_ok(known.add_all(out_local_safe));
            oom_ok(ns.copy_from(local_imp_safe)); oom_ok(nt.copy_from(unsafe_locals));
            for (size_t ai = 0; ai < assigns.len; ++ai) {
                if (is_safe_loader_value(assigns.data[ai].val, known, false, yaml_aliases)) {
                    for (size_t ni = 0; ni < assigns.data[ai].names.len; ++ni) oom_ok(ns.insert(assigns.data[ai].names.data[ni]));
                } else {
                    for (size_t ni = 0; ni < assigns.data[ai].names.len; ++ni) oom_ok(nt.insert(assigns.data[ai].names.data[ni]));
                }
            }
            ns.sub_all(nt);
            if (ns.equal_live(out_local_safe) && nt.equal_live(out_tainted)) break;
            out_local_safe = static_cast<StrSet&&>(ns);
            out_tainted = static_cast<StrSet&&>(nt);
        }
        return true;
    }

    bool func_returns_only_safe_yaml_loader(uint32_t fdef) const noexcept {
        if (tv.count_role(fdef, PRISM_ROLE_DECORATORS) > 0) return false;
        Buf<uint32_t> fb, rets;
        oom_ok(tv.role_children(fdef, PRISM_ROLE_BODY, fb));
        if (!always_returns_or_raises(tv, fb)) return false;
        StrSet empty_u, lsafe, ltaint, eff;
        if (!analyze_func_local_loaders(fdef, safe_yaml_loaders, empty_u, yaml_module_aliases, lsafe, ltaint, rets)) return false;
        if (rets.len == 0) return false;
        oom_ok(eff.copy_from(safe_yaml_loaders)); eff.sub_all(ltaint); oom_ok(eff.add_all(lsafe));
        for (size_t i = 0; i < rets.len; ++i) {
            uint32_t rv = tv.first_role(rets.data[i], PRISM_ROLE_VALUE);
            if (rv == PRISM_NONE_U32 || !is_safe_loader_value(rv, eff, false, yaml_module_aliases)) return false;
        }
        return true;
    }

    bool propagate_safe_yaml_loaders() noexcept {
        for (size_t i = 0; i < body_stmts.len; ++i) {
            uint32_t st = body_stmts.data[i];
            if (tv.is_def_node(st)) oom_ok(module_func_def_names.insert(tv.name(st)));
        }
        StrSet global_mut;
        for (size_t fi = 0; fi < func_defs.len; ++fi) {
            Buf<uint32_t> fb, fsubs;
            oom_ok(tv.role_children(func_defs.data[fi], PRISM_ROLE_BODY, fb));
            oom_ok(tv.iter_func_body_nodes(fb, false, fsubs));
            for (size_t si = 0; si < fsubs.len; ++si) {
                if (tv.kind(fsubs.data[si]) == PRISM_AST_GLOBAL) {
                    tv.each_role(fsubs.data[si], PRISM_ROLE_NAMES, [&](uint32_t idn) noexcept { oom_ok(global_mut.insert(tv.name(idn))); });
                }
            }
        }
        StrSet seed_safe, alias_safe, sub_safe, unsafe_alias;
        oom_ok(seed_safe.copy_from(safe_yaml_loaders));
        seed_safe.sub_all(module_unsafe_names);
        seed_safe.sub_all(global_mut);
        seed_safe.sub_all(module_func_def_names);
        oom_ok(unsafe_alias.copy_from(module_unsafe_names));
        oom_ok(unsafe_alias.add_all(global_mut));
        oom_ok(unsafe_alias.add_all(module_func_def_names));
        size_t max_it = module_assign_nodes.len + class_bases.len + 2u; if (max_it < 8u) max_it = 8u;
        for (size_t it = 0; it < max_it; ++it) {
            StrSet known, ns, nu, kc, nsub;
            oom_ok(known.copy_from(seed_safe)); known.sub_all(unsafe_alias); oom_ok(known.add_all(alias_safe)); oom_ok(known.add_all(sub_safe));
            oom_ok(nu.copy_from(module_unsafe_names)); oom_ok(nu.add_all(global_mut)); oom_ok(nu.add_all(module_func_def_names));
            for (size_t ai = 0; ai < module_assign_nodes.len; ++ai) {
                uint32_t an = module_assign_nodes.data[ai];
                if (tv.kind(an) == PRISM_AST_ASSIGN) {
                    bool all_nm = true;
                    tv.each_role(an, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept { if (tv.kind(t) != PRISM_AST_NAME) all_nm = false; });
                    if (all_nm && is_safe_loader_value(tv.first_role(an, PRISM_ROLE_VALUE), known, false, yaml_module_aliases)) {
                        tv.each_role(an, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept { oom_ok(ns.insert(tv.name(t))); });
                    } else {
                        tv.each_role(an, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept {
                            oom_ok(tv.collect_store_or_del_names(t, false, false, nu));
                        });
                    }
                } else if (tv.kind(an) == PRISM_AST_ANN_ASSIGN) {
                    uint32_t tg = tv.first_role(an, PRISM_ROLE_TARGET);
                    uint32_t val = tv.first_role(an, PRISM_ROLE_VALUE);
                    if (tg != PRISM_NONE_U32 && tv.kind(tg) == PRISM_AST_NAME && val != PRISM_NONE_U32 &&
                        is_safe_loader_value(val, known, false, yaml_module_aliases)) {
                        oom_ok(ns.insert(tv.name(tg)));
                    } else if (val != PRISM_NONE_U32 && tg != PRISM_NONE_U32) {
                        oom_ok(tv.collect_store_or_del_names(tg, false, false, nu));
                    }
                }
            }
            ns.sub_all(nu);
            oom_ok(kc.copy_from(seed_safe)); kc.sub_all(nu); oom_ok(kc.add_all(ns)); oom_ok(kc.add_all(sub_safe));
            for (size_t ci = 0; ci < class_bases.len; ++ci) {
                const auto& cb = class_bases.data[ci];
                bool all_ok = cb.bases.len > 0;
                for (size_t bi = 0; bi < cb.bases.len && all_ok; ++bi) {
                    if (!is_safe_loader_value(cb.bases.data[bi], kc, false, yaml_module_aliases, false)) all_ok = false;
                }
                if (all_ok) oom_ok(nsub.insert(cb.name));
                else oom_ok(nu.insert(cb.name));
            }
            nsub.sub_all(nu);
            if (ns.equal_live(alias_safe) && nsub.equal_live(sub_safe) && nu.equal_live(unsafe_alias)) break;
            alias_safe = static_cast<StrSet&&>(ns);
            sub_safe = static_cast<StrSet&&>(nsub);
            unsafe_alias = static_cast<StrSet&&>(nu);
        }
        StrSet unsafe_top;
        oom_ok(unsafe_top.copy_from(module_unsafe_names)); oom_ok(unsafe_top.add_all(global_mut));
        oom_ok(module_unsafe_names.add_all(unsafe_alias));
        oom_ok(safe_yaml_loaders.copy_from(seed_safe)); safe_yaml_loaders.sub_all(module_unsafe_names);
        oom_ok(safe_yaml_loaders.add_all(alias_safe)); oom_ok(safe_yaml_loaders.add_all(sub_safe));
        for (size_t ai = 0; ai < module_assign_nodes.len; ++ai) {
            uint32_t an = module_assign_nodes.data[ai];
            if (tv.kind(an) == PRISM_AST_ASSIGN) {
                tv.each_role(an, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept {
                    oom_ok(tv.collect_store_or_del_names(t, false, false, unsafe_top));
                });
            } else {
                oom_ok(tv.collect_store_or_del_names(tv.first_role(an, PRISM_ROLE_TARGET), false, false, unsafe_top));
            }
        }
        oom_ok(rebound_top_level_names.copy_from(unsafe_top));
        oom_ok(rebound_top_level_names.add_all(safe_yaml_loaders));
        U32Set top_fd_ids;
        for (size_t i = 0; i < body_stmts.len; ++i) {
            uint32_t st = body_stmts.data[i];
            uint8_t k = tv.kind(st);
            if (k == PRISM_AST_FUNCTION_DEF) {
                oom_ok(top_fd_ids.insert(st));
                if (func_returns_only_safe_yaml_loader(st)) oom_ok(safe_yaml_loader_funcs.insert(tv.name(st)));
                else oom_ok(unsafe_top.insert(tv.name(st)));
            } else if (k == PRISM_AST_ASYNC_FUNCTION_DEF) {
                oom_ok(top_fd_ids.insert(st));
                oom_ok(unsafe_top.insert(tv.name(st)));
                oom_ok(rebound_top_level_names.insert(tv.name(st)));
            } else if (k == PRISM_AST_CLASS_DEF) {
                oom_ok(unsafe_top.insert(tv.name(st)));
                oom_ok(rebound_top_level_names.insert(tv.name(st)));
            }
        }
        for (size_t fi = 0; fi < func_defs.len; ++fi) {
            uint32_t fd = func_defs.data[fi];
            if (!top_fd_ids.contains(fd)) {
                oom_ok(unsafe_top.insert(tv.name(fd)));
                oom_ok(rebound_top_level_names.insert(tv.name(fd)));
            }
        }
        safe_yaml_loader_funcs.sub_all(unsafe_top);
        return !oom;
    }

    void record_stdlib_binding(ByteSpan bound, ByteSpan role) noexcept {
        const ByteSpan* prev = stdlib_cb_bound_roles.find(bound.ptr, bound.len);
        if (prev && prev->ptr) {
            if (!(*prev == role)) oom_ok(stdlib_cb_rebound_names.insert(bound));
        } else {
            ByteSpan* slot = oom_ptr(stdlib_cb_bound_roles.upsert(bound.ptr, bound.len));
            if (slot) *slot = role;
        }
    }

    void collect_module_block_def_names(const Buf<uint32_t>& stmts, uint32_t depth = 0) noexcept {
        if (depth > 256u) return;
        Buf<uint32_t> tmp;
        for (size_t i = 0; i < stmts.len; ++i) {
            uint32_t st = stmts.data[i];
            uint8_t k = tv.kind(st);
            if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) {
                oom_ok(stdlib_cb_rebound_names.insert(tv.name(st)));
            } else if (k == PRISM_AST_IF || k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH ||
                       k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR || k == PRISM_AST_WHILE) {
                oom_ok(tv.role_children(st, PRISM_ROLE_BODY, tmp)); collect_module_block_def_names(tmp, depth + 1u);
                oom_ok(tv.role_children(st, PRISM_ROLE_ORELSE, tmp)); if (tmp.len) collect_module_block_def_names(tmp, depth + 1u);
            } else if (tv.is_try_node(st)) {
                oom_ok(tv.role_children(st, PRISM_ROLE_BODY, tmp)); collect_module_block_def_names(tmp, depth + 1u);
                Buf<uint32_t> hs; oom_ok(tv.role_children(st, PRISM_ROLE_HANDLERS, hs));
                for (size_t hi = 0; hi < hs.len; ++hi) { oom_ok(tv.role_children(hs.data[hi], PRISM_ROLE_BODY, tmp)); collect_module_block_def_names(tmp, depth + 1u); }
                oom_ok(tv.role_children(st, PRISM_ROLE_ORELSE, tmp)); collect_module_block_def_names(tmp, depth + 1u);
                oom_ok(tv.role_children(st, PRISM_ROLE_FINALBODY, tmp)); collect_module_block_def_names(tmp, depth + 1u);
            } else if (k == PRISM_AST_MATCH) {
                Buf<uint32_t> cs; oom_ok(tv.role_children(st, PRISM_ROLE_CASES, cs));
                for (size_t ci = 0; ci < cs.len; ++ci) { oom_ok(tv.role_children(cs.data[ci], PRISM_ROLE_BODY, tmp)); collect_module_block_def_names(tmp, depth + 1u); }
            }
        }
    }

    void collect_stdlib_bindings() noexcept {
        oom_ok(stdlib_cb_rebound_names.copy_from(module_rebound_yaml_names));
        collect_module_block_def_names(body_stmts);
        // Copy monkeypatched attrs into stdlib_cb_mutated_attrs
        for (size_t i = 0; i < monkeypatched_yaml_attrs.set.map.cap; ++i) {
            const auto& e = monkeypatched_yaml_attrs.set.map.table[i];
            if (e.used && e.val != 0u) {
                for (size_t p = 0; p < e.len; ++p) {
                    if (e.ptr[p] == 0u) {
                        oom_ok(stdlib_cb_mutated_attrs.insert(ByteSpan{e.ptr + p + 1u, e.len - p - 1u}));
                        break;
                    }
                }
            }
        }

        Buf<uint32_t> mod_stmts;
        oom_ok(collect_module_scope_stmts(tv, body_stmts, mod_stmts));
        for (size_t i = 0; i < mod_stmts.len; ++i) {
            uint32_t mst = mod_stmts.data[i];
            uint8_t k = tv.kind(mst);
            if (k == PRISM_AST_IMPORT) {
                tv.each_role(mst, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                    ByteSpan an = tv.name(al), aas = tv.aux(al);
                    ByteSpan b = TapeView::alias_bound_name(an, aas, true);
                    if (span_eq_cstr(an, "logging")) {
                        record_stdlib_binding(b, prism::ds::cspan("mod|logging")); oom_ok(logging_mod_aliases.insert(b));
                    } else if (span_eq_cstr(an, "logging.handlers")) {
                        if (aas.len) { record_stdlib_binding(aas, prism::ds::cspan("mod|logging.handlers")); logging_handlers_aliases.insert(aas); }
                        else { record_stdlib_binding(prism::ds::cspan("logging"), prism::ds::cspan("mod|logging")); oom_ok(logging_mod_aliases.insert_cstr("logging")); }
                    } else if (an.starts_with("logging.", 8) && aas.len == 0) {
                        record_stdlib_binding(prism::ds::cspan("logging"), prism::ds::cspan("mod|logging")); oom_ok(logging_mod_aliases.insert_cstr("logging"));
                    } else if (span_eq_cstr(an, "socketserver")) {
                        record_stdlib_binding(b, prism::ds::cspan("mod|socketserver")); oom_ok(socketserver_mod_aliases.insert(b));
                    } else if (span_eq_cstr(an, "http.server")) {
                        if (aas.len) { record_stdlib_binding(aas, prism::ds::cspan("mod|http.server")); http_server_aliases.insert(aas); }
                        else { record_stdlib_binding(prism::ds::cspan("http"), prism::ds::cspan("pkg|http")); oom_ok(http_pkg_aliases.insert_cstr("http")); }
                    } else if ((span_eq_cstr(an, "http") || an.starts_with("http.", 5)) && aas.len == 0) {
                        record_stdlib_binding(prism::ds::cspan("http"), prism::ds::cspan("pkg|http")); oom_ok(http_pkg_aliases.insert_cstr("http"));
                    } else if (span_eq_cstr(an, "wsgiref.simple_server")) {
                        if (aas.len) { record_stdlib_binding(aas, prism::ds::cspan("mod|wsgiref.simple_server")); wsgiref_simple_aliases.insert(aas); }
                        else { record_stdlib_binding(prism::ds::cspan("wsgiref"), prism::ds::cspan("pkg|wsgiref")); oom_ok(wsgiref_pkg_aliases.insert_cstr("wsgiref")); }
                    } else if ((span_eq_cstr(an, "wsgiref") || an.starts_with("wsgiref.", 8)) && aas.len == 0) {
                        record_stdlib_binding(prism::ds::cspan("wsgiref"), prism::ds::cspan("pkg|wsgiref")); oom_ok(wsgiref_pkg_aliases.insert_cstr("wsgiref"));
                    } else if (span_eq_cstr(an, "sys")) {
                        record_stdlib_binding(b, prism::ds::cspan("mod|sys")); oom_ok(sys_mod_aliases.insert(b));
                    } else {
                        oom_ok(stdlib_cb_rebound_names.insert(b));
                    }
                });
            } else if (k == PRISM_AST_IMPORT_FROM) {
                if (tv.importfrom_has_star(mst)) {
                    has_module_wildcard_import = true;
                } else if (tv.extra(mst) == 0) {
                    ByteSpan mod = tv.name(mst);
                    if (span_eq_cstr(mod, "logging")) {
                        tv.each_role(mst, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                            ByteSpan an = tv.name(al); ByteSpan b = TapeView::alias_bound_name(an, tv.aux(al), false);
                            if (span_eq_cstr(an, "handlers")) { record_stdlib_binding(b, prism::ds::cspan("mod|logging.handlers")); logging_handlers_aliases.insert(b); }
                            else if (is_stdlib_logging_handler(an)) { record_stdlib_binding(b, intern_role("cls", an, "logging")); oom_ok(logging_handler_classes.set(b, an)); }
                            else oom_ok(stdlib_cb_rebound_names.insert(b));
                        });
                    } else if (span_eq_cstr(mod, "logging.handlers")) {
                        tv.each_role(mst, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                            ByteSpan an = tv.name(al); ByteSpan b = TapeView::alias_bound_name(an, tv.aux(al), false);
                            if (is_stdlib_logging_handler(an)) { record_stdlib_binding(b, intern_role("cls", an, "logging.handlers")); logging_handler_classes.set(b, an); }
                            else oom_ok(stdlib_cb_rebound_names.insert(b));
                        });
                    } else if (span_eq_cstr(mod, "socketserver")) {
                        tv.each_role(mst, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                            ByteSpan an = tv.name(al); ByteSpan b = TapeView::alias_bound_name(an, tv.aux(al), false);
                            if (is_stdlib_socketserver_class(an)) {
                                record_stdlib_binding(b, intern_role("cls", an, "socketserver"));
                                auto* s = oom_ptr(stdlib_server_classes.upsert(b.ptr, b.len));
                                if (s) *s = SrvSpec{prism::ds::cspan("socketserver"), an, 1};
                            } else oom_ok(stdlib_cb_rebound_names.insert(b));
                        });
                    } else if (span_eq_cstr(mod, "http")) {
                        tv.each_role(mst, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                            ByteSpan an = tv.name(al); ByteSpan b = TapeView::alias_bound_name(an, tv.aux(al), false);
                            if (span_eq_cstr(an, "server")) { record_stdlib_binding(b, prism::ds::cspan("mod|http.server")); http_server_aliases.insert(b); }
                            else oom_ok(stdlib_cb_rebound_names.insert(b));
                        });
                    } else if (span_eq_cstr(mod, "http.server")) {
                        tv.each_role(mst, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                            ByteSpan an = tv.name(al); ByteSpan b = TapeView::alias_bound_name(an, tv.aux(al), false);
                            if (is_stdlib_http_server_class(an)) {
                                record_stdlib_binding(b, intern_role("cls", an, "http.server"));
                                auto* s = oom_ptr(stdlib_server_classes.upsert(b.ptr, b.len));
                                if (s) *s = SrvSpec{prism::ds::cspan("http.server"), an, 1};
                            } else oom_ok(stdlib_cb_rebound_names.insert(b));
                        });
                    } else if (span_eq_cstr(mod, "wsgiref")) {
                        tv.each_role(mst, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                            ByteSpan an = tv.name(al); ByteSpan b = TapeView::alias_bound_name(an, tv.aux(al), false);
                            if (span_eq_cstr(an, "simple_server")) { record_stdlib_binding(b, prism::ds::cspan("mod|wsgiref.simple_server")); wsgiref_simple_aliases.insert(b); }
                            else oom_ok(stdlib_cb_rebound_names.insert(b));
                        });
                    } else if (span_eq_cstr(mod, "wsgiref.simple_server")) {
                        tv.each_role(mst, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                            ByteSpan an = tv.name(al); ByteSpan b = TapeView::alias_bound_name(an, tv.aux(al), false);
                            if (is_stdlib_wsgi_server_class(an)) {
                                record_stdlib_binding(b, intern_role("cls", an, "wsgiref.simple_server"));
                                auto* s = oom_ptr(stdlib_server_classes.upsert(b.ptr, b.len));
                                if (s) *s = SrvSpec{prism::ds::cspan("wsgiref.simple_server"), an, 1};
                            } else oom_ok(stdlib_cb_rebound_names.insert(b));
                        });
                    } else if (span_eq_cstr(mod, "sys")) {
                        tv.each_role(mst, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                            ByteSpan an = tv.name(al); ByteSpan b = TapeView::alias_bound_name(an, tv.aux(al), false);
                            if (span_eq_cstr(an, "exc_info")) { record_stdlib_binding(b, prism::ds::cspan("fn|sys|exc_info")); sys_exc_info_aliases.insert(b); }
                            else if (span_eq_cstr(an, "exception")) { record_stdlib_binding(b, prism::ds::cspan("fn|sys|exception")); oom_ok(sys_exception_aliases.insert(b)); }
                            else oom_ok(stdlib_cb_rebound_names.insert(b));
                        });
                    } else {
                        tv.each_role(mst, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                            oom_ok(stdlib_cb_rebound_names.insert(TapeView::alias_bound_name(tv.name(al), tv.aux(al), false)));
                        });
                    }
                } else {
                    tv.each_role(mst, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        oom_ok(stdlib_cb_rebound_names.insert(TapeView::alias_bound_name(tv.name(al), tv.aux(al), false)));
                    });
                }
            } else if (k == PRISM_AST_DELETE) {
                tv.each_role(mst, PRISM_ROLE_TARGETS, [&](uint32_t dt) noexcept {
                    Buf<uint32_t> ns; Buf<uint8_t> hv; oom_ok(tv.walk_bfs_safe(dt, ns, hv));
                    for (size_t j = 0; j < ns.len; ++j) {
                        uint32_t inn = ns.data[j];
                        if (tv.kind(inn) == PRISM_AST_NAME && tv.has_ctx_del(inn)) oom_ok(stdlib_cb_rebound_names.insert(tv.name(inn)));
                        else if (tv.kind(inn) == PRISM_AST_ATTRIBUTE && tv.has_ctx_del(inn)) oom_ok(stdlib_cb_mutated_attrs.insert(tv.name(inn)));
                    }
                });
            }
        }

        for (size_t i = 0; i < all_nodes.len; ++i) {
            uint32_t sn = all_nodes.data[i];
            uint8_t sk = tv.kind(sn);
            if (sk == PRISM_AST_FUNCTION_DEF || sk == PRISM_AST_ASYNC_FUNCTION_DEF || sk == PRISM_AST_CLASS_DEF) {
                Buf<uint32_t> sb, ssubs;
                oom_ok(tv.role_children(sn, PRISM_ROLE_BODY, sb));
                oom_ok(tv.iter_func_body_nodes(sb, false, ssubs));
                StrSet gn;
                for (size_t j = 0; j < ssubs.len; ++j) {
                    if (tv.kind(ssubs.data[j]) == PRISM_AST_GLOBAL) {
                        tv.each_role(ssubs.data[j], PRISM_ROLE_NAMES, [&](uint32_t idn) noexcept { oom_ok(gn.insert(tv.name(idn))); });
                    }
                }
                if (!gn.empty()) {
                    for (size_t j = 0; j < ssubs.len; ++j) {
                        uint32_t sg = ssubs.data[j];
                        uint8_t gk = tv.kind(sg);
                        if (gk == PRISM_AST_NAME && (tv.has_ctx_store(sg) || tv.has_ctx_del(sg)) && gn.contains(tv.name(sg))) {
                            oom_ok(stdlib_cb_rebound_names.insert(tv.name(sg)));
                        } else if (gk == PRISM_AST_IMPORT || gk == PRISM_AST_IMPORT_FROM) {
                            tv.each_role(sg, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                                ByteSpan bg = TapeView::alias_bound_name(tv.name(al), tv.aux(al), true);
                                if (gn.contains(bg)) oom_ok(stdlib_cb_rebound_names.insert(bg));
                            });
                        } else if ((gk == PRISM_AST_FUNCTION_DEF || gk == PRISM_AST_ASYNC_FUNCTION_DEF ||
                                    gk == PRISM_AST_CLASS_DEF || gk == PRISM_AST_EXCEPT_HANDLER ||
                                    gk == PRISM_AST_MATCH_AS || gk == PRISM_AST_MATCH_STAR || gk == PRISM_AST_MATCH_MAPPING) &&
                                   tv.name(sg).len > 0 && gn.contains(tv.name(sg))) {
                            oom_ok(stdlib_cb_rebound_names.insert(tv.name(sg)));
                        }
                    }
                }
            }
            if (sk == PRISM_AST_ATTRIBUTE && (tv.has_ctx_store(sn) || tv.has_ctx_del(sn))) {
                oom_ok(stdlib_cb_mutated_attrs.insert(tv.name(sn)));
            } else if (sk == PRISM_AST_CALL) {
                uint32_t fn = tv.first_role(sn, PRISM_ROLE_FUNC);
                if (fn != PRISM_NONE_U32 && tv.kind(fn) == PRISM_AST_NAME &&
                    (span_eq_cstr(tv.name(fn), "setattr") || span_eq_cstr(tv.name(fn), "delattr"))) {
                    Buf<uint32_t> args; oom_ok(tv.role_children(sn, PRISM_ROLE_ARGS, args));
                    if (args.len >= 2u) {
                        ByteSpan s1{};
                        if (tv.is_const_str(args.data[1], &s1)) oom_ok(stdlib_cb_mutated_attrs.insert(s1));
                        else if (tv.kind(args.data[0]) == PRISM_AST_NAME) oom_ok(stdlib_cb_rebound_names.insert(tv.name(args.data[0])));
                        else if (tv.kind(args.data[0]) == PRISM_AST_ATTRIBUTE) oom_ok(stdlib_cb_mutated_attrs.insert(tv.name(args.data[0])));
                    }
                }
            }
        }
    }

    bool is_stdlib_logging_handler_base(uint32_t base) const noexcept {
        if (has_module_wildcard_import || base == PRISM_NONE_U32) return false;
        if (tv.kind(base) == PRISM_AST_NAME) {
            ByteSpan id = tv.name(base), orig;
            return logging_handler_classes.get(id, &orig) &&
                   !stdlib_cb_rebound_names.contains(id) && !stdlib_cb_mutated_attrs.contains(orig);
        }
        if (tv.kind(base) == PRISM_AST_ATTRIBUTE && is_stdlib_logging_handler(tv.name(base))) {
            if (stdlib_cb_mutated_attrs.contains(tv.name(base))) return false;
            uint32_t val = tv.first_role(base, PRISM_ROLE_VALUE);
            if (val != PRISM_NONE_U32 && tv.kind(val) == PRISM_AST_NAME) {
                ByteSpan vid = tv.name(val);
                return (logging_mod_aliases.contains(vid) || logging_handlers_aliases.contains(vid)) &&
                       !stdlib_cb_rebound_names.contains(vid);
            }
            if (val != PRISM_NONE_U32 && tv.kind(val) == PRISM_AST_ATTRIBUTE &&
                span_eq_cstr(tv.name(val), "handlers") && !stdlib_cb_mutated_attrs.contains_cstr("handlers")) {
                uint32_t vv = tv.first_role(val, PRISM_ROLE_VALUE);
                if (vv != PRISM_NONE_U32 && tv.kind(vv) == PRISM_AST_NAME) {
                    return logging_mod_aliases.contains(tv.name(vv)) && !stdlib_cb_rebound_names.contains(tv.name(vv));
                }
            }
        }
        return false;
    }

    bool is_stdlib_socketserver_base(uint32_t base) const noexcept {
        if (has_module_wildcard_import || base == PRISM_NONE_U32) return false;
        if (tv.kind(base) == PRISM_AST_NAME) {
            ByteSpan id = tv.name(base);
            const SrvSpec* sp = stdlib_server_classes.find(id.ptr, id.len);
            if (!sp || !sp->valid || stdlib_cb_rebound_names.contains(id)) return false;
            if (stdlib_cb_mutated_attrs.contains(sp->attr)) return false;
            if (span_eq_cstr(sp->mod, "http.server") && stdlib_cb_mutated_attrs.contains_cstr("server")) return false;
            if (span_eq_cstr(sp->mod, "wsgiref.simple_server") && stdlib_cb_mutated_attrs.contains_cstr("simple_server")) return false;
            return true;
        }
        if (tv.kind(base) == PRISM_AST_ATTRIBUTE) {
            ByteSpan attr = tv.name(base);
            if (stdlib_cb_mutated_attrs.contains(attr)) return false;
            uint32_t val = tv.first_role(base, PRISM_ROLE_VALUE);
            if (val != PRISM_NONE_U32 && tv.kind(val) == PRISM_AST_NAME && !stdlib_cb_rebound_names.contains(tv.name(val))) {
                ByteSpan vid = tv.name(val);
                if (is_stdlib_socketserver_class(attr) && socketserver_mod_aliases.contains(vid)) return true;
                if (is_stdlib_http_server_class(attr) && http_server_aliases.contains(vid)) return !stdlib_cb_mutated_attrs.contains_cstr("server");
                if (is_stdlib_wsgi_server_class(attr) && wsgiref_simple_aliases.contains(vid)) return !stdlib_cb_mutated_attrs.contains_cstr("simple_server");
            } else if (val != PRISM_NONE_U32 && tv.kind(val) == PRISM_AST_ATTRIBUTE) {
                uint32_t vv = tv.first_role(val, PRISM_ROLE_VALUE);
                if (vv != PRISM_NONE_U32 && tv.kind(vv) == PRISM_AST_NAME && !stdlib_cb_rebound_names.contains(tv.name(vv))) {
                    if (is_stdlib_http_server_class(attr) && span_eq_cstr(tv.name(val), "server") &&
                        !stdlib_cb_mutated_attrs.contains_cstr("server") && http_pkg_aliases.contains(tv.name(vv))) return true;
                    if (is_stdlib_wsgi_server_class(attr) && span_eq_cstr(tv.name(val), "simple_server") &&
                        !stdlib_cb_mutated_attrs.contains_cstr("simple_server") && wsgiref_pkg_aliases.contains(tv.name(vv))) return true;
                }
            }
        }
        return false;
    }

    void named_expr_targets(const TapeView& tv, const Buf<uint32_t>& roots, StrSet& out) const noexcept {
        Buf<uint32_t> stk;
        Buf<uint8_t> seen;
        if (!seen.resize_zero(tv.t->node_count)) { oom = true; return; }
        for (size_t i = 0; i < roots.len; ++i) oom_ok(stk.push(roots.data[i]));
        while (stk.len > 0) {
            uint32_t sub = stk.data[--stk.len];
            if (sub == PRISM_NONE_U32 || sub >= tv.t->node_count || seen.data[sub]) continue;
            seen.data[sub] = 1u;
            uint8_t k = tv.kind(sub);
            if (k == PRISM_AST_NAMED_EXPR) {
                uint32_t tg = tv.first_role(sub, PRISM_ROLE_TARGET);
                if (tg != PRISM_NONE_U32 && tv.kind(tg) == PRISM_AST_NAME) oom_ok(out.insert(tv.name(tg)));
            }
            if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) continue;
            if (k == PRISM_AST_LAMBDA) {
                uint32_t args = tv.func_args_node(sub);
                if (args != PRISM_NONE_U32) {
                    tv.each_role(args, PRISM_ROLE_DEFAULTS, [&](uint32_t d) noexcept { oom_ok(stk.push(d)); });
                    tv.each_role(args, PRISM_ROLE_KW_DEFAULTS, [&](uint32_t d) noexcept {
                        if (tv.kind(d) != PRISM_AST_NONE_SLOT) oom_ok(stk.push(d));
                    });
                }
                continue;
            }
            tv.each_child(sub, [&](uint32_t ch, uint8_t) noexcept {
                uint8_t ck = tv.kind(ch);
                if (ck != PRISM_AST_IDENT_STR && ck != PRISM_AST_NONE_SLOT && ck != PRISM_AST_CMP_OP) oom_ok(stk.push(ch));
            });
        }
    }

    bool collect_block_bound_names(const TapeView& tv, const Buf<uint32_t>& stmts, StrSet& bound) const noexcept {
        bool has_wc = false;
        Buf<uint32_t> subs;
        oom_ok(tv.iter_func_body_nodes(stmts, true, subs));
        for (size_t i = 0; i < subs.len; ++i) {
            uint32_t sub = subs.data[i];
            uint8_t k = tv.kind(sub);
            if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) {
                oom_ok(bound.insert(tv.name(sub)));
            } else if (k == PRISM_AST_ASSIGN) {
                tv.each_role(sub, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept { oom_ok(tv.collect_store_or_del_names(t, false, false, bound)); });
            } else if (k == PRISM_AST_ANN_ASSIGN || k == PRISM_AST_AUG_ASSIGN || k == PRISM_AST_NAMED_EXPR ||
                       k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR) {
                oom_ok(tv.collect_store_or_del_names(tv.first_role(sub, PRISM_ROLE_TARGET), false, false, bound));
            } else if (k == PRISM_AST_DELETE) {
                tv.each_role(sub, PRISM_ROLE_TARGETS, [&](uint32_t dt) noexcept { oom_ok(tv.collect_store_or_del_names(dt, true, false, bound)); });
            } else if (k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH) {
                tv.each_role(sub, PRISM_ROLE_ITEMS, [&](uint32_t wi) noexcept {
                    uint32_t ov = tv.first_role(wi, PRISM_ROLE_OPTIONAL_VARS);
                    if (ov != PRISM_NONE_U32) oom_ok(tv.collect_store_or_del_names(ov, false, false, bound));
                });
            } else if (k == PRISM_AST_EXCEPT_HANDLER || k == PRISM_AST_MATCH_AS ||
                       k == PRISM_AST_MATCH_STAR || k == PRISM_AST_MATCH_MAPPING) {
                if (tv.name(sub).len > 0) oom_ok(bound.insert(tv.name(sub)));
            } else if (k == PRISM_AST_TYPE_ALIAS) {
                uint32_t nm = tv.first_role(sub, PRISM_ROLE_TARGET);
                if (nm != PRISM_NONE_U32 && tv.kind(nm) == PRISM_AST_NAME) oom_ok(bound.insert(tv.name(nm)));
            } else if (k == PRISM_AST_IMPORT_FROM) {
                tv.each_role(sub, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                    if (span_eq_cstr(tv.name(al), "*")) has_wc = true;
                    else oom_ok(bound.insert(TapeView::alias_bound_name(tv.name(al), tv.aux(al), false)));
                });
            } else if (k == PRISM_AST_IMPORT) {
                tv.each_role(sub, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                    oom_ok(bound.insert(TapeView::alias_bound_name(tv.name(al), tv.aux(al), true)));
                });
            }
        }
        named_expr_targets(tv, stmts, bound);
        return has_wc;
    }

    void collect_header_nodes(const TapeView& tv, uint32_t st, Buf<uint32_t>& out) const noexcept {
        uint8_t k = tv.kind(st);
        if (k == PRISM_AST_CLASS_DEF) {
            tv.each_role(st, PRISM_ROLE_DECORATORS, [&](uint32_t d) noexcept { oom_ok(out.push(d)); });
            tv.each_role(st, PRISM_ROLE_BASES, [&](uint32_t b) noexcept { oom_ok(out.push(b)); });
            tv.each_role(st, PRISM_ROLE_KEYWORDS, [&](uint32_t kw) noexcept { oom_ok(out.push(tv.first_role(kw, PRISM_ROLE_VALUE))); });
        } else if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF) {
            tv.each_role(st, PRISM_ROLE_DECORATORS, [&](uint32_t d) noexcept { oom_ok(out.push(d)); });
            uint32_t ret = tv.first_role(st, PRISM_ROLE_RETURNS);
            if (ret != PRISM_NONE_U32) oom_ok(out.push(ret));
            uint32_t args = tv.func_args_node(st);
            if (args != PRISM_NONE_U32) {
                tv.each_role(args, PRISM_ROLE_DEFAULTS, [&](uint32_t d) noexcept { oom_ok(out.push(d)); });
                tv.each_role(args, PRISM_ROLE_KW_DEFAULTS, [&](uint32_t d) noexcept {
                    if (tv.kind(d) != PRISM_AST_NONE_SLOT) oom_ok(out.push(d));
                });
                static const uint8_t kAR[5] = {
                    PRISM_ROLE_POSONLYARGS, PRISM_ROLE_ARG_ARGS, PRISM_ROLE_KWONLYARGS,
                    PRISM_ROLE_VARARG, PRISM_ROLE_KWARG
                };
                for (int ri = 0; ri < 5; ++ri) {
                    tv.each_role(args, kAR[ri], [&](uint32_t a) noexcept {
                        uint32_t an = tv.first_role(a, PRISM_ROLE_ANNOTATION);
                        if (an != PRISM_NONE_U32) oom_ok(out.push(an));
                    });
                }
            }
        }
    }

    void collect_block_hdr_walrus(const TapeView& tv, const Buf<uint32_t>& stmts, StrSet& out) const noexcept {
        Buf<uint32_t> subs, hdrs;
        oom_ok(tv.iter_func_body_nodes(stmts, true, subs));
        for (size_t i = 0; i < subs.len; ++i) {
            uint8_t k = tv.kind(subs.data[i]);
            if (k == PRISM_AST_CLASS_DEF || k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF) {
                hdrs.clear();
                collect_header_nodes(tv, subs.data[i], hdrs);
                named_expr_targets(tv, hdrs, out);
            }
        }
    }

    void walk_callback_classes(
        const Buf<uint32_t>& stmts,
        const StrSet& fn_sh,
        const StrSet& cls_sh,
        U32Set& log_he_ids,
        U32Set& srv_he_ids,
        uint32_t depth = 0
    ) const noexcept {
        if (depth > 256u) return;
        StrSet active_sh;
        oom_ok(active_sh.copy_from(fn_sh)); oom_ok(active_sh.add_all(cls_sh));
        Buf<uint32_t> tmp;
        for (size_t i = 0; i < stmts.len; ++i) {
            uint32_t st = stmts.data[i];
            uint8_t k = tv.kind(st);
            if (k == PRISM_AST_CLASS_DEF) {
                StrSet cls_tp, base_sh;
                tv.each_role(st, PRISM_ROLE_TYPE_PARAMS, [&](uint32_t tp) noexcept {
                    if (tv.name(tp).len) oom_ok(cls_tp.insert(tv.name(tp)));
                });
                oom_ok(base_sh.copy_from(active_sh)); oom_ok(base_sh.add_all(cls_tp));
                bool is_log_base = false, is_srv_base = false;
                tv.each_role(st, PRISM_ROLE_BASES, [&](uint32_t b) noexcept {
                    ByteSpan rt = tv.attr_root_name(b);
                    if (rt.len > 0 && !base_sh.contains(rt)) {
                        if (is_stdlib_logging_handler_base(b)) is_log_base = true;
                        if (is_stdlib_socketserver_base(b)) is_srv_base = true;
                    }
                });
                oom_ok(tv.role_children(st, PRISM_ROLE_BODY, tmp));
                if (is_log_base || is_srv_base) {
                    for (size_t ci = 0; ci < tmp.len; ++ci) {
                        uint32_t cst = tmp.data[ci];
                        if (tv.kind(cst) != PRISM_AST_FUNCTION_DEF || tv.count_role(cst, PRISM_ROLE_DECORATORS) > 0) continue;
                        uint32_t args = tv.func_args_node(cst);
                        uint32_t npos = args != PRISM_NONE_U32 ? (tv.count_role(args, PRISM_ROLE_POSONLYARGS) + tv.count_role(args, PRISM_ROLE_ARG_ARGS)) : 0u;
                        bool all_kwd = true;
                        if (args != PRISM_NONE_U32) {
                            tv.each_role(args, PRISM_ROLE_KW_DEFAULTS, [&](uint32_t d) noexcept {
                                if (tv.kind(d) == PRISM_AST_NONE_SLOT) all_kwd = false;
                            });
                        }
                        if (!all_kwd || contains_yield_in_frame(tv, cst)) continue;
                        if (is_log_base && span_eq_cstr(tv.name(cst), "handleError") && npos == 2u) oom_ok(log_he_ids.insert(cst));
                        if (is_srv_base && span_eq_cstr(tv.name(cst), "handle_error") && npos == 3u) oom_ok(srv_he_ids.insert(cst));
                    }
                }
                StrSet own_b, hw;
                bool wc = collect_block_bound_names(tv, tmp, own_b);
                if (!wc) {
                    collect_block_hdr_walrus(tv, tmp, hw);
                    oom_ok(own_b.add_all(hw));
                    StrSet nf; oom_ok(nf.copy_from(fn_sh)); oom_ok(nf.add_all(cls_tp));
                    walk_callback_classes(tmp, nf, own_b, log_he_ids, srv_he_ids, depth + 1u);
                }
            } else if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF) {
                StrSet fp, ftp, fb_b, hw, empty_c;
                oom_ok(tv.collect_fn_params(st, fp));
                tv.each_role(st, PRISM_ROLE_TYPE_PARAMS, [&](uint32_t tp) noexcept {
                    if (tv.name(tp).len) oom_ok(ftp.insert(tv.name(tp)));
                });
                oom_ok(tv.role_children(st, PRISM_ROLE_BODY, tmp));
                bool wc = collect_block_bound_names(tv, tmp, fb_b);
                if (!wc) {
                    collect_block_hdr_walrus(tv, tmp, hw);
                    StrSet nf; oom_ok(nf.copy_from(fn_sh)); oom_ok(nf.add_all(fp)); oom_ok(nf.add_all(ftp)); oom_ok(nf.add_all(fb_b)); oom_ok(nf.add_all(hw));
                    walk_callback_classes(tmp, nf, empty_c, log_he_ids, srv_he_ids, depth + 1u);
                }
            } else if (k == PRISM_AST_IF || k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH ||
                       k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR || k == PRISM_AST_WHILE) {
                oom_ok(tv.role_children(st, PRISM_ROLE_BODY, tmp)); walk_callback_classes(tmp, fn_sh, cls_sh, log_he_ids, srv_he_ids, depth + 1u);
                oom_ok(tv.role_children(st, PRISM_ROLE_ORELSE, tmp)); if (tmp.len) walk_callback_classes(tmp, fn_sh, cls_sh, log_he_ids, srv_he_ids, depth + 1u);
            } else if (tv.is_try_node(st)) {
                oom_ok(tv.role_children(st, PRISM_ROLE_BODY, tmp)); walk_callback_classes(tmp, fn_sh, cls_sh, log_he_ids, srv_he_ids, depth + 1u);
                Buf<uint32_t> hs; oom_ok(tv.role_children(st, PRISM_ROLE_HANDLERS, hs));
                for (size_t hi = 0; hi < hs.len; ++hi) { oom_ok(tv.role_children(hs.data[hi], PRISM_ROLE_BODY, tmp)); walk_callback_classes(tmp, fn_sh, cls_sh, log_he_ids, srv_he_ids, depth + 1u); }
                oom_ok(tv.role_children(st, PRISM_ROLE_ORELSE, tmp)); walk_callback_classes(tmp, fn_sh, cls_sh, log_he_ids, srv_he_ids, depth + 1u);
                oom_ok(tv.role_children(st, PRISM_ROLE_FINALBODY, tmp)); walk_callback_classes(tmp, fn_sh, cls_sh, log_he_ids, srv_he_ids, depth + 1u);
            } else if (k == PRISM_AST_MATCH) {
                Buf<uint32_t> cs; oom_ok(tv.role_children(st, PRISM_ROLE_CASES, cs));
                for (size_t ci = 0; ci < cs.len; ++ci) { oom_ok(tv.role_children(cs.data[ci], PRISM_ROLE_BODY, tmp)); walk_callback_classes(tmp, fn_sh, cls_sh, log_he_ids, srv_he_ids, depth + 1u); }
            }
        }
    }

    void collect_except_helpers_and_nullables() noexcept {
        U32Set log_he_ids, srv_he_ids;
        StrSet root_hw, empty_c;
        collect_block_hdr_walrus(tv, body_stmts, root_hw);
        walk_callback_classes(body_stmts, root_hw, empty_c, log_he_ids, srv_he_ids);

        StrSet rmtree_cbs;
        U32Set he_ref_lines, she_ref_lines;
        struct CallSites { Buf<uint32_t> lines; };
        // Use small helper: call_site_lines stored in SpanMap<uint32_t> index into Buf<Buf<uint32_t>>
        ObjBuf<CallSites> site_lists;
        SpanMap<uint32_t> site_idx; // val = idx + 1
        auto add_site = [&](ByteSpan nm, uint32_t ln) noexcept {
            uint32_t* slot = oom_ptr(site_idx.upsert(nm.ptr, nm.len));
            if (!slot) return;
            if (*slot == 0) {
                CallSites cs; oom_ok(cs.lines.push(ln));
                oom_ok(site_lists.push_move(cs));
                *slot = static_cast<uint32_t>(site_lists.len);
            } else {
                oom_ok(site_lists.data[*slot - 1u].lines.push(ln));
            }
        };

        for (size_t i = 0; i < all_nodes.len; ++i) {
            uint32_t nd = all_nodes.data[i];
            uint8_t k = tv.kind(nd);
            if (k == PRISM_AST_ATTRIBUTE || k == PRISM_AST_NAME) {
                ByteSpan nm = tv.name(nd);
                if (span_eq_cstr(nm, "handleError")) oom_ok(he_ref_lines.insert(tv.line(nd)));
                else if (span_eq_cstr(nm, "handle_error")) oom_ok(she_ref_lines.insert(tv.line(nd)));
            } else if (k == PRISM_AST_MATCH_CLASS) {
                tv.each_role(nd, PRISM_ROLE_KWD_ATTRS, [&](uint32_t idn) noexcept {
                    ByteSpan ka = tv.name(idn);
                    if (span_eq_cstr(ka, "handleError")) oom_ok(he_ref_lines.insert(tv.line(nd)));
                    else if (span_eq_cstr(ka, "handle_error")) oom_ok(she_ref_lines.insert(tv.line(nd)));
                });
            } else if (k == PRISM_AST_CALL) {
                tv.each_role(nd, PRISM_ROLE_KEYWORDS, [&](uint32_t kw) noexcept {
                    ByteSpan ka = tv.name(kw);
                    if (span_eq_cstr(ka, "onerror") || span_eq_cstr(ka, "onexc")) {
                        uint32_t kv = tv.first_role(kw, PRISM_ROLE_VALUE);
                        if (kv != PRISM_NONE_U32 && (tv.kind(kv) == PRISM_AST_NAME || tv.kind(kv) == PRISM_AST_ATTRIBUTE)) {
                            oom_ok(rmtree_cbs.insert(tv.name(kv)));
                        }
                    }
                });
                uint32_t fn = tv.first_role(nd, PRISM_ROLE_FUNC);
                ByteSpan cname{};
                if (fn != PRISM_NONE_U32 && (tv.kind(fn) == PRISM_AST_NAME || tv.kind(fn) == PRISM_AST_ATTRIBUTE)) cname = tv.name(fn);
                if (span_eq_cstr(cname, "getattr") || span_eq_cstr(cname, "attrgetter") || span_eq_cstr(cname, "methodcaller")) {
                    bool is_ag = span_eq_cstr(cname, "attrgetter");
                    tv.each_role(nd, PRISM_ROLE_ARGS, [&](uint32_t a) noexcept {
                        ByteSpan sv{};
                        if (!tv.is_const_str(a, &sv)) return;
                        if (is_ag) {
                            size_t pos = 0;
                            while (pos <= sv.len) {
                                size_t st = pos;
                                while (pos < sv.len && sv.ptr[pos] != '.') ++pos;
                                ByteSpan seg{sv.ptr + st, pos - st};
                                if (span_eq_cstr(seg, "handleError")) oom_ok(he_ref_lines.insert(tv.line(nd)));
                                if (span_eq_cstr(seg, "handle_error")) oom_ok(she_ref_lines.insert(tv.line(nd)));
                                ++pos;
                            }
                        } else {
                            if (span_eq_cstr(sv, "handleError")) oom_ok(he_ref_lines.insert(tv.line(nd)));
                            if (span_eq_cstr(sv, "handle_error")) oom_ok(she_ref_lines.insert(tv.line(nd)));
                        }
                    });
                }
                if (cname.len > 0) add_site(cname, tv.line(nd));
            }
        }

        U32Set exc_ctx;
        for (size_t i = 0; i < except_lines.cap; ++i) {
            if (except_lines.used[i]) oom_ok(exc_ctx.insert(except_lines.keys[i]));
        }
        auto all_lines_in_ctx = [&](const U32Set& s, const U32Set& excl) -> bool {
            for (size_t i = 0; i < s.cap; ++i) {
                if (s.used[i] && !excl.contains(s.keys[i]) && !exc_ctx.contains(s.keys[i])) return false;
            }
            return true;
        };
        auto call_lines_in_ctx = [&](ByteSpan nm, const U32Set& excl, bool require_nonempty) -> bool {
            const uint32_t* p = site_idx.find(nm.ptr, nm.len);
            if (!p || *p == 0) return !require_nonempty;
            const auto& ls = site_lists.data[*p - 1u].lines;
            for (size_t i = 0; i < ls.len; ++i) {
                if (!excl.contains(ls.data[i]) && !exc_ctx.contains(ls.data[i])) return false;
            }
            return true;
        };

        U32Set all_he_own, all_she_own;
        for (size_t fi = 0; fi < func_defs.len; ++fi) {
            uint32_t fd = func_defs.data[fi];
            if (log_he_ids.contains(fd)) {
                Buf<uint32_t> fb, sub; oom_ok(tv.role_children(fd, PRISM_ROLE_BODY, fb)); oom_ok(tv.iter_func_body_nodes(fb, false, sub));
                for (size_t j = 0; j < sub.len; ++j) if (tv.line(sub.data[j])) oom_ok(all_he_own.insert(tv.line(sub.data[j])));
            }
            if (srv_he_ids.contains(fd)) {
                Buf<uint32_t> fb, sub; oom_ok(tv.role_children(fd, PRISM_ROLE_BODY, fb)); oom_ok(tv.iter_func_body_nodes(fb, false, sub));
                for (size_t j = 0; j < sub.len; ++j) if (tv.line(sub.data[j])) oom_ok(all_she_own.insert(tv.line(sub.data[j])));
            }
        }
        bool he_ext_ok = call_lines_in_ctx(prism::ds::cspan("handleError"), all_he_own, false) && all_lines_in_ctx(he_ref_lines, all_he_own);
        bool she_ext_ok = call_lines_in_ctx(prism::ds::cspan("handle_error"), all_she_own, false) && all_lines_in_ctx(she_ref_lines, all_she_own);

        U32Set added_helpers;
        for (size_t fi = 0; fi < func_defs.len; ++fi) {
            uint32_t fd = func_defs.data[fi];
            StrSet anames;
            uint32_t args = tv.func_args_node(fd);
            if (args != PRISM_NONE_U32) {
                tv.each_role(args, PRISM_ROLE_POSONLYARGS, [&](uint32_t a) noexcept { oom_ok(anames.insert(tv.name(a))); });
                tv.each_role(args, PRISM_ROLE_ARG_ARGS, [&](uint32_t a) noexcept { oom_ok(anames.insert(tv.name(a))); });
                tv.each_role(args, PRISM_ROLE_KWONLYARGS, [&](uint32_t a) noexcept { oom_ok(anames.insert(tv.name(a))); });
            }
            if (log_he_ids.contains(fd) && he_ext_ok) {
                oom_ok(added_helpers.insert(fd));
                Buf<uint32_t> fb, sub; oom_ok(tv.role_children(fd, PRISM_ROLE_BODY, fb)); oom_ok(tv.iter_func_body_nodes(fb, false, sub));
                for (size_t j = 0; j < sub.len; ++j) { uint32_t ln = tv.line(sub.data[j]); if (ln) { oom_ok(except_helper_lines.insert(ln)); oom_ok(exc_ctx.insert(ln)); } }
            } else if (srv_he_ids.contains(fd) && she_ext_ok) {
                oom_ok(added_helpers.insert(fd));
                Buf<uint32_t> fb, sub; oom_ok(tv.role_children(fd, PRISM_ROLE_BODY, fb)); oom_ok(tv.iter_func_body_nodes(fb, false, sub));
                for (size_t j = 0; j < sub.len; ++j) { uint32_t ln = tv.line(sub.data[j]); if (ln) { oom_ok(except_helper_lines.insert(ln)); oom_ok(exc_ctx.insert(ln)); } }
            } else if (anames.contains_cstr("exc_info") || rmtree_cbs.contains(tv.name(fd))) {
                oom_ok(added_helpers.insert(fd));
                Buf<uint32_t> ns; Buf<uint8_t> hv; oom_ok(tv.walk_bfs_safe(fd, ns, hv));
                for (size_t j = 0; j < ns.len; ++j) { uint32_t ln = tv.line(ns.data[j]); if (ln) { oom_ok(except_helper_lines.insert(ln)); oom_ok(exc_ctx.insert(ln)); } }
            }
        }
        bool chg = true;
        U32Set empty_excl;
        while (chg) {
            chg = false;
            for (size_t fi = 0; fi < func_defs.len; ++fi) {
                uint32_t fd = func_defs.data[fi];
                if (added_helpers.contains(fd)) continue;
                if (call_lines_in_ctx(tv.name(fd), empty_excl, true)) {
                    oom_ok(added_helpers.insert(fd));
                    chg = true;
                    Buf<uint32_t> ns; Buf<uint8_t> hv; oom_ok(tv.walk_bfs_safe(fd, ns, hv));
                    for (size_t j = 0; j < ns.len; ++j) { uint32_t ln = tv.line(ns.data[j]); if (ln) { oom_ok(except_helper_lines.insert(ln)); oom_ok(exc_ctx.insert(ln)); } }
                }
            }
        }

        // Nullable type names
        for (size_t i = 0; i < all_nodes.len; ++i) {
            uint32_t sn = all_nodes.data[i];
            uint8_t k = tv.kind(sn);
            if (k == PRISM_AST_IMPORT_FROM && tv.extra(sn) == 0) {
                ByteSpan mod = tv.name(sn);
                if (span_eq_cstr(mod, "typing") || span_eq_cstr(mod, "typing_extensions")) {
                    tv.each_role(sn, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        ByteSpan an = tv.name(al);
                        if (span_eq_cstr(an, "Optional") || span_eq_cstr(an, "Any") || span_eq_cstr(an, "Union")) {
                            oom_ok(nullable_type_names.insert(TapeView::alias_bound_name(an, tv.aux(al), false)));
                        }
                    });
                } else if (span_eq_cstr(mod, "types")) {
                    tv.each_role(sn, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        if (span_eq_cstr(tv.name(al), "NoneType")) {
                            oom_ok(nullable_type_names.insert(TapeView::alias_bound_name(tv.name(al), tv.aux(al), false)));
                        }
                    });
                }
            } else if (k == PRISM_AST_ASSIGN) {
                tv.each_role(sn, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept {
                    Buf<uint32_t> ns; Buf<uint8_t> hv; oom_ok(tv.walk_bfs_safe(t, ns, hv));
                    for (size_t j = 0; j < ns.len; ++j) {
                        uint32_t inn = ns.data[j];
                        if ((tv.kind(inn) == PRISM_AST_NAME || tv.kind(inn) == PRISM_AST_ATTRIBUTE) && tv.has_ctx_store(inn)) {
                            oom_ok(nullable_type_names.insert(tv.name(inn)));
                        }
                    }
                });
            } else if (k == PRISM_AST_ANN_ASSIGN) {
                uint32_t tg = tv.first_role(sn, PRISM_ROLE_TARGET);
                if (tg != PRISM_NONE_U32 && (tv.kind(tg) == PRISM_AST_NAME || tv.kind(tg) == PRISM_AST_ATTRIBUTE)) {
                    oom_ok(nullable_type_names.insert(tv.name(tg)));
                }
            } else if (k == PRISM_AST_NAMED_EXPR) {
                uint32_t tg = tv.first_role(sn, PRISM_ROLE_TARGET);
                if (tg != PRISM_NONE_U32 && tv.kind(tg) == PRISM_AST_NAME) oom_ok(nullable_type_names.insert(tv.name(tg)));
            } else if (k == PRISM_AST_CALL && tv.is_name_eq(tv.first_role(sn, PRISM_ROLE_FUNC), "setattr")) {
                Buf<uint32_t> args; oom_ok(tv.role_children(sn, PRISM_ROLE_ARGS, args));
                ByteSpan s1{};
                if (args.len >= 2u && tv.is_const_str(args.data[1], &s1)) oom_ok(nullable_type_names.insert(s1));
            } else if (k == PRISM_AST_TYPE_ALIAS) {
                uint32_t nm = tv.first_role(sn, PRISM_ROLE_TARGET);
                if (nm != PRISM_NONE_U32 && tv.kind(nm) == PRISM_AST_NAME) oom_ok(nullable_type_names.insert(tv.name(nm)));
            }
        }
    }

    void collect_local_bound_and_reassigned(uint32_t fdef, StrSet& bound, StrSet& reassigned) const noexcept {
        oom_ok(tv.collect_fn_params(fdef, bound));
        Buf<uint32_t> fb, subs;
        oom_ok(tv.role_children(fdef, PRISM_ROLE_BODY, fb));
        oom_ok(tv.iter_func_body_nodes(fb, true, subs));
        for (size_t i = 0; i < subs.len; ++i) {
            uint32_t s = subs.data[i];
            uint8_t k = tv.kind(s);
            if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) {
                oom_ok(reassigned.insert(tv.name(s)));
            } else if (k == PRISM_AST_ASSIGN) {
                tv.each_role(s, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept { oom_ok(tv.collect_store_or_del_names(t, false, false, reassigned)); });
            } else if (k == PRISM_AST_ANN_ASSIGN || k == PRISM_AST_AUG_ASSIGN || k == PRISM_AST_NAMED_EXPR ||
                       k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR) {
                oom_ok(tv.collect_store_or_del_names(tv.first_role(s, PRISM_ROLE_TARGET), false, false, reassigned));
            } else if (k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH) {
                tv.each_role(s, PRISM_ROLE_ITEMS, [&](uint32_t wi) noexcept {
                    uint32_t ov = tv.first_role(wi, PRISM_ROLE_OPTIONAL_VARS);
                    if (ov != PRISM_NONE_U32) oom_ok(tv.collect_store_or_del_names(ov, false, false, reassigned));
                });
            } else if (k == PRISM_AST_EXCEPT_HANDLER || k == PRISM_AST_MATCH_AS ||
                       k == PRISM_AST_MATCH_STAR || k == PRISM_AST_MATCH_MAPPING) {
                if (tv.name(s).len > 0) oom_ok(reassigned.insert(tv.name(s)));
            } else if (k == PRISM_AST_IMPORT_FROM) {
                tv.each_role(s, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept { oom_ok(reassigned.insert(TapeView::alias_bound_name(tv.name(al), tv.aux(al), false))); });
            } else if (k == PRISM_AST_IMPORT) {
                tv.each_role(s, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept { oom_ok(reassigned.insert(TapeView::alias_bound_name(tv.name(al), tv.aux(al), true))); });
            }
        }
        oom_ok(bound.add_all(reassigned));
    }

    void collect_unreachable_bare_raises() noexcept {
        StrSet always_top;
        SpanMap<uint32_t> top_counts;
        for (size_t i = 0; i < body_stmts.len; ++i) {
            uint32_t st = body_stmts.data[i];
            if (tv.is_def_node(st)) {
                ByteSpan nm = tv.name(st);
                uint32_t* c = oom_ptr(top_counts.upsert(nm.ptr, nm.len));
                if (c) ++(*c);
            }
        }
        for (size_t i = 0; i < body_stmts.len; ++i) {
            uint32_t st = body_stmts.data[i];
            if (tv.kind(st) == PRISM_AST_FUNCTION_DEF && tv.count_role(st, PRISM_ROLE_DECORATORS) == 0) {
                ByteSpan nm = tv.name(st);
                const uint32_t* c = top_counts.find(nm.ptr, nm.len);
                if (c && *c == 1u && !rebound_top_level_names.contains(nm) && !contains_yield_in_frame(tv, st)) {
                    Buf<uint32_t> fb; oom_ok(tv.role_children(st, PRISM_ROLE_BODY, fb));
                    if (always_raises(tv, fb)) oom_ok(always_top.insert(nm));
                }
            }
        }
        StrSet shadowed_dec;
        for (size_t i = 0; i < all_nodes.len; ++i) {
            uint32_t n = all_nodes.data[i];
            uint8_t k = tv.kind(n);
            auto chk = [&](ByteSpan s) noexcept {
                if (span_eq_cstr(s, "staticmethod") || span_eq_cstr(s, "classmethod")) oom_ok(shadowed_dec.insert(s));
            };
            if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) {
                chk(tv.name(n));
                if (tv.is_def_node(n)) {
                    uint32_t args = tv.func_args_node(n);
                    if (args != PRISM_NONE_U32) {
                        tv.each_role(args, PRISM_ROLE_POSONLYARGS, [&](uint32_t a) noexcept { chk(tv.name(a)); });
                        tv.each_role(args, PRISM_ROLE_ARG_ARGS, [&](uint32_t a) noexcept { chk(tv.name(a)); });
                        tv.each_role(args, PRISM_ROLE_KWONLYARGS, [&](uint32_t a) noexcept { chk(tv.name(a)); });
                    }
                }
            } else if (k == PRISM_AST_NAME && tv.has_ctx_store(n)) {
                chk(tv.name(n));
            } else if (k == PRISM_AST_EXCEPT_HANDLER || k == PRISM_AST_MATCH_AS || k == PRISM_AST_MATCH_STAR || k == PRISM_AST_MATCH_MAPPING) {
                chk(tv.name(n));
            } else if (k == PRISM_AST_IMPORT || k == PRISM_AST_IMPORT_FROM) {
                tv.each_role(n, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept { chk(TapeView::alias_bound_name(tv.name(al), tv.aux(al), true)); });
            }
        }
        StrSet non_raising_methods, mut_attrs;
        for (size_t i = 0; i < monkeypatched_yaml_attrs.set.map.cap; ++i) {
            const auto& e = monkeypatched_yaml_attrs.set.map.table[i];
            if (e.used && e.val != 0u) {
                for (size_t p = 0; p < e.len; ++p) {
                    if (e.ptr[p] == 0u) { oom_ok(mut_attrs.insert(ByteSpan{e.ptr + p + 1u, e.len - p - 1u})); break; }
                }
            }
        }
        struct ClsCand { uint32_t cls_id; StrSet methods; };
        ObjBuf<ClsCand> cls_cands;
        for (size_t i = 0; i < all_nodes.len; ++i) {
            uint32_t cls = all_nodes.data[i];
            if (tv.kind(cls) != PRISM_AST_CLASS_DEF) continue;
            Buf<uint32_t> cb; oom_ok(tv.role_children(cls, PRISM_ROLE_BODY, cb));
            Buf<ClsStmtRec> crecs; oom_ok(collect_cls_body_stmts(tv, cb, true, crecs));
            SpanMap<uint32_t> mc;
            StrSet cls_as;
            for (size_t j = 0; j < crecs.len; ++j) {
                uint32_t st = crecs.data[j].node;
                uint8_t k = tv.kind(st);
                if (tv.is_def_node(st)) {
                    ByteSpan nm = tv.name(st);
                    uint32_t* c = oom_ptr(mc.upsert(nm.ptr, nm.len)); if (c) ++(*c);
                    if (!crecs.data[j].direct) oom_ok(non_raising_methods.insert(nm));
                } else if (k == PRISM_AST_CLASS_DEF) {
                    oom_ok(cls_as.insert(tv.name(st)));
                } else if (k == PRISM_AST_ASSIGN) {
                    tv.each_role(st, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept { oom_ok(tv.collect_store_or_del_names(t, false, false, cls_as)); });
                } else if (k == PRISM_AST_ANN_ASSIGN || k == PRISM_AST_AUG_ASSIGN) {
                    oom_ok(tv.collect_store_or_del_names(tv.first_role(st, PRISM_ROLE_TARGET), false, false, cls_as));
                } else if (k == PRISM_AST_IMPORT || k == PRISM_AST_IMPORT_FROM) {
                    tv.each_role(st, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept { oom_ok(cls_as.insert(TapeView::alias_bound_name(tv.name(al), tv.aux(al), true))); });
                }
            }
            ClsCand cc; cc.cls_id = cls;
            for (size_t j = 0; j < cb.len; ++j) {
                uint32_t st = cb.data[j];
                if (tv.kind(st) == PRISM_AST_ASYNC_FUNCTION_DEF) {
                    oom_ok(non_raising_methods.insert(tv.name(st)));
                } else if (tv.kind(st) == PRISM_AST_FUNCTION_DEF) {
                    bool allowed_d = true;
                    tv.each_role(st, PRISM_ROLE_DECORATORS, [&](uint32_t d) noexcept {
                        if (!(tv.kind(d) == PRISM_AST_NAME &&
                              (span_eq_cstr(tv.name(d), "staticmethod") || span_eq_cstr(tv.name(d), "classmethod")) &&
                              !shadowed_dec.contains(tv.name(d)))) allowed_d = false;
                    });
                    ByteSpan nm = tv.name(st);
                    const uint32_t* cnt = mc.find(nm.ptr, nm.len);
                    Buf<uint32_t> mb; oom_ok(tv.role_children(st, PRISM_ROLE_BODY, mb));
                    if (allowed_d && !contains_yield_in_frame(tv, st) && cnt && *cnt == 1u &&
                        !cls_as.contains(nm) && !mut_attrs.contains(nm) && always_raises(tv, mb)) {
                        oom_ok(cc.methods.insert(nm));
                    } else {
                        oom_ok(non_raising_methods.insert(nm));
                    }
                }
            }
            oom_ok(non_raising_methods.add_all(cls_as));
            oom_ok(cls_cands.push_move(cc));
        }
        auto get_cls_methods = [&](uint32_t cls_id) -> const StrSet* {
            for (size_t i = 0; i < cls_cands.len; ++i) {
                if (cls_cands.data[i].cls_id == cls_id) return &cls_cands.data[i].methods;
            }
            return nullptr;
        };
        auto walk = [&](auto& self, const Buf<uint32_t>& stmts, const StrSet& loc_b, const StrSet& reas,
                        uint32_t enc_cls, ByteSpan first_param, uint32_t depth) noexcept -> void {
            if (depth > 256u) return;
            const StrSet* cm = enc_cls != PRISM_NONE_U32 ? get_cls_methods(enc_cls) : nullptr;
            Buf<uint32_t> tmp;
            for (size_t idx = 0; idx < stmts.len; ++idx) {
                uint32_t st = stmts.data[idx];
                if (tv.kind(st) == PRISM_AST_RAISE && tv.first_role(st, PRISM_ROLE_EXC) == PRISM_NONE_U32 &&
                    idx > 0 && tv.kind(stmts.data[idx - 1u]) == PRISM_AST_EXPR) {
                    uint32_t pv = tv.first_role(stmts.data[idx - 1u], PRISM_ROLE_VALUE);
                    if (pv != PRISM_NONE_U32 && tv.kind(pv) == PRISM_AST_CALL) {
                        uint32_t cfn = tv.first_role(pv, PRISM_ROLE_FUNC);
                        if (cfn != PRISM_NONE_U32 && tv.kind(cfn) == PRISM_AST_NAME &&
                            always_top.contains(tv.name(cfn)) && !loc_b.contains(tv.name(cfn))) {
                            oom_ok(unreachable_bare_raise_lines.insert(tv.line(st)));
                        } else if (enc_cls != PRISM_NONE_U32 && cm && cfn != PRISM_NONE_U32 &&
                                   tv.kind(cfn) == PRISM_AST_ATTRIBUTE) {
                            uint32_t rv = tv.first_role(cfn, PRISM_ROLE_VALUE);
                            ByteSpan attr = tv.name(cfn);
                            if (rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME &&
                                cm->contains(attr) && !non_raising_methods.contains(attr)) {
                                ByteSpan recv = tv.name(rv);
                                if ((first_param.len > 0 && recv == first_param && !reas.contains(first_param)) ||
                                    (recv == tv.name(enc_cls) && !loc_b.contains(recv))) {
                                    oom_ok(unreachable_bare_raise_lines.insert(tv.line(st)));
                                }
                            }
                        }
                    }
                }
                uint8_t k = tv.kind(st);
                if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF) {
                    StrSet fb_b, fb_r; collect_local_bound_and_reassigned(st, fb_b, fb_r);
                    oom_ok(fb_b.add_all(loc_b));
                    oom_ok(tv.role_children(st, PRISM_ROLE_BODY, tmp));
                    self(self, tmp, fb_b, fb_r, PRISM_NONE_U32, ByteSpan{nullptr, 0}, depth + 1u);
                } else if (k == PRISM_AST_CLASS_DEF) {
                    Buf<uint32_t> cb; oom_ok(tv.role_children(st, PRISM_ROLE_BODY, cb));
                    for (size_t ci = 0; ci < cb.len; ++ci) {
                        uint32_t cst = cb.data[ci];
                        if (tv.is_def_node(cst)) {
                            StrSet fb_b, fb_r; collect_local_bound_and_reassigned(cst, fb_b, fb_r);
                            oom_ok(fb_b.add_all(loc_b));
                            bool is_stat = false;
                            tv.each_role(cst, PRISM_ROLE_DECORATORS, [&](uint32_t d) noexcept {
                                if (tv.is_name_eq(d, "staticmethod")) is_stat = true;
                            });
                            ByteSpan fp{};
                            if (!is_stat) {
                                uint32_t args = tv.func_args_node(cst);
                                if (args != PRISM_NONE_U32) {
                                    uint32_t p0 = tv.first_role(args, PRISM_ROLE_POSONLYARGS);
                                    if (p0 == PRISM_NONE_U32) p0 = tv.first_role(args, PRISM_ROLE_ARG_ARGS);
                                    if (p0 != PRISM_NONE_U32) fp = tv.name(p0);
                                }
                            }
                            oom_ok(tv.role_children(cst, PRISM_ROLE_BODY, tmp));
                            self(self, tmp, fb_b, fb_r, st, fp, depth + 1u);
                        } else {
                            Buf<uint32_t> one; oom_ok(one.push(cst));
                            StrSet empty_r;
                            self(self, one, loc_b, empty_r, st, ByteSpan{nullptr, 0}, depth + 1u);
                        }
                    }
                } else if (k == PRISM_AST_IF || k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR || k == PRISM_AST_WHILE) {
                    oom_ok(tv.role_children(st, PRISM_ROLE_BODY, tmp)); self(self, tmp, loc_b, reas, enc_cls, first_param, depth + 1u);
                    oom_ok(tv.role_children(st, PRISM_ROLE_ORELSE, tmp)); if (tmp.len) self(self, tmp, loc_b, reas, enc_cls, first_param, depth + 1u);
                } else if (k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH) {
                    oom_ok(tv.role_children(st, PRISM_ROLE_BODY, tmp)); self(self, tmp, loc_b, reas, enc_cls, first_param, depth + 1u);
                } else if (tv.is_try_node(st)) {
                    oom_ok(tv.role_children(st, PRISM_ROLE_BODY, tmp)); self(self, tmp, loc_b, reas, enc_cls, first_param, depth + 1u);
                    Buf<uint32_t> hs; oom_ok(tv.role_children(st, PRISM_ROLE_HANDLERS, hs));
                    for (size_t hi = 0; hi < hs.len; ++hi) { oom_ok(tv.role_children(hs.data[hi], PRISM_ROLE_BODY, tmp)); self(self, tmp, loc_b, reas, enc_cls, first_param, depth + 1u); }
                    oom_ok(tv.role_children(st, PRISM_ROLE_ORELSE, tmp)); if (tmp.len) self(self, tmp, loc_b, reas, enc_cls, first_param, depth + 1u);
                    oom_ok(tv.role_children(st, PRISM_ROLE_FINALBODY, tmp)); if (tmp.len) self(self, tmp, loc_b, reas, enc_cls, first_param, depth + 1u);
                } else if (k == PRISM_AST_MATCH) {
                    Buf<uint32_t> cs; oom_ok(tv.role_children(st, PRISM_ROLE_CASES, cs));
                    for (size_t ci = 0; ci < cs.len; ++ci) { oom_ok(tv.role_children(cs.data[ci], PRISM_ROLE_BODY, tmp)); self(self, tmp, loc_b, reas, enc_cls, first_param, depth + 1u); }
                }
            }
        };
        StrSet empty_b, empty_r;
        walk(walk, body_stmts, empty_b, empty_r, PRISM_NONE_U32, ByteSpan{nullptr, 0}, 0u);
    }

    struct MethodEnc {
        const StrSet* safe;
        const StrSet* unsafe;
        const StrSet* yaml_aliases;
        const StrMapSlab* yaml_direct;
    };

    void save_call_scope(uint32_t call_id, const StrSet& safe, const StrSet& unsafe,
                         const StrSet& ya, const StrMapSlab& yd, const StrSet& cb) noexcept {
        if (!call_scopes || call_id >= call_scopes_len) return;
        CallScopeEntry* e = static_cast<CallScopeEntry*>(prism::rt::alloc_bytes(sizeof(CallScopeEntry)));
        if (!e) { oom = true; return; }
        prism::rt::mem_set(e, 0, sizeof(CallScopeEntry));
        if (!e->safe.copy_from(safe) ||
            !e->unsafe.copy_from(unsafe) ||
            !e->yaml_aliases.copy_from(ya) ||
            !e->yaml_direct.copy_from(yd) ||
            !e->comp_bound.copy_from(cb)) {
            e->~CallScopeEntry();
            prism::rt::free_bytes(e);
            oom = true;
            return;
        }
        if (call_scopes[call_id]) { call_scopes[call_id]->~CallScopeEntry(); prism::rt::free_bytes(call_scopes[call_id]); }
        call_scopes[call_id] = e;
    }

    void walk_func_outer_exprs(uint32_t fdef, const StrSet& safe, const StrSet& unsafe,
                               const StrSet& ya, const StrMapSlab& yd, const MethodEnc* me, uint32_t depth) noexcept {
        if (oom) return;
        StrSet empty_cb;
        tv.each_role(fdef, PRISM_ROLE_DECORATORS, [&](uint32_t d) noexcept { if (!oom) walk_scope_for_calls(d, safe, unsafe, ya, yd, me, empty_cb, depth + 1u); });
        if (oom) return;
        uint32_t ret = tv.first_role(fdef, PRISM_ROLE_RETURNS);
        if (ret != PRISM_NONE_U32) walk_scope_for_calls(ret, safe, unsafe, ya, yd, me, empty_cb, depth + 1u);
        if (oom) return;
        uint32_t args = tv.func_args_node(fdef);
        if (args != PRISM_NONE_U32) {
            tv.each_role(args, PRISM_ROLE_DEFAULTS, [&](uint32_t d) noexcept { if (!oom) walk_scope_for_calls(d, safe, unsafe, ya, yd, me, empty_cb, depth + 1u); });
            if (oom) return;
            tv.each_role(args, PRISM_ROLE_KW_DEFAULTS, [&](uint32_t d) noexcept {
                if (!oom && tv.kind(d) != PRISM_AST_NONE_SLOT) walk_scope_for_calls(d, safe, unsafe, ya, yd, me, empty_cb, depth + 1u);
            });
            if (oom) return;
            static const uint8_t kAR[5] = {PRISM_ROLE_POSONLYARGS, PRISM_ROLE_ARG_ARGS, PRISM_ROLE_KWONLYARGS, PRISM_ROLE_VARARG, PRISM_ROLE_KWARG};
            for (int ri = 0; ri < 5 && !oom; ++ri) {
                tv.each_role(args, kAR[ri], [&](uint32_t a) noexcept {
                    if (oom) return;
                    uint32_t an = tv.first_role(a, PRISM_ROLE_ANNOTATION);
                    if (an != PRISM_NONE_U32) walk_scope_for_calls(an, safe, unsafe, ya, yd, me, empty_cb, depth + 1u);
                });
            }
        }
    }

    void walk_scope_for_calls(uint32_t cur, const StrSet& cur_safe, const StrSet& cur_unsafe,
                              const StrSet& cur_ya, const StrMapSlab& cur_yd,
                              const MethodEnc* me, const StrSet& cur_cb, uint32_t depth = 0) noexcept {
        if (oom || cur == PRISM_NONE_U32 || depth > 256u) return;
        uint8_t k = tv.kind(cur);
        if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF) {
            walk_func_outer_exprs(cur, cur_safe, cur_unsafe, cur_ya, cur_yd, me, depth);
            if (oom) return;
            const StrSet& bs = me ? *me->safe : cur_safe;
            const StrSet& bu = me ? *me->unsafe : cur_unsafe;
            const StrSet& bya = me ? *me->yaml_aliases : cur_ya;
            const StrMapSlab& byd = me ? *me->yaml_direct : cur_yd;
            StrSet loc_gn, loc_reb, loc_ya;
            StrMapSlab loc_yd;
            Buf<uint32_t> fb, subs;
            if (!tv.role_children(cur, PRISM_ROLE_BODY, fb) || !tv.iter_func_body_nodes(fb, true, subs)) {
                oom = true;
                return;
            }
            for (size_t i = 0; i < subs.len; ++i) {
                uint32_t s = subs.data[i];
                uint8_t sk = tv.kind(s);
                if (sk == PRISM_AST_GLOBAL || sk == PRISM_AST_NONLOCAL) {
                    tv.each_role(s, PRISM_ROLE_NAMES, [&](uint32_t idn) noexcept { oom_ok(loc_gn.insert(tv.name(idn))); });
                } else if (sk == PRISM_AST_FUNCTION_DEF || sk == PRISM_AST_ASYNC_FUNCTION_DEF || sk == PRISM_AST_CLASS_DEF) {
                    oom_ok(loc_reb.insert(tv.name(s)));
                } else if (sk == PRISM_AST_ASSIGN) {
                    tv.each_role(s, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept { oom_ok(tv.collect_store_or_del_names(t, false, false, loc_reb)); });
                } else if (sk == PRISM_AST_ANN_ASSIGN || sk == PRISM_AST_AUG_ASSIGN || sk == PRISM_AST_NAMED_EXPR ||
                           sk == PRISM_AST_FOR || sk == PRISM_AST_ASYNC_FOR) {
                    oom_ok(tv.collect_store_or_del_names(tv.first_role(s, PRISM_ROLE_TARGET), false, false, loc_reb));
                } else if (sk == PRISM_AST_WITH || sk == PRISM_AST_ASYNC_WITH) {
                    tv.each_role(s, PRISM_ROLE_ITEMS, [&](uint32_t wi) noexcept {
                        uint32_t ov = tv.first_role(wi, PRISM_ROLE_OPTIONAL_VARS);
                        if (ov != PRISM_NONE_U32) oom_ok(tv.collect_store_or_del_names(ov, false, false, loc_reb));
                    });
                } else if (sk == PRISM_AST_EXCEPT_HANDLER || sk == PRISM_AST_MATCH_AS ||
                           sk == PRISM_AST_MATCH_STAR || sk == PRISM_AST_MATCH_MAPPING) {
                    if (tv.name(s).len) oom_ok(loc_reb.insert(tv.name(s)));
                } else if (sk == PRISM_AST_IMPORT) {
                    tv.each_role(s, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        ByteSpan an = tv.name(al), aas = tv.aux(al);
                        if (span_eq_cstr(an, "yaml") || (span_eq_cstr(an, "ruamel.yaml") && aas.len > 0)) {
                            oom_ok(loc_ya.insert(TapeView::alias_bound_name(an, aas, true)));
                        }
                    });
                } else if (sk == PRISM_AST_IMPORT_FROM && tv.extra(s) == 0) {
                    ByteSpan mod = tv.name(s);
                    if (span_eq_cstr(mod, "yaml") || span_eq_cstr(mod, "ruamel.yaml")) {
                        tv.each_role(s, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                            ByteSpan an = tv.name(al);
                            if (span_eq_cstr(an, "*")) {
                                oom_ok(loc_yd.set(prism::ds::cspan("load"), prism::ds::cspan("load")));
                                oom_ok(loc_yd.set(prism::ds::cspan("unsafe_load"), prism::ds::cspan("unsafe_load")));
                            } else if (span_eq_cstr(an, "load") || span_eq_cstr(an, "unsafe_load")) {
                                oom_ok(loc_yd.set(TapeView::alias_bound_name(an, tv.aux(al), false), an));
                            }
                        });
                    } else if (span_eq_cstr(mod, "ruamel")) {
                        tv.each_role(s, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                            if (span_eq_cstr(tv.name(al), "yaml")) oom_ok(loc_ya.insert(TapeView::alias_bound_name(tv.name(al), tv.aux(al), false)));
                        });
                    }
                }
            }
            Buf<uint32_t> nns; Buf<uint8_t> vis;
            oom_ok(tv.walk_bfs_safe(cur, nns, vis));
            for (size_t i = 0; i < nns.len; ++i) {
                uint32_t ns = nns.data[i];
                if (ns != cur && tv.is_def_node(ns)) {
                    StrSet nnl, nya; StrMapSlab nyd;
                    Buf<uint32_t> nfb, nsubs; oom_ok(tv.role_children(ns, PRISM_ROLE_BODY, nfb));
                    oom_ok(tv.iter_func_body_nodes(nfb, false, nsubs));
                    for (size_t j = 0; j < nsubs.len; ++j) {
                        uint32_t x = nsubs.data[j];
                        uint8_t xk = tv.kind(x);
                        if (xk == PRISM_AST_NONLOCAL) tv.each_role(x, PRISM_ROLE_NAMES, [&](uint32_t idn) noexcept { nnl.insert(tv.name(idn)); });
                        else if (xk == PRISM_AST_IMPORT) tv.each_role(x, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                            ByteSpan an = tv.name(al), aas = tv.aux(al);
                            if (span_eq_cstr(an, "yaml") || (span_eq_cstr(an, "ruamel.yaml") && aas.len > 0)) oom_ok(nya.insert(TapeView::alias_bound_name(an, aas, true)));
                        });
                        else if (xk == PRISM_AST_IMPORT_FROM && tv.extra(x) == 0) {
                            ByteSpan mod = tv.name(x);
                            if (span_eq_cstr(mod, "yaml") || span_eq_cstr(mod, "ruamel.yaml")) {
                                tv.each_role(x, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                                    ByteSpan an = tv.name(al);
                                    if (span_eq_cstr(an, "load") || span_eq_cstr(an, "unsafe_load")) oom_ok(nyd.set(TapeView::alias_bound_name(an, tv.aux(al), false), an));
                                });
                            } else if (span_eq_cstr(mod, "ruamel")) {
                                tv.each_role(x, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                                    if (span_eq_cstr(tv.name(al), "yaml")) oom_ok(nya.insert(TapeView::alias_bound_name(tv.name(al), tv.aux(al), false)));
                                });
                            }
                        }
                    }
                    oom_ok(loc_reb.add_all(nnl));
                    nnl.for_each([&](ByteSpan nm) noexcept {
                        if (nya.contains(nm)) oom_ok(loc_ya.insert(nm));
                        ByteSpan dk;
                        if (nyd.get(nm, &dk)) oom_ok(loc_yd.set(nm, dk));
                    });
                }
            }
            StrSet loc_uncond;
            for (size_t i = 0; i < fb.len; ++i) {
                uint32_t st = fb.data[i];
                if (tv.kind(st) == PRISM_AST_IMPORT_FROM && is_non_pyyaml_import_from(tv, st)) {
                    tv.each_role(st, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        ByteSpan b = TapeView::alias_bound_name(tv.name(al), tv.aux(al), false);
                        if (!loc_gn.contains(b) && !loc_reb.contains(b)) oom_ok(loc_uncond.insert(b));
                    });
                } else if (tv.kind(st) == PRISM_AST_IMPORT) {
                    tv.each_role(st, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        ByteSpan an = tv.name(al);
                        if (!span_eq_cstr(an, "yaml") && !an.starts_with("yaml.", 5) && !an.starts_with("ruamel.", 7)) {
                            ByteSpan b = TapeView::alias_bound_name(an, tv.aux(al), true);
                            if (!loc_gn.contains(b) && !loc_reb.contains(b)) oom_ok(loc_uncond.insert(b));
                        }
                    });
                }
            }
            StrSet ch_ya, ch_safe, ch_unsafe, lsafe, lunsafe;
            StrMapSlab ch_yd;
            if (!ch_ya.copy_from(bya) || !ch_ya.sub_all(loc_uncond) || !ch_ya.add_all(loc_ya)) { oom = true; return; }
            for (size_t i = 0; i < byd.map.cap; ++i) {
                const auto& e = byd.map.table[i];
                if (e.used && e.val.ptr && !loc_uncond.contains(ByteSpan{e.ptr, e.len})) {
                    if (!ch_yd.set(ByteSpan{e.ptr, e.len}, e.val)) { oom = true; return; }
                }
            }
            for (size_t i = 0; i < loc_yd.map.cap; ++i) {
                const auto& e = loc_yd.map.table[i];
                if (e.used && e.val.ptr) {
                    if (!ch_yd.set(ByteSpan{e.ptr, e.len}, e.val)) { oom = true; return; }
                }
            }
            Buf<uint32_t> dummy_rets;
            analyze_func_local_loaders(cur, bs, bu, ch_ya, lsafe, lunsafe, dummy_rets);
            if (!ch_safe.copy_from(bs) || !ch_safe.sub_all(lunsafe) || !ch_safe.add_all(lsafe) ||
                !ch_unsafe.copy_from(bu) || !ch_unsafe.add_all(lunsafe) || !ch_unsafe.sub_all(lsafe)) {
                oom = true;
                return;
            }
            for (size_t i = 0; i < fb.len; ++i) {
                walk_scope_for_calls(fb.data[i], ch_safe, ch_unsafe, ch_ya, ch_yd, nullptr, cur_cb, depth + 1u);
                if (oom) return;
            }
            return;
        }
        if (k == PRISM_AST_CLASS_DEF) {
            StrSet empty_cb;
            tv.each_role(cur, PRISM_ROLE_DECORATORS, [&](uint32_t d) noexcept { if (!oom) walk_scope_for_calls(d, cur_safe, cur_unsafe, cur_ya, cur_yd, me, empty_cb, depth + 1u); });
            if (oom) return;
            tv.each_role(cur, PRISM_ROLE_BASES, [&](uint32_t b) noexcept { if (!oom) walk_scope_for_calls(b, cur_safe, cur_unsafe, cur_ya, cur_yd, me, empty_cb, depth + 1u); });
            if (oom) return;
            tv.each_role(cur, PRISM_ROLE_KEYWORDS, [&](uint32_t kw) noexcept { if (!oom) walk_scope_for_calls(tv.first_role(kw, PRISM_ROLE_VALUE), cur_safe, cur_unsafe, cur_ya, cur_yd, me, empty_cb, depth + 1u); });
            if (oom) return;
            MethodEnc next_me = me ? *me : MethodEnc{&cur_safe, &cur_unsafe, &cur_ya, &cur_yd};
            Buf<uint32_t> cb;
            if (!tv.role_children(cur, PRISM_ROLE_BODY, cb)) { oom = true; return; }
            Buf<ClsStmtRec> crecs; oom_ok(collect_cls_body_stmts(tv, cb, true, crecs));
            StrSet cls_u, cls_ya; StrMapSlab cls_yd;
            if (!cls_ya.copy_from(cur_ya) || !cls_yd.copy_from(cur_yd)) { oom = true; return; }
            for (size_t i = 0; i < crecs.len; ++i) {
                uint32_t st = crecs.data[i].node;
                uint8_t sk = tv.kind(st);
                if (sk == PRISM_AST_ASSIGN) tv.each_role(st, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept { if (!tv.collect_store_or_del_names(t, false, false, cls_u)) oom = true; });
                else if (sk == PRISM_AST_ANN_ASSIGN || sk == PRISM_AST_AUG_ASSIGN) { if (!tv.collect_store_or_del_names(tv.first_role(st, PRISM_ROLE_TARGET), false, false, cls_u)) oom = true; }
                else if (sk == PRISM_AST_IMPORT) tv.each_role(st, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                    ByteSpan an = tv.name(al), aas = tv.aux(al);
                    if (span_eq_cstr(an, "yaml") || (span_eq_cstr(an, "ruamel.yaml") && aas.len > 0)) {
                        if (!cls_ya.insert(TapeView::alias_bound_name(an, aas, true))) oom = true;
                    }
                });
                else if (sk == PRISM_AST_IMPORT_FROM && tv.extra(st) == 0) {
                    ByteSpan mod = tv.name(st);
                    if (span_eq_cstr(mod, "yaml") || span_eq_cstr(mod, "ruamel.yaml")) {
                        tv.each_role(st, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                            ByteSpan an = tv.name(al);
                            if (span_eq_cstr(an, "*")) {
                                if (!cls_yd.set(prism::ds::cspan("load"), prism::ds::cspan("load")) ||
                                    !cls_yd.set(prism::ds::cspan("unsafe_load"), prism::ds::cspan("unsafe_load"))) oom = true;
                            } else if (span_eq_cstr(an, "load") || span_eq_cstr(an, "unsafe_load")) {
                                if (!cls_yd.set(TapeView::alias_bound_name(an, tv.aux(al), false), an)) oom = true;
                            }
                        });
                    } else if (span_eq_cstr(mod, "ruamel")) {
                        tv.each_role(st, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                            if (span_eq_cstr(tv.name(al), "yaml")) {
                                if (!cls_ya.insert(TapeView::alias_bound_name(tv.name(al), tv.aux(al), false))) oom = true;
                            }
                        });
                    }
                }
                if (oom) return;
            }
            StrSet cs, cu;
            if (!cs.copy_from(cur_safe) || !cs.sub_all(cls_u) ||
                !cu.copy_from(cur_unsafe) || !cu.add_all(cls_u)) {
                oom = true;
                return;
            }
            for (size_t i = 0; i < cb.len; ++i) {
                walk_scope_for_calls(cb.data[i], cs, cu, cls_ya, cls_yd, &next_me, empty_cb, depth + 1u);
                if (oom) return;
            }
            return;
        }
        if (k == PRISM_AST_LIST_COMP || k == PRISM_AST_SET_COMP || k == PRISM_AST_DICT_COMP || k == PRISM_AST_GENERATOR_EXP) {
            StrSet cu, cy, next_cb, ns_safe, ns_unsafe;
            tv.each_role(cur, PRISM_ROLE_GENERATORS, [&](uint32_t g) noexcept {
                if (!tv.collect_store_or_del_names(tv.first_role(g, PRISM_ROLE_TARGET), false, false, cu)) oom = true;
            });
            if (oom) return;
            if (!cy.copy_from(cur_ya) || (cu.contains_cstr("yaml") && !cy.insert_cstr("yaml")) ||
                !next_cb.copy_from(cur_cb) || !next_cb.add_all(cu) ||
                !ns_safe.copy_from(cur_safe) || !ns_safe.sub_all(cu) ||
                !ns_unsafe.copy_from(cur_unsafe) || !ns_unsafe.add_all(cu)) {
                oom = true;
                return;
            }
            tv.each_child(cur, [&](uint32_t ch, uint8_t) noexcept {
                if (oom) return;
                uint8_t ck = tv.kind(ch);
                if (ck != PRISM_AST_IDENT_STR && ck != PRISM_AST_NONE_SLOT && ck != PRISM_AST_CMP_OP) {
                    walk_scope_for_calls(ch, ns_safe, ns_unsafe, cy, cur_yd, me, next_cb, depth + 1u);
                }
            });
            return;
        }
        if (k == PRISM_AST_LAMBDA) {
            StrSet empty_cb;
            uint32_t args = tv.func_args_node(cur);
            if (args != PRISM_NONE_U32) {
                tv.each_role(args, PRISM_ROLE_DEFAULTS, [&](uint32_t d) noexcept { if (!oom) walk_scope_for_calls(d, cur_safe, cur_unsafe, cur_ya, cur_yd, me, empty_cb, depth + 1u); });
                if (oom) return;
                tv.each_role(args, PRISM_ROLE_KW_DEFAULTS, [&](uint32_t d) noexcept {
                    if (!oom && tv.kind(d) != PRISM_AST_NONE_SLOT) walk_scope_for_calls(d, cur_safe, cur_unsafe, cur_ya, cur_yd, me, empty_cb, depth + 1u);
                });
                if (oom) return;
            }
            StrSet lp, ls, lu;
            if (!tv.collect_fn_params(cur, lp)) { oom = true; return; }
            const StrSet& bs = me ? *me->safe : cur_safe;
            const StrSet& bu = me ? *me->unsafe : cur_unsafe;
            const StrSet& bya = me ? *me->yaml_aliases : cur_ya;
            const StrMapSlab& byd = me ? *me->yaml_direct : cur_yd;
            if (!ls.copy_from(bs) || !ls.sub_all(lp) || !lu.copy_from(bu) || !lu.add_all(lp)) {
                oom = true;
                return;
            }
            walk_scope_for_calls(tv.first_role(cur, PRISM_ROLE_BODY), ls, lu, bya, byd, nullptr, cur_cb, depth + 1u);
            return;
        }
        if (k == PRISM_AST_CALL) {
            save_call_scope(cur, cur_safe, cur_unsafe, cur_ya, cur_yd, cur_cb);
            if (oom) return;
        }
        tv.each_child(cur, [&](uint32_t ch, uint8_t) noexcept {
            if (oom) return;
            uint8_t ck = tv.kind(ch);
            if (ck != PRISM_AST_IDENT_STR && ck != PRISM_AST_NONE_SLOT && ck != PRISM_AST_CMP_OP) {
                walk_scope_for_calls(ch, cur_safe, cur_unsafe, cur_ya, cur_yd, me, cur_cb, depth + 1u);
            }
        });
    }

    bool run_prescan() noexcept {
        if (!safe_yaml_loaders.insert_cstr("SafeLoader") || !safe_yaml_loaders.insert_cstr("CSafeLoader") ||
            !safe_yaml_loaders.insert_cstr("BaseLoader") || !safe_yaml_loaders.insert_cstr("CBaseLoader") ||
            !yaml_module_aliases.insert_cstr("yaml") ||
            !nullable_type_names.insert_cstr("None") || !nullable_type_names.insert_cstr("NoneType") ||
            !nullable_type_names.insert_cstr("Optional") || !nullable_type_names.insert_cstr("Any") ||
            !nullable_type_names.insert_cstr("object")) {
            return false;
        }

        if (!collect_ast_facts()) return false;
        bool needs_deep = needs_yaml_flow || needs_bare_raise_flow || needs_tarfile_check;
        if (needs_deep) {
            if (!collect_detailed_ast_facts() || !collect_module_yaml_imports() || !propagate_safe_yaml_loaders()) return false;
        }
        if (needs_bare_raise_flow) {
            collect_stdlib_bindings();
            if (oom) return false;
            collect_except_helpers_and_nullables();
            if (oom) return false;
            SysExcGuardAnalyzer sa{
                tv, has_module_wildcard_import, nullable_type_names, stdlib_cb_mutated_attrs,
                stdlib_cb_rebound_names, sys_exc_info_aliases, sys_exception_aliases, sys_mod_aliases, {}
            };
            StrSet e1, e2, e3, e4;
            if (!sa.walk(body_stmts, e1, e2, e3, false, e4) || sa.oom) return false;
            sys_guarded_bare_raise_lines = static_cast<U32Set&&>(sa.guarded_lines);
            collect_unreachable_bare_raises();
            if (oom) return false;
        }
        if (needs_tarfile_flow) {
            TarfileScopeAnalyzer ta{tv, {}, {}, {}, false, {}, false, false};
            if (!ta.init(all_nodes)) {
                if (ta.depth_exceeded && !ta.oom) depth_exceeded = true;
                else oom = true;
                return false;
            }
            StrSet e;
            if (!ta.analyze_scope(body_stmts, e, e, e, e, true, false, e, e, e)) {
                if (ta.depth_exceeded && !ta.oom) depth_exceeded = true;
                else oom = true;
                return false;
            }
            exact_tarfile_extract_ids = static_cast<U32Set&&>(ta.exact_extract_ids);
            exact_tarfile_extractall_ids = static_cast<U32Set&&>(ta.exact_extractall_ids);
            pep706_filtered_extract_ids = static_cast<U32Set&&>(ta.pep706_filtered_ids);
        }
        if (needs_yaml_flow) {
            call_scopes_len = tv.t->node_count;
            if (call_scopes_len > size_t(-1) / sizeof(CallScopeEntry*)) return false;
            call_scopes = static_cast<CallScopeEntry**>(prism::rt::alloc_bytes(call_scopes_len * sizeof(CallScopeEntry*)));
            if (!call_scopes) return false;
            prism::rt::mem_set(call_scopes, 0, call_scopes_len * sizeof(CallScopeEntry*));
            StrSet empty_u, empty_cb;
            walk_scope_for_calls(tv.t->root_node, safe_yaml_loaders, empty_u, yaml_module_aliases, yaml_direct_load_funcs, nullptr, empty_cb);
            if (oom) return false;
        }
        return !oom;
    }

    // ============================================================ Emit rules (_defects_calls.py)

    uint32_t is_os_close_call(uint32_t node, ByteSpan* out_fd) const noexcept {
        if (node == PRISM_NONE_U32 || tv.kind(node) != PRISM_AST_CALL) return 0u;
        uint32_t fn = tv.first_role(node, PRISM_ROLE_FUNC);
        if (fn != PRISM_NONE_U32 && tv.kind(fn) == PRISM_AST_ATTRIBUTE && span_eq_cstr(tv.name(fn), "close")) {
            uint32_t rv = tv.first_role(fn, PRISM_ROLE_VALUE);
            if (rv != PRISM_NONE_U32 && tv.is_name_eq(rv, "os") && tv.count_role(node, PRISM_ROLE_ARGS) == 1u) {
                uint32_t a0 = tv.first_role(node, PRISM_ROLE_ARGS);
                if (a0 != PRISM_NONE_U32 && tv.kind(a0) == PRISM_AST_NAME) {
                    if (out_fd) *out_fd = tv.name(a0);
                    return 1u;
                }
            }
        }
        return 0u;
    }

    bool is_neg1(uint32_t expr) const noexcept {
        int32_t v = 0;
        if (expr != PRISM_NONE_U32 && tv.kind(expr) == PRISM_AST_UNARY_OP && tv.extra(expr) == PRISM_UNARYOP_USUB) {
            uint32_t op = tv.first_role(expr, PRISM_ROLE_OPERAND);
            return op != PRISM_NONE_U32 && tv.is_const_int(op, &v) && v == 1;
        }
        return false;
    }

    bool is_int0(uint32_t expr) const noexcept {
        int32_t v = -1;
        return expr != PRISM_NONE_U32 && tv.is_const_int(expr, &v) && v == 0;
    }

    void if_fd_guard(uint32_t test, StrSet& gn, StrSet& gneg, StrSet& gnf, StrSet& gpf, uint32_t depth = 0) const noexcept {
        if (test == PRISM_NONE_U32 || depth > 128u) return;
        uint8_t k = tv.kind(test);
        if (k == PRISM_AST_BOOL_OP && tv.extra(test) == PRISM_BOOLOP_AND) {
            tv.each_role(test, PRISM_ROLE_VALUES, [&](uint32_t p) noexcept { if_fd_guard(p, gn, gneg, gnf, gpf, depth + 1u); });
            return;
        }
        if (k == PRISM_AST_UNARY_OP && tv.extra(test) == PRISM_UNARYOP_NOT) {
            uint32_t op = tv.first_role(test, PRISM_ROLE_OPERAND);
            if (op != PRISM_NONE_U32 && tv.kind(op) == PRISM_AST_NAME) oom_ok(gnf.insert(tv.name(op)));
            return;
        }
        if (k == PRISM_AST_NAME) { oom_ok(gpf.insert(tv.name(test))); return; }
        if (k == PRISM_AST_COMPARE && tv.count_role(test, PRISM_ROLE_OPS) == 1u && tv.count_role(test, PRISM_ROLE_COMPARATORS) == 1u) {
            uint32_t op = tv.extra(tv.first_role(test, PRISM_ROLE_OPS));
            uint32_t l = tv.first_role(test, PRISM_ROLE_LEFT);
            uint32_t r = tv.first_role(test, PRISM_ROLE_COMPARATORS);
            bool bv = false;
            if (op == PRISM_CMPOP_ISNOT) {
                if (tv.kind(l) == PRISM_AST_NAME && tv.is_const_none(r)) oom_ok(gn.insert(tv.name(l)));
                else if (tv.kind(r) == PRISM_AST_NAME && tv.is_const_none(l)) oom_ok(gn.insert(tv.name(r)));
            } else if (op == PRISM_CMPOP_IS || op == PRISM_CMPOP_EQ) {
                if (tv.kind(l) == PRISM_AST_NAME && tv.is_const_bool(r, &bv)) oom_ok((bv ? gpf : gnf).insert(tv.name(l)));
                else if (tv.kind(r) == PRISM_AST_NAME && tv.is_const_bool(l, &bv)) oom_ok((bv ? gpf : gnf).insert(tv.name(r)));
            } else if (op == PRISM_CMPOP_GTE) {
                if (tv.kind(l) == PRISM_AST_NAME && is_int0(r)) oom_ok(gneg.insert(tv.name(l)));
            } else if (op == PRISM_CMPOP_LTE) {
                if (tv.kind(r) == PRISM_AST_NAME && is_int0(l)) oom_ok(gneg.insert(tv.name(r)));
            } else if (op == PRISM_CMPOP_NOTEQ) {
                if (tv.kind(l) == PRISM_AST_NAME && is_neg1(r)) oom_ok(gneg.insert(tv.name(l)));
                else if (tv.kind(r) == PRISM_AST_NAME && is_neg1(l)) oom_ok(gneg.insert(tv.name(r)));
            }
        }
    }

    void check_if_assert_compare(uint32_t node) noexcept {
        uint8_t k = tv.kind(node);
        if (k == PRISM_AST_IF) {
            uint32_t test = tv.first_role(node, PRISM_ROLE_TEST);
            if (test != PRISM_NONE_U32 && tv.kind(test) == PRISM_AST_BOOL_OP && tv.extra(test) == PRISM_BOOLOP_OR) {
                Buf<uint32_t> vals;
                if (!tv.role_children(test, PRISM_ROLE_VALUES, vals)) { oom = true; return; }
                for (size_t i = 1u; i < vals.len; ++i) {
                    ByteSpan sv{};
                    if (tv.is_const_str(vals.data[i], &sv) && sv.len > 0) {
                        Buf<uint8_t> d;
                        if (!str_append_cstr(d, "Always-truthy string literal ") ||
                            !str_append_py_repr(d, sv) ||
                            !str_append_cstr(d, " in `or` condition makes subsequent branches unreachable")) {
                            oom = true;
                            return;
                        }
                        add("if_or_nonempty_str_always_true", "high", tv.line(node), ByteSpan{d.data, d.len}, "isolated_hook_and_boundary_tests");
                        if (oom) return;
                        break;
                    }
                }
            }
            Buf<uint32_t> oe;
            if (!tv.role_children(node, PRISM_ROLE_ORELSE, oe)) { oom = true; return; }
            if (oe.len == 1u && tv.kind(oe.data[0]) == PRISM_AST_IF) {
                struct SeenCond { uint32_t first_ln; uint32_t first_if; ByteSpan first_body_dump; };
                SpanMap<SeenCond> seen_conds;
                uint32_t cur = node;
                while (cur != PRISM_NONE_U32 && tv.kind(cur) == PRISM_AST_IF) {
                    uint32_t ct = tv.first_role(cur, PRISM_ROLE_TEST);
                    Buf<uint32_t> tns; Buf<uint8_t> vis;
                    if (!tv.walk_bfs_safe(ct, tns, vis)) { oom = true; return; }
                    bool stateful = false;
                    for (size_t i = 0; i < tns.len; ++i) {
                        if (tv.kind(tns.data[i]) == PRISM_AST_CALL) {
                            uint32_t cf = tv.first_role(tns.data[i], PRISM_ROLE_FUNC);
                            if (!(cf != PRISM_NONE_U32 && tv.kind(cf) == PRISM_AST_NAME && is_pure_call_name(tv.name(cf)))) {
                                stateful = true; break;
                            }
                        }
                    }
                    if (!stateful) {
                        ByteSpan cd = tv.meta_str(cur, PRISM_META_DUMP_TEST);
                        if (cd.len) {
                            SeenCond* prev = oom_ptr(seen_conds.upsert(cd.ptr, cd.len));
                            if (!prev) { oom = true; return; }
                            if (prev->first_ln == 0) {
                                prev->first_ln = tv.line(cur);
                                prev->first_if = cur;
                                prev->first_body_dump = ByteSpan{nullptr, 0};
                            } else {
                                if (!prev->first_body_dump.ptr) {
                                    prev->first_body_dump = tv.meta_str(prev->first_if, PRISM_META_DUMP_BODY);
                                }
                                ByteSpan bd = tv.meta_str(cur, PRISM_META_DUMP_BODY);
                                if (!(bd == prev->first_body_dump)) {
                                    Buf<uint8_t> d;
                                    if (!str_append_cstr(d, "Duplicate `elif` condition matching L") ||
                                        !str_append_u32_dec(d, prev->first_ln) ||
                                        !str_append_cstr(d, " with distinct branch body (unreachable code)")) {
                                        oom = true;
                                        return;
                                    }
                                    add("duplicate_if_elif_condition", "high", tv.line(cur), ByteSpan{d.data, d.len}, "isolated_hook_and_boundary_tests");
                                    if (oom) return;
                                }
                            }
                        }
                    }
                    Buf<uint32_t> coe;
                    if (!tv.role_children(cur, PRISM_ROLE_ORELSE, coe)) { oom = true; return; }
                    if (coe.len == 1u && tv.kind(coe.data[0]) == PRISM_AST_IF) cur = coe.data[0];
                    else break;
                }
            }
        } else if (k == PRISM_AST_ASSERT) {
            uint32_t t = tv.first_role(node, PRISM_ROLE_TEST);
            uint32_t msg = tv.first_role(node, PRISM_ROLE_MSG);
            if (t != PRISM_NONE_U32 && tv.kind(t) == PRISM_AST_TUPLE && tv.count_role(t, PRISM_ROLE_ELTS) >= 2u && msg == PRISM_NONE_U32) {
                add_cstr("assert_nonempty_tuple_always_true", "high", tv.line(node),
                         "Non-empty tuple assertion `assert (cond, msg)` is always truthy and never fails",
                         "isolated_hook_and_boundary_tests");
            }
        } else if (k == PRISM_AST_COMPARE && tv.count_role(node, PRISM_ROLE_OPS) == 1u && tv.count_role(node, PRISM_ROLE_COMPARATORS) == 1u) {
            uint32_t op = tv.extra(tv.first_role(node, PRISM_ROLE_OPS));
            if (op == PRISM_CMPOP_IN || op == PRISM_CMPOP_NOTIN) {
                ByteSpan sv{};
                if (tv.is_const_str(tv.first_role(node, PRISM_ROLE_COMPARATORS), &sv) &&
                    prism::ds::utf8_codepoint_len(sv.ptr, sv.len) >= 2u) {
                    if (match_in_parenthesized_str(tv.line_text(tv.line(node)))) {
                        Buf<uint8_t> d;
                        if (!str_append_cstr(d, "Membership check against parenthesized string (") ||
                            !str_append_py_repr(d, sv) ||
                            !str_append_cstr(d, ") performs substring match; add trailing comma for a tuple or use `==`")) {
                            oom = true;
                            return;
                        }
                        add("in_parenthesized_str_not_tuple", "high", tv.line(node), ByteSpan{d.data, d.len}, "allowlist_and_constant_time");
                    }
                }
            }
        }
    }

    void check_try_double_os_close(uint32_t node) noexcept {
        // Trap 3 parity: called for PRISM_AST_TRY ONLY, never PRISM_AST_TRY_STAR!
        Buf<uint32_t> body; oom_ok(tv.role_children(node, PRISM_ROLE_BODY, body));
        StrSet inner_closed;
        StrMapSlab cleared; // fd -> "none" | "neg"
        struct BoolInfo { ByteSpan flag_nm; uint8_t flag_val; size_t after_idx; uint8_t valid; };
        SpanMap<BoolInfo> bool_flag;
        for (size_t idx = 0; idx < body.len; ++idx) {
            bool next_exits = (idx + 1u < body.len) && (tv.kind(body.data[idx + 1u]) == PRISM_AST_RETURN || tv.kind(body.data[idx + 1u]) == PRISM_AST_BREAK);
            if (next_exits) continue;
            uint32_t st = body.data[idx];
            ByteSpan fd_nm{};
            if (tv.kind(st) == PRISM_AST_EXPR && is_os_close_call(tv.first_role(st, PRISM_ROLE_VALUE), &fd_nm) && idx + 1u < body.len) {
                uint32_t nxt = body.data[idx + 1u];
                uint8_t sk = 0; // 1=none, 2=neg
                bool has_bf = false; ByteSpan bf_nm{}; bool bf_val = false;
                if (tv.kind(nxt) == PRISM_AST_ASSIGN && tv.count_role(nxt, PRISM_ROLE_TARGETS) == 1u) {
                    uint32_t t0 = tv.first_role(nxt, PRISM_ROLE_TARGETS);
                    uint32_t v = tv.first_role(nxt, PRISM_ROLE_VALUE);
                    if (tv.kind(t0) == PRISM_AST_NAME) {
                        if (tv.name(t0) == fd_nm) {
                            if (tv.is_const_none(v)) sk = 1;
                            else if (is_neg1(v)) sk = 2;
                        }
                        if (tv.is_const_bool(v, &bf_val)) { has_bf = true; bf_nm = tv.name(t0); }
                    }
                }
                if (sk != 0 && !inner_closed.contains(fd_nm)) {
                    if (idx + 2u < body.len) oom_ok(cleared.set(fd_nm, sk == 1 ? prism::ds::cspan("none") : prism::ds::cspan("neg")));
                } else if (has_bf && !inner_closed.contains(fd_nm)) {
                    if (idx + 2u < body.len) {
                        BoolInfo* bi = oom_ptr(bool_flag.upsert(fd_nm.ptr, fd_nm.len));
                        if (bi) *bi = BoolInfo{bf_nm, static_cast<uint8_t>(bf_val ? 1 : 0), idx + 2u, 1};
                    }
                } else {
                    oom_ok(inner_closed.insert(fd_nm));
                    oom_ok(cleared.set(fd_nm, ByteSpan{nullptr, 0}));
                    BoolInfo* bi = oom_ptr(bool_flag.upsert(fd_nm.ptr, fd_nm.len));
                    if (bi) bi->valid = 0;
                }
            }
        }
        bool any_bf = false;
        for (size_t i = 0; i < bool_flag.cap; ++i) if (bool_flag.table[i].used && bool_flag.table[i].val.valid) { any_bf = true; break; }
        bool any_cl = false;
        for (size_t i = 0; i < cleared.map.cap; ++i) if (cleared.map.table[i].used && cleared.map.table[i].val.ptr) { any_cl = true; break; }
        if (inner_closed.empty() && !any_cl && !any_bf) return;

        for (size_t i = 0; i < bool_flag.cap; ++i) {
            auto& e = bool_flag.table[i];
            if (!e.used || !e.val.valid) continue;
            StrSet tail_st;
            for (size_t ti = e.val.after_idx; ti < body.len; ++ti) oom_ok(tv.collect_store_or_del_names(body.data[ti], true, true, tail_st));
            if (tail_st.contains(e.val.flag_nm)) { e.val.valid = 0; inner_closed.insert(ByteSpan{e.ptr, e.len}); }
        }

        Buf<uint32_t> hs; oom_ok(tv.role_children(node, PRISM_ROLE_HANDLERS, hs));
        for (size_t hi = 0; hi < hs.len; ++hi) {
            uint32_t h = hs.data[hi];
            StrSet rebound;
            oom_ok(tv.collect_store_or_del_names(h, true, true, rebound));
            if (tv.name(h).len) oom_ok(rebound.insert(tv.name(h)));
            SpanMap<uint32_t> cc_in_h;
            Buf<uint32_t> hns; Buf<uint8_t> vis; oom_ok(tv.walk_bfs_safe(h, hns, vis));
            for (size_t j = 0; j < hns.len; ++j) {
                ByteSpan cfd{};
                if (is_os_close_call(hns.data[j], &cfd)) {
                    uint32_t* cnt = oom_ptr(cc_in_h.upsert(cfd.ptr, cfd.len)); if (cnt) ++(*cnt);
                }
            }
            auto walk_h = [&](auto& self, uint32_t cur, const StrSet& gn, const StrSet& gneg,
                              const StrSet& gnf, const StrSet& gpf, uint32_t d) noexcept -> void {
                if (cur == PRISM_NONE_U32 || d > 256u) return;
                if (tv.kind(cur) == PRISM_AST_IF) {
                    uint32_t t = tv.first_role(cur, PRISM_ROLE_TEST);
                    self(self, t, gn, gneg, gnf, gpf, d + 1u);
                    StrSet an, aneg, anf, apf;
                    oom_ok(an.copy_from(gn)); oom_ok(aneg.copy_from(gneg)); oom_ok(anf.copy_from(gnf)); oom_ok(apf.copy_from(gpf));
                    if_fd_guard(t, an, aneg, anf, apf);
                    tv.each_role(cur, PRISM_ROLE_BODY, [&](uint32_t b) noexcept { self(self, b, an, aneg, anf, apf, d + 1u); });
                    StrSet enf, epf; oom_ok(enf.copy_from(gnf)); oom_ok(epf.copy_from(gpf));
                    ByteSpan sf_nm{}; bool sf_has = false, sf_pol = false;
                    if (tv.kind(t) == PRISM_AST_NAME) { sf_nm = tv.name(t); sf_has = true; sf_pol = true; }
                    else if (tv.kind(t) == PRISM_AST_UNARY_OP && tv.extra(t) == PRISM_UNARYOP_NOT && tv.kind(tv.first_role(t, PRISM_ROLE_OPERAND)) == PRISM_AST_NAME) {
                        sf_nm = tv.name(tv.first_role(t, PRISM_ROLE_OPERAND)); sf_has = true; sf_pol = false;
                    } else if (tv.kind(t) == PRISM_AST_COMPARE && tv.count_role(t, PRISM_ROLE_OPS) == 1u && tv.count_role(t, PRISM_ROLE_COMPARATORS) == 1u) {
                        uint32_t op = tv.extra(tv.first_role(t, PRISM_ROLE_OPS));
                        uint32_t l = tv.first_role(t, PRISM_ROLE_LEFT), r = tv.first_role(t, PRISM_ROLE_COMPARATORS);
                        bool bv = false;
                        if (op == PRISM_CMPOP_IS || op == PRISM_CMPOP_EQ) {
                            if (tv.kind(l) == PRISM_AST_NAME && tv.is_const_bool(r, &bv)) { sf_nm = tv.name(l); sf_has = true; sf_pol = bv; }
                            else if (tv.kind(r) == PRISM_AST_NAME && tv.is_const_bool(l, &bv)) { sf_nm = tv.name(r); sf_has = true; sf_pol = bv; }
                        }
                    }
                    if (sf_has) (sf_pol ? enf : epf).insert(sf_nm);
                    tv.each_role(cur, PRISM_ROLE_ORELSE, [&](uint32_t o) noexcept { self(self, o, gn, gneg, enf, epf, d + 1u); });
                    return;
                }
                ByteSpan fd_nm{};
                if (is_os_close_call(cur, &fd_nm)) {
                    const BoolInfo* bf = bool_flag.find(fd_nm.ptr, fd_nm.len);
                    bool bvalid = bf && bf->valid;
                    bool bguard = bvalid && !rebound.contains(bf->flag_nm) &&
                                  ((bf->flag_val == 1 && gnf.contains(bf->flag_nm)) || (bf->flag_val == 0 && gpf.contains(bf->flag_nm)));
                    ByteSpan clv{}; bool has_cl = cleared.get(fd_nm, &clv);
                    const uint32_t* hc = cc_in_h.find(fd_nm.ptr, fd_nm.len);
                    bool is_guarded = !inner_closed.contains(fd_nm) && !rebound.contains(fd_nm) && hc && *hc == 1u &&
                                      ((has_cl && span_eq_cstr(clv, "none") && gn.contains(fd_nm)) ||
                                       (has_cl && span_eq_cstr(clv, "neg") && gneg.contains(fd_nm)) || bguard);
                    if ((inner_closed.contains(fd_nm) || has_cl || bvalid) && !is_guarded) {
                        Buf<uint8_t> d;
                        if (!str_append_cstr(d, "`os.close(") ||
                            !str_append_span(d, fd_nm) ||
                            !str_append_cstr(d, ")` called both mid-try and in `except` handler (EBADF / CWE-675 FD-reuse risk)")) {
                            oom = true; return;
                        }
                        add("double_os_close_in_except", "high", tv.line(cur), ByteSpan{d.data, d.len}, "atomic_persistence_and_fds");
                    }
                }
                tv.each_child(cur, [&](uint32_t ch, uint8_t) noexcept {
                    uint8_t ck = tv.kind(ch);
                    if (ck != PRISM_AST_IDENT_STR && ck != PRISM_AST_NONE_SLOT && ck != PRISM_AST_CMP_OP) {
                        self(self, ch, gn, gneg, gnf, gpf, d + 1u);
                    }
                });
            };
            StrSet e1, e2, e3, e4;
            tv.each_role(h, PRISM_ROLE_BODY, [&](uint32_t hst) noexcept { walk_h(walk_h, hst, e1, e2, e3, e4, 0u); });
        }
    }

    void check_for_and_bare_raise(uint32_t node) noexcept {
        uint8_t k = tv.kind(node);
        if (k == PRISM_AST_FOR) {
            uint32_t it = tv.first_role(node, PRISM_ROLE_ITER);
            ByteSpan iter_name{};
            if (it != PRISM_NONE_U32 && tv.kind(it) == PRISM_AST_NAME) {
                iter_name = tv.name(it);
            } else if (it != PRISM_NONE_U32 && tv.kind(it) == PRISM_AST_CALL &&
                       tv.count_role(it, PRISM_ROLE_ARGS) == 0 && tv.count_role(it, PRISM_ROLE_KEYWORDS) == 0) {
                uint32_t fn = tv.first_role(it, PRISM_ROLE_FUNC);
                if (fn != PRISM_NONE_U32 && tv.kind(fn) == PRISM_AST_ATTRIBUTE) {
                    ByteSpan at = tv.name(fn);
                    uint32_t rv = tv.first_role(fn, PRISM_ROLE_VALUE);
                    if ((span_eq_cstr(at, "keys") || span_eq_cstr(at, "items") || span_eq_cstr(at, "values")) &&
                        rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME) {
                        iter_name = tv.name(rv);
                    }
                }
            }
            if (iter_name.len > 0) {
                Buf<uint32_t> fb; oom_ok(tv.role_children(node, PRISM_ROLE_BODY, fb));
                uint32_t mut_ln = block_mutates_iter_without_exit(tv, fb, iter_name);
                if (mut_ln > 0) {
                    Buf<uint8_t> d;
                    if (!str_append_cstr(d, "Mutates `") || !str_append_span(d, iter_name) ||
                        !str_append_cstr(d, "` while iterating directly over it (L") ||
                        !str_append_u32_dec(d, tv.line(node)) ||
                        !str_append_cstr(d, "); raises RuntimeError on dict/OrderedDict")) {
                        oom = true; return;
                    }
                    add("mutate_dict_during_iteration", "critical", mut_ln, ByteSpan{d.data, d.len}, "isolated_hook_and_boundary_tests");
                }
            }
        } else if (k == PRISM_AST_RAISE && tv.first_role(node, PRISM_ROLE_EXC) == PRISM_NONE_U32) {
            uint32_t ln = tv.line(node);
            if (!except_lines.contains(ln) && !except_helper_lines.contains(ln) &&
                !unreachable_bare_raise_lines.contains(ln) && !sys_guarded_bare_raise_lines.contains(ln)) {
                if (!match_bare_raise_suppress_comment(tv.line_text(ln))) {
                    add_cstr("bare_raise_outside_except", "high", ln,
                             "Bare `raise` outside an `except` block raises RuntimeError: No active exception to reraise",
                             "isolated_hook_and_boundary_tests");
                }
            }
        }
    }

    void check_call_regex_and_str(uint32_t node) noexcept {
        uint32_t fn = tv.first_role(node, PRISM_ROLE_FUNC);
        if (fn == PRISM_NONE_U32 || tv.kind(fn) != PRISM_AST_ATTRIBUTE) return;
        ByteSpan attr = tv.name(fn);
        uint32_t rv = tv.first_role(fn, PRISM_ROLE_VALUE);
        Buf<uint32_t> args; oom_ok(tv.role_children(node, PRISM_ROLE_ARGS, args));
        bool is_re_mod = (rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME &&
                          (span_eq_cstr(tv.name(rv), "re") || span_eq_cstr(tv.name(rv), "regex")));
        if (is_re_mod && (span_eq_cstr(attr, "sub") || span_eq_cstr(attr, "subn")) && args.len == 4u && is_re_flag_expr(tv, args.data[3])) {
            Buf<uint8_t> d;
            if (!str_append_char(d, '`') || !str_append_span(d, tv.name(rv)) || !str_append_char(d, '.') ||
                !str_append_span(d, attr) || !str_append_cstr(d, "` passes regex flag as positional 4th arg (`count`), not `flags=`")) {
                oom = true; return;
            }
            add("re_sub_flags_as_count_bug", "high", tv.line(node), ByteSpan{d.data, d.len}, "isolated_hook_and_boundary_tests");
        }
        if (is_re_mod && span_eq_cstr(attr, "split") && args.len == 3u && is_re_flag_expr(tv, args.data[2])) {
            Buf<uint8_t> d;
            if (!str_append_char(d, '`') || !str_append_span(d, tv.name(rv)) ||
                !str_append_cstr(d, ".split` passes regex flag as positional 3rd arg (`maxsplit`), not `flags=`")) {
                oom = true; return;
            }
            add("re_split_flags_as_maxsplit_bug", "high", tv.line(node), ByteSpan{d.data, d.len}, "isolated_hook_and_boundary_tests");
        }
        if (is_re_mod && is_re_func_name(attr)) {
            uint32_t pat_e = args.len > 0 ? args.data[0] : PRISM_NONE_U32;
            if (pat_e == PRISM_NONE_U32) tv.has_kw_name(node, "pattern", &pat_e);
            ByteSpan pat{};
            if (pat_e != PRISM_NONE_U32 && tv.is_const_str(pat_e, &pat)) {
                if (pat.contains_byte(0x08u)) {
                    ByteSpan lt = tv.line_text(tv.line(node));
                    if (!lt.contains("\\u0008", 6) && !lt.contains("\\x08", 4)) {
                        add_cstr("nonraw_regex_backspace_escape", "high", tv.line(node),
                                 "Non-raw string literal in regex contains `\\b` parsed as ASCII backspace `\\x08` instead of word boundary `r'\\b'`",
                                 "isolated_hook_and_boundary_tests");
                    }
                }
                if (has_nested_quantifier_redos(pat) &&
                    !(is_unanchored_re_func(attr) && is_tailfree_single_atomic_group(pat))) {
                    size_t p = 0, cp = 0;
                    while (p < pat.len && cp < 60u) { prism::ds::utf8_next(pat.ptr, pat.len, p); ++cp; }
                    Buf<uint8_t> d;
                    if (!str_append_cstr(d, "Regex pattern ") ||
                        !str_append_py_repr(d, ByteSpan{pat.ptr, p}) ||
                        !str_append_cstr(d, " contains nested unbounded quantifiers (catastrophic backtracking / ReDoS CWE-1333)")) {
                        oom = true;
                        return;
                    }
                    add("redos_nested_quantifier", "high", tv.line(node), ByteSpan{d.data, d.len}, "safe_eval_and_parsers");
                }
            }
        }
        if ((span_eq_cstr(attr, "lstrip") || span_eq_cstr(attr, "rstrip")) && args.len == 1u) {
            ByteSpan s{};
            if (tv.is_const_str(args.data[0], &s)) {
                size_t cp_len = 0, alpha_cnt = 0;
                Buf<uint32_t> uniq_cps;
                size_t pos = 0;
                while (pos < s.len) {
                    uint32_t cp = prism::ds::utf8_next(s.ptr, s.len, pos);
                    ++cp_len;
                    if (is_py_alpha_cp(cp)) ++alpha_cnt;
                    bool found = false;
                    for (size_t u = 0; u < uniq_cps.len; ++u) if (uniq_cps.data[u] == cp) { found = true; break; }
                    if (!found && !uniq_cps.push(cp)) { oom = true; return; }
                }
                if (cp_len >= 4u && alpha_cnt >= 3u && uniq_cps.len >= 4u && is_path_prefix_hint_ci(s, &oom)) {
                    const char* repl = span_eq_cstr(attr, "lstrip") ? "removeprefix" : "removesuffix";
                    const char* scar = span_eq_cstr(attr, "lstrip") ? "str_lstrip_charset_bug" : "str_rstrip_charset_bug";
                    Buf<uint8_t> d;
                    if (!str_append_cstr(d, "`.") || !str_append_span(d, attr) || !str_append_char(d, '(') ||
                        !str_append_py_repr(d, s) ||
                        !str_append_cstr(d, ")` strips any character in the set rather than the literal prefix/suffix; use `.") ||
                        !str_append_cstr(d, repl) || !str_append_char(d, '(') || !str_append_py_repr(d, s) ||
                        !str_append_cstr(d, ")`")) {
                        oom = true;
                        return;
                    }
                    add(scar, "high", tv.line(node), ByteSpan{d.data, d.len}, "safe_archive_and_paths");
                }
            }
        }
    }

    bool check_call_tarfile_extract(uint32_t node) noexcept {
        uint32_t fn = tv.first_role(node, PRISM_ROLE_FUNC);
        if (fn == PRISM_NONE_U32 || tv.kind(fn) != PRISM_AST_ATTRIBUTE) return false;
        ByteSpan attr = tv.name(fn);
        uint32_t rv = tv.first_role(fn, PRISM_ROLE_VALUE);
        bool is_ea = span_eq_cstr(attr, "extractall") &&
                     (exact_tarfile_extractall_ids.contains(node) ||
                      (rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME &&
                       (tarfile_vars.contains(tv.name(rv)) ||
                        span_contains_ci_ascii(tv.name(rv), "tar", &oom) ||
                        span_contains_ci_ascii(tv.name(rv), "tf", &oom) ||
                        span_contains_ci_ascii(tv.name(rv), "archive", &oom))));
        if (oom) return false;
        bool is_ex = span_eq_cstr(attr, "extract") && exact_tarfile_extract_ids.contains(node);
        bool raw_pep706 = pep706_filtered_extract_ids.contains(node);
        bool has_pep706 = raw_pep706 && guard_trusted(PRISM_TAPE_F_DISQ_DATA_FILTER_GUARD);
        if (!((is_ea || is_ex) && !tv.has_kw_name(node, "filter") && !has_pep706)) return false;

        ByteSpan recv_nm = (rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME) ? tv.name(rv) : ByteSpan{nullptr, 0};
        bool is_exact_tar = is_ex || exact_tarfile_extractall_ids.contains(node) ||
                            (recv_nm.len > 0 && tarfile_vars.contains(recv_nm));
        uint32_t nline = tv.line(node);
        if (recv_nm.len > 0) {
            for (size_t i = 0; i < all_nodes.len; ++i) {
                uint32_t zn = all_nodes.data[i];
                if (tv.kind(zn) == PRISM_AST_WITH && tv.line(zn) <= nline && nline <= tv.end_line(zn)) {
                    bool is_zip = false;
                    tv.each_role(zn, PRISM_ROLE_ITEMS, [&](uint32_t wi) noexcept {
                        if (is_zip) return;
                        uint32_t ov = tv.first_role(wi, PRISM_ROLE_OPTIONAL_VARS);
                        uint32_t ce = tv.first_role(wi, PRISM_ROLE_CONTEXT_EXPR);
                        if (ov != PRISM_NONE_U32 && tv.kind(ov) == PRISM_AST_NAME && tv.name(ov) == recv_nm &&
                            ce != PRISM_NONE_U32 && tv.kind(ce) == PRISM_AST_CALL) {
                            uint32_t cfn = tv.first_role(ce, PRISM_ROLE_FUNC);
                            if (cfn != PRISM_NONE_U32 && (tv.kind(cfn) == PRISM_AST_ATTRIBUTE || tv.kind(cfn) == PRISM_AST_NAME) &&
                                span_eq_cstr(tv.name(cfn), "ZipFile")) is_zip = true;
                        }
                    });
                    if (is_zip) return true;
                }
            }
        }

        // pre_window = "\n".join(code_lines[max(0, lineno - 26) : max(0, lineno - 1)])
        const auto& clines = tv.eff_code_lines();
        ByteSpan csrc = tv.code_src();
        size_t lo = nline > 26u ? static_cast<size_t>(nline - 26u) : 0u;
        size_t hi = nline > 1u ? static_cast<size_t>(nline - 1u) : 0u;
        if (hi > clines.len) hi = clines.len;
        Buf<uint8_t> pre;
        for (size_t li = lo; li < hi; ++li) {
            if (li > lo) oom_ok(pre.push('\n'));
            LineSpan ls = clines.data[li];
            if (!str_append_bytes(pre, csrc.ptr + ls.start, ls.end - ls.start)) { oom = true; return false; }
        }
        ByteSpan pre_sp{pre.data, pre.len};

        bool helper_valid = false;
        if (!has_any_module_wildcard_import) {
            uint32_t mv = PRISM_NONE_U32;
            if (tv.has_kw_name(node, "members", &mv) && mv != PRISM_NONE_U32 && tv.kind(mv) == PRISM_AST_CALL) {
                uint32_t hfn = tv.first_role(mv, PRISM_ROLE_FUNC);
                if (hfn != PRISM_NONE_U32 && tv.kind(hfn) == PRISM_AST_NAME) {
                    ByteSpan hname = tv.name(hfn);
                    uint32_t match_h = PRISM_NONE_U32, match_cnt = 0;
                    for (size_t i = 0; i < body_stmts.len; ++i) {
                        uint32_t st = body_stmts.data[i];
                        if (tv.kind(st) == PRISM_AST_FUNCTION_DEF && tv.name(st) == hname &&
                            tv.count_role(st, PRISM_ROLE_DECORATORS) == 0) {
                            match_h = st; ++match_cnt;
                        }
                    }
                    bool shadowed = false;
                    for (size_t fi = 0; fi < func_defs.len && !shadowed; ++fi) {
                        uint32_t fd = func_defs.data[fi];
                        if (tv.line(fd) <= nline && nline <= tv.end_line(fd)) {
                            StrSet ps; oom_ok(tv.collect_fn_params(fd, ps));
                            if (ps.contains(hname)) { shadowed = true; break; }
                            Buf<uint32_t> fb, sub; oom_ok(tv.role_children(fd, PRISM_ROLE_BODY, fb));
                            oom_ok(tv.iter_func_body_nodes(fb, false, sub));
                            for (size_t j = 0; j < sub.len; ++j) {
                                uint32_t s = sub.data[j];
                                if (tv.kind(s) == PRISM_AST_NAME && tv.name(s) == hname && (tv.has_ctx_store(s) || tv.has_ctx_del(s))) { shadowed = true; break; }
                                if ((tv.kind(s) == PRISM_AST_FUNCTION_DEF || tv.kind(s) == PRISM_AST_ASYNC_FUNCTION_DEF || tv.kind(s) == PRISM_AST_CLASS_DEF) && tv.name(s) == hname) { shadowed = true; break; }
                            }
                        }
                    }
                    if (match_cnt == 1u && !rebound_top_level_names.contains(hname) && !shadowed) {
                        Buf<uint32_t> hb, hsub; oom_ok(tv.role_children(match_h, PRISM_ROLE_BODY, hb));
                        oom_ok(tv.iter_func_body_nodes(hb, false, hsub));
                        bool has_rel = false, has_chk = false;
                        for (size_t j = 0; j < hsub.len; ++j) {
                            if (tv.kind(hsub.data[j]) == PRISM_AST_CALL) {
                                uint32_t cf = tv.first_role(hsub.data[j], PRISM_ROLE_FUNC);
                                if (cf != PRISM_NONE_U32 && tv.kind(cf) == PRISM_AST_ATTRIBUTE) {
                                    ByteSpan ca = tv.name(cf);
                                    if (span_eq_cstr(ca, "is_relative_to") || span_eq_cstr(ca, "commonpath")) has_rel = true;
                                    if (span_eq_cstr(ca, "isfile") || span_eq_cstr(ca, "isreg") || span_eq_cstr(ca, "issym") || span_eq_cstr(ca, "islnk")) has_chk = true;
                                }
                            }
                        }
                        if (has_rel && has_chk) helper_valid = true;
                    }
                }
            }
        }

        bool raw_hand = pre_sp.contains("TarSafe", 7) ||
                        ((pre_sp.contains("is_absolute", 11) || pre_sp.contains("isabs", 5) ||
                          pre_sp.contains("commonpath", 10) || pre_sp.contains("is_relative_to", 14) ||
                          pre_sp.contains("_safe_", 6)) &&
                         (pre_sp.contains("isfile", 6) || pre_sp.contains("isreg", 5) ||
                          pre_sp.contains("issym", 5) || pre_sp.contains("islnk", 5))) ||
                        helper_valid;
        bool has_hand = raw_hand && guard_trusted(PRISM_TAPE_F_DISQ_HAND_TAR_GUARD);
        bool is_zip_window = !is_exact_tar && src_find_window_contains_zip_ci(tv.src(), tv.line_text(nline), &oom);
        if (oom) return false;
        if (!has_hand && (is_exact_tar || !is_zip_window)) {
            const char* note = "";
            if (raw_pep706 && !guard_trusted(PRISM_TAPE_F_DISQ_DATA_FILTER_GUARD)) note = " [guard disqualified: data_filter_guard]";
            else if (raw_hand && !has_hand) note = " [guard disqualified: hand_tar_guard]";
            const char* scar = is_ex ? "tarfile_extract_no_filter" : "tarfile_extractall_no_filter";
            const char* lbl = is_ex ? "tarfile.extract()" : "tarfile.extractall()";
            Buf<uint8_t> d;
            if (!str_append_cstr(d, "Unfiltered `") || !str_append_cstr(d, lbl) ||
                !str_append_cstr(d, "` without `filter='data'` or explicit member/symlink validation (CWE-22 TarSlip)") ||
                !str_append_cstr(d, note)) {
                oom = true;
                return false;
            }
            add(scar, "high", nline, ByteSpan{d.data, d.len}, "safe_archive_and_paths");
        }
        return false;
    }

    void check_call_yaml_load(uint32_t node) noexcept {
        uint32_t fn = tv.first_role(node, PRISM_ROLE_FUNC);
        if (fn == PRISM_NONE_U32) return;
        const CallScopeEntry* cse = (call_scopes && node < call_scopes_len) ? call_scopes[node] : nullptr;
        const StrSet& scope_ya = cse ? cse->yaml_aliases : yaml_module_aliases;
        const StrMapSlab& scope_yd = cse ? cse->yaml_direct : yaml_direct_load_funcs;
        const StrSet& scope_safe = cse ? cse->safe : safe_yaml_loaders;
        StrSet empty_u;
        const StrSet& scope_unsafe = cse ? cse->unsafe : empty_u;

        ByteSpan yaml_kind{};
        bool raw_safe_ruamel = false;
        if (tv.kind(fn) == PRISM_AST_ATTRIBUTE) {
            uint32_t rv = tv.first_role(fn, PRISM_ROLE_VALUE);
            ByteSpan attr = tv.name(fn);
            if (rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME &&
                (span_eq_cstr(attr, "load") || span_eq_cstr(attr, "unsafe_load"))) {
                ByteSpan rid = tv.name(rv);
                if (scope_ya.contains(rid) || safe_ruamel_vars.contains(rid) || unsafe_ruamel_vars.contains(rid) ||
                    (span_eq_cstr(attr, "unsafe_load") && span_eq_cstr(rid, "yaml"))) {
                    yaml_kind = attr;
                    bool in_cb = cse && cse->comp_bound.contains(rid);
                    raw_safe_ruamel = span_eq_cstr(attr, "load") && safe_ruamel_vars.contains(rid) && !in_cb;
                }
            }
        } else if (tv.kind(fn) == PRISM_AST_NAME) {
            scope_yd.get(tv.name(fn), &yaml_kind);
        }
        if (yaml_kind.len == 0 || (raw_safe_ruamel && guard_trusted(PRISM_TAPE_F_DISQ_RUAMEL_SAFE_GUARD))) return;

        auto is_safe_expr = [&](auto& self, uint32_t expr, uint32_t d) noexcept -> bool {
            if (expr == PRISM_NONE_U32 || d > 64u) return false;
            uint8_t k = tv.kind(expr);
            if (k == PRISM_AST_IF_EXP) {
                return self(self, tv.first_role(expr, PRISM_ROLE_BODY), d + 1u) &&
                       self(self, tv.first_role(expr, PRISM_ROLE_ORELSE), d + 1u);
            }
            if (k == PRISM_AST_CALL) {
                uint32_t cf = tv.first_role(expr, PRISM_ROLE_FUNC);
                if (cf != PRISM_NONE_U32 && tv.kind(cf) == PRISM_AST_NAME) {
                    ByteSpan cn = tv.name(cf);
                    if (span_eq_cstr(cn, "getattr")) return is_safe_loader_value(expr, scope_safe, false, scope_ya);
                    if (scope_unsafe.contains(cn)) return false;
                    return safe_yaml_loader_funcs.contains(cn);
                }
                return false;
            }
            if (k == PRISM_AST_NAME && scope_unsafe.contains(tv.name(expr))) return false;
            return is_safe_loader_value(expr, scope_safe, true, scope_ya);
        };

        bool is_unsafe_load = span_eq_cstr(yaml_kind, "unsafe_load");
        bool raw_noqa = false;
        if (!is_unsafe_load) {
            uint32_t s = tv.line(node), e = tv.end_line(node);
            for (uint32_t ln = s; ln <= e; ++ln) if (tv.has_noqa_s506(ln)) { raw_noqa = true; break; }
        }
        bool has_safe = raw_noqa && guard_trusted(PRISM_TAPE_F_DISQ_NOQA_S506_GUARD);
        if (!is_unsafe_load) {
            uint32_t lv = PRISM_NONE_U32;
            if (tv.has_kw_name(node, "Loader", &lv) && is_safe_expr(is_safe_expr, lv, 0u)) has_safe = true;
            Buf<uint32_t> args; oom_ok(tv.role_children(node, PRISM_ROLE_ARGS, args));
            if (args.len >= 2u && is_safe_expr(is_safe_expr, args.data[1], 0u)) has_safe = true;
        }
        if (!has_safe) {
            const char* note = "";
            if (!is_unsafe_load && raw_safe_ruamel && !guard_trusted(PRISM_TAPE_F_DISQ_RUAMEL_SAFE_GUARD)) note = " [guard disqualified: ruamel_safe_yaml_guard]";
            else if (raw_noqa && !guard_trusted(PRISM_TAPE_F_DISQ_NOQA_S506_GUARD)) note = " [guard disqualified: noqa_s506_guard]";
            Buf<uint8_t> d;
            if (!str_append_cstr(d, "`yaml.") || !str_append_span(d, yaml_kind) ||
                !str_append_cstr(d, "()` called without SafeLoader/BaseLoader (arbitrary object deserialization CWE-502)") ||
                !str_append_cstr(d, note)) {
                oom = true; return;
            }
            add("unsafe_yaml_load", "critical", tv.line(node), ByteSpan{d.data, d.len}, "safe_eval_and_parsers");
        }
    }

    // ------------------------------------------------------------ Path & ZipFile guards

    bool is_dunder_file_tainted() noexcept {
        if (dunder_tainted_cached) return dunder_tainted_val;
        dunder_tainted_cached = true;
        U32Set safe_getattr;
        for (size_t i = 0; i < all_nodes.len; ++i) {
            uint32_t n = all_nodes.data[i];
            if (tv.kind(n) == PRISM_AST_CALL && tv.is_name_eq(tv.first_role(n, PRISM_ROLE_FUNC), "getattr") &&
                tv.count_role(n, PRISM_ROLE_KEYWORDS) == 0) {
                Buf<uint32_t> args; oom_ok(tv.role_children(n, PRISM_ROLE_ARGS, args));
                bool any_star = false;
                for (size_t ai = 0; ai < args.len; ++ai) if (tv.kind(args.data[ai]) == PRISM_AST_STARRED) any_star = true;
                ByteSpan s1{};
                if ((args.len == 2u || args.len == 3u) && !any_star && tv.is_const_str(args.data[1], &s1) && !is_dunder_file_reflect_name(s1)) {
                    oom_ok(safe_getattr.insert(tv.first_role(n, PRISM_ROLE_FUNC)));
                }
            }
        }
        for (size_t i = 0; i < all_nodes.len; ++i) {
            uint32_t n = all_nodes.data[i];
            uint8_t k = tv.kind(n);
            if (k == PRISM_AST_NAME) {
                ByteSpan id = tv.name(n);
                if (span_eq_cstr(id, "__file__") && (tv.has_ctx_store(n) || tv.has_ctx_del(n))) { dunder_tainted_val = true; return true; }
                if (span_eq_cstr(id, "getattr") && !safe_getattr.contains(n)) { dunder_tainted_val = true; return true; }
                if (!span_eq_cstr(id, "__file__") && is_dunder_file_reflect_name(id)) { dunder_tainted_val = true; return true; }
            } else if (k == PRISM_AST_ATTRIBUTE) {
                ByteSpan at = tv.name(n);
                if (span_eq_cstr(at, "__file__") && (tv.has_ctx_store(n) || tv.has_ctx_del(n))) { dunder_tainted_val = true; return true; }
                if (!span_eq_cstr(at, "__file__") && is_dunder_file_reflect_name(at)) { dunder_tainted_val = true; return true; }
            } else if (k == PRISM_AST_IMPORT_FROM) {
                ByteSpan m = tv.name(n);
                if (m.len > 0) {
                    size_t dot = m.len; for (size_t p = 0; p < m.len; ++p) if (m.ptr[p] == '.') { dot = p; break; }
                    if (is_dunder_file_reflect_name(ByteSpan{m.ptr, dot})) { dunder_tainted_val = true; return true; }
                }
            } else if (k == PRISM_AST_KEYWORD && span_eq_cstr(tv.name(n), "__file__")) {
                dunder_tainted_val = true; return true;
            } else if (k == PRISM_AST_CONSTANT) {
                ByteSpan sv{};
                if (tv.is_const_str(n, &sv) && sv.contains("__file__", 8)) { dunder_tainted_val = true; return true; }
                if (tv.is_const_bytes(n, &sv) && sv.contains("__file__", 8)) { dunder_tainted_val = true; return true; }
            } else if (k == PRISM_AST_GLOBAL || k == PRISM_AST_NONLOCAL) {
                bool bad = false;
                tv.each_role(n, PRISM_ROLE_NAMES, [&](uint32_t idn) noexcept { if (span_eq_cstr(tv.name(idn), "__file__")) bad = true; });
                if (bad) { dunder_tainted_val = true; return true; }
            } else if (k == PRISM_AST_ARG || k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF ||
                       k == PRISM_AST_CLASS_DEF || k == PRISM_AST_EXCEPT_HANDLER || k == PRISM_AST_MATCH_AS ||
                       k == PRISM_AST_MATCH_STAR || k == PRISM_AST_MATCH_MAPPING || k == PRISM_AST_TYPE_VAR ||
                       k == PRISM_AST_PARAM_SPEC || k == PRISM_AST_TYPE_VAR_TUPLE) {
                if (span_eq_cstr(tv.name(n), "__file__")) { dunder_tainted_val = true; return true; }
            } else if (k == PRISM_AST_ALIAS) {
                ByteSpan an = tv.name(n);
                ByteSpan b = TapeView::alias_bound_name(an, tv.aux(n), true);
                if (span_eq_cstr(an, "*") || is_dunder_file_reflect_name(an) || span_eq_cstr(b, "__file__")) {
                    dunder_tainted_val = true; return true;
                }
            } else if (k == PRISM_AST_MATCH_CLASS) {
                bool bad = false;
                tv.each_role(n, PRISM_ROLE_KWD_ATTRS, [&](uint32_t idn) noexcept {
                    if (is_dunder_file_reflect_name(tv.name(idn))) bad = true;
                });
                if (bad) { dunder_tainted_val = true; return true; }
            } else if (k == PRISM_AST_TYPE_ALIAS) {
                uint32_t nm = tv.first_role(n, PRISM_ROLE_TARGET);
                if (nm != PRISM_NONE_U32 && tv.is_name_eq(nm, "__file__")) { dunder_tainted_val = true; return true; }
            }
        }
        dunder_tainted_val = false;
        return false;
    }

    struct PathEnv {
        StrSet os_a, path_a, rp_a, norm_a, plib_a, pcls_a, zip_a, zcls_a, zip_vars, shadow;
        bool copy_from(const PathEnv& o) noexcept {
            return os_a.copy_from(o.os_a) && path_a.copy_from(o.path_a) && rp_a.copy_from(o.rp_a) &&
                   norm_a.copy_from(o.norm_a) && plib_a.copy_from(o.plib_a) && pcls_a.copy_from(o.pcls_a) &&
                   zip_a.copy_from(o.zip_a) && zcls_a.copy_from(o.zcls_a) && zip_vars.copy_from(o.zip_vars) &&
                   shadow.copy_from(o.shadow);
        }
    };

    bool is_path_mod(uint32_t expr, const PathEnv& e) const noexcept {
        if (expr == PRISM_NONE_U32) return false;
        if (tv.kind(expr) == PRISM_AST_NAME && e.path_a.contains(tv.name(expr)) && !e.shadow.contains(tv.name(expr))) return true;
        if (tv.kind(expr) == PRISM_AST_ATTRIBUTE && span_eq_cstr(tv.name(expr), "path")) {
            uint32_t rv = tv.first_role(expr, PRISM_ROLE_VALUE);
            return rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME && e.os_a.contains(tv.name(rv)) && !e.shadow.contains(tv.name(rv));
        }
        return false;
    }

    ByteSpan is_lexical_norm_call(uint32_t expr, const PathEnv& e, bool tainted) const noexcept {
        if (expr == PRISM_NONE_U32 || tv.kind(expr) != PRISM_AST_CALL) return ByteSpan{nullptr, 0};
        if (!tainted && tv.count_role(expr, PRISM_ROLE_ARGS) == 1u && tv.count_role(expr, PRISM_ROLE_KEYWORDS) == 0 &&
            tv.is_name_eq(tv.first_role(expr, PRISM_ROLE_ARGS), "__file__") && !e.shadow.contains_cstr("__file__")) {
            return ByteSpan{nullptr, 0};
        }
        uint32_t fn = tv.first_role(expr, PRISM_ROLE_FUNC);
        if (fn == PRISM_NONE_U32) return ByteSpan{nullptr, 0};
        if (tv.kind(fn) == PRISM_AST_ATTRIBUTE) {
            ByteSpan at = tv.name(fn);
            if ((span_eq_cstr(at, "abspath") || span_eq_cstr(at, "normpath")) && is_path_mod(tv.first_role(fn, PRISM_ROLE_VALUE), e)) {
                return at;
            }
        }
        if (tv.kind(fn) == PRISM_AST_NAME && e.norm_a.contains(tv.name(fn)) && !e.shadow.contains(tv.name(fn))) return tv.name(fn);
        return ByteSpan{nullptr, 0};
    }

    bool is_zip_ctor(uint32_t expr, const StrSet& zip_a, const StrSet& zcls_a, const StrSet& shadow) const noexcept {
        if (expr == PRISM_NONE_U32 || tv.kind(expr) != PRISM_AST_CALL) return false;
        uint32_t fn = tv.first_role(expr, PRISM_ROLE_FUNC);
        if (fn == PRISM_NONE_U32) return false;
        if (tv.kind(fn) == PRISM_AST_ATTRIBUTE && span_eq_cstr(tv.name(fn), "ZipFile")) {
            uint32_t rv = tv.first_role(fn, PRISM_ROLE_VALUE);
            return rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME && zip_a.contains(tv.name(rv)) && !shadow.contains(tv.name(rv));
        }
        return tv.kind(fn) == PRISM_AST_NAME && zcls_a.contains(tv.name(fn)) && !shadow.contains(tv.name(fn));
    }

    bool is_zip_ann(uint32_t ann, const StrSet& zip_a, const StrSet& zcls_a, const StrSet& shadow) const noexcept {
        if (ann == PRISM_NONE_U32) return false;
        ByteSpan sv{};
        if (tv.is_const_str(ann, &sv)) {
            size_t st = 0;
            for (size_t i = sv.len; i > 0; --i) if (sv.ptr[i - 1u] == '.') { st = i; break; }
            return span_eq_cstr(ByteSpan{sv.ptr + st, sv.len - st}, "ZipFile");
        }
        if (tv.kind(ann) == PRISM_AST_NAME) return zcls_a.contains(tv.name(ann)) && !shadow.contains(tv.name(ann));
        if (tv.kind(ann) == PRISM_AST_ATTRIBUTE && span_eq_cstr(tv.name(ann), "ZipFile")) {
            uint32_t rv = tv.first_role(ann, PRISM_ROLE_VALUE);
            return rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME && zip_a.contains(tv.name(rv)) && !shadow.contains(tv.name(rv));
        }
        return false;
    }

    uint8_t zip_iter_kind(uint32_t it, const PathEnv& e, bool* via_enum) const noexcept {
        *via_enum = false;
        if (it == PRISM_NONE_U32) return 0; // 0=none, 1=namelist, 2=infolist
        if (tv.kind(it) == PRISM_AST_CALL && tv.is_name_eq(tv.first_role(it, PRISM_ROLE_FUNC), "enumerate") &&
            !e.shadow.contains_cstr("enumerate") && tv.count_role(it, PRISM_ROLE_ARGS) > 0) {
            it = tv.first_role(it, PRISM_ROLE_ARGS);
            *via_enum = true;
        }
        auto is_zrecv = [&](uint32_t r) -> bool {
            if (r == PRISM_NONE_U32) return false;
            return (tv.kind(r) == PRISM_AST_NAME && e.zip_vars.contains(tv.name(r))) || is_zip_ctor(r, e.zip_a, e.zcls_a, e.shadow);
        };
        if (tv.kind(it) == PRISM_AST_CALL && tv.count_role(it, PRISM_ROLE_ARGS) == 0 && tv.count_role(it, PRISM_ROLE_KEYWORDS) == 0) {
            uint32_t fn = tv.first_role(it, PRISM_ROLE_FUNC);
            if (fn != PRISM_NONE_U32 && tv.kind(fn) == PRISM_AST_ATTRIBUTE) {
                if (span_eq_cstr(tv.name(fn), "namelist") && is_zrecv(tv.first_role(fn, PRISM_ROLE_VALUE))) return 1;
                if (span_eq_cstr(tv.name(fn), "infolist") && is_zrecv(tv.first_role(fn, PRISM_ROLE_VALUE))) return 2;
            }
        }
        if (tv.kind(it) == PRISM_AST_ATTRIBUTE && span_eq_cstr(tv.name(it), "filelist") && is_zrecv(tv.first_role(it, PRISM_ROLE_VALUE))) {
            return 2;
        }
        return 0;
    }

    ByteSpan extract_loop_var(uint32_t target, bool via_enum) const noexcept {
        if (target == PRISM_NONE_U32) return ByteSpan{nullptr, 0};
        if (!via_enum) return tv.kind(target) == PRISM_AST_NAME ? tv.name(target) : ByteSpan{nullptr, 0};
        if ((tv.kind(target) == PRISM_AST_TUPLE || tv.kind(target) == PRISM_AST_LIST) &&
            tv.count_role(target, PRISM_ROLE_ELTS) == 2u) {
            Buf<uint32_t> elts; oom_ok(tv.role_children(target, PRISM_ROLE_ELTS, elts));
            if (elts.len == 2u && tv.kind(elts.data[1]) == PRISM_AST_NAME) return tv.name(elts.data[1]);
        }
        return ByteSpan{nullptr, 0};
    }

    bool branch_always_terminates(const Buf<uint32_t>& body, uint32_t depth = 0) const noexcept {
        if (depth > 256u) return false;
        Buf<uint32_t> b, o;
        for (size_t i = 0; i < body.len; ++i) {
            uint32_t st = body.data[i];
            uint8_t k = tv.kind(st);
            if (k == PRISM_AST_RETURN || k == PRISM_AST_RAISE || k == PRISM_AST_BREAK || k == PRISM_AST_CONTINUE) return true;
            if (k == PRISM_AST_IF) {
                oom_ok(tv.role_children(st, PRISM_ROLE_BODY, b));
                oom_ok(tv.role_children(st, PRISM_ROLE_ORELSE, o));
                if (o.len > 0 && branch_always_terminates(b, depth + 1u) && branch_always_terminates(o, depth + 1u)) return true;
            }
        }
        return false;
    }

    void emit_zip_nul_in_expr(uint32_t expr, uint8_t zkind, ByteSpan lvar, uint32_t depth = 0) noexcept {
        if (expr == PRISM_NONE_U32 || depth > 256u) return;
        uint8_t k = tv.kind(expr);
        if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) return;
        if (k == PRISM_AST_LAMBDA) {
            StrSet lp; oom_ok(tv.collect_fn_params(expr, lp));
            uint32_t args = tv.func_args_node(expr);
            if (args != PRISM_NONE_U32) {
                tv.each_role(args, PRISM_ROLE_DEFAULTS, [&](uint32_t d) noexcept { emit_zip_nul_in_expr(d, zkind, lvar, depth + 1u); });
                tv.each_role(args, PRISM_ROLE_KW_DEFAULTS, [&](uint32_t d) noexcept {
                    if (tv.kind(d) != PRISM_AST_NONE_SLOT) emit_zip_nul_in_expr(d, zkind, lvar, depth + 1u);
                });
            }
            if (!lp.contains(lvar)) emit_zip_nul_in_expr(tv.first_role(expr, PRISM_ROLE_BODY), zkind, lvar, depth + 1u);
            return;
        }
        if (k == PRISM_AST_GENERATOR_EXP || k == PRISM_AST_LIST_COMP || k == PRISM_AST_SET_COMP || k == PRISM_AST_DICT_COMP) {
            bool sh = false;
            Buf<uint32_t> gens; oom_ok(tv.role_children(expr, PRISM_ROLE_GENERATORS, gens));
            for (size_t gi = 0; gi < gens.len; ++gi) {
                uint32_t g = gens.data[gi];
                if (!sh) emit_zip_nul_in_expr(tv.first_role(g, PRISM_ROLE_ITER), zkind, lvar, depth + 1u);
                StrSet tg; oom_ok(tv.collect_store_or_del_names(tv.first_role(g, PRISM_ROLE_TARGET), true, true, tg));
                if (tg.contains(lvar)) sh = true;
                if (!sh) tv.each_role(g, PRISM_ROLE_IFS, [&](uint32_t ife) noexcept { emit_zip_nul_in_expr(ife, zkind, lvar, depth + 1u); });
            }
            if (!sh) {
                if (k == PRISM_AST_DICT_COMP) {
                    emit_zip_nul_in_expr(tv.first_role(expr, PRISM_ROLE_KEY), zkind, lvar, depth + 1u);
                    emit_zip_nul_in_expr(tv.first_role(expr, PRISM_ROLE_VALUE), zkind, lvar, depth + 1u);
                } else {
                    emit_zip_nul_in_expr(tv.first_role(expr, PRISM_ROLE_ELT), zkind, lvar, depth + 1u);
                }
            }
            return;
        }
        if (k == PRISM_AST_COMPARE && tv.count_role(expr, PRISM_ROLE_OPS) == 1u && tv.count_role(expr, PRISM_ROLE_COMPARATORS) == 1u) {
            uint32_t op = tv.extra(tv.first_role(expr, PRISM_ROLE_OPS));
            ByteSpan ls{};
            if ((op == PRISM_CMPOP_IN || op == PRISM_CMPOP_NOTIN) &&
                tv.is_const_str(tv.first_role(expr, PRISM_ROLE_LEFT), &ls) && ls.len == 1u && ls.ptr[0] == 0u) {
                uint32_t comp = tv.first_role(expr, PRISM_ROLE_COMPARATORS);
                if (zkind == 1 && tv.kind(comp) == PRISM_AST_NAME && tv.name(comp) == lvar) {
                    add_cstr("zipfile_nul_check_on_truncated_filename", "high", tv.line(expr),
                             "NUL-byte check inspects `namelist()` (`ZipInfo.filename`), which Python's `zipfile` truncates at the first `\\x00`; iterate `infolist()` and check `info.orig_filename` instead",
                             "safe_archive_and_paths");
                    return;
                }
                if (zkind == 2 && tv.kind(comp) == PRISM_AST_ATTRIBUTE && span_eq_cstr(tv.name(comp), "filename")) {
                    uint32_t rv = tv.first_role(comp, PRISM_ROLE_VALUE);
                    if (rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME && tv.name(rv) == lvar) {
                        add_cstr("zipfile_nul_check_on_truncated_filename", "high", tv.line(expr),
                                 "NUL-byte check inspects `ZipInfo.filename`, which Python's `zipfile` truncates at the first `\\x00`; check `info.orig_filename` instead",
                                 "safe_archive_and_paths");
                        return;
                    }
                }
            }
        }
        tv.each_child(expr, [&](uint32_t ch, uint8_t) noexcept {
            uint8_t ck = tv.kind(ch);
            if (ck != PRISM_AST_IDENT_STR && ck != PRISM_AST_NONE_SLOT && ck != PRISM_AST_CMP_OP) {
                emit_zip_nul_in_expr(ch, zkind, lvar, depth + 1u);
            }
        });
    }

    bool node_stores_var(uint32_t root, ByteSpan var) const noexcept {
        if (root == PRISM_NONE_U32) return false;
        StrSet s; oom_ok(tv.collect_store_or_del_names(root, true, true, s));
        return s.contains(var);
    }

    bool scan_loop_body_before_rebind(const Buf<uint32_t>& body, uint8_t zkind, ByteSpan lvar, uint32_t depth = 0) noexcept {
        if (depth > 256u) return true;
        Buf<uint32_t> tmp, tmp2;
        for (size_t i = 0; i < body.len; ++i) {
            uint32_t st = body.data[i];
            uint8_t k = tv.kind(st);
            if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) {
                if (tv.name(st) == lvar) return true;
                continue;
            }
            if (k == PRISM_AST_IF) {
                uint32_t t = tv.first_role(st, PRISM_ROLE_TEST);
                emit_zip_nul_in_expr(t, zkind, lvar);
                if (node_stores_var(t, lvar)) return true;
                oom_ok(tv.role_children(st, PRISM_ROLE_BODY, tmp));
                oom_ok(tv.role_children(st, PRISM_ROLE_ORELSE, tmp2));
                bool br = scan_loop_body_before_rebind(tmp, zkind, lvar, depth + 1u);
                bool or_r = scan_loop_body_before_rebind(tmp2, zkind, lvar, depth + 1u);
                if ((br && !branch_always_terminates(tmp)) || (or_r && !branch_always_terminates(tmp2))) return true;
                continue;
            }
            if (k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH) {
                bool reb = false;
                tv.each_role(st, PRISM_ROLE_ITEMS, [&](uint32_t wi) noexcept {
                    if (reb) return;
                    emit_zip_nul_in_expr(tv.first_role(wi, PRISM_ROLE_CONTEXT_EXPR), zkind, lvar);
                    uint32_t ov = tv.first_role(wi, PRISM_ROLE_OPTIONAL_VARS);
                    if (ov != PRISM_NONE_U32 && node_stores_var(ov, lvar)) reb = true;
                });
                if (reb) return true;
                oom_ok(tv.role_children(st, PRISM_ROLE_BODY, tmp));
                if (scan_loop_body_before_rebind(tmp, zkind, lvar, depth + 1u) && !branch_always_terminates(tmp)) return true;
                continue;
            }
            if (k == PRISM_AST_MATCH) {
                emit_zip_nul_in_expr(tv.first_role(st, PRISM_ROLE_SUBJECT), zkind, lvar);
                bool any_c = false;
                Buf<uint32_t> cs; oom_ok(tv.role_children(st, PRISM_ROLE_CASES, cs));
                for (size_t ci = 0; ci < cs.len; ++ci) {
                    uint32_t mc = cs.data[ci];
                    oom_ok(tv.role_children(mc, PRISM_ROLE_BODY, tmp));
                    if (node_stores_var(tv.first_role(mc, PRISM_ROLE_PATTERN), lvar)) {
                        if (!branch_always_terminates(tmp)) any_c = true;
                        continue;
                    }
                    uint32_t mg = tv.first_role(mc, PRISM_ROLE_GUARD);
                    if (mg != PRISM_NONE_U32) emit_zip_nul_in_expr(mg, zkind, lvar);
                    if (scan_loop_body_before_rebind(tmp, zkind, lvar, depth + 1u) && !branch_always_terminates(tmp)) any_c = true;
                }
                if (any_c) return true;
                continue;
            }
            if (tv.is_try_node(st)) {
                Buf<uint32_t> b, hs, oe, fb;
                oom_ok(tv.role_children(st, PRISM_ROLE_BODY, b));
                oom_ok(tv.role_children(st, PRISM_ROLE_HANDLERS, hs));
                oom_ok(tv.role_children(st, PRISM_ROLE_ORELSE, oe));
                oom_ok(tv.role_children(st, PRISM_ROLE_FINALBODY, fb));
                bool b_reb = scan_loop_body_before_rebind(b, zkind, lvar, depth + 1u);
                bool any_prior = false;
                auto check_part = [&](const Buf<uint32_t>& part) {
                    if (any_prior) return;
                    Buf<uint32_t> subs; oom_ok(tv.iter_func_body_nodes(part, false, subs));
                    for (size_t j = 0; j < subs.len; ++j) if (node_stores_var(subs.data[j], lvar)) { any_prior = true; return; }
                };
                check_part(b); check_part(oe);
                for (size_t hi = 0; hi < hs.len; ++hi) {
                    if (tv.name(hs.data[hi]) == lvar || node_stores_var(tv.first_role(hs.data[hi], PRISM_ROLE_EXC_TYPE), lvar)) any_prior = true;
                    oom_ok(tv.role_children(hs.data[hi], PRISM_ROLE_BODY, tmp)); check_part(tmp);
                }
                bool f_any = false;
                {
                    Buf<uint32_t> fsubs; oom_ok(tv.iter_func_body_nodes(fb, false, fsubs));
                    for (size_t j = 0; j < fsubs.len; ++j) if (node_stores_var(fsubs.data[j], lvar)) { f_any = true; break; }
                    f_any = f_any && !branch_always_terminates(fb);
                }
                if (b_reb) return true;
                bool h_reb = false;
                for (size_t hi = 0; hi < hs.len; ++hi) {
                    uint32_t h = hs.data[hi];
                    oom_ok(tv.role_children(h, PRISM_ROLE_BODY, tmp));
                    if (tv.name(h) == lvar || node_stores_var(tv.first_role(h, PRISM_ROLE_EXC_TYPE), lvar)) {
                        if (!branch_always_terminates(tmp)) h_reb = true;
                        continue;
                    }
                    if (scan_loop_body_before_rebind(tmp, zkind, lvar, depth + 1u) && !branch_always_terminates(tmp)) h_reb = true;
                }
                bool o_reb = scan_loop_body_before_rebind(oe, zkind, lvar, depth + 1u) && !branch_always_terminates(oe);
                bool f_reb = f_any;
                if (!any_prior) f_reb = (scan_loop_body_before_rebind(fb, zkind, lvar, depth + 1u) && !branch_always_terminates(fb)) || f_any;
                if (h_reb || o_reb || f_reb) return true;
                continue;
            }
            if (k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR) {
                emit_zip_nul_in_expr(tv.first_role(st, PRISM_ROLE_ITER), zkind, lvar);
                if (node_stores_var(tv.first_role(st, PRISM_ROLE_TARGET), lvar)) return true;
                oom_ok(tv.role_children(st, PRISM_ROLE_BODY, tmp)); oom_ok(tv.role_children(st, PRISM_ROLE_ORELSE, tmp2));
                bool br = scan_loop_body_before_rebind(tmp, zkind, lvar, depth + 1u);
                bool or_r = scan_loop_body_before_rebind(tmp2, zkind, lvar, depth + 1u);
                if (br || (or_r && !branch_always_terminates(tmp2))) return true;
                continue;
            }
            if (k == PRISM_AST_WHILE) {
                emit_zip_nul_in_expr(tv.first_role(st, PRISM_ROLE_TEST), zkind, lvar);
                oom_ok(tv.role_children(st, PRISM_ROLE_BODY, tmp)); oom_ok(tv.role_children(st, PRISM_ROLE_ORELSE, tmp2));
                bool br = scan_loop_body_before_rebind(tmp, zkind, lvar, depth + 1u);
                bool or_r = scan_loop_body_before_rebind(tmp2, zkind, lvar, depth + 1u);
                if (br || (or_r && !branch_always_terminates(tmp2))) return true;
                continue;
            }
            if (k == PRISM_AST_ASSIGN) {
                emit_zip_nul_in_expr(tv.first_role(st, PRISM_ROLE_VALUE), zkind, lvar);
                bool reb = false;
                tv.each_role(st, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept { if (node_stores_var(t, lvar)) reb = true; });
                if (reb) return true;
                continue;
            }
            if (k == PRISM_AST_ANN_ASSIGN) {
                uint32_t v = tv.first_role(st, PRISM_ROLE_VALUE);
                if (v != PRISM_NONE_U32) emit_zip_nul_in_expr(v, zkind, lvar);
                if (node_stores_var(tv.first_role(st, PRISM_ROLE_TARGET), lvar)) return true;
                continue;
            }
            if (k == PRISM_AST_AUG_ASSIGN) {
                emit_zip_nul_in_expr(tv.first_role(st, PRISM_ROLE_VALUE), zkind, lvar);
                if (node_stores_var(tv.first_role(st, PRISM_ROLE_TARGET), lvar)) return true;
                continue;
            }
            if (k == PRISM_AST_DELETE) {
                bool reb = false;
                tv.each_role(st, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept { if (node_stores_var(t, lvar)) reb = true; });
                if (reb) return true;
                continue;
            }
            emit_zip_nul_in_expr(st, zkind, lvar);
            if (node_stores_var(st, lvar)) return true;
        }
        return false;
    }

    void scan_expr_with_shadow(uint32_t node, const PathEnv& e, bool in_cls, const PathEnv* enc_env, uint32_t depth = 0) noexcept {
        if (node == PRISM_NONE_U32 || depth > 256u) return;
        uint8_t k = tv.kind(node);
        if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) return;
        if (k == PRISM_AST_LAMBDA) {
            StrSet lp; oom_ok(tv.collect_fn_params(node, lp));
            uint32_t args = tv.func_args_node(node);
            if (args != PRISM_NONE_U32) {
                tv.each_role(args, PRISM_ROLE_DEFAULTS, [&](uint32_t d) noexcept { scan_expr_with_shadow(d, e, in_cls, enc_env, depth + 1u); });
                tv.each_role(args, PRISM_ROLE_KW_DEFAULTS, [&](uint32_t d) noexcept {
                    if (tv.kind(d) != PRISM_AST_NONE_SLOT) scan_expr_with_shadow(d, e, in_cls, enc_env, depth + 1u);
                });
            }
            PathEnv ne; oom_ok(ne.copy_from((in_cls && enc_env) ? *enc_env : e));
            ne.zip_vars.sub_all(lp); oom_ok(ne.shadow.add_all(lp));
            scan_expr_with_shadow(tv.first_role(node, PRISM_ROLE_BODY), ne, false, nullptr, depth + 1u);
            return;
        }
        if (k == PRISM_AST_GENERATOR_EXP || k == PRISM_AST_LIST_COMP || k == PRISM_AST_SET_COMP || k == PRISM_AST_DICT_COMP) {
            const PathEnv& base = (in_cls && enc_env) ? *enc_env : e;
            PathEnv cur; oom_ok(cur.copy_from(base));
            struct ActiveZ { uint8_t zkind; ByteSpan lvar; };
            Buf<ActiveZ> az;
            Buf<uint32_t> gens; oom_ok(tv.role_children(node, PRISM_ROLE_GENERATORS, gens));
            for (size_t gi = 0; gi < gens.len; ++gi) {
                uint32_t g = gens.data[gi];
                uint32_t it = tv.first_role(g, PRISM_ROLE_ITER);
                bool via_enum = false; uint8_t zk = 0;
                if (gi == 0 && in_cls) {
                    scan_expr_with_shadow(it, e, true, enc_env, depth + 1u);
                    zk = zip_iter_kind(it, e, &via_enum);
                } else {
                    scan_expr_with_shadow(it, cur, false, nullptr, depth + 1u);
                    zk = zip_iter_kind(it, cur, &via_enum);
                }
                for (size_t ai = 0; ai < az.len; ++ai) emit_zip_nul_in_expr(it, az.data[ai].zkind, az.data[ai].lvar);
                ByteSpan lvar = zk ? extract_loop_var(tv.first_role(g, PRISM_ROLE_TARGET), via_enum) : ByteSpan{nullptr, 0};
                StrSet tg; oom_ok(tv.collect_store_or_del_names(tv.first_role(g, PRISM_ROLE_TARGET), true, true, tg));
                oom_ok(cur.shadow.add_all(tg)); cur.zip_vars.sub_all(tg);
                Buf<ActiveZ> naz;
                for (size_t ai = 0; ai < az.len; ++ai) if (!tg.contains(az.data[ai].lvar)) naz.push(az.data[ai]);
                if (zk && lvar.len > 0) oom_ok(naz.push(ActiveZ{zk, lvar}));
                az = static_cast<Buf<ActiveZ>&&>(naz);
                tv.each_role(g, PRISM_ROLE_IFS, [&](uint32_t ife) noexcept {
                    scan_expr_with_shadow(ife, cur, false, nullptr, depth + 1u);
                    for (size_t ai = 0; ai < az.len; ++ai) emit_zip_nul_in_expr(ife, az.data[ai].zkind, az.data[ai].lvar);
                });
            }
            auto visit_elt = [&](uint32_t en) {
                scan_expr_with_shadow(en, cur, false, nullptr, depth + 1u);
                for (size_t ai = 0; ai < az.len; ++ai) emit_zip_nul_in_expr(en, az.data[ai].zkind, az.data[ai].lvar);
            };
            if (k == PRISM_AST_DICT_COMP) { visit_elt(tv.first_role(node, PRISM_ROLE_KEY)); visit_elt(tv.first_role(node, PRISM_ROLE_VALUE)); }
            else visit_elt(tv.first_role(node, PRISM_ROLE_ELT));
            return;
        }
        if (k == PRISM_AST_CALL) {
            uint32_t fn = tv.first_role(node, PRISM_ROLE_FUNC);
            bool is_rp = false;
            if (fn != PRISM_NONE_U32) {
                is_rp = (tv.kind(fn) == PRISM_AST_ATTRIBUTE && span_eq_cstr(tv.name(fn), "realpath") && is_path_mod(tv.first_role(fn, PRISM_ROLE_VALUE), e)) ||
                        (tv.kind(fn) == PRISM_AST_NAME && e.rp_a.contains(tv.name(fn)) && !e.shadow.contains(tv.name(fn)));
            }
            if (is_rp && tv.count_role(node, PRISM_ROLE_ARGS) > 0) {
                uint32_t a0 = tv.first_role(node, PRISM_ROLE_ARGS);
                bool tainted = in_cls || (tv.kind(a0) == PRISM_AST_CALL && tv.count_role(a0, PRISM_ROLE_ARGS) == 1u &&
                                          tv.count_role(a0, PRISM_ROLE_KEYWORDS) == 0 &&
                                          tv.is_name_eq(tv.first_role(a0, PRISM_ROLE_ARGS), "__file__") &&
                                          is_dunder_file_tainted());
                ByteSpan ik = is_lexical_norm_call(a0, e, tainted);
                if (ik.len > 0) {
                    Buf<uint8_t> d;
                    if (!str_append_cstr(d, "`realpath()` wraps `") || !str_append_span(d, ik) ||
                        !str_append_cstr(d, "()`, collapsing `..` lexically before symlinks are resolved on POSIX (symlink escape bypass); call `os.path.realpath(path)` directly")) {
                        oom = true; return;
                    }
                    add("realpath_wraps_abspath_or_normpath", "high", tv.line(node), ByteSpan{d.data, d.len}, "safe_archive_and_paths");
                }
            }
            if (fn != PRISM_NONE_U32 && tv.kind(fn) == PRISM_AST_ATTRIBUTE && span_eq_cstr(tv.name(fn), "resolve")) {
                uint32_t pv = tv.first_role(fn, PRISM_ROLE_VALUE);
                if (pv != PRISM_NONE_U32 && tv.kind(pv) == PRISM_AST_CALL && tv.count_role(pv, PRISM_ROLE_ARGS) > 0) {
                    uint32_t ctor = tv.first_role(pv, PRISM_ROLE_FUNC);
                    bool is_pctor = false;
                    if (ctor != PRISM_NONE_U32 && tv.kind(ctor) == PRISM_AST_NAME && e.pcls_a.contains(tv.name(ctor)) && !e.shadow.contains(tv.name(ctor))) is_pctor = true;
                    else if (ctor != PRISM_NONE_U32 && tv.kind(ctor) == PRISM_AST_ATTRIBUTE) {
                        ByteSpan ca = tv.name(ctor);
                        uint32_t cv = tv.first_role(ctor, PRISM_ROLE_VALUE);
                        if ((span_eq_cstr(ca, "Path") || span_eq_cstr(ca, "PosixPath") || span_eq_cstr(ca, "WindowsPath")) &&
                            cv != PRISM_NONE_U32 && tv.kind(cv) == PRISM_AST_NAME && e.plib_a.contains(tv.name(cv)) && !e.shadow.contains(tv.name(cv))) is_pctor = true;
                    }
                    if (is_pctor) {
                        uint32_t a0 = tv.first_role(pv, PRISM_ROLE_ARGS);
                        bool tainted = in_cls || (tv.kind(a0) == PRISM_AST_CALL && tv.count_role(a0, PRISM_ROLE_ARGS) == 1u &&
                                                  tv.count_role(a0, PRISM_ROLE_KEYWORDS) == 0 &&
                                                  tv.is_name_eq(tv.first_role(a0, PRISM_ROLE_ARGS), "__file__") &&
                                                  is_dunder_file_tainted());
                        ByteSpan ik = is_lexical_norm_call(a0, e, tainted);
                        if (ik.len > 0) {
                            Buf<uint8_t> d;
                            if (!str_append_cstr(d, "`Path(...).resolve()` wraps `") || !str_append_span(d, ik) ||
                                !str_append_cstr(d, "()`, collapsing `..` lexically before symlinks are resolved on POSIX; call `Path(path).resolve()` directly")) {
                                oom = true; return;
                            }
                            add("realpath_wraps_abspath_or_normpath", "high", tv.line(node), ByteSpan{d.data, d.len}, "safe_archive_and_paths");
                        }
                    }
                }
            }
        }
        if (k == PRISM_AST_FOR) {
            bool via_enum = false;
            uint8_t zk = zip_iter_kind(tv.first_role(node, PRISM_ROLE_ITER), e, &via_enum);
            ByteSpan lvar = zk ? extract_loop_var(tv.first_role(node, PRISM_ROLE_TARGET), via_enum) : ByteSpan{nullptr, 0};
            if (zk && lvar.len > 0) {
                Buf<uint32_t> fb; oom_ok(tv.role_children(node, PRISM_ROLE_BODY, fb));
                scan_loop_body_before_rebind(fb, zk, lvar);
            }
        }
        tv.each_child(node, [&](uint32_t ch, uint8_t) noexcept {
            uint8_t ck = tv.kind(ch);
            if (ck != PRISM_AST_IDENT_STR && ck != PRISM_AST_NONE_SLOT && ck != PRISM_AST_CMP_OP) {
                scan_expr_with_shadow(ch, e, in_cls, enc_env, depth + 1u);
            }
        });
    }

    void check_path_and_zip_guards() noexcept {
        if (!(can_hit_realpath || can_hit_zip_nul)) return;
        auto scan_scope = [&](auto& self, const Buf<uint32_t>& stmts, const StrSet& pnames,
                              const StrSet& ann_zips, const PathEnv& inh, bool is_cls, uint32_t depth) noexcept -> void {
            if (depth > 256u) return;
            Buf<uint32_t> body_nodes;
            if (!tv.iter_func_body_nodes(stmts, false, body_nodes)) { oom = true; return; }
            StrSet l_os, l_path, l_rp, l_norm, l_plib, l_pcls, l_zip, l_zcls, l_nonimp;
            for (size_t i = 0; i < body_nodes.len; ++i) {
                uint32_t n = body_nodes.data[i];
                uint8_t k = tv.kind(n);
                if (k == PRISM_AST_IMPORT) {
                    tv.each_role(n, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        ByteSpan an = tv.name(al), aas = tv.aux(al);
                        if (span_eq_cstr(an, "os")) oom_ok(l_os.insert(aas.len ? aas : prism::ds::cspan("os")));
                        else if (span_eq_cstr(an, "os.path")) { if (aas.len) oom_ok(l_path.insert(aas)); else oom_ok(l_os.insert_cstr("os")); }
                        else if (span_eq_cstr(an, "posixpath") || span_eq_cstr(an, "ntpath")) oom_ok(l_path.insert(aas.len ? aas : an));
                        else if (span_eq_cstr(an, "pathlib")) oom_ok(l_plib.insert(aas.len ? aas : prism::ds::cspan("pathlib")));
                        else if (span_eq_cstr(an, "zipfile")) oom_ok(l_zip.insert(aas.len ? aas : prism::ds::cspan("zipfile")));
                        else oom_ok(l_nonimp.insert(TapeView::alias_bound_name(an, aas, true)));
                    });
                } else if (k == PRISM_AST_IMPORT_FROM && tv.extra(n) == 0) {
                    ByteSpan mod = tv.name(n);
                    tv.each_role(n, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        ByteSpan an = tv.name(al); ByteSpan b = TapeView::alias_bound_name(an, tv.aux(al), false);
                        if (span_eq_cstr(mod, "os")) { if (span_eq_cstr(an, "path")) oom_ok(l_path.insert(b)); else oom_ok(l_nonimp.insert(b)); }
                        else if (span_eq_cstr(mod, "os.path") || span_eq_cstr(mod, "posixpath") || span_eq_cstr(mod, "ntpath")) {
                            if (span_eq_cstr(an, "realpath")) oom_ok(l_rp.insert(b));
                            else if (span_eq_cstr(an, "abspath") || span_eq_cstr(an, "normpath")) oom_ok(l_norm.insert(b));
                            else oom_ok(l_nonimp.insert(b));
                        } else if (span_eq_cstr(mod, "pathlib")) {
                            if (span_eq_cstr(an, "Path") || span_eq_cstr(an, "PosixPath") || span_eq_cstr(an, "WindowsPath")) oom_ok(l_pcls.insert(b));
                            else oom_ok(l_nonimp.insert(b));
                        } else if (span_eq_cstr(mod, "zipfile")) {
                            if (span_eq_cstr(an, "ZipFile")) oom_ok(l_zcls.insert(b));
                            else oom_ok(l_nonimp.insert(b));
                        } else oom_ok(l_nonimp.insert(b));
                    });
                } else if (k == PRISM_AST_ASSIGN) {
                    tv.each_role(n, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept { oom_ok(tv.collect_store_or_del_names(t, true, true, l_nonimp)); });
                } else if (k == PRISM_AST_ANN_ASSIGN || k == PRISM_AST_AUG_ASSIGN || k == PRISM_AST_NAMED_EXPR ||
                           k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR) {
                    oom_ok(tv.collect_store_or_del_names(tv.first_role(n, PRISM_ROLE_TARGET), true, true, l_nonimp));
                } else if (k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH) {
                    tv.each_role(n, PRISM_ROLE_ITEMS, [&](uint32_t wi) noexcept {
                        uint32_t ov = tv.first_role(wi, PRISM_ROLE_OPTIONAL_VARS);
                        if (ov != PRISM_NONE_U32) oom_ok(tv.collect_store_or_del_names(ov, true, true, l_nonimp));
                    });
                } else if (k == PRISM_AST_EXCEPT_HANDLER) {
                    if (tv.name(n).len) oom_ok(l_nonimp.insert(tv.name(n)));
                } else if (k == PRISM_AST_DELETE) {
                    tv.each_role(n, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept { oom_ok(tv.collect_store_or_del_names(t, true, true, l_nonimp)); });
                } else if (k == PRISM_AST_MATCH) {
                    tv.each_role(n, PRISM_ROLE_CASES, [&](uint32_t mc) noexcept {
                        oom_ok(tv.collect_store_or_del_names(tv.first_role(mc, PRISM_ROLE_PATTERN), true, true, l_nonimp));
                    });
                }
            }
            // Note: _iter_func_body_nodes(yield_nested_defs=True) adds nested def names to l_nonimp
            Buf<uint32_t> bn_defs;
            if (!tv.iter_func_body_nodes(stmts, true, bn_defs)) { oom = true; return; }
            for (size_t i = 0; i < bn_defs.len; ++i) {
                uint8_t k = tv.kind(bn_defs.data[i]);
                if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) {
                    if (!l_nonimp.insert(tv.name(bn_defs.data[i]))) { oom = true; return; }
                }
            }
            PathEnv cur;
            if (!cur.os_a.copy_from(inh.os_a) || !cur.os_a.add_all(l_os) ||
                !cur.path_a.copy_from(inh.path_a) || !cur.path_a.add_all(l_path) ||
                !cur.rp_a.copy_from(inh.rp_a) || !cur.rp_a.add_all(l_rp) ||
                !cur.norm_a.copy_from(inh.norm_a) || !cur.norm_a.add_all(l_norm) ||
                !cur.plib_a.copy_from(inh.plib_a) || !cur.plib_a.add_all(l_plib) ||
                !cur.pcls_a.copy_from(inh.pcls_a) || !cur.pcls_a.add_all(l_pcls) ||
                !cur.zip_a.copy_from(inh.zip_a) || !cur.zip_a.add_all(l_zip) ||
                !cur.zcls_a.copy_from(inh.zcls_a) || !cur.zcls_a.add_all(l_zcls) ||
                !cur.zip_vars.copy_from(ann_zips) ||
                !cur.shadow.copy_from(inh.shadow)) {
                oom = true;
                return;
            }
            cur.shadow.sub_all(l_os); cur.shadow.sub_all(l_path); cur.shadow.sub_all(l_rp); cur.shadow.sub_all(l_norm);
            cur.shadow.sub_all(l_plib); cur.shadow.sub_all(l_pcls); cur.shadow.sub_all(l_zip); cur.shadow.sub_all(l_zcls);
            if (!cur.shadow.add_all(pnames) || !cur.shadow.add_all(l_nonimp)) { oom = true; return; }
            StrSet non_zip;
            for (size_t i = 0; i < body_nodes.len; ++i) {
                uint32_t n = body_nodes.data[i];
                uint8_t k = tv.kind(n);
                if (k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH) {
                    tv.each_role(n, PRISM_ROLE_ITEMS, [&](uint32_t wi) noexcept {
                        uint32_t ov = tv.first_role(wi, PRISM_ROLE_OPTIONAL_VARS);
                        if (ov == PRISM_NONE_U32) return;
                        if (tv.kind(ov) == PRISM_AST_NAME) {
                            if (is_zip_ctor(tv.first_role(wi, PRISM_ROLE_CONTEXT_EXPR), cur.zip_a, cur.zcls_a, cur.shadow)) oom_ok(cur.zip_vars.insert(tv.name(ov)));
                            else oom_ok(non_zip.insert(tv.name(ov)));
                        } else oom_ok(tv.collect_store_or_del_names(ov, true, true, non_zip));
                    });
                } else if (k == PRISM_AST_ASSIGN) {
                    if (tv.count_role(n, PRISM_ROLE_TARGETS) == 1u && tv.kind(tv.first_role(n, PRISM_ROLE_TARGETS)) == PRISM_AST_NAME) {
                        ByteSpan nm = tv.name(tv.first_role(n, PRISM_ROLE_TARGETS));
                        if (is_zip_ctor(tv.first_role(n, PRISM_ROLE_VALUE), cur.zip_a, cur.zcls_a, cur.shadow)) oom_ok(cur.zip_vars.insert(nm));
                        else oom_ok(non_zip.insert(nm));
                    } else tv.each_role(n, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept { oom_ok(tv.collect_store_or_del_names(t, true, true, non_zip)); });
                } else if (k == PRISM_AST_ANN_ASSIGN) {
                    uint32_t tg = tv.first_role(n, PRISM_ROLE_TARGET);
                    uint32_t val = tv.first_role(n, PRISM_ROLE_VALUE);
                    if (tg != PRISM_NONE_U32 && tv.kind(tg) == PRISM_AST_NAME) {
                        if ((val != PRISM_NONE_U32 && is_zip_ctor(val, cur.zip_a, cur.zcls_a, cur.shadow)) ||
                            is_zip_ann(tv.first_role(n, PRISM_ROLE_ANNOTATION), cur.zip_a, cur.zcls_a, cur.shadow)) {
                            oom_ok(cur.zip_vars.insert(tv.name(tg)));
                        } else if (val != PRISM_NONE_U32) oom_ok(non_zip.insert(tv.name(tg)));
                    }
                } else if (k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR || k == PRISM_AST_NAMED_EXPR) {
                    oom_ok(tv.collect_store_or_del_names(tv.first_role(n, PRISM_ROLE_TARGET), true, true, non_zip));
                } else if (k == PRISM_AST_EXCEPT_HANDLER) {
                    if (tv.name(n).len) oom_ok(non_zip.insert(tv.name(n)));
                } else if (k == PRISM_AST_DELETE) {
                    tv.each_role(n, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept { oom_ok(tv.collect_store_or_del_names(t, true, true, non_zip)); });
                } else if (k == PRISM_AST_MATCH) {
                    tv.each_role(n, PRISM_ROLE_CASES, [&](uint32_t mc) noexcept {
                        oom_ok(tv.collect_store_or_del_names(tv.first_role(mc, PRISM_ROLE_PATTERN), true, true, non_zip));
                    });
                }
            }
            cur.zip_vars.sub_all(non_zip);

            PathEnv child_env;
            if (!child_env.copy_from(is_cls ? inh : cur)) { oom = true; return; }
            child_env.zip_vars.clear();
            const PathEnv* cls_enc = is_cls ? &child_env : nullptr;

            for (size_t i = 0; i < stmts.len; ++i) {
                uint32_t st = stmts.data[i];
                uint8_t k = tv.kind(st);
                if (k != PRISM_AST_FUNCTION_DEF && k != PRISM_AST_ASYNC_FUNCTION_DEF && k != PRISM_AST_CLASS_DEF) {
                    scan_expr_with_shadow(st, cur, is_cls, cls_enc);
                }
            }

            // Collect nested defs via BFS queue matching _defects_calls.py:1490
            Buf<uint32_t> q, nested;
            for (size_t i = 0; i < stmts.len; ++i) {
                if (!q.push(stmts.data[i])) { oom = true; return; }
            }
            size_t head = 0;
            while (head < q.len) {
                uint32_t st = q.data[head++];
                uint8_t k = tv.kind(st);
                if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) {
                    if (!nested.push(st)) { oom = true; return; }
                    continue;
                }
                bool qok = true;
                tv.each_role(st, PRISM_ROLE_BODY, [&](uint32_t c) noexcept { if (qok) qok = q.push(c); });
                tv.each_role(st, PRISM_ROLE_ORELSE, [&](uint32_t c) noexcept { if (qok) qok = q.push(c); });
                tv.each_role(st, PRISM_ROLE_FINALBODY, [&](uint32_t c) noexcept { if (qok) qok = q.push(c); });
                if (tv.is_try_node(st)) {
                    tv.each_role(st, PRISM_ROLE_HANDLERS, [&](uint32_t h) noexcept {
                        tv.each_role(h, PRISM_ROLE_BODY, [&](uint32_t c) noexcept { if (qok) qok = q.push(c); });
                    });
                }
                if (k == PRISM_AST_MATCH) {
                    tv.each_role(st, PRISM_ROLE_CASES, [&](uint32_t mc) noexcept {
                        tv.each_role(mc, PRISM_ROLE_BODY, [&](uint32_t c) noexcept { if (qok) qok = q.push(c); });
                    });
                }
                if (!qok) { oom = true; return; }
            }

            for (size_t i = 0; i < nested.len; ++i) {
                if (oom) return;
                uint32_t sub = nested.data[i];
                uint8_t k = tv.kind(sub);
                if (tv.is_def_node(sub)) {
                    tv.each_role(sub, PRISM_ROLE_DECORATORS, [&](uint32_t d) noexcept { if (!oom) scan_expr_with_shadow(d, cur, is_cls, cls_enc); });
                    if (oom) return;
                    uint32_t args = tv.func_args_node(sub);
                    StrSet pns, az;
                    if (args != PRISM_NONE_U32) {
                        tv.each_role(args, PRISM_ROLE_DEFAULTS, [&](uint32_t d) noexcept { if (!oom) scan_expr_with_shadow(d, cur, is_cls, cls_enc); });
                        if (oom) return;
                        tv.each_role(args, PRISM_ROLE_KW_DEFAULTS, [&](uint32_t d) noexcept {
                            if (!oom && tv.kind(d) != PRISM_AST_NONE_SLOT) scan_expr_with_shadow(d, cur, is_cls, cls_enc);
                        });
                        if (oom) return;
                        static const uint8_t kAR[5] = {PRISM_ROLE_POSONLYARGS, PRISM_ROLE_ARG_ARGS, PRISM_ROLE_KWONLYARGS, PRISM_ROLE_VARARG, PRISM_ROLE_KWARG};
                        for (int ri = 0; ri < 5 && !oom; ++ri) {
                            tv.each_role(args, kAR[ri], [&](uint32_t a) noexcept {
                                if (oom) return;
                                if (!pns.insert(tv.name(a))) { oom = true; return; }
                                uint32_t an = tv.first_role(a, PRISM_ROLE_ANNOTATION);
                                if (an != PRISM_NONE_U32) {
                                    scan_expr_with_shadow(an, cur, is_cls, cls_enc);
                                    if (oom) return;
                                    if (is_zip_ann(an, child_env.zip_a, child_env.zcls_a, child_env.shadow) && !az.insert(tv.name(a))) {
                                        oom = true;
                                        return;
                                    }
                                }
                            });
                        }
                        if (oom) return;
                    }
                    uint32_t ret = tv.first_role(sub, PRISM_ROLE_RETURNS);
                    if (ret != PRISM_NONE_U32) { scan_expr_with_shadow(ret, cur, is_cls, cls_enc); if (oom) return; }
                    Buf<uint32_t> fb;
                    if (!tv.role_children(sub, PRISM_ROLE_BODY, fb)) { oom = true; return; }
                    PathEnv pass_inh;
                    if (!pass_inh.copy_from(child_env)) { oom = true; return; }
                    self(self, fb, pns, az, pass_inh, false, depth + 1u);
                } else if (k == PRISM_AST_CLASS_DEF) {
                    tv.each_role(sub, PRISM_ROLE_DECORATORS, [&](uint32_t d) noexcept { if (!oom) scan_expr_with_shadow(d, cur, is_cls, cls_enc); });
                    if (oom) return;
                    tv.each_role(sub, PRISM_ROLE_BASES, [&](uint32_t b) noexcept { if (!oom) scan_expr_with_shadow(b, cur, is_cls, cls_enc); });
                    if (oom) return;
                    tv.each_role(sub, PRISM_ROLE_KEYWORDS, [&](uint32_t kw) noexcept { if (!oom) scan_expr_with_shadow(tv.first_role(kw, PRISM_ROLE_VALUE), cur, is_cls, cls_enc); });
                    if (oom) return;
                    Buf<uint32_t> cb;
                    if (!tv.role_children(sub, PRISM_ROLE_BODY, cb)) { oom = true; return; }
                    StrSet ep, ea; PathEnv pass_inh;
                    if (!pass_inh.copy_from(child_env)) { oom = true; return; }
                    self(self, cb, ep, ea, pass_inh, true, depth + 1u);
                }
            }
        };
        StrSet ep, ea; PathEnv empty_inh;
        scan_scope(scan_scope, body_stmts, ep, ea, empty_inh, false, 0u);
    }

    bool emit_all() noexcept {
        check_path_and_zip_guards();
        if (oom) return false;
        const Buf<uint32_t>& nodes = use_emit_candidates ? emit_candidates : all_nodes;
        for (size_t i = 0; i < nodes.len; ++i) {
            uint32_t nd = nodes.data[i];
            uint8_t k = tv.kind(nd);
            if (k == PRISM_AST_CALL) {
                check_call_regex_and_str(nd);
                if (oom) return false;
                if (needs_tarfile_check && check_call_tarfile_extract(nd)) {
                    if (oom) return false;
                    continue;
                }
                if (oom) return false;
                if (needs_yaml_flow) check_call_yaml_load(nd);
            } else if (k == PRISM_AST_IF || k == PRISM_AST_ASSERT || k == PRISM_AST_COMPARE) {
                check_if_assert_compare(nd);
            } else if (k == PRISM_AST_FOR || k == PRISM_AST_RAISE) {
                check_for_and_bare_raise(nd);
            } else if (k == PRISM_AST_TRY) {
                check_try_double_os_close(nd);
            }
            if (oom) return false;
        }
        return !oom;
    }
};

// Deduplicate findings per file by (scar_type, file_index, line) preserving first occurrence.
inline PrismStatus finalize_defect_batch(
    const PrismAstTape* tapes,
    size_t tape_count,
    size_t max_findings,
    bool do_sort,
    Buf<DefectFindingRec>& raw,
    Buf<uint8_t>& pool,
    PrismDefectBatchOut* out
) noexcept {
    Buf<DefectFindingRec> uniq;
    // Key: scar_type + file_index (4 bytes) + line (4 bytes)
    SpanMap<uint8_t> seen;
    struct KeySlab { KeySlab* next; size_t cap; size_t used; uint8_t data[1]; };
    KeySlab* kslabs = nullptr;
    auto free_slabs = [&]() noexcept {
        while (kslabs) { KeySlab* nx = kslabs->next; prism::rt::free_bytes(kslabs); kslabs = nx; }
    };
    // Returns: 1 = inserted new, 0 = duplicate, -1 = OOM
    auto push_key = [&](const DefectFindingRec& r) noexcept -> int {
        size_t need = r.scar_len + 8u;
        if (!kslabs || kslabs->cap - kslabs->used < need) {
            size_t cap = need > 4096u ? need : 4096u;
            KeySlab* ns = static_cast<KeySlab*>(prism::rt::alloc_bytes(sizeof(KeySlab) + cap));
            if (!ns) return -1;
            ns->next = kslabs; ns->cap = cap; ns->used = 0; kslabs = ns;
        }
        uint8_t* dst = kslabs->data + kslabs->used;
        prism::rt::mem_copy(dst, pool.data + r.scar_off, r.scar_len);
        prism::rt::mem_copy(dst + r.scar_len, &r.file_index, 4);
        prism::rt::mem_copy(dst + r.scar_len + 4u, &r.line, 4);
        kslabs->used += need;
        uint8_t* slot = seen.upsert(dst, need);
        if (!slot) return -1;
        if (*slot != 0u) return 0;
        *slot = 1u;
        return 1;
    };
    for (size_t i = 0; i < raw.len; ++i) {
        int res = push_key(raw.data[i]);
        if (res < 0) { free_slabs(); return PRISM_ERR_NOMEM; }
        if (res > 0) {
            DefectFindingRec rec = raw.data[i];
            if (uniq.len > 0xFFFFFFFFu) { free_slabs(); return PRISM_ERR_OVERFLOW; }
            rec.seq = static_cast<uint32_t>(uniq.len);
            if (!uniq.push(rec)) { free_slabs(); return PRISM_ERR_NOMEM; }
        }
    }
    free_slabs();

    if (do_sort && uniq.len > 1u) {
        prism::ds::sort_span(uniq.span(), [&](const DefectFindingRec& a, const DefectFindingRec& b) noexcept {
            if (a.sev_rank != b.sev_rank) return a.sev_rank < b.sev_rank;
            if (a.file_index != b.file_index && a.file_index < tape_count && b.file_index < tape_count) {
                int cp = prism::ds::cmp_bytes(
                    ByteSpan{tapes[a.file_index].path.ptr, tapes[a.file_index].path.len},
                    ByteSpan{tapes[b.file_index].path.ptr, tapes[b.file_index].path.len});
                if (cp != 0) return cp < 0;
            }
            if (a.line != b.line) return a.line < b.line;
            return a.seq < b.seq;
        });
    }
    size_t keep = (max_findings > 0 && uniq.len > max_findings) ? max_findings : uniq.len;
    if (keep > 0) {
        PrismDefectItem* items = static_cast<PrismDefectItem*>(prism::rt::alloc_bytes(keep * sizeof(PrismDefectItem)));
        if (!items) return PRISM_ERR_NOMEM;
        for (size_t i = 0; i < keep; ++i) {
            const auto& r = uniq.data[i];
            items[i] = PrismDefectItem{
                r.line, r.scar_off, r.scar_len, r.sev_off, r.sev_len,
                r.detail_off, r.detail_len, r.recipe_off, r.recipe_len,
                r.snip_off, r.snip_len, r.file_index
            };
        }
        out->items = items;
        out->count = keep;
        out->str_buf = pool.data;
        out->str_len = pool.len;
        pool.data = nullptr; pool.len = 0; pool.cap = 0;
    }
    return PRISM_OK;
}

inline PrismStatus scan_python_defects_tape_one(
    const PrismAstTape* tape,
    PrismDefectBatchOut* out
) noexcept {
    if (!out || out->struct_size < sizeof(PrismDefectBatchOut)) {
        return out ? PRISM_ERR_ABI_MISMATCH : PRISM_ERR_INVALID_ARG;
    }
    out->items = nullptr; out->count = 0; out->str_buf = nullptr; out->str_len = 0;
    TapeView tv;
    bool tv_oom = false;
    if (!tv.init(tape, &tv_oom)) return tv_oom ? PRISM_ERR_NOMEM : PRISM_ERR_INVALID_ARG;
    Buf<DefectFindingRec> raw;
    Buf<uint8_t> pool;
    DefectFlow flow(tv, 0u, raw, pool);
    if (!flow.run_prescan()) return (flow.depth_exceeded && !flow.oom) ? PRISM_ERR_UNSUPPORTED : PRISM_ERR_NOMEM;
    if (!flow.emit_all()) return PRISM_ERR_NOMEM;
    return finalize_defect_batch(tape, 1u, 0u, false, raw, pool, out);
}

inline PrismStatus scan_python_defects_tape_batch_ex(
    const PrismAstTape* tapes,
    size_t tape_count,
    size_t max_findings,
    PrismDefectBatchOut* out,
    uint8_t* out_file_status,
    bool trusted_tapes = false
) noexcept {
    if (!out || out->struct_size < sizeof(PrismDefectBatchOut)) {
        return out ? PRISM_ERR_ABI_MISMATCH : PRISM_ERR_INVALID_ARG;
    }
    out->items = nullptr; out->count = 0; out->str_buf = nullptr; out->str_len = 0;
    if (tape_count == 0) return PRISM_OK;
    if (tape_count > 0xFFFFFFFFu) return PRISM_ERR_OVERFLOW;
    if (!tapes) return PRISM_ERR_INVALID_ARG;
    if (out_file_status) {
        prism::rt::mem_set(out_file_status, 0, tape_count);
    }
    Buf<DefectFindingRec> raw;
    Buf<uint8_t> pool;
    // Process files in sorted path order matching scan_python_defects
    Buf<uint32_t> order;
    if (!order.reserve(tape_count)) return PRISM_ERR_NOMEM;
    for (size_t i = 0; i < tape_count; ++i) {
        if (tapes[i].path.len > 0 && !tapes[i].path.ptr) return PRISM_ERR_INVALID_ARG;
        order.push(static_cast<uint32_t>(i));
    }
    prism::ds::sort_span(order.span(), [&](uint32_t a, uint32_t b) noexcept {
        return prism::ds::cmp_bytes(
            ByteSpan{tapes[a].path.ptr, tapes[a].path.len},
            ByteSpan{tapes[b].path.ptr, tapes[b].path.len}) < 0;
    });
    bool any_depth_fallback = false;
    TapeView tv;
    for (size_t oi = 0; oi < order.len; ++oi) {
        uint32_t fi = order.data[oi];
        bool tv_oom = false;
        if (!tv.init_ex(&tapes[fi], !trusted_tapes, true, &tv_oom)) return tv_oom ? PRISM_ERR_NOMEM : PRISM_ERR_INVALID_ARG;
        DefectFlow flow(tv, fi, raw, pool);
        if (!flow.run_prescan()) {
            if (flow.depth_exceeded && !flow.oom) {
                if (out_file_status) {
                    out_file_status[fi] = 1u;
                    any_depth_fallback = true;
                    continue;
                }
                return PRISM_ERR_UNSUPPORTED;
            }
            return PRISM_ERR_NOMEM;
        }
        if (!flow.emit_all()) return PRISM_ERR_NOMEM;
    }
    // Defer max_findings cap when any file fell back so caller merges/sorts/caps identically to pure Python.
    size_t eff_cap = any_depth_fallback ? 0u : max_findings;
    return finalize_defect_batch(tapes, tape_count, eff_cap, true, raw, pool, out);
}

inline PrismStatus scan_python_defects_tape_batch(
    const PrismAstTape* tapes,
    size_t tape_count,
    size_t max_findings,
    PrismDefectBatchOut* out
) noexcept {
    return scan_python_defects_tape_batch_ex(tapes, tape_count, max_findings, out, nullptr);
}

} // namespace prism::ast_def

#endif // PRISM_NATIVE_KERNELS_AST_DEFECTS_HPP
