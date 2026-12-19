// Deterministic OOM-injection sweep test for Stage 3 AST defect scanner.
// Compiled strictly with -DPRISM_TEST_OOM_HOOK=1 against native headers (never affects Release/WASM ABI).
#define PRISM_TEST_OOM_HOOK 1

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

#include "ast_defects.hpp"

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

int main() {
    TapeBuilder tb = build_torture_tape();
    PrismAstTape t = tb.view(0);

    // Baseline pass without injected OOM to count total allocations and confirm findings exist.
    auto& st = prism::rt::test_oom_state();
    st = {false, 0, 0};
    PrismDefectBatchOut out{};
    out.struct_size = sizeof(out);
    PrismStatus base = prism::ast_def::scan_python_defects_tape_one(&t, &out);
    assert(base == PRISM_OK);
    const size_t total_allocs = st.count;
    const size_t expected_count = out.count;
    assert(expected_count >= 5);
    free_batch(&out);

    size_t failures = 0;
    for (size_t i = 0; i < total_allocs; ++i) {
        st = {true, i, 0};
        out = {};
        out.struct_size = sizeof(out);
        PrismStatus s = prism::ast_def::scan_python_defects_tape_one(&t, &out);
        st.active = false;
        if (s != PRISM_ERR_NOMEM) {
            std::fprintf(stderr, "OOM LEAK at alloc #%zu/%zu: got status=%d count=%zu (expected %zu)\n",
                         i, total_allocs, static_cast<int>(s), out.count, expected_count);
            ++failures;
        } else {
            assert(out.items == nullptr && out.str_buf == nullptr && out.count == 0);
        }
        free_batch(&out);
    }
    if (failures > 0) {
        std::fprintf(stderr, "test_ast_tape_oom: FAILED (%zu/%zu alloc sites did not return PRISM_ERR_NOMEM)\n",
                     failures, total_allocs);
        return 1;
    }
    std::printf("test_ast_tape_oom: ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM, baseline findings=%zu)\n",
                total_allocs, total_allocs, expected_count);
    return 0;
}
