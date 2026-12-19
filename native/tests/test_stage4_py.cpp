// Stage 4 C++20 libc-only Python lexer/parser + raw batch ABI tests.
// Verified under Release, ASan+UBSan, and TSan builds of libprism_native.
#include <cassert>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

#include "ast_tape.h"

namespace {

static PrismBytes bs(const std::string& s) {
    return PrismBytes{reinterpret_cast<const uint8_t*>(s.data()), s.size()};
}
static PrismBytes bs(const std::string&&) = delete;

static std::string slice(const uint8_t* p, uint32_t off, uint32_t len) {
    return (p && len) ? std::string(reinterpret_cast<const char*>(p + off), len) : std::string();
}

static PrismStatus parse_check(const std::string& path, const std::string& src, uint32_t flags, size_t* out_nodes = nullptr) {
    PrismOwnedTape* ot = nullptr;
    PrismStatus st = prism_parse_py_to_tape(bs(path), bs(src), flags, 0u, &ot);
    if (st == PRISM_OK) {
        assert(ot != nullptr);
        const PrismAstTape* t = prism_owned_tape_view(ot);
        assert(t != nullptr && t->node_count > 0);
        if (out_nodes) *out_nodes = t->node_count;
        prism_free_owned_tape(ot);
    } else {
        assert(ot == nullptr);
    }
    return st;
}

} // namespace

