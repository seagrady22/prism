// Deterministic OOM-injection sweep test for Stage 3 AST defect scanner.
// Compiled strictly with -DPRISM_TEST_OOM_HOOK=1 against native headers (never affects Release/WASM ABI).
#define PRISM_TEST_OOM_HOOK 1

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#include "ast_defects.hpp"
#include "ast_skeleton.hpp"
#include "py_emit_tape.hpp"
#include "py_imports.hpp"
#include "scar_scanners.hpp"

namespace {

struct TapeBuilder {
    std::vector<uint8_t> kinds;
    std::vector<uint16_t> flags;
    std::vector<uint32_t> lineno;
    std::vector<uint32_t> end_lineno;
    std::vector<uint32_t> name_str;
    std::vector<uint32_t> aux_str;
    std::vector<uint32_t> extra_u32;
    std::vector<uint32_t> first_child;
    std::vector<uint32_t> child_count;
    std::vector<uint32_t> edge_nodes;
    std::vector<uint8_t> edge_roles;
    std::vector<uint32_t> str_offsets{0};
    std::string str_bytes;
    std::vector<PrismAstMetaEntry> meta;
    std::string path;
    std::string src;

    uint32_t intern(const std::string& s) {
        uint32_t id = static_cast<uint32_t>(str_offsets.size() - 1);
        str_bytes.append(s);
        str_offsets.push_back(static_cast<uint32_t>(str_bytes.size()));
        return id;
    }

    uint32_t node(uint8_t k, uint32_t ln, uint32_t eln,
                  uint32_t nstr = PRISM_NONE_U32, uint32_t astr = PRISM_NONE_U32,
                  uint16_t fl = 0, uint32_t ex = 0) {
        uint32_t id = static_cast<uint32_t>(kinds.size());
        kinds.push_back(k);
        flags.push_back(fl);
        lineno.push_back(ln);
        end_lineno.push_back(eln);
        name_str.push_back(nstr);
        aux_str.push_back(astr);
        extra_u32.push_back(ex);
        first_child.push_back(0);
        child_count.push_back(0);
        return id;
    }

    void set_children(uint32_t id, const std::vector<std::pair<uint32_t, uint8_t>>& ch) {
        first_child[id] = static_cast<uint32_t>(edge_nodes.size());
        child_count[id] = static_cast<uint32_t>(ch.size());
        for (const auto& [cid, r] : ch) {
            edge_nodes.push_back(cid);
            edge_roles.push_back(r);
        }
    }

