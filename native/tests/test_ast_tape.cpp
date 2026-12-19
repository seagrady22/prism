// Stage 3 C++ ABI, malformed/cyclic-tape bounds, and kernel sanity tests.
// Run against Release, ASan+UBSan, and TSan builds of libprism_native.
#include <cassert>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

#include "ast_tape.h"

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

static std::string out_str(const uint8_t* buf, uint32_t off, uint32_t len) {
    return (buf && len) ? std::string(reinterpret_cast<const char*>(buf + off), len) : std::string();
}

} // namespace

int main() {
    // 1. ABI flag check
    PrismAbiInfo info{};
    info.struct_size = sizeof(info);
    assert(prism_abi_get_info(&info) == PRISM_OK);
    assert((info.flags & PRISM_ABI_FLAG_HAS_STAGE3) != 0u);
    assert((info.flags & PRISM_ABI_FLAG_HAS_KERNELS) != 0u);

    // 2. Null / ABI mismatch / malformed tape rejection
    PrismDefectBatchOut dout{};
    assert(prism_scan_python_defects_tape(nullptr, nullptr) == PRISM_ERR_INVALID_ARG);
    assert(prism_scan_python_defects_tape(nullptr, &dout) == PRISM_ERR_ABI_MISMATCH);
    dout.struct_size = sizeof(dout);
    assert(prism_scan_python_defects_tape(nullptr, &dout) == PRISM_ERR_INVALID_ARG);

    PrismSkelBatchOut sout{};
    sout.struct_size = sizeof(sout);
    assert(prism_extract_python_skeleton_tape(nullptr, 0, &sout) == PRISM_ERR_INVALID_ARG);

    PrismSeamEdgeBatchOut eout{};
    eout.struct_size = sizeof(eout);
    assert(prism_extract_ast_seam_edges_tape(nullptr, 0, nullptr, 0, nullptr, 0, &eout) == PRISM_OK);
    assert(eout.count == 0);

    // Malformed edge target out-of-bounds
    TapeBuilder bad;
    bad.path = "bad.py";
    bad.src = "x = 1\n";
    uint32_t r = bad.node(PRISM_AST_MODULE, 1, 1);
    bad.set_children(r, {{99u, PRISM_ROLE_BODY}});
    PrismAstTape bt = bad.view(r);
    assert(prism_scan_python_defects_tape(&bt, &dout) == PRISM_ERR_INVALID_ARG);
    assert(prism_extract_python_skeleton_tape(&bt, 0, &sout) == PRISM_ERR_INVALID_ARG);

    // Bad string ID out-of-bounds
    TapeBuilder bads;
    bads.path = "bads.py";
    bads.src = "pass\n";
    bads.node(PRISM_AST_MODULE, 1, 1, 777u);
    PrismAstTape bst = bads.view(0);
    assert(prism_scan_python_defects_tape(&bst, &dout) == PRISM_ERR_INVALID_ARG);

    // Cyclic and shared-child (non-tree DAG) tapes must be rejected cleanly
    TapeBuilder cyc;
    cyc.path = "cyc.py";
    cyc.src = "def f(): pass\n";
    uint32_t m = cyc.node(PRISM_AST_MODULE, 1, 1);
    uint32_t f = cyc.node(PRISM_AST_FUNCTION_DEF, 1, 1, cyc.intern("f"));
    cyc.set_children(m, {{f, PRISM_ROLE_BODY}});
    cyc.set_children(f, {{m, PRISM_ROLE_BODY}});
    PrismAstTape ct = cyc.view(m);
    assert(prism_scan_python_defects_tape(&ct, &dout) == PRISM_ERR_INVALID_ARG);
    assert(prism_extract_python_skeleton_tape(&ct, 0, &sout) == PRISM_ERR_INVALID_ARG);

    TapeBuilder dag;
    dag.path = "dag.py";
    dag.src = "try: pass\nexcept: pass\n";
    uint32_t dm = dag.node(PRISM_AST_MODULE, 1, 2);
    uint32_t dt = dag.node(PRISM_AST_TRY, 1, 2);
    uint32_t dp = dag.node(PRISM_AST_PASS, 1, 1);
    dag.set_children(dm, {{dt, PRISM_ROLE_BODY}});
    dag.set_children(dt, {{dp, PRISM_ROLE_BODY}, {dp, PRISM_ROLE_FINALBODY}});
    PrismAstTape dt_tape = dag.view(dm);
    assert(prism_scan_python_defects_tape(&dt_tape, &dout) == PRISM_ERR_INVALID_ARG);

    // 3. Real defect detection: bare raise outside except
    TapeBuilder br;
    br.path = "pkg/bare.py";
    br.src = "raise\n";
    uint32_t bm = br.node(PRISM_AST_MODULE, 1, 1);
    uint32_t bra = br.node(PRISM_AST_RAISE, 1, 1);
    br.set_children(bm, {{bra, PRISM_ROLE_BODY}});
    PrismAstTape brt = br.view(bm);
    assert(prism_scan_python_defects_tape(&brt, &dout) == PRISM_OK);
    assert(dout.count == 1);
    assert(out_str(dout.str_buf, dout.items[0].scar_type_off, dout.items[0].scar_type_len) == "bare_raise_outside_except");
    prism_free_defect_batch(&dout);

    // 4. Skeleton extraction with docstring + terms
    TapeBuilder sk;
    sk.path = "pkg/mod.py";
    sk.src = "def hello(x):\n    \"\"\"Say hi\"\"\"\n    return x\n";
    uint32_t sm = sk.node(PRISM_AST_MODULE, 1, 3);
    uint32_t sf = sk.node(PRISM_AST_FUNCTION_DEF, 1, 3, sk.intern("hello"));
    sk.set_children(sm, {{sf, PRISM_ROLE_BODY}});
    sk.meta.push_back(PrismAstMetaEntry{sf, PRISM_META_DEF_ARGS_UNP, {0, 0, 0}, sk.intern("x")});
    sk.meta.push_back(PrismAstMetaEntry{sf, PRISM_META_DOC_FIRST, {0, 0, 0}, sk.intern("Say hi")});
    PrismAstTape skt = sk.view(sm);
    assert(prism_extract_python_skeleton_tape(&skt, PRISM_SKEL_OPT_COMPUTE_TERMS, &sout) == PRISM_OK);
    assert(sout.count == 1);
    assert(out_str(sout.str_buf, sout.items[0].event_id_off, sout.items[0].event_id_len) == "pkg/mod.py::hello");
    assert(out_str(sout.str_buf, sout.items[0].sig_off, sout.items[0].sig_len) == "def hello(x)  # Say hi");
    assert(sout.items[0].terms_len > 0);
    prism_free_skel_batch(&sout);
    assert(sout.items == nullptr && sout.count == 0);

    // 5. Seam edges with node_count == 0 placeholder path-only tape
    PrismAstTape tapes[2]{};
    tapes[0] = skt;
    std::string readme = "README.md";
    tapes[1].struct_size = sizeof(PrismAstTape);
    tapes[1].path = PrismBytes{reinterpret_cast<const uint8_t*>(readme.data()), readme.size()};
    PrismSeamEventIn evs[1]{};
    std::string eid = "pkg/mod.py::hello";
    std::string sn = "hello";
    evs[0].file_index = 0;
    evs[0].start_line = 1;
    evs[0].end_line = 3;
    evs[0].is_callable = 1;
    evs[0].event_id = PrismBytes{reinterpret_cast<const uint8_t*>(eid.data()), eid.size()};
    evs[0].short_name = PrismBytes{reinterpret_cast<const uint8_t*>(sn.data()), sn.size()};
    assert(prism_extract_ast_seam_edges_tape(tapes, 2, evs, 1, nullptr, 0, &eout) == PRISM_OK);
    prism_free_seam_batch(&eout);

    std::puts("test_ast_tape: ALL PASSED");
    return 0;
}