int main() {
    // 1. ABI flag includes HAS_STAGE4
    PrismAbiInfo info{};
    info.struct_size = sizeof(info);
    assert(prism_abi_get_info(&info) == PRISM_OK);
    assert((info.flags & PRISM_ABI_FLAG_HAS_KERNELS) != 0u);
    assert((info.flags & PRISM_ABI_FLAG_HAS_STAGE3) != 0u);
    assert((info.flags & PRISM_ABI_FLAG_HAS_STAGE4) != 0u);
    assert((info.flags & PRISM_ABI_FLAG_NO_EXCEPTIONS) != 0u);
    assert((info.flags & PRISM_ABI_FLAG_LIBC_ONLY) != 0u);

    // 2. Syntax coverage: BOM, CRLF/CR, PEP 701 f-strings, match/case, except*, PEP 695, multiline decorators, parenthesized with
    size_t nc = 0;
    const std::string kitchen_sink =
        "\xEF\xBB\xBF"
        "\"\"\"Module doc\r\nsecond\"\"\"\r\n"
        "from __future__ import annotations\r"
        "import os, yaml  # unicode comment: \xC3\xA9\xE2\x9C\x93\n"
        "type Alias[T: int = int] = list[T] | None\n"
        "@(\n    dec1\n)\n"
        "async def run[U](a: int, /, b: 'str | None' = 'ok', *args: int, c: bytes = b'x', **kw) -> Alias[int]:\n"
        "    \"\"\"Doc line.\"\"\"\n"
        "    x = f\"hi {a!r:>5} {f'inner {b}'}\"\n"
        "    y = (\n        'part1' 'part2'\n        f' {x}'\n    )\n"
        "    z = (n := len(y))\n"
        "    async with (ctx1() as c1, ctx2() as c2):\n"
        "        try:\n"
        "            match (a, c1):\n"
        "                case (1 | 2, {'k': v, **rest}) if v:\n"
        "                    return y\n"
        "                case Cls(1, attr=val) as full:\n"
        "                    return str(full)\n"
        "        except* ValueError as eg:\n"
        "            pass\n"
        "        finally:\n"
        "            async for item in aiter():\n"
        "                yield item\n"
        "    return [i for i in range(z) if i > 0]\n"
        "class C(Base, metaclass=type, **{}):\n"
        "    def m(self, k=lambda p, q=1: p + q if p else (q,)):\n"
        "        return self.x[1:5:2]\n";
    assert(parse_check("pkg/ks.py", kitchen_sink, PRISM_PARSE_FLAG_DEFECTS | PRISM_PARSE_FLAG_SKELETON, &nc) == PRISM_OK);
    assert(nc > 50);

    // 3. Deep 320-term left-associative BinOp chain parses iteratively without stack overflow
    std::string deep = "def f(x):\n    return ";
    for (int i = 0; i < 320; ++i) deep += (i ? " + x" : "x");
    deep += "\n";
    assert(parse_check("pkg/deep.py", deep, PRISM_PARSE_FLAG_DEFECTS | PRISM_PARSE_FLAG_SKELETON) == PRISM_OK);

    // 4. Deep nested parens (>180) and >95 indented blocks fail closed cleanly with PRISM_ERR_UNSUPPORTED (no crash)
    std::string nested = std::string(220, '(') + "1" + std::string(220, ')') + "\n";
    assert(parse_check("pkg/nested.py", nested, PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
    std::string blocks;
    for (int i = 0; i < 101; ++i) blocks += std::string(static_cast<size_t>(i * 4), ' ') + "if True:\n";
    blocks += std::string(101 * 4, ' ') + "pass\n";
    assert(parse_check("pkg/blocks101.py", blocks, PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);

    // 5. Fail-closed edge cases (incl. Triad audit findings)
    assert(parse_check("bad.py", "def (:\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
    assert(parse_check("surr.py", "x = '\xED\xA0\x80'\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
    assert(parse_check("esc_surr.py", "x = '\\ud800'\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
    assert(parse_check("tstr.py", "x = t'hello {a}'\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
    assert(parse_check("non_ascii_id.py", "caf\xC3\xA9 = 1\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
    assert(parse_check("mixed_tab.py", "def f():\n\tx = 1\n        y = 2\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
    assert(parse_check("nul_str.py", std::string("x = \"a\x00b\"\n", 10), PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
    assert(parse_check("num_0777.py", "x = 0777\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
    assert(parse_check("num_09.py", "x = 09\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
    assert(parse_check("num_dd.py", "x = 1__0\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
    assert(parse_check("num_tr.py", "x = 1_\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
    assert(parse_check("num_du.py", "x = 1._5\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
    assert(parse_check("gen_arg.py", "f(a, x for x in y)\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
    assert(parse_check("fstr_esc.py", "x = f\"\\{{y}\"\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
    assert(parse_check("fstr_dbg_ws.py", "x = f\"{a = }\"\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
    assert(parse_check("fstr_set_ok.py", "print(f\"{ {1} } {y}\")\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_OK);
    // Version ceiling flags
    assert(parse_check("py310_ex.py", "try:\n    pass\nexcept* ValueError:\n    pass\n", PRISM_PARSE_FLAG_MAX_PY310) == PRISM_ERR_UNSUPPORTED);
    assert(parse_check("py311_type.py", "type X = int\n", PRISM_PARSE_FLAG_MAX_PY311) == PRISM_ERR_UNSUPPORTED);
    assert(parse_check("py311_fstr.py", "x = f\"{d[\"k\"]}\"\n", PRISM_PARSE_FLAG_MAX_PY311) == PRISM_ERR_UNSUPPORTED);
    assert(parse_check("py312_tdef.py", "type X[T = int] = list[T]\n", PRISM_PARSE_FLAG_MAX_PY312) == PRISM_ERR_UNSUPPORTED);
    assert(parse_check("py312_type.py", "type X[T: int] = list[T]\n", PRISM_PARSE_FLAG_MAX_PY312) == PRISM_OK);
    assert(parse_check("esc_lit_ok.py", "CS = '\\\\ud800-\\\\udbff'\n", PRISM_PARSE_FLAG_DEFECTS | PRISM_PARSE_FLAG_SKELETON) == PRISM_OK);
    std::string big_hex = "def f(x=0x" + std::string(4200, 'f') + "):\n    return 0\n";
    assert(parse_check("bighex.py", big_hex, PRISM_PARSE_FLAG_SKELETON) == PRISM_ERR_UNSUPPORTED);

    // 6. Per-file fail-closed raw batch defects scan: bad file gets status=1 while good files run natively
    constexpr uint32_t RFSZ = static_cast<uint32_t>(sizeof(PrismRawPyFileIn));
    std::string p0 = "pkg/ok_yaml.py", s0 = "import yaml\ndef f(x):\n    return yaml.load(x)\n";
    std::string p1 = "pkg/bad.py", s1 = "def (:\n";
    std::string p2 = "pkg/ok_noqa.py", s2 = "import yaml\nx = yaml.load(y)  ## noqa: S506\nz = yaml.load(y)  # why # noqa: S506\n";
    std::string p3 = "pkg/ok_bare.py", s3 = "if x or 'always':\n    pass\nraise\n";
    std::string p4 = "pkg/ok_elif.py", s4 = "if x == 1:\n    return 1\nelif x == 1:\n    return 2\n";
    std::string p5 = "pkg/empty.py", s5 = "";
    PrismRawPyFileIn files[6]{
        {RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0, 0, bs(p0), bs(s0)},
        {RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0, 0, bs(p1), bs(s1)},
        {RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0, 0, bs(p2), bs(s2)},
        {RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0, 0, bs(p3), bs(s3)},
        {RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0, 0, bs(p4), bs(s4)},
        {RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0, 0, bs(p5), bs(s5)},
    };
    uint8_t status[6]{9, 9, 9, 9, 9, 9};
    PrismDefectBatchOut dout{};
    dout.struct_size = sizeof(dout);
    assert(prism_scan_python_defects_raw_batch(files, 6, 50, &dout, status) == PRISM_OK);
    assert(status[0] == 0 && status[1] == 1 && status[2] == 0 && status[3] == 0 && status[4] == 0 && status[5] == 0);
    assert(dout.count == 4); // unsafe_yaml_load (p0), if_or_nonempty_str (p3), bare_raise (p3), duplicate_if_elif (p4)
    assert(slice(dout.str_buf, dout.items[0].scar_type_off, dout.items[0].scar_type_len) == "unsafe_yaml_load");
    assert(dout.items[0].file_index == 0); // maps back to original files[] index!
    prism_free_defect_batch(&dout);

    // 7. Raw batch skeleton extraction
    PrismSkelBatchOut sout[2]{};
    sout[0].struct_size = sizeof(PrismSkelBatchOut);
    sout[1].struct_size = sizeof(PrismSkelBatchOut);
    PrismRawPyFileIn sfiles[2]{
        {RFSZ, PRISM_PARSE_FLAG_SKELETON, 0, 0, bs(p0), bs(s0)},
        {RFSZ, PRISM_PARSE_FLAG_SKELETON, 0, 0, bs(p1), bs(s1)},
    };
    uint8_t sstat[2]{9, 9};
    assert(prism_extract_python_skeleton_raw_batch(sfiles, 2, PRISM_SKEL_OPT_COMPUTE_TERMS, sout, sstat) == PRISM_OK);
    assert(sstat[0] == 0 && sstat[1] == 1);
    assert(sout[0].count == 2); // imports + def f
    assert(slice(sout[0].str_buf, sout[0].items[1].sig_off, sout[0].items[1].sig_len) == "def f(x)");
    prism_free_skel_batches(sout, 2);

    // 8. Raw seam edge extraction
    std::string sp0 = "pkg/a.py", ss0 = "from .b import helper\ndef run():\n    return helper()\n";
    std::string sp1 = "pkg/b.py", ss1 = "def helper():\n    return 1\n";
    PrismRawPyFileIn smfiles[2]{
        {RFSZ, 0u, 0u, 0u, bs(sp0), bs(ss0)},
        {RFSZ, 0u, 0u, 0u, bs(sp1), bs(ss1)},
    };
    std::string e0 = "pkg/a.py::run", n0 = "run";
    std::string e1 = "pkg/b.py::helper", n1 = "helper";
    PrismSeamEventIn sevs[2]{
        {0, 2, 3, 1, 0, {0, 0}, bs(e0), bs(n0)},
        {1, 1, 2, 1, 0, {0, 0}, bs(e1), bs(n1)},
    };
    uint8_t smstat[2]{9, 9};
    PrismSeamEdgeBatchOut eout{};
    eout.struct_size = sizeof(eout);
    assert(prism_extract_ast_seam_edges_raw(smfiles, 2, sevs, 2, nullptr, 0, &eout, smstat) == PRISM_OK);
    assert(smstat[0] == 0 && smstat[1] == 0);
    assert(eout.count == 1);
    assert(eout.items[0].src_ev_idx == 0 && eout.items[0].dst_ev_idx == 1);
    prism_free_seam_batch(&eout);

    // 9. Deep 257-term expr in tarfile file (both def default and `with` ctx) returns PRISM_ERR_UNSUPPORTED (not PRISM_ERR_NOMEM)
    {
        const std::string deep_path = "pkg/deep_tar.py";
        std::string deep_expr;
        for (int i = 0; i < 257; ++i) deep_expr += "1+";
        deep_expr += "1";
        std::string cases[2]{
            "import tarfile\ndef f(x=" + deep_expr + "):\n    tarfile.open(x).extractall()\n",
            "import tarfile\nwith (" + deep_expr + "):\n    tarfile.open(x).extractall()\n",
        };
        for (int ci = 0; ci < 2; ++ci) {
            PrismRawPyFileIn df{RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0, 0, bs(deep_path), bs(cases[ci])};
            uint8_t dst[1]{9};
            PrismDefectBatchOut dd{};
            dd.struct_size = sizeof(dd);
            PrismStatus rc = prism_scan_python_defects_raw_batch(&df, 1, 20, &dd, dst);
            assert(rc == PRISM_ERR_UNSUPPORTED);
            assert(dd.items == nullptr && dd.count == 0);
            prism_free_defect_batch(&dd);
        }
    }

    // 10. eval-mode leading/trailing whitespace, comment, form-feed, BOM, backslash parity (matches CPython ast.parse(..., mode="eval"))
    {
        const char* ok_eval[] = {
            "def f(x: ' #c\\nint'): return x\n",
            "def f(x: '  \\nint'): return x\n",
            "def f(x: '\\fint'): return x\n",
            "def f(x: '  \\fint'): return x\n",
            "def f(x: 'int\\n  #c\\n'): return x\n",
            "def f(x: 'int\\n\\f'): return x\n",
            "def f(x: '\\tint'): return x\n", // fails closed via eval_ann fallback
        };
        for (int i = 0; i < 6; ++i) {
            assert(parse_check("ev.py", ok_eval[i], PRISM_PARSE_FLAG_DEFECTS) == PRISM_OK);
        }
        // IndentationError / BOM / backslash-at-line-start cases MUST fail closed
        assert(parse_check("ev_bad1.py", "def f(x: '\\n int'): return x\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("ev_bad2.py", "def f(x: '#c\\n\\tint'): return x\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("ev_bad3.py", ok_eval[6], PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("ev_bad4.py", "def f(x: 'int\\n  '): return x\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("ev_bad5.py", "def f(x: '\\\\\\n int'): return x\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("ev_bad6.py", "def f(x: '\\ufeffint'): return x\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
    }

    // 11. ABI mismatch & null checks
    PrismDefectBatchOut bad_out{};
    assert(prism_scan_python_defects_raw_batch(files, 1, 10, &bad_out, status) == PRISM_ERR_ABI_MISMATCH);
    PrismRawPyFileIn bad_fin{};
    assert(prism_extract_python_skeleton_raw(&bad_fin, 0, &sout[0]) == PRISM_ERR_ABI_MISMATCH);
    assert(prism_parse_py_to_tape(bs(p0), bs(s0), 0u, 0u, nullptr) == PRISM_ERR_INVALID_ARG);
    assert(prism_extract_python_skeleton_raw(nullptr, 0, &sout[0]) == PRISM_ERR_INVALID_ARG);

    std::puts("test_stage4_py: ALL PASSED");
    return 0;
}