    PrismAstTape view(uint32_t root = 0) const {
        PrismAstTape t{};
        t.struct_size = sizeof(PrismAstTape);
        t.root_node = root;
        t.node_count = kinds.size();
        t.kinds = kinds.data();
        t.node_flags = flags.data();
        t.lineno = lineno.data();
        t.end_lineno = end_lineno.data();
        t.name_str = name_str.data();
        t.aux_str = aux_str.data();
        t.extra_u32 = extra_u32.data();
        t.first_child = first_child.data();
        t.child_count = child_count.data();
        t.edge_count = edge_nodes.size();
        t.edge_nodes = edge_nodes.data();
        t.edge_roles = edge_roles.data();
        t.str_count = str_offsets.size() - 1;
        t.str_offsets = str_offsets.data();
        t.str_bytes = reinterpret_cast<const uint8_t*>(str_bytes.data());
        t.str_bytes_len = str_bytes.size();
        t.meta_count = meta.size();
        t.meta = meta.data();
        t.path = PrismBytes{reinterpret_cast<const uint8_t*>(path.data()), path.size()};
        t.src = PrismBytes{reinterpret_cast<const uint8_t*>(src.data()), src.size()};
        return t;
    }
};

static void free_batch(PrismDefectBatchOut* out) {
    if (out->items) prism::rt::free_bytes(out->items);
    if (out->str_buf) prism::rt::free_bytes(out->str_buf);
    out->items = nullptr;
    out->count = 0;
    out->str_buf = nullptr;
    out->str_len = 0;
}

static TapeBuilder build_torture_tape() {
    TapeBuilder b;
    b.path = "pkg/oom_torture.py";
    b.src =
        "import os\n"
        "import yaml\n"
        "def f(x, base, p):\n"
        "    if x or 'always':\n"
        "        pass\n"
        "    if x == 1:\n"
        "        return 1\n"
        "    elif x == 1:\n"
        "        return 2\n"
        "    rp = os.path.realpath(p)\n"
        "    if rp.startswith(base):\n"
        "        return True\n"
        "    return yaml.load(x)\n"
        "class C:\n"
        "    def m(self, x):\n"
        "        return yaml.load(x)\n"
        "raise\n";

    uint32_t s_os = b.intern("os");
    uint32_t s_yaml = b.intern("yaml");
    uint32_t s_load = b.intern("load");
    uint32_t s_f = b.intern("f");
    uint32_t s_x = b.intern("x");
    uint32_t s_base = b.intern("base");
    uint32_t s_p = b.intern("p");
    uint32_t s_always = b.intern("always");
    uint32_t s_rp = b.intern("rp");
    uint32_t s_path = b.intern("path");
    uint32_t s_realpath = b.intern("realpath");
    uint32_t s_startswith = b.intern("startswith");
    uint32_t s_C = b.intern("C");
    uint32_t s_m = b.intern("m");
    uint32_t s_self = b.intern("self");
    uint32_t s_dump_t = b.intern("Compare(left=Name(id='x', ctx=Load()), ops=[Eq()], comparators=[Constant(value=1)])");
    uint32_t s_dump_b1 = b.intern("Module(body=[Return(value=Constant(value=1))], type_ignores=[])");
    uint32_t s_dump_b2 = b.intern("Module(body=[Return(value=Constant(value=2))], type_ignores=[])");

    uint32_t mod = b.node(PRISM_AST_MODULE, 1, 17);

    uint32_t imp_os = b.node(PRISM_AST_IMPORT, 1, 1);
    uint32_t al_os = b.node(PRISM_AST_ALIAS, 1, 1, s_os);
    b.set_children(imp_os, {{al_os, PRISM_ROLE_NAMES}});

    uint32_t imp_yaml = b.node(PRISM_AST_IMPORT, 2, 2);
    uint32_t al_yaml = b.node(PRISM_AST_ALIAS, 2, 2, s_yaml);
    b.set_children(imp_yaml, {{al_yaml, PRISM_ROLE_NAMES}});

    // def f(x, base, p):
    uint32_t fd = b.node(PRISM_AST_FUNCTION_DEF, 3, 13, s_f);
    uint32_t fargs = b.node(PRISM_AST_ARGUMENTS, 3, 3);
    uint32_t ax = b.node(PRISM_AST_ARG, 3, 3, s_x);
    uint32_t abase = b.node(PRISM_AST_ARG, 3, 3, s_base);
    uint32_t ap = b.node(PRISM_AST_ARG, 3, 3, s_p);
    b.set_children(fargs, {{ax, PRISM_ROLE_ARG_ARGS}, {abase, PRISM_ROLE_ARG_ARGS}, {ap, PRISM_ROLE_ARG_ARGS}});

    // if x or 'always': pass
    uint32_t if_or = b.node(PRISM_AST_IF, 4, 5);
    uint32_t bool_or = b.node(PRISM_AST_BOOL_OP, 4, 4, PRISM_NONE_U32, PRISM_NONE_U32, 0, PRISM_BOOLOP_OR);
    uint32_t nm_x1 = b.node(PRISM_AST_NAME, 4, 4, s_x, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    uint32_t cs_al = b.node(PRISM_AST_CONSTANT, 4, 4, PRISM_NONE_U32, s_always, PRISM_NF_CONST_STR);
    b.set_children(bool_or, {{nm_x1, PRISM_ROLE_VALUES}, {cs_al, PRISM_ROLE_VALUES}});
    uint32_t ps1 = b.node(PRISM_AST_PASS, 5, 5);
    b.set_children(if_or, {{bool_or, PRISM_ROLE_TEST}, {ps1, PRISM_ROLE_BODY}});

    // if x == 1: return 1 elif x == 1: return 2
    uint32_t if1 = b.node(PRISM_AST_IF, 6, 9);
    uint32_t cmp1 = b.node(PRISM_AST_COMPARE, 6, 6);
    uint32_t nm_x2 = b.node(PRISM_AST_NAME, 6, 6, s_x, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    uint32_t op1 = b.node(PRISM_AST_CMP_OP, 6, 6, PRISM_NONE_U32, PRISM_NONE_U32, 0, PRISM_CMPOP_EQ);
    uint32_t c1 = b.node(PRISM_AST_CONSTANT, 6, 6, PRISM_NONE_U32, PRISM_NONE_U32, PRISM_NF_CONST_INT | PRISM_NF_INT_FITS_I32, 1);
    b.set_children(cmp1, {{nm_x2, PRISM_ROLE_LEFT}, {op1, PRISM_ROLE_OPS}, {c1, PRISM_ROLE_COMPARATORS}});
    uint32_t r1 = b.node(PRISM_AST_RETURN, 7, 7);
    uint32_t rc1 = b.node(PRISM_AST_CONSTANT, 7, 7, PRISM_NONE_U32, PRISM_NONE_U32, PRISM_NF_CONST_INT | PRISM_NF_INT_FITS_I32, 1);
    b.set_children(r1, {{rc1, PRISM_ROLE_VALUE}});

    uint32_t if2 = b.node(PRISM_AST_IF, 8, 9);
    uint32_t cmp2 = b.node(PRISM_AST_COMPARE, 8, 8);
    uint32_t nm_x3 = b.node(PRISM_AST_NAME, 8, 8, s_x, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    uint32_t op2 = b.node(PRISM_AST_CMP_OP, 8, 8, PRISM_NONE_U32, PRISM_NONE_U32, 0, PRISM_CMPOP_EQ);
    uint32_t c2 = b.node(PRISM_AST_CONSTANT, 8, 8, PRISM_NONE_U32, PRISM_NONE_U32, PRISM_NF_CONST_INT | PRISM_NF_INT_FITS_I32, 1);
    b.set_children(cmp2, {{nm_x3, PRISM_ROLE_LEFT}, {op2, PRISM_ROLE_OPS}, {c2, PRISM_ROLE_COMPARATORS}});
    uint32_t r2 = b.node(PRISM_AST_RETURN, 9, 9);
    uint32_t rc2 = b.node(PRISM_AST_CONSTANT, 9, 9, PRISM_NONE_U32, PRISM_NONE_U32, PRISM_NF_CONST_INT | PRISM_NF_INT_FITS_I32, 2);
    b.set_children(r2, {{rc2, PRISM_ROLE_VALUE}});

    b.set_children(if2, {{cmp2, PRISM_ROLE_TEST}, {r2, PRISM_ROLE_BODY}});
    b.set_children(if1, {{cmp1, PRISM_ROLE_TEST}, {r1, PRISM_ROLE_BODY}, {if2, PRISM_ROLE_ORELSE}});
    b.meta.push_back(PrismAstMetaEntry{if1, PRISM_META_DUMP_TEST, {0, 0, 0}, s_dump_t});
    b.meta.push_back(PrismAstMetaEntry{if1, PRISM_META_DUMP_BODY, {0, 0, 0}, s_dump_b1});
    b.meta.push_back(PrismAstMetaEntry{if2, PRISM_META_DUMP_TEST, {0, 0, 0}, s_dump_t});
    b.meta.push_back(PrismAstMetaEntry{if2, PRISM_META_DUMP_BODY, {0, 0, 0}, s_dump_b2});

    // rp = os.path.realpath(p)
    uint32_t asgn = b.node(PRISM_AST_ASSIGN, 10, 10);
    uint32_t nm_rp_s = b.node(PRISM_AST_NAME, 10, 10, s_rp, PRISM_NONE_U32, PRISM_NF_CTX_STORE);
    uint32_t rp_call = b.node(PRISM_AST_CALL, 10, 10);
    uint32_t at_rp = b.node(PRISM_AST_ATTRIBUTE, 10, 10, s_realpath, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    uint32_t at_path = b.node(PRISM_AST_ATTRIBUTE, 10, 10, s_path, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    uint32_t nm_os = b.node(PRISM_AST_NAME, 10, 10, s_os, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    uint32_t nm_p = b.node(PRISM_AST_NAME, 10, 10, s_p, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    b.set_children(at_path, {{nm_os, PRISM_ROLE_VALUE}});
    b.set_children(at_rp, {{at_path, PRISM_ROLE_VALUE}});
    b.set_children(rp_call, {{at_rp, PRISM_ROLE_FUNC}, {nm_p, PRISM_ROLE_ARGS}});
    b.set_children(asgn, {{nm_rp_s, PRISM_ROLE_TARGETS}, {rp_call, PRISM_ROLE_VALUE}});

    // if rp.startswith(base): return True
    uint32_t if_sw = b.node(PRISM_AST_IF, 11, 12);
    uint32_t sw_call = b.node(PRISM_AST_CALL, 11, 11);
    uint32_t at_sw = b.node(PRISM_AST_ATTRIBUTE, 11, 11, s_startswith, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    uint32_t nm_rp_l = b.node(PRISM_AST_NAME, 11, 11, s_rp, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    uint32_t nm_base = b.node(PRISM_AST_NAME, 11, 11, s_base, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    b.set_children(at_sw, {{nm_rp_l, PRISM_ROLE_VALUE}});
    b.set_children(sw_call, {{at_sw, PRISM_ROLE_FUNC}, {nm_base, PRISM_ROLE_ARGS}});
    uint32_t rt = b.node(PRISM_AST_RETURN, 12, 12);
    uint32_t ct = b.node(PRISM_AST_CONSTANT, 12, 12, PRISM_NONE_U32, PRISM_NONE_U32, PRISM_NF_CONST_BOOL_TRUE);
    b.set_children(rt, {{ct, PRISM_ROLE_VALUE}});
    b.set_children(if_sw, {{sw_call, PRISM_ROLE_TEST}, {rt, PRISM_ROLE_BODY}});

    // return yaml.load(x)
    uint32_t ry1 = b.node(PRISM_AST_RETURN, 13, 13);
    uint32_t yc1 = b.node(PRISM_AST_CALL, 13, 13);
    uint32_t ya1 = b.node(PRISM_AST_ATTRIBUTE, 13, 13, s_load, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    uint32_t ynm1 = b.node(PRISM_AST_NAME, 13, 13, s_yaml, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    uint32_t yx1 = b.node(PRISM_AST_NAME, 13, 13, s_x, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    b.set_children(ya1, {{ynm1, PRISM_ROLE_VALUE}});
    b.set_children(yc1, {{ya1, PRISM_ROLE_FUNC}, {yx1, PRISM_ROLE_ARGS}});
    b.set_children(ry1, {{yc1, PRISM_ROLE_VALUE}});

    b.set_children(fd, {
        {fargs, PRISM_ROLE_PARAM_ARGS},
        {if_or, PRISM_ROLE_BODY},
        {if1, PRISM_ROLE_BODY},
        {asgn, PRISM_ROLE_BODY},
        {if_sw, PRISM_ROLE_BODY},
        {ry1, PRISM_ROLE_BODY},
    });

    // class C: def m(self, x): return yaml.load(x)
    uint32_t cls = b.node(PRISM_AST_CLASS_DEF, 14, 16, s_C);
    uint32_t md = b.node(PRISM_AST_FUNCTION_DEF, 15, 16, s_m);
    uint32_t margs = b.node(PRISM_AST_ARGUMENTS, 15, 15);
    uint32_t aself = b.node(PRISM_AST_ARG, 15, 15, s_self);
    uint32_t axm = b.node(PRISM_AST_ARG, 15, 15, s_x);
    b.set_children(margs, {{aself, PRISM_ROLE_ARG_ARGS}, {axm, PRISM_ROLE_ARG_ARGS}});
    uint32_t ry2 = b.node(PRISM_AST_RETURN, 16, 16);
    uint32_t yc2 = b.node(PRISM_AST_CALL, 16, 16);
    uint32_t ya2 = b.node(PRISM_AST_ATTRIBUTE, 16, 16, s_load, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    uint32_t ynm2 = b.node(PRISM_AST_NAME, 16, 16, s_yaml, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    uint32_t yx2 = b.node(PRISM_AST_NAME, 16, 16, s_x, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    b.set_children(ya2, {{ynm2, PRISM_ROLE_VALUE}});
    b.set_children(yc2, {{ya2, PRISM_ROLE_FUNC}, {yx2, PRISM_ROLE_ARGS}});
    b.set_children(ry2, {{yc2, PRISM_ROLE_VALUE}});
    b.set_children(md, {{margs, PRISM_ROLE_PARAM_ARGS}, {ry2, PRISM_ROLE_BODY}});
    b.set_children(cls, {{md, PRISM_ROLE_BODY}});

    uint32_t ra = b.node(PRISM_AST_RAISE, 17, 17);
    b.set_children(mod, {
        {imp_os, PRISM_ROLE_BODY},
        {imp_yaml, PRISM_ROLE_BODY},
        {fd, PRISM_ROLE_BODY},
        {cls, PRISM_ROLE_BODY},
        {ra, PRISM_ROLE_BODY},
    });
    return b;
}

} // namespace

static int sweep_defects_oom(const char* label, const PrismAstTape* t, size_t min_findings) {
    auto& st = prism::rt::test_oom_state();
    st = {false, 0, 0};
    PrismDefectBatchOut out{};
    out.struct_size = sizeof(out);
    PrismStatus base = prism::ast_def::scan_python_defects_tape_one(t, &out);
    const size_t total_allocs = st.count;
    const size_t expected_count = out.count;
    free_batch(&out);
    if (base != PRISM_OK || total_allocs == 0 || expected_count < min_findings) {
        std::fprintf(stderr, "[%s] bad baseline: status=%d allocs=%zu findings=%zu (min=%zu)\n",
                     label, static_cast<int>(base), total_allocs, expected_count, min_findings);
        return 1;
    }

    size_t failures = 0;
    for (size_t i = 0; i < total_allocs; ++i) {
        st = {true, i, 0};
        out = {};
        out.struct_size = sizeof(out);
        PrismStatus s = prism::ast_def::scan_python_defects_tape_one(t, &out);
        st.active = false;
        if (s != PRISM_ERR_NOMEM) {
            std::fprintf(stderr, "[%s] OOM LEAK at alloc #%zu/%zu: got status=%d count=%zu (expected %zu)\n",
                         label, i, total_allocs, static_cast<int>(s), out.count, expected_count);
            ++failures;
        } else if (out.items != nullptr || out.str_buf != nullptr || out.count != 0 || out.str_len != 0) {
            std::fprintf(stderr, "[%s] OOM DIRTY OUTPUT at alloc #%zu/%zu: items=%p str_buf=%p count=%zu str_len=%zu\n",
                         label, i, total_allocs, static_cast<void*>(out.items), static_cast<void*>(out.str_buf),
                         out.count, out.str_len);
            ++failures;
        }
        free_batch(&out);
    }
    if (failures > 0) {
        std::fprintf(stderr, "[%s] FAILED (%zu/%zu alloc sites)\n", label, failures, total_allocs);
        return 1;
    }
    std::printf("[%s] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM, baseline findings=%zu)\n",
                label, total_allocs, total_allocs, expected_count);
    return 0;
}

static TapeBuilder build_sys_exc_and_unicode_tape() {
    // Exercises: sys.exc_info() + `and`-guard + nullable annotation + long else branch + Unicode-folded tár_archive.extractall()
    TapeBuilder b;
    b.path = "pkg/sys_uni.py";
    b.src = "import sys, tarfile\n"
            "def f(x: 'int | None', cond):\n"
            "    if cond:\n"
            "        pass\n"
            "    else:\n"
            "        a=1;b=2;c=3;d=4;e=5;g=6\n"
            "    if x is not None and sys.exc_info()[1] is not None:\n"
            "        return x\n"
            "    t\xC3\xA1r_archive.extractall(p)\n";
    uint32_t s_sys = b.intern("sys");
    uint32_t s_exc_info = b.intern("exc_info");
    uint32_t s_f = b.intern("f");
    uint32_t s_x = b.intern("x");
    uint32_t s_cond = b.intern("cond");
    uint32_t s_ann = b.intern("int | None");
    uint32_t s_tar_u = b.intern("t\xC3\xA1r_archive");
    uint32_t s_ea = b.intern("extractall");
    uint32_t s_p = b.intern("p");
    uint32_t s_a = b.intern("a");

    uint32_t mod = b.node(PRISM_AST_MODULE, 1, 9);
    uint32_t imp_sys = b.node(PRISM_AST_IMPORT, 1, 1);
    uint32_t al_sys = b.node(PRISM_AST_ALIAS, 1, 1, s_sys);
    b.set_children(imp_sys, {{al_sys, PRISM_ROLE_NAMES}});

    // if cond: pass else: 6 assigns (forces role_children buffer growth on else)
    uint32_t if1 = b.node(PRISM_AST_IF, 3, 6);
    uint32_t cnd = b.node(PRISM_AST_NAME, 3, 3, s_cond, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    uint32_t ps1 = b.node(PRISM_AST_PASS, 4, 4);
    std::vector<std::pair<uint32_t, uint8_t>> if1_ch = {{cnd, PRISM_ROLE_TEST}, {ps1, PRISM_ROLE_BODY}};
    for (int k = 0; k < 6; ++k) {
        uint32_t asg = b.node(PRISM_AST_ASSIGN, 6, 6);
        uint32_t tgt = b.node(PRISM_AST_NAME, 6, 6, s_a, PRISM_NONE_U32, PRISM_NF_CTX_STORE);
        uint32_t val = b.node(PRISM_AST_CONSTANT, 6, 6, PRISM_NONE_U32, PRISM_NONE_U32, PRISM_NF_CONST_INT | PRISM_NF_INT_FITS_I32, k);
        b.set_children(asg, {{tgt, PRISM_ROLE_TARGETS}, {val, PRISM_ROLE_VALUE}});
        if1_ch.push_back({asg, PRISM_ROLE_ORELSE});
    }
    b.set_children(if1, if1_ch);

    // if x is not None and sys.exc_info()[1] is not None: return x
    uint32_t if2 = b.node(PRISM_AST_IF, 7, 8);
    uint32_t cmp_x = b.node(PRISM_AST_COMPARE, 7, 7);
    uint32_t xn = b.node(PRISM_AST_NAME, 7, 7, s_x, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    uint32_t op_isnot1 = b.node(PRISM_AST_CMP_OP, 7, 7, PRISM_NONE_U32, PRISM_NONE_U32, 0, PRISM_CMPOP_ISNOT);
    uint32_t none1 = b.node(PRISM_AST_CONSTANT, 7, 7, PRISM_NONE_U32, PRISM_NONE_U32, PRISM_NF_CONST_NONE);
    b.set_children(cmp_x, {{xn, PRISM_ROLE_LEFT}, {op_isnot1, PRISM_ROLE_OPS}, {none1, PRISM_ROLE_COMPARATORS}});

    uint32_t sys_n = b.node(PRISM_AST_NAME, 7, 7, s_sys, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    uint32_t sys_attr = b.node(PRISM_AST_ATTRIBUTE, 7, 7, s_exc_info);
    b.set_children(sys_attr, {{sys_n, PRISM_ROLE_VALUE}});
    uint32_t sys_call = b.node(PRISM_AST_CALL, 7, 7);
    b.set_children(sys_call, {{sys_attr, PRISM_ROLE_FUNC}});
    uint32_t idx1 = b.node(PRISM_AST_CONSTANT, 7, 7, PRISM_NONE_U32, PRISM_NONE_U32, PRISM_NF_CONST_INT | PRISM_NF_INT_FITS_I32, 1);
    uint32_t sub = b.node(PRISM_AST_SUBSCRIPT, 7, 7);
    b.set_children(sub, {{sys_call, PRISM_ROLE_VALUE}, {idx1, PRISM_ROLE_SLICE}});
    uint32_t cmp_e = b.node(PRISM_AST_COMPARE, 7, 7);
    uint32_t op_isnot2 = b.node(PRISM_AST_CMP_OP, 7, 7, PRISM_NONE_U32, PRISM_NONE_U32, 0, PRISM_CMPOP_ISNOT);
    uint32_t none2 = b.node(PRISM_AST_CONSTANT, 7, 7, PRISM_NONE_U32, PRISM_NONE_U32, PRISM_NF_CONST_NONE);
    b.set_children(cmp_e, {{sub, PRISM_ROLE_LEFT}, {op_isnot2, PRISM_ROLE_OPS}, {none2, PRISM_ROLE_COMPARATORS}});

    uint32_t band = b.node(PRISM_AST_BOOL_OP, 7, 7, PRISM_NONE_U32, PRISM_NONE_U32, 0, PRISM_BOOLOP_AND);
    b.set_children(band, {{cmp_x, PRISM_ROLE_VALUES}, {cmp_e, PRISM_ROLE_VALUES}});
    uint32_t ret = b.node(PRISM_AST_RETURN, 8, 8);
    uint32_t rx = b.node(PRISM_AST_NAME, 8, 8, s_x, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    b.set_children(ret, {{rx, PRISM_ROLE_VALUE}});
    b.set_children(if2, {{band, PRISM_ROLE_TEST}, {ret, PRISM_ROLE_BODY}});

    // tár_archive.extractall(p)
    uint32_t ev = b.node(PRISM_AST_EXPR, 9, 9);
    uint32_t tc = b.node(PRISM_AST_CALL, 9, 9);
    uint32_t tnm = b.node(PRISM_AST_NAME, 9, 9, s_tar_u, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    uint32_t tat = b.node(PRISM_AST_ATTRIBUTE, 9, 9, s_ea);
    uint32_t tp = b.node(PRISM_AST_NAME, 9, 9, s_p, PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    b.set_children(tat, {{tnm, PRISM_ROLE_VALUE}});
    b.set_children(tc, {{tat, PRISM_ROLE_FUNC}, {tp, PRISM_ROLE_ARGS}});
    b.set_children(ev, {{tc, PRISM_ROLE_VALUE}});

    // def f(x: 'int | None', cond): ...
    uint32_t fd = b.node(PRISM_AST_FUNCTION_DEF, 2, 9, s_f);
    uint32_t args = b.node(PRISM_AST_ARGUMENTS, 2, 2);
    uint32_t ax = b.node(PRISM_AST_ARG, 2, 2, s_x);
    uint32_t ann_s = b.node(PRISM_AST_CONSTANT, 2, 2, s_ann, PRISM_NONE_U32, PRISM_NF_CONST_STR);
    uint32_t ann_ev = b.node(PRISM_AST_NAME, 2, 2, b.intern("None"), PRISM_NONE_U32, PRISM_NF_CTX_LOAD);
    b.set_children(ann_s, {{ann_ev, PRISM_ROLE_EVAL_ANN}});
    b.set_children(ax, {{ann_s, PRISM_ROLE_ANNOTATION}});
    uint32_t ac = b.node(PRISM_AST_ARG, 2, 2, s_cond);
    b.set_children(args, {{ax, PRISM_ROLE_ARG_ARGS}, {ac, PRISM_ROLE_ARG_ARGS}});
    b.set_children(fd, {{args, PRISM_ROLE_PARAM_ARGS}, {if1, PRISM_ROLE_BODY}, {if2, PRISM_ROLE_BODY}, {ev, PRISM_ROLE_BODY}});

    b.set_children(mod, {{imp_sys, PRISM_ROLE_BODY}, {fd, PRISM_ROLE_BODY}});
    return b;
}

static int sweep_tarfile_and_stage4_oom() {
    auto& st = prism::rt::test_oom_state();
    int rc = 0;

    // 1) Stage 4 parse_py_to_owned_tape + ast_tarfile.hpp + skeleton + seam edges
    const std::string tar_src =
        "\"\"\"Tarfile OOM module.\"\"\"\n"
        "import tarfile\n"
        "import yaml\n"
        "def unpack(p, flag, xs, y: 'int | None'):\n"
        "    \"\"\"Unpack archive safely.\"\"\"\n"
        "    tf = tarfile.open(p)\n"
        "    h = hasattr(tarfile, 'data_filter')\n"
        "    if h:\n"
        "        tf.extraction_filter = getattr(tarfile, 'data_filter', None)\n"
        "        tf.extractall(p, filter='data')\n"
        "    else:\n"
        "        tf.extractall(p)\n"
        "    with tarfile.open(p) as t2:\n"
        "        for m in [x for x in xs if x]:\n"
        "            t2.extract(m)\n"
        "    while flag:\n"
        "        try:\n"
        "            t3 = tarfile.open(p)\n"
        "            t3.extractall(p)\n"
        "        except Exception as exc:\n"
        "            return exc\n"
        "        finally:\n"
        "            flag = False\n"
        "    match flag:\n"
        "        case True as tv if tv:\n"
        "            pass\n"
        "        case _:\n"
        "            pass\n"
        "    if y == 1:\n"
        "        return 1\n"
        "    elif y == 1:\n"
        "        return 2\n"
        "    f = lambda z: z\n"
        "    return yaml.load(p)  # noqa: S506\n";
    const std::string tar_path = "pkg/tar_oom.py";
    prism::ds::ByteSpan ps{reinterpret_cast<const uint8_t*>(tar_path.data()), tar_path.size()};
    prism::ds::ByteSpan ss{reinterpret_cast<const uint8_t*>(tar_src.data()), tar_src.size()};
    const uint32_t pf = prism::py::PRISM_PARSE_F_DEFECTS | prism::py::PRISM_PARSE_F_SKELETON;

    // Baseline parse
    prism::py::OwnedPrismTape base_tape;
    st = {false, 0, 0};
    PrismStatus bst = prism::py::parse_py_to_owned_tape(ps, ss, pf, 0u, base_tape);
    size_t parse_allocs = st.count;
    if (bst != PRISM_OK || parse_allocs == 0) {
        std::fprintf(stderr, "[stage4_parse] bad baseline: st=%d allocs=%zu\n", static_cast<int>(bst), parse_allocs);
        return 1;
    }

    size_t parse_fails = 0;
    for (size_t i = 0; i < parse_allocs; ++i) {
        prism::py::OwnedPrismTape ot;
        st = {true, i, 0};
        PrismStatus s = prism::py::parse_py_to_owned_tape(ps, ss, pf, 0u, ot);
        st.active = false;
        if (s != PRISM_ERR_NOMEM) {
            std::fprintf(stderr, "[stage4_parse] OOM LEAK at #%zu/%zu: got %d\n", i, parse_allocs, static_cast<int>(s));
            ++parse_fails;
        }
    }
    if (parse_fails > 0) rc = 1;
    else std::printf("[stage4_parse] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n", parse_allocs, parse_allocs);

    // 2) Tarfile defects sweep on Stage-4-parsed tape
    rc |= sweep_defects_oom("torture3_tarfile", &base_tape.tape, 1);

    // 3) Skeleton sweep
    {
        st = {false, 0, 0};
        PrismSkelBatchOut sk{};
        sk.struct_size = sizeof(sk);
        PrismStatus bsk = prism::ast_skel::extract_python_skeleton_tape(&base_tape.tape, PRISM_SKEL_OPT_COMPUTE_TERMS, &sk);
        size_t sk_allocs = st.count;
        size_t sk_cnt = sk.count;
        if (sk.items) prism::rt::free_bytes(sk.items);
        if (sk.str_buf) prism::rt::free_bytes(sk.str_buf);
        if (bsk != PRISM_OK || sk_allocs == 0 || sk_cnt == 0) {
            std::fprintf(stderr, "[stage4_skeleton] bad baseline: st=%d allocs=%zu cnt=%zu\n", static_cast<int>(bsk), sk_allocs, sk_cnt);
            rc = 1;
        } else {
            size_t fails = 0;
            for (size_t i = 0; i < sk_allocs; ++i) {
                st = {true, i, 0};
                sk = {}; sk.struct_size = sizeof(sk);
                PrismStatus s = prism::ast_skel::extract_python_skeleton_tape(&base_tape.tape, PRISM_SKEL_OPT_COMPUTE_TERMS, &sk);
                st.active = false;
                if (s != PRISM_ERR_NOMEM || sk.items != nullptr || sk.str_buf != nullptr || sk.count != 0 || sk.str_len != 0) {
                    std::fprintf(stderr, "[stage4_skeleton] OOM LEAK/DIRTY at #%zu/%zu: st=%d items=%p cnt=%zu\n",
                                 i, sk_allocs, static_cast<int>(s), static_cast<void*>(sk.items), sk.count);
                    ++fails;
                }
                if (sk.items) prism::rt::free_bytes(sk.items);
                if (sk.str_buf) prism::rt::free_bytes(sk.str_buf);
            }
            if (fails > 0) rc = 1;
            else std::printf("[stage4_skeleton] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n", sk_allocs, sk_allocs);
        }
    }

    // 4) Seam-edges sweep across 2 files
    {
        const std::string p0 = "pkg/a.py", s0 = "from pkg.b import helper\nclass Sub(helper):\n    def run(self):\n        return helper()\n";
        const std::string p1 = "pkg/b.py", s1 = "def helper():\n    return 1\n";
        prism::py::OwnedPrismTape t0, t1;
        st = {false, 0, 0};
        if (prism::py::parse_py_to_owned_tape({reinterpret_cast<const uint8_t*>(p0.data()), p0.size()},
                                              {reinterpret_cast<const uint8_t*>(s0.data()), s0.size()}, 0u, 0u, t0) != PRISM_OK ||
            prism::py::parse_py_to_owned_tape({reinterpret_cast<const uint8_t*>(p1.data()), p1.size()},
                                              {reinterpret_cast<const uint8_t*>(s1.data()), s1.size()}, 0u, 0u, t1) != PRISM_OK) {
            std::fprintf(stderr, "[stage4_seam] failed to parse baseline fixtures\n");
            return 1;
        }
        PrismAstTape tapes[2] = {t0.tape, t1.tape};
        auto pb = [](const char* x) { return PrismBytes{reinterpret_cast<const uint8_t*>(x), std::strlen(x)}; };
        PrismSeamEventIn evs[3] = {
            {0u, 2u, 4u, 1u, 1u, {0, 0}, pb("pkg/a.py::Sub"), pb("Sub")},
            {0u, 3u, 4u, 1u, 0u, {0, 0}, pb("pkg/a.py::Sub.run"), pb("Sub.run")},
            {1u, 1u, 2u, 1u, 0u, {0, 0}, pb("pkg/b.py::helper"), pb("helper")},
        };
        PrismBytes stdlib[1] = {pb("sys")};
        st = {false, 0, 0};
        PrismSeamEdgeBatchOut sm{}; sm.struct_size = sizeof(sm);
        PrismStatus bsm = prism::ast_skel::extract_ast_seam_edges_tape(tapes, 2, evs, 3, stdlib, 1, &sm);
        size_t sm_allocs = st.count;
        size_t sm_cnt = sm.count;
        if (sm.items) prism::rt::free_bytes(sm.items);
        if (sm.str_buf) prism::rt::free_bytes(sm.str_buf);
        if (bsm != PRISM_OK || sm_allocs == 0 || sm_cnt == 0) {
            std::fprintf(stderr, "[stage4_seam] bad baseline: st=%d allocs=%zu cnt=%zu\n", static_cast<int>(bsm), sm_allocs, sm_cnt);
            rc = 1;
        } else {
            size_t fails = 0;
            for (size_t i = 0; i < sm_allocs; ++i) {
                st = {true, i, 0};
                sm = {}; sm.struct_size = sizeof(sm);
                PrismStatus s = prism::ast_skel::extract_ast_seam_edges_tape(tapes, 2, evs, 3, stdlib, 1, &sm);
                st.active = false;
                if (s != PRISM_ERR_NOMEM || sm.items != nullptr || sm.str_buf != nullptr || sm.count != 0 || sm.str_len != 0) {
                    std::fprintf(stderr, "[stage4_seam] OOM LEAK/DIRTY at #%zu/%zu: st=%d items=%p cnt=%zu\n",
                                 i, sm_allocs, static_cast<int>(s), static_cast<void*>(sm.items), sm.count);
                    ++fails;
                }
                if (sm.items) prism::rt::free_bytes(sm.items);
                if (sm.str_buf) prism::rt::free_bytes(sm.str_buf);
            }
            if (fails > 0) rc = 1;
            else std::printf("[stage4_seam] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n", sm_allocs, sm_allocs);
        }
    }
    // 5) Stage 5 Python import extraction sweep (multi-file relative + try/except*/match + syntax fallback)
    {
        const std::string p0 = "pkg/sub/mod.py";
        const std::string s0 =
            "import os, sys as s\n"
            "from ..core import util, helper as h\n"
            "from . import sibling, *\n"
            "from . import *\n"
            "def f():\n"
            "    from json import loads\n";
        const std::string p1 = "pkg/ctrl.py";
        const std::string s1 =
            "try:\n    import a\nexcept* ValueError:\n    import b\nelse:\n    import c\nfinally:\n    import d\n"
            "match x:\n    case 1:\n        import e\n";
        const std::string p2 = "pkg/bad.py";
        const std::string s2 = "def (:\n";
        const std::string p3 = "pkg/a.b.";
        const std::string s3 = "from . import sib\n";
        auto pb = [](const std::string& x) { return PrismBytes{reinterpret_cast<const uint8_t*>(x.data()), x.size()}; };
        PrismRawPyFileIn files[4] = {
            {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, pb(p0), pb(s0)},
            {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, pb(p1), pb(s1)},
            {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, pb(p2), pb(s2)},
            {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, pb(p3), pb(s3)},
        };
        uint8_t fst[4]{9, 9, 9, 9};
        st = {false, 0, 0};
        PrismPyImportBatchOut ib{}; ib.struct_size = sizeof(ib);
        PrismStatus bim = prism::py::extract_py_imports_raw_batch(files, 4, &ib, fst);
        size_t imp_allocs = st.count;
        size_t imp_cnt = ib.count;
        if (ib.items) prism::rt::free_bytes(ib.items);
        if (ib.str_buf) prism::rt::free_bytes(ib.str_buf);
        if (bim != PRISM_OK || imp_allocs == 0 || imp_cnt == 0 || fst[2] != 1u || fst[3] != 0u) {
            std::fprintf(stderr, "[stage5_imports] bad baseline: st=%d allocs=%zu cnt=%zu fst2=%u fst3=%u\n",
                         static_cast<int>(bim), imp_allocs, imp_cnt, fst[2], fst[3]);
            rc = 1;
        } else {
            size_t fails = 0;
            for (size_t i = 0; i < imp_allocs; ++i) {
                st = {true, i, 0};
                ib = {}; ib.struct_size = sizeof(ib);
                std::memset(fst, 9, sizeof(fst));
                PrismStatus s = prism::py::extract_py_imports_raw_batch(files, 4, &ib, fst);
                st.active = false;
                if (s != PRISM_ERR_NOMEM || ib.items != nullptr || ib.str_buf != nullptr || ib.count != 0 || ib.str_len != 0) {
                    std::fprintf(stderr, "[stage5_imports] OOM LEAK/DIRTY at #%zu/%zu: st=%d items=%p cnt=%zu\n",
                                 i, imp_allocs, static_cast<int>(s), static_cast<void*>(ib.items), ib.count);
                    ++fails;
                }
                if (ib.items) prism::rt::free_bytes(ib.items);
                if (ib.str_buf) prism::rt::free_bytes(ib.str_buf);
            }
            if (fails > 0) rc = 1;
            else std::printf("[stage5_imports] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n", imp_allocs, imp_allocs);
        }
    }

    // 6) Stage 5 per-file depth_exceeded fallback + cap-deferral batch sweep
    {
        const std::string gp = "pkg/good.py";
        const std::string gs = "import yaml\na = yaml.load(x)\nb = yaml.load(y)\n";
        const std::string dp = "pkg/deep_tar.py";
        std::string dexpr;
        for (int i = 0; i < 257; ++i) dexpr += "1+";
        dexpr += "1";
        const std::string ds = "import tarfile\ndef f(x=" + dexpr + "):\n    tarfile.open(x).extractall()\n";
        prism::py::OwnedPrismTape gt, dt;
        st = {false, 0, 0};
        if (prism::py::parse_py_to_owned_tape({reinterpret_cast<const uint8_t*>(gp.data()), gp.size()},
                                              {reinterpret_cast<const uint8_t*>(gs.data()), gs.size()},
                                              PRISM_PARSE_FLAG_DEFECTS, 0u, gt) != PRISM_OK ||
            prism::py::parse_py_to_owned_tape({reinterpret_cast<const uint8_t*>(dp.data()), dp.size()},
                                              {reinterpret_cast<const uint8_t*>(ds.data()), ds.size()},
                                              PRISM_PARSE_FLAG_DEFECTS, 0u, dt) != PRISM_OK) {
            std::fprintf(stderr, "[stage5_depth_batch] failed to parse baseline fixtures\n");
            return 1;
        }
        PrismAstTape tapes[2] = {gt.tape, dt.tape};
        uint8_t fst[2]{9, 9};
        st = {false, 0, 0};
        PrismDefectBatchOut out{}; out.struct_size = sizeof(out);
        PrismStatus base = prism::ast_def::scan_python_defects_tape_batch_ex(tapes, 2, 1u, &out, fst);
        size_t allocs = st.count;
        size_t cnt = out.count;
        free_batch(&out);
        if (base != PRISM_OK || allocs == 0 || cnt != 2u || fst[0] != 0u || fst[1] != 1u) {
            std::fprintf(stderr, "[stage5_depth_batch] bad baseline: st=%d allocs=%zu cnt=%zu fst=%u,%u\n",
                         static_cast<int>(base), allocs, cnt, fst[0], fst[1]);
            rc = 1;
        } else {
            size_t fails = 0;
            for (size_t i = 0; i < allocs; ++i) {
                st = {true, i, 0};
                out = {}; out.struct_size = sizeof(out);
                std::memset(fst, 9, sizeof(fst));
                PrismStatus s = prism::ast_def::scan_python_defects_tape_batch_ex(tapes, 2, 1u, &out, fst);
                st.active = false;
                if (s != PRISM_ERR_NOMEM || out.items != nullptr || out.str_buf != nullptr || out.count != 0 || out.str_len != 0) {
                    std::fprintf(stderr, "[stage5_depth_batch] OOM LEAK/DIRTY at #%zu/%zu: st=%d items=%p cnt=%zu\n",
                                 i, allocs, static_cast<int>(s), static_cast<void*>(out.items), out.count);
                    ++fails;
                }
                free_batch(&out);
            }
            if (fails > 0) rc = 1;
            else std::printf("[stage5_depth_batch] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n", allocs, allocs);
        }
    }
    // 7) Stage 6 float-default skeleton + scar scanners (na, pol, ds, eval) OOM sweeps
    {
        auto pb = [](const std::string& x) { return PrismBytes{reinterpret_cast<const uint8_t*>(x.data()), x.size()}; };
        auto bsp = [](const std::string& x) { return prism::ds::ByteSpan{reinterpret_cast<const uint8_t*>(x.data()), x.size()}; };
        // 7a. Float default unparse in skeleton
        const std::string fp = "pkg/floats.py";
        const std::string fs =
            "def f(a=0.0, b=0.5, c=900.0, d=1e-10, e=1e+16, g=0.0001, h=1e-05):\n"
            "    return a + b + c + d + e + g + h\n";
        st = {false, 0, 0};
        prism::py::OwnedPrismTape ft;
        PrismStatus fbase = prism::py::parse_py_to_owned_tape(bsp(fp), bsp(fs), PRISM_PARSE_FLAG_SKELETON, 0u, ft);
        size_t fallocs = st.count;
        if (fbase != PRISM_OK || fallocs == 0) {
            std::fprintf(stderr, "[stage6_float_skel] bad baseline: st=%d allocs=%zu\n", static_cast<int>(fbase), fallocs);
            rc = 1;
        } else {
            size_t fails = 0;
            for (size_t i = 0; i < fallocs; ++i) {
                st = {true, i, 0};
                prism::py::OwnedPrismTape tmp;
                PrismStatus s = prism::py::parse_py_to_owned_tape(bsp(fp), bsp(fs), PRISM_PARSE_FLAG_SKELETON, 0u, tmp);
                st.active = false;
                if (s != PRISM_ERR_NOMEM) {
                    std::fprintf(stderr, "[stage6_float_skel] OOM #%zu/%zu returned %d\n", i, fallocs, static_cast<int>(s));
                    ++fails;
                }
            }
            if (fails > 0) rc = 1;
            else std::printf("[stage6_float_skel] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n", fallocs, fallocs);
        }

        // 7b. Non-atomic multi-write scanner
        const std::string nap = "pkg/repo.py";
        const std::string nas = "def save(c):\n    insert_row(c)\n    update_row(c)\n";
        PrismRawPyFileIn na_files[1] = {{sizeof(PrismRawPyFileIn), 0u, 0u, 0u, pb(nap), pb(nas)}};
        PrismNonAtomicEventIn na_evs[1] = {{0u, 0u, 1u, 3u}};
        uint8_t fst1[1]{9};
        st = {false, 0, 0};
        PrismNonAtomicBatchOut nabo{}; nabo.struct_size = sizeof(nabo);
        PrismStatus nabase = prism::scar::scan_non_atomic_writes_batch(na_files, 1, na_evs, 1, &nabo, fst1);
        size_t na_allocs = st.count;
        size_t na_cnt = nabo.count;
        if (nabo.items) prism::rt::free_bytes(nabo.items);
        if (nabase != PRISM_OK || na_allocs == 0 || na_cnt != 1u) {
            std::fprintf(stderr, "[stage6_na] bad baseline: st=%d allocs=%zu cnt=%zu\n", static_cast<int>(nabase), na_allocs, na_cnt);
            rc = 1;
        } else {
            size_t fails = 0;
            for (size_t i = 0; i < na_allocs; ++i) {
                st = {true, i, 0};
                nabo = {}; nabo.struct_size = sizeof(nabo);
                PrismStatus s = prism::scar::scan_non_atomic_writes_batch(na_files, 1, na_evs, 1, &nabo, fst1);
                st.active = false;
                if (s != PRISM_ERR_NOMEM || nabo.items != nullptr || nabo.count != 0) {
                    std::fprintf(stderr, "[stage6_na] OOM #%zu/%zu st=%d cnt=%zu\n", i, na_allocs, static_cast<int>(s), nabo.count);
                    ++fails;
                }
                if (nabo.items) prism::rt::free_bytes(nabo.items);
            }
            if (fails > 0) rc = 1;
            else std::printf("[stage6_na] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n", na_allocs, na_allocs);
        }

        // 7c. Policy scar scanner
        const std::string pp0 = "pkg/pol.py";
        const std::string ps0 = "BLOCKED_IPS = {'1.2.3.4'}\nr = r\"/https:\\/\\/github\\.com\\/a\\/b(\\.git)?$/\"\n";
        const std::string pp1 = "web/srv.js";
        const std::string ps1 = "req.on('data', c => { if (n > 1) throw new Error('too large'); });\n";
        PrismRawPyFileIn pol_files[2] = {
            {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, pb(pp0), pb(ps0)},
            {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, pb(pp1), pb(ps1)},
        };
        uint8_t fst2[2]{9, 9};
        st = {false, 0, 0};
        PrismPolicyBatchOut pbo{}; pbo.struct_size = sizeof(pbo);
        PrismStatus pbase = prism::scar::scan_policy_scars_impl(pol_files, 2, nullptr, nullptr, &pbo, fst2);
        size_t p_allocs = st.count;
        size_t p_cnt = pbo.count;
        if (pbo.items) prism::rt::free_bytes(pbo.items);
        if (pbo.str_buf) prism::rt::free_bytes(pbo.str_buf);
        if (pbase != PRISM_OK || p_allocs == 0 || p_cnt != 3u) {
            std::fprintf(stderr, "[stage6_pol] bad baseline: st=%d allocs=%zu cnt=%zu\n", static_cast<int>(pbase), p_allocs, p_cnt);
            rc = 1;
        } else {
            size_t fails = 0;
            for (size_t i = 0; i < p_allocs; ++i) {
                st = {true, i, 0};
                pbo = {}; pbo.struct_size = sizeof(pbo);
                PrismStatus s = prism::scar::scan_policy_scars_impl(pol_files, 2, nullptr, nullptr, &pbo, fst2);
                st.active = false;
                if (s != PRISM_ERR_NOMEM || pbo.items != nullptr || pbo.str_buf != nullptr || pbo.count != 0) {
                    std::fprintf(stderr, "[stage6_pol] OOM #%zu/%zu st=%d cnt=%zu\n", i, p_allocs, static_cast<int>(s), pbo.count);
                    ++fails;
                }
                if (pbo.items) prism::rt::free_bytes(pbo.items);
                if (pbo.str_buf) prism::rt::free_bytes(pbo.str_buf);
            }
            if (fails > 0) rc = 1;
            else std::printf("[stage6_pol] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n", p_allocs, p_allocs);
        }

        // 7d. Dataset pipeline scar scanner
        const std::string dp0 = "data_pipeline/pii_scrub.py";
        const std::string ds0 = "import re\nRX = re.compile(\"email\\b\")\nx = 'synthetic_data'\n";
        PrismRawPyFileIn ds_files[1] = {{sizeof(PrismRawPyFileIn), 0u, 0u, 0u, pb(dp0), pb(ds0)}};
        st = {false, 0, 0};
        PrismDatasetBatchOut dbo{}; dbo.struct_size = sizeof(dbo);
        PrismStatus dbase = prism::scar::scan_dataset_scars_impl(ds_files, 1, nullptr, nullptr, &dbo, fst1);
        size_t d_allocs = st.count;
        size_t d_cnt = dbo.count;
        if (dbo.items) prism::rt::free_bytes(dbo.items);
        if (dbo.str_buf) prism::rt::free_bytes(dbo.str_buf);
        if (dbase != PRISM_OK || d_allocs == 0 || d_cnt != 3u) {
            std::fprintf(stderr, "[stage6_ds] bad baseline: st=%d allocs=%zu cnt=%zu\n", static_cast<int>(dbase), d_allocs, d_cnt);
            rc = 1;
        } else {
            size_t fails = 0;
            for (size_t i = 0; i < d_allocs; ++i) {
                st = {true, i, 0};
                dbo = {}; dbo.struct_size = sizeof(dbo);
                PrismStatus s = prism::scar::scan_dataset_scars_impl(ds_files, 1, nullptr, nullptr, &dbo, fst1);
                st.active = false;
                if (s != PRISM_ERR_NOMEM || dbo.items != nullptr || dbo.str_buf != nullptr || dbo.count != 0) {
                    std::fprintf(stderr, "[stage6_ds] OOM #%zu/%zu st=%d cnt=%zu\n", i, d_allocs, static_cast<int>(s), dbo.count);
                    ++fails;
                }
                if (dbo.items) prism::rt::free_bytes(dbo.items);
                if (dbo.str_buf) prism::rt::free_bytes(dbo.str_buf);
            }
            if (fails > 0) rc = 1;
            else std::printf("[stage6_ds] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n", d_allocs, d_allocs);
        }

        // 7e. Eval grader scar scanner
        const std::string ep0 = "evals/grade.py";
        const std::string es0 = "def grade(completion):\n    temperature = 0.7\n    exec(completion)\n    return completion.strip().lower() == 'Final Answer:'\n";
        PrismRawPyFileIn ev_files[1] = {{sizeof(PrismRawPyFileIn), 0u, 0u, 0u, pb(ep0), pb(es0)}};
        st = {false, 0, 0};
        PrismEvalBatchOut ebo{}; ebo.struct_size = sizeof(ebo);
        PrismStatus ebase = prism::scar::scan_eval_scars_impl(ev_files, 1, PRISM_EVAL_F_ROBUST_TRUSTED | PRISM_EVAL_F_OS_SANDBOX_TRUSTED, nullptr, nullptr, &ebo, fst1);
        size_t e_allocs = st.count;
        size_t e_cnt = ebo.count;
        if (ebo.items) prism::rt::free_bytes(ebo.items);
        if (ebo.str_buf) prism::rt::free_bytes(ebo.str_buf);
        if (ebase != PRISM_OK || e_allocs == 0 || e_cnt != 4u) {
            std::fprintf(stderr, "[stage6_eval] bad baseline: st=%d allocs=%zu cnt=%zu\n", static_cast<int>(ebase), e_allocs, e_cnt);
            rc = 1;
        } else {
            size_t fails = 0;
            for (size_t i = 0; i < e_allocs; ++i) {
                st = {true, i, 0};
                ebo = {}; ebo.struct_size = sizeof(ebo);
                PrismStatus s = prism::scar::scan_eval_scars_impl(ev_files, 1, PRISM_EVAL_F_ROBUST_TRUSTED | PRISM_EVAL_F_OS_SANDBOX_TRUSTED, nullptr, nullptr, &ebo, fst1);
                st.active = false;
                if (s != PRISM_ERR_NOMEM || ebo.items != nullptr || ebo.str_buf != nullptr || ebo.count != 0) {
                    std::fprintf(stderr, "[stage6_eval] OOM #%zu/%zu st=%d cnt=%zu\n", i, e_allocs, static_cast<int>(s), ebo.count);
                    ++fails;
                }
                if (ebo.items) prism::rt::free_bytes(ebo.items);
                if (ebo.str_buf) prism::rt::free_bytes(ebo.str_buf);
            }
            if (fails > 0) rc = 1;
            else std::printf("[stage6_eval] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n", e_allocs, e_allocs);
        }

        // 7f. Fused arena_lookup path (pol/ds/eval) + non-ASCII pol + eval '#' guard fallback + BOM/syntax
        //     + emit_arena_to_owned_tape -> extract_python_skeleton_tape + extract_py_imports_from_arena
        {
            const std::string fp_pol = "pkg/pol_u.py";
            const std::string fs_pol = "BLOCKED_IPS = {'1.2.3.4'}\nx = '\xc3\xa9'\n";
            const std::string fp_ds = "data_pipeline/ds_u.py";
            const std::string fs_ds = "import re\nRX = re.compile(\"email\\b\")\nx = 'synthetic_data'\n";
            const std::string fp_ev = "evals/ev_u.py";
            const std::string fs_ev = "def grade(completion):\n    temperature = 0.7\n    exec(completion)\n    return completion.strip().lower() == 'Final Answer:'\n";
            const std::string fp_evg = "evals/ev_guard.py";
            const std::string fs_evg = "# docker sandbox\nexec(code)\n";
            const std::string fp_bom = "pkg/bom.py";
            const std::string fs_bom = "\xef\xbb\xbf" "BLOCKED_IPS = {'1'}\n";
            prism::py::LexResult lr_p, lr_d, lr_e;
            prism::py::PyAstArena ar_p, ar_d, ar_e;
            uint32_t rt_p = PRISM_NONE_U32, rt_d = PRISM_NONE_U32, rt_e = PRISM_NONE_U32;
            st = {false, 0, 0};
            if (prism::py::parse_py_source(bsp(fs_pol), false, false, false, lr_p, ar_p, &rt_p) != PRISM_OK ||
                prism::py::parse_py_source(bsp(fs_ds), false, false, false, lr_d, ar_d, &rt_d) != PRISM_OK ||
                prism::py::parse_py_source(bsp(fs_ev), false, false, false, lr_e, ar_e, &rt_e) != PRISM_OK) {
                std::fprintf(stderr, "[stage6_fused] failed to parse baseline arenas\n");
                return 1;
            }
            struct LocalCtx {
                const prism::py::PyAstArena* ar[3];
                uint32_t rt[3];
            } lctx{{&ar_p, &ar_d, &ar_e}, {rt_p, rt_d, rt_e}};
            auto lk = [](const void* c, size_t idx, const prism::py::PyAstArena** oa, uint32_t* ort) noexcept -> bool {
                const auto* lc = static_cast<const LocalCtx*>(c);
                if (idx >= 3u) return false;
                *oa = lc->ar[idx];
                *ort = lc->rt[idx];
                return true;
            };
            PrismRawPyFileIn ff[5] = {
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, pb(fp_pol), pb(fs_pol)},
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, pb(fp_ds), pb(fs_ds)},
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, pb(fp_ev), pb(fs_ev)},
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, pb(fp_evg), pb(fs_evg)},
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, pb(fp_bom), pb(fs_bom)},
            };
            uint8_t fst5[5]{};
            // Fused emit -> skeleton + imports sweep
            auto run_fused_pipe = [&]() -> PrismStatus {
                prism::py::OwnedPrismTape ot;
                PrismStatus s = prism::py::emit_arena_to_owned_tape(
                    bsp(fp_ds), bsp(fs_ds), ar_d, rt_d,
                    lr_d.has_code_no_comments,
                    prism::ds::ByteSpan{lr_d.code_no_comments.data, lr_d.code_no_comments.len},
                    lr_d.noqa_s506_lines.data, lr_d.noqa_s506_lines.len,
                    PRISM_PARSE_FLAG_SKELETON, 0u, ot
                );
                if (s != PRISM_OK) return s;
                PrismSkelBatchOut sko{}; sko.struct_size = sizeof(sko);
                s = prism::ast_skel::extract_python_skeleton_tape(&ot.tape, PRISM_SKEL_OPT_COMPUTE_TERMS, &sko);
                if (sko.items) prism::rt::free_bytes(sko.items);
                if (sko.str_buf) prism::rt::free_bytes(sko.str_buf);
                if (s != PRISM_OK) return s;
                prism::ds::Buf<PrismPyImportItem> ii;
                prism::ds::Buf<uint8_t> ip;
                if (!prism::py::extract_py_imports_from_arena(ar_d, rt_d, bsp(fp_ds), 0u, ii, ip)) {
                    return PRISM_ERR_NOMEM;
                }
                return PRISM_OK;
            };
            st = {false, 0, 0};
            PrismStatus fpb = run_fused_pipe();
            size_t fp_allocs = st.count;
            if (fpb != PRISM_OK || fp_allocs == 0) {
                std::fprintf(stderr, "[stage6_fused_pipe] bad baseline: st=%d allocs=%zu\n", static_cast<int>(fpb), fp_allocs);
                rc = 1;
            } else {
                size_t fails = 0;
                for (size_t i = 0; i < fp_allocs; ++i) {
                    st = {true, i, 0};
                    PrismStatus s = run_fused_pipe();
                    st.active = false;
                    if (s != PRISM_ERR_NOMEM) {
                        std::fprintf(stderr, "[stage6_fused_pipe] OOM #%zu/%zu st=%d\n", i, fp_allocs, static_cast<int>(s));
                        ++fails;
                    }
                }
                if (fails > 0) rc = 1;
                else std::printf("[stage6_fused_pipe] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n", fp_allocs, fp_allocs);
            }
            // Fused policy + dataset + eval (including BOM + '#' guard fallback)
            st = {false, 0, 0};
            PrismPolicyBatchOut pbo{}; pbo.struct_size = sizeof(pbo);
            PrismStatus pfs = prism::scar::scan_policy_scars_impl(ff, 5, &lctx, lk, &pbo, fst5);
            size_t pf_allocs = st.count;
            if (pbo.items) prism::rt::free_bytes(pbo.items);
            if (pbo.str_buf) prism::rt::free_bytes(pbo.str_buf);
            if (pfs != PRISM_OK || pf_allocs == 0 || fst5[4] != 1u) {
                std::fprintf(stderr, "[stage6_fused_pol] bad baseline: st=%d allocs=%zu fst4=%u\n", static_cast<int>(pfs), pf_allocs, fst5[4]);
                rc = 1;
            } else {
                size_t fails = 0;
                for (size_t i = 0; i < pf_allocs; ++i) {
                    st = {true, i, 0};
                    pbo = {}; pbo.struct_size = sizeof(pbo);
                    PrismStatus s = prism::scar::scan_policy_scars_impl(ff, 5, &lctx, lk, &pbo, fst5);
                    st.active = false;
                    if (s != PRISM_ERR_NOMEM || pbo.items != nullptr || pbo.str_buf != nullptr) { ++fails; }
                    if (pbo.items) prism::rt::free_bytes(pbo.items);
                    if (pbo.str_buf) prism::rt::free_bytes(pbo.str_buf);
                }
                if (fails > 0) rc = 1;
                else std::printf("[stage6_fused_pol] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n", pf_allocs, pf_allocs);
            }
            st = {false, 0, 0};
            PrismEvalBatchOut ebo{}; ebo.struct_size = sizeof(ebo);
            PrismStatus efs = prism::scar::scan_eval_scars_impl(ff, 5, PRISM_EVAL_F_ROBUST_TRUSTED | PRISM_EVAL_F_OS_SANDBOX_TRUSTED, &lctx, lk, &ebo, fst5);
            size_t ef_allocs = st.count;
            if (ebo.items) prism::rt::free_bytes(ebo.items);
            if (ebo.str_buf) prism::rt::free_bytes(ebo.str_buf);
            if (efs != PRISM_OK || ef_allocs == 0 || fst5[3] != 1u) {
                std::fprintf(stderr, "[stage6_fused_eval] bad baseline: st=%d allocs=%zu fst3=%u\n", static_cast<int>(efs), ef_allocs, fst5[3]);
                rc = 1;
            } else {
                size_t fails = 0;
                for (size_t i = 0; i < ef_allocs; ++i) {
                    st = {true, i, 0};
                    ebo = {}; ebo.struct_size = sizeof(ebo);
                    PrismStatus s = prism::scar::scan_eval_scars_impl(ff, 5, PRISM_EVAL_F_ROBUST_TRUSTED | PRISM_EVAL_F_OS_SANDBOX_TRUSTED, &lctx, lk, &ebo, fst5);
                    st.active = false;
                    if (s != PRISM_ERR_NOMEM || ebo.items != nullptr || ebo.str_buf != nullptr) { ++fails; }
                    if (ebo.items) prism::rt::free_bytes(ebo.items);
                    if (ebo.str_buf) prism::rt::free_bytes(ebo.str_buf);
                }
                if (fails > 0) rc = 1;
                else std::printf("[stage6_fused_eval] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n", ef_allocs, ef_allocs);
            }
            // Fused dataset (with non-null ArenaLookupFn + syntax-error fallback rollback)
            {
                const std::string ds_pii_p = "data_pipeline/pii_u.py";
                const std::string ds_bad_p = "data_pipeline/bad.py";
                const std::string ds_bad_s = "def (:\nx = 'synthetic_data'\n";
                PrismRawPyFileIn dsf[2] = {
                    {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, pb(ds_pii_p), pb(fs_ds)},
                    {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, pb(ds_bad_p), pb(ds_bad_s)},
                };
                struct DsCtx { const prism::py::PyAstArena* ar; uint32_t rt; } dctx{&ar_d, rt_d};
                auto dlk = [](const void* c, size_t idx, const prism::py::PyAstArena** oa, uint32_t* ort) noexcept -> bool {
                    const auto* dc = static_cast<const DsCtx*>(c);
                    if (idx != 0u) return false;
                    *oa = dc->ar;
                    *ort = dc->rt;
                    return true;
                };
                uint8_t dfst[2]{9, 9};
                st = {false, 0, 0};
                PrismDatasetBatchOut dbo{}; dbo.struct_size = sizeof(dbo);
                PrismStatus dfs = prism::scar::scan_dataset_scars_impl(dsf, 2, &dctx, dlk, &dbo, dfst);
                size_t df_allocs = st.count;
                size_t df_cnt = dbo.count;
                if (dbo.items) prism::rt::free_bytes(dbo.items);
                if (dbo.str_buf) prism::rt::free_bytes(dbo.str_buf);
                if (dfs != PRISM_OK || df_allocs == 0 || df_cnt != 3u || dfst[0] != 0u || dfst[1] != 1u) {
                    std::fprintf(stderr, "[stage6_fused_ds] bad baseline: st=%d allocs=%zu cnt=%zu fst=%u,%u\n",
                                 static_cast<int>(dfs), df_allocs, df_cnt, dfst[0], dfst[1]);
                    rc = 1;
                } else {
                    size_t fails = 0;
                    for (size_t i = 0; i < df_allocs; ++i) {
                        st = {true, i, 0};
                        dbo = {}; dbo.struct_size = sizeof(dbo);
                        PrismStatus s = prism::scar::scan_dataset_scars_impl(dsf, 2, &dctx, dlk, &dbo, dfst);
                        st.active = false;
                        if (s != PRISM_ERR_NOMEM || dbo.items != nullptr || dbo.str_buf != nullptr || dbo.count != 0) {
                            ++fails;
                        }
                        if (dbo.items) prism::rt::free_bytes(dbo.items);
                        if (dbo.str_buf) prism::rt::free_bytes(dbo.str_buf);
                    }
                    if (fails > 0) rc = 1;
                    else std::printf("[stage6_fused_ds] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n", df_allocs, df_allocs);
                }
            }
        }
    }
    return rc;
}

int main() {
    // Overflow cap checks: Buf/ObjBuf must reject sizes > PTRDIFF_MAX / sizeof(T) without allocating
    {
        auto& st = prism::rt::test_oom_state();
        st = {false, 0, 0};
        const size_t ptrdiff_max = (size_t(-1) >> 1);
        prism::ds::Buf<uint8_t> b;
        assert(!b.reserve(size_t(-1)));
        assert(!b.reserve(ptrdiff_max + 1u));
        assert(b.data == nullptr && b.len == 0 && b.cap == 0);
        const uint8_t dummy = 'x';
        assert(!prism::ast_ir::str_append_bytes(b, &dummy, size_t(-1)));
        assert(!prism::ast_ir::str_append_bytes(b, &dummy, ptrdiff_max + 1u));
        assert(b.data == nullptr && b.len == 0 && b.cap == 0);
        prism::ast_ir::ObjBuf<prism::ds::Buf<uint8_t>> ob;
        assert(!ob.reserve(size_t(-1)));
        assert(!ob.reserve((ptrdiff_max / sizeof(prism::ds::Buf<uint8_t>)) + 1u));
        assert(ob.data == nullptr && ob.len == 0 && ob.cap == 0);
        prism::ds::SpanMap<uint32_t> sm;
        assert(!sm.init(size_t(-1)));
        assert(!sm.init((ptrdiff_max / sizeof(prism::ds::SpanMap<uint32_t>::Entry)) + 1u));
        assert(sm.table == nullptr && sm.cap == 0);
        assert(st.count == 0); // zero allocations attempted for overflowed requests
    }

    TapeBuilder tb1 = build_torture_tape();
    PrismAstTape t1 = tb1.view(0);
    int rc = sweep_defects_oom("torture1", &t1, 5);
    TapeBuilder tb2 = build_sys_exc_and_unicode_tape();
    PrismAstTape t2 = tb2.view(0);
    rc |= sweep_defects_oom("torture2_sysexc_uni", &t2, 1);
    rc |= sweep_tarfile_and_stage4_oom();
    if (rc == 0) {
        std::printf("test_ast_tape_oom: ALL PASSED\n");
    }
    return rc;
}
