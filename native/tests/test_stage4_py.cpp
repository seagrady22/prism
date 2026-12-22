// Stage 4 C++20 libc-only Python lexer/parser + raw batch ABI tests.
// Verified under Release, ASan+UBSan, and TSan builds of libprism_native.
#include <cassert>
#include <cstdio>
#include <cstring>
#include <string>
#include <thread>
#include <vector>

#include "ast_tape.h"
#include "prism_kernels.h"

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

    // 2. Syntax coverage: CRLF/CR, PEP 701 f-strings, match/case, except*, PEP 695, multiline decorators, parenthesized with
    size_t nc = 0;
    const std::string kitchen_sink =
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

    // 9. Tarfile depth_exceeded (>256 nested expr) must fall back PER-FILE (never poison batch or truncate sibling findings)
    {
        const std::string deep_path = "pkg/deep_tar.py";
        const std::string good_path = "pkg/good_def.py";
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
            assert(rc == PRISM_OK);
            assert(dst[0] == 1u);
            assert(dd.items == nullptr && dd.count == 0);
            prism_free_defect_batch(&dd);
        }
        // 2-file batch with max_findings=1: good file has 2 findings; deep_tar falls back so cap MUST be deferred!
        const std::string good_src = "import yaml\na = yaml.load(x)\nb = yaml.load(y)\n";
        PrismRawPyFileIn bf[2]{
            {RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0, 0, bs(good_path), bs(good_src)},
            {RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0, 0, bs(deep_path), bs(cases[0])},
        };
        uint8_t bst[2]{9, 9};
        PrismDefectBatchOut bd{};
        bd.struct_size = sizeof(bd);
        assert(prism_scan_python_defects_raw_batch(bf, 2, 1, &bd, bst) == PRISM_OK);
        assert(bst[0] == 0u && bst[1] == 1u);
        assert(bd.count == 2u);
        assert(bd.items[0].file_index == 0u && bd.items[1].file_index == 0u);
        assert(bd.items[0].line == 2u && bd.items[1].line == 3u);
        prism_free_defect_batch(&bd);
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
            "def f(x: 'int\\n# c'): return x\n",
        };
        for (size_t i = 0; i < sizeof(ok_eval) / sizeof(ok_eval[0]); ++i) {
            assert(parse_check("ev.py", ok_eval[i], PRISM_PARSE_FLAG_DEFECTS) == PRISM_OK);
        }
        // IndentationError / BOM / backslash-at-line-start / post-newline-token cases MUST fail closed
        const char* bad_eval_tab = "def f(x: '\\tint'): return x\n";
        assert(parse_check("ev_bad1.py", "def f(x: '\\n int'): return x\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("ev_bad2.py", "def f(x: '#c\\n\\tint'): return x\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("ev_bad3.py", bad_eval_tab, PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("ev_bad4.py", "def f(x: 'int\\n  '): return x\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("ev_bad5.py", "def f(x: '\\\\\\n int'): return x\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("ev_bad6.py", "def f(x: '\\ufeffint'): return x\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("ev_bad7.py", "def f(x: 'int\\n+ 1'): return x\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("ev_bad8.py", "def f(x: 'int\\r+ 1'): return x\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("ev_bad9.py", "def f(x: 'int\\n\\f+ 1'): return x\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("ev_bad10.py", "def f(x: 'int\\n#c\\n+ 1'): return x\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("ev_bad11.py", "def f(x: '\\nint \\\\\\r'): return x\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("mod_bs_eof.py", "x = 1 \\\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("mod_bs_eof0.py", "\\\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
    }

    // 10b. Stage 5 fuzz regressions: leading BOM, indented backslash continuation, bare CR + noqa, PEP 701 <3.12, imports extractor
    {
        assert(parse_check("bom.py", "\xEF\xBB\xBFx = 1\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("bom.py", "\xEF\xBB\xBFx = 1\n", PRISM_PARSE_FLAG_SKELETON) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("bs_ind.py", "def f():\n    x = 1\n  \\\n    return x\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("bs_ind0.py", "  \\\nx = 1\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("cr_noqa.py", "import yaml\ryaml.load(x)  # noqa: S506\r", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("pep701_cmt.py", "x = f'{a # c\n + 1}'\n", PRISM_PARSE_FLAG_DEFECTS | PRISM_PARSE_FLAG_MAX_PY310) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("pep701_bs.py", "x = f\"{'\\n'}\"\n", PRISM_PARSE_FLAG_DEFECTS | PRISM_PARSE_FLAG_MAX_PY310) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("pep701_nl.py", "x = f'{a\n + 1}'\n", PRISM_PARSE_FLAG_DEFECTS | PRISM_PARSE_FLAG_MAX_PY311) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("pep701_q_st.py", "x = f'{'''a'''}'\n", PRISM_PARSE_FLAG_DEFECTS | PRISM_PARSE_FLAG_MAX_PY311) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("pep701_q_ts.py", "x = f'''{'a'}'''\n", PRISM_PARSE_FLAG_DEFECTS | PRISM_PARSE_FLAG_MAX_PY311) == PRISM_OK);
        assert(parse_check("pep701_ok12.py", "x = f'{a # c\n + 1}'\n", PRISM_PARSE_FLAG_DEFECTS | PRISM_PARSE_FLAG_MAX_PY312) == PRISM_OK);
        assert(parse_check("exc_walrus.py", "try:\n    pass\nexcept e := ValueError:\n    pass\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);

        const std::string ip0 = "pkg/sub/mod.py";
        const std::string isrc0 =
            "import os, sys as s\n"
            "from ..core import util, helper as h\n"
            "from . import sibling\n"
            "from ....deep import root_mod\n"
            "from ... import rates\n"
            "from . import *\n"
            "def f():\n"
            "    from json import loads\n";
        const std::string ip1 = "pkg/ctrl.py";
        const std::string isrc1 =
            "try:\n    import a\nexcept* ValueError:\n    import b\nelse:\n    import c\nfinally:\n    import d\n"
            "match x:\n    case 1:\n        import e\n";
        const std::string ip2 = "pkg/bad.py";
        const std::string isrc2 = "def (:\n";
        const std::string ip3 = "pkg/a.b.";
        const std::string isrc3 = "from . import sib\n";
        const std::string ip4 = "pkg/..py";
        const std::string isrc4 = "from . import sib2\n";
        const std::string ip5 = "pkg/sub/win.pyw";
        const std::string isrc5 = "from . import gui\n";
        PrismRawPyFileIn ifi[6]{
            {RFSZ, 0u, 0u, 0u, bs(ip0), bs(isrc0)},
            {RFSZ, 0u, 0u, 0u, bs(ip1), bs(isrc1)},
            {RFSZ, 0u, 0u, 0u, bs(ip2), bs(isrc2)},
            {RFSZ, 0u, 0u, 0u, bs(ip3), bs(isrc3)},
            {RFSZ, 0u, 0u, 0u, bs(ip4), bs(isrc4)},
            {RFSZ, 0u, 0u, 0u, bs(ip5), bs(isrc5)},
        };
        PrismPyImportBatchOut ib{};
        ib.struct_size = sizeof(ib);
        uint8_t ist[6]{9, 9, 9, 9, 9, 9};
        assert(prism_extract_py_imports_raw_batch(ifi, 6, &ib, ist) == PRISM_OK);
        assert(ist[0] == 0u && ist[1] == 0u && ist[2] == 1u && ist[3] == 0u && ist[4] == 0u && ist[5] == 0u);
        assert(ib.count == 15u);
        assert(ib.items[0].file_index == 0u && slice(ib.str_buf, ib.items[0].base_off, ib.items[0].base_len) == "os");
        assert(ib.items[1].file_index == 0u && slice(ib.str_buf, ib.items[1].base_off, ib.items[1].base_len) == "sys");
        assert(ib.items[2].file_index == 0u && slice(ib.str_buf, ib.items[2].base_off, ib.items[2].base_len) == ".pkg.core");
        assert(slice(ib.str_buf, ib.items[2].subs_off, ib.items[2].subs_len) == ".pkg.core.util\n.pkg.core.helper");
        assert(ib.items[3].file_index == 0u && slice(ib.str_buf, ib.items[3].base_off, ib.items[3].base_len) == ".pkg.sub");
        assert(slice(ib.str_buf, ib.items[3].subs_off, ib.items[3].subs_len) == ".pkg.sub.sibling");
        // Over-deep `from ....deep import root_mod` (level 4 > 3 parts) skipped; `from ... import rates` -> base=".", subs=".rates"
        assert(ib.items[4].file_index == 0u && slice(ib.str_buf, ib.items[4].base_off, ib.items[4].base_len) == ".");
        assert(slice(ib.str_buf, ib.items[4].subs_off, ib.items[4].subs_len) == ".rates");
        assert(ib.items[5].file_index == 0u && slice(ib.str_buf, ib.items[5].base_off, ib.items[5].base_len) == ".pkg.sub");
        assert(ib.items[5].subs_len == 0u);
        assert(ib.items[6].file_index == 0u && slice(ib.str_buf, ib.items[6].base_off, ib.items[6].base_len) == "json");
        assert(slice(ib.str_buf, ib.items[6].subs_off, ib.items[6].subs_len) == "json.loads");
        // FIFO BFS order (matching ast.walk / eidophone._extract_py_imports_from_tree): body->orelse->finalbody then handler.body->case.body
        assert(ib.items[7].file_index == 1u && slice(ib.str_buf, ib.items[7].base_off, ib.items[7].base_len) == "a");
        assert(ib.items[8].file_index == 1u && slice(ib.str_buf, ib.items[8].base_off, ib.items[8].base_len) == "c");
        assert(ib.items[9].file_index == 1u && slice(ib.str_buf, ib.items[9].base_off, ib.items[9].base_len) == "d");
        assert(ib.items[10].file_index == 1u && slice(ib.str_buf, ib.items[10].base_off, ib.items[10].base_len) == "b");
        assert(ib.items[11].file_index == 1u && slice(ib.str_buf, ib.items[11].base_off, ib.items[11].base_len) == "e");
        // Trailing-dot, double-dot, and .pyw relative paths preserve leading '.'
        assert(ib.items[12].file_index == 3u && slice(ib.str_buf, ib.items[12].base_off, ib.items[12].base_len) == ".pkg");
        assert(slice(ib.str_buf, ib.items[12].subs_off, ib.items[12].subs_len) == ".pkg.sib");
        assert(ib.items[13].file_index == 4u && slice(ib.str_buf, ib.items[13].base_off, ib.items[13].base_len) == ".pkg");
        assert(slice(ib.str_buf, ib.items[13].subs_off, ib.items[13].subs_len) == ".pkg.sib2");
        assert(ib.items[14].file_index == 5u && slice(ib.str_buf, ib.items[14].base_off, ib.items[14].base_len) == ".pkg.sub");
        assert(slice(ib.str_buf, ib.items[14].subs_off, ib.items[14].subs_len) == ".pkg.sub.gui");
        prism_free_py_import_batch(&ib);
    }

    // 11. Stage 6 float-default unparse, scar scanners, and fused batch smoke + ABI checks
    {
        std::string fp = "pkg/floats.py";
        std::string fs = "def f(a=0.0, b=0.5, c=900.0, d=1e-10, e=1e16, g=0.0001, h=1e-05):\n    return a\n";
        PrismRawPyFileIn ff{RFSZ, PRISM_PARSE_FLAG_SKELETON, 0u, 0u, bs(fp), bs(fs)};
        PrismSkelBatchOut fsout{}; fsout.struct_size = sizeof(fsout);
        PrismStatus fst_st = prism_extract_python_skeleton_raw(&ff, PRISM_SKEL_OPT_COMPUTE_TERMS, &fsout);
        assert(fst_st == PRISM_OK);
        assert(fsout.count == 1u);
        std::string sig = slice(fsout.str_buf, fsout.items[0].sig_off, fsout.items[0].sig_len);
        assert(sig == "def f(a=0.0, b=0.5, c=900.0, d=1e-10, e=1e+16, g=0.0001, h=1e-05)");
        prism_free_skel_batch(&fsout);

        // Overflowing float (>15 sig digits or |exp|>300) MUST fail closed with PRISM_ERR_UNSUPPORTED.
        std::string fbad = "def f(a=1.0000000000000001):\n    return a\n";
        PrismRawPyFileIn fbf{RFSZ, PRISM_PARSE_FLAG_SKELETON, 0u, 0u, bs(fp), bs(fbad)};
        PrismSkelBatchOut fbsout{}; fbsout.struct_size = sizeof(fbsout);
        PrismStatus fbst = prism_extract_python_skeleton_raw(&fbf, 0u, &fbsout);
        assert(fbst == PRISM_ERR_UNSUPPORTED);
        prism_free_skel_batch(&fbsout);

        // Invalid UTF-8 expansion regressions (Stage 6 Triad w5 FAULTs #1 & #2): must not overflow under ASan.
        {
            std::string bad_llm(341, '\xff');
            bad_llm.append(659, 'a');
            uint32_t cc[12]{};
            PrismStatus lst = prism_count_llm_content_hits(bs(bad_llm), cc);
            assert(lst == PRISM_OK);
            // Also exercise max_codepoints > 0 branch via prism_infer_llm_band_batch.
            PrismBytes lbp[1] = {bs(fp)};
            PrismBytes lbs[1] = {bs(bad_llm)};
            PrismBytes lbt[1] = {bs(bad_llm)};
            PrismBytes lbv[1] = {PrismBytes{nullptr, 0}};
            uint8_t lbid[1]{255};
            PrismStatus ibst = prism_infer_llm_band_batch(lbp, lbs, lbt, lbv, 1, lbid);
            assert(ibst == PRISM_OK && lbid[0] < 12u);

            std::string bad_scar(5, '\xff');
            bad_scar.append(11, 'a');
            PrismRawPyFileIn bsf[1] = {{RFSZ, 0u, 0u, 0u, bs(fp), bs(bad_scar)}};
            PrismNonAtomicEventIn bnae[1] = {{0u, 0u, 1u, 1u}};
            PrismNonAtomicBatchOut bnabo{}; bnabo.struct_size = sizeof(bnabo);
            uint8_t bst1[1]{9};
            PrismStatus bnst = prism_scan_non_atomic_writes_batch(bsf, 1, bnae, 1, &bnabo, bst1);
            assert(bnst == PRISM_OK);
            prism_free_non_atomic_batch(&bnabo);
        }

        // Fused batch smoke
        std::string p_na = "pkg/db.py";
        std::string s_na = "import os\ndef save(c):\n    insert_row(c)\n    update_row(c)\n";
        std::string p_pol = "pkg/pol.py";
        std::string s_pol = "BLOCKED_IPS = {'1.2.3.4'}\n";
        std::string p_ds = "data_pipeline/pii.py";
        std::string s_ds = "import re\nRX = re.compile(\"email\\b\")\nx = 'synthetic_data'\n";
        std::string p_ev = "evals/g.py";
        std::string s_ev = "def g(completion):\n    temperature = 0.5\n    exec(completion)\n    return completion.strip().lower() == 'Final Answer:'\n";
        PrismRawPyFileIn fbatch[4] = {
            {RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, bs(p_na), bs(s_na)},
            {RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, bs(p_pol), bs(s_pol)},
            {RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, bs(p_ds), bs(s_ds)},
            {RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, bs(p_ev), bs(s_ev)},
        };
        PrismParsedBatch* pb_ptr = nullptr;
        uint8_t fst4[4]{9, 9, 9, 9};
        PrismStatus pbp_st = prism_parse_py_batch_fused(fbatch, 4, &pb_ptr, fst4);
        assert(pbp_st == PRISM_OK);
        assert(pb_ptr != nullptr && fst4[0] == 0 && fst4[1] == 0 && fst4[2] == 0 && fst4[3] == 0);
        uint32_t imap[4]{0u, 1u, 2u, 3u};

        PrismSkelBatchOut sk4[4]{};
        for (int i = 0; i < 4; ++i) sk4[i].struct_size = sizeof(PrismSkelBatchOut);
        PrismStatus sk4_st = prism_batch_extract_skeleton(pb_ptr, PRISM_SKEL_OPT_COMPUTE_TERMS, sk4, fst4);
        assert(sk4_st == PRISM_OK);
        assert(sk4[0].count == 2u);
        prism_free_skel_batches(sk4, 4);

        PrismDefectBatchOut df4{}; df4.struct_size = sizeof(df4);
        PrismStatus df4_st = prism_batch_scan_defects(pb_ptr, 0u, 20u, &df4, fst4);
        assert(df4_st == PRISM_OK);
        prism_free_defect_batch(&df4);

        PrismPyImportBatchOut im4{}; im4.struct_size = sizeof(im4);
        PrismStatus im4_st = prism_batch_extract_imports(pb_ptr, &im4, fst4);
        assert(im4_st == PRISM_OK);
        assert(im4.count == 2u);
        prism_free_py_import_batch(&im4);

        PrismNonAtomicEventIn nae[1] = {{0u, 0u, 2u, 4u}};
        PrismNonAtomicBatchOut nabo{}; nabo.struct_size = sizeof(nabo);
        PrismStatus na_st = prism_scan_non_atomic_writes_batch(fbatch, 4, nae, 1, &nabo, fst4);
        assert(na_st == PRISM_OK);
        assert(nabo.count == 1u && nabo.items[0].write_calls == 2u && nabo.items[0].is_cross_store == 0u);
        prism_free_non_atomic_batch(&nabo);

        PrismPolicyBatchOut pbo{}; pbo.struct_size = sizeof(pbo);
        PrismStatus pol_st = prism_scan_policy_scars_fused(fbatch, 4, pb_ptr, imap, &pbo, fst4);
        assert(pol_st == PRISM_OK);
        assert(pbo.count == 1u && pbo.items[0].kind == 0u && slice(pbo.str_buf, pbo.items[0].sym_off, pbo.items[0].sym_len) == "BLOCKED_IPS");
        prism_free_policy_batch(&pbo);

        PrismDatasetBatchOut dbo{}; dbo.struct_size = sizeof(dbo);
        PrismStatus ds_st = prism_scan_dataset_scars_fused(fbatch, 4, pb_ptr, imap, &dbo, fst4);
        assert(ds_st == PRISM_OK);
        assert(dbo.count == 3u && dbo.has_pipeline_file == 1u && dbo.first_pipeline_file_idx == 2u);
        prism_free_dataset_batch(&dbo);

        PrismEvalBatchOut ebo{}; ebo.struct_size = sizeof(ebo);
        PrismStatus ev_st = prism_scan_eval_scars_fused(fbatch, 4, PRISM_EVAL_F_ROBUST_TRUSTED | PRISM_EVAL_F_OS_SANDBOX_TRUSTED, pb_ptr, imap, &ebo, fst4);
        assert(ev_st == PRISM_OK);
        assert(ebo.count == 4u);
        prism_free_eval_batch(&ebo);

        prism_free_parsed_batch(pb_ptr);

        // Triad w6 FAULT regression: skeleton-only fused parse MUST fail closed (status=1) in defect scan
        // so `# noqa: S506` / comment-stripped lines are never silently skipped.
        {
            std::string nq_p = "pkg/nq.py";
            std::string nq_s = "import yaml\nyaml.load(data)  # noqa: S506\n";
            PrismRawPyFileIn nqf[1] = {{RFSZ, PRISM_PARSE_FLAG_SKELETON, 0u, 0u, bs(nq_p), bs(nq_s)}};
            PrismParsedBatch* nqb = nullptr;
            uint8_t nqst[1]{9};
            PrismStatus nq_pst = prism_parse_py_batch_fused(nqf, 1, &nqb, nqst);
            assert(nq_pst == PRISM_OK && nqb != nullptr && nqst[0] == 0u);
            PrismDefectBatchOut nqd{}; nqd.struct_size = sizeof(nqd);
            nqst[0] = 9;
            PrismStatus nq_dst = prism_batch_scan_defects(nqb, 0u, 10u, &nqd, nqst);
            assert(nq_dst == PRISM_OK && nqst[0] == 1u && nqd.count == 0u);
            prism_free_defect_batch(&nqd);
            prism_free_parsed_batch(nqb);
        }

        // Null/ABI checks for Stage 6 entrypoints
        PrismNonAtomicBatchOut bad_na{};
        PrismStatus bad_na_st = prism_scan_non_atomic_writes_batch(fbatch, 1, nae, 1, &bad_na, fst4);
        assert(bad_na_st == PRISM_ERR_ABI_MISMATCH);
        PrismStatus bad_pb_st = prism_parse_py_batch_fused(fbatch, 1, nullptr, fst4);
        assert(bad_pb_st == PRISM_ERR_INVALID_ARG);

        // Regressions for Stage 6 review fixes:
        // (a) is_ds_test_path / is_eval_self_test_path must match Python pt.lower() (not fold İ/ı/ſ).
        // (b) match_provenance_signal must walk UTF-8 code points across multi-byte İ/ı in `wİthout`.
        // (c) path_suffix_lower must strip trailing '/' and NOT split on '\\' before caller normalizes.
        {
            std::string lp_ds = "te\xC5\xBFt_foo.py"; // teſt_foo.py
            std::string ls_ds = "import dolma\nx = 'synthetic data'\n";
            std::string pp_ds = "dolma/prov.py";
            std::string ps_ds = "x = 'synth_data'  # w\xC4\xB0thout provenance\n";
            std::string mp_ds = "dolma/a.md/";
            std::string ms_ds = "x = 'synthetic data'\n";
            PrismRawPyFileIn rds[3] = {
                {RFSZ, 0u, 0u, 0u, bs(lp_ds), bs(ls_ds)},
                {RFSZ, 0u, 0u, 0u, bs(pp_ds), bs(ps_ds)},
                {RFSZ, 0u, 0u, 0u, bs(mp_ds), bs(ms_ds)},
            };
            PrismDatasetBatchOut rdbo{}; rdbo.struct_size = sizeof(rdbo);
            uint8_t rdst[3]{9, 9, 9};
            PrismStatus rds_st = prism_scan_dataset_scars_fused(rds, 3, nullptr, nullptr, &rdbo, rdst);
            assert(rds_st == PRISM_OK);
            // file 0 (teſt_foo.py) -> untracked_synthetic_feedback_loop; file 1 (wİthout) -> untracked; file 2 (.md/) -> skipped
            assert(rdbo.count == 2u && rdbo.items[0].file_index == 0u && rdbo.items[1].file_index == 1u);
            prism_free_dataset_batch(&rdbo);

            std::string lp_ev = "eval/te\xC5\xBFt_foo.py";
            std::string ls_ev = "exact_match(a, b)\n";
            std::string sp_ev = "eval/a.py/";
            std::string bp_ev = "eval/a.py\\";
            PrismRawPyFileIn rev[3] = {
                {RFSZ, 0u, 0u, 0u, bs(lp_ev), bs(ls_ev)},
                {RFSZ, 0u, 0u, 0u, bs(sp_ev), bs(ls_ev)},
                {RFSZ, 0u, 0u, 0u, bs(bp_ev), bs(ls_ev)},
            };
            PrismEvalBatchOut rebo{}; rebo.struct_size = sizeof(rebo);
            uint8_t rest[3]{9, 9, 9};
            PrismStatus rev_st = prism_scan_eval_scars_fused(rev, 3, 0u, nullptr, nullptr, &rebo, rest);
            assert(rev_st == PRISM_OK && rebo.count == 3u);
            prism_free_eval_batch(&rebo);

            std::string sp_js = "dir/a.js/";
            std::string ss_js = "s.on('data', () => { throw 'too large'; })\n";
            PrismRawPyFileIn rpol[1] = {{RFSZ, 0u, 0u, 0u, bs(sp_js), bs(ss_js)}};
            PrismPolicyBatchOut rpbo{}; rpbo.struct_size = sizeof(rpbo);
            uint8_t rpst[1]{9};
            PrismStatus rpol_st = prism_scan_policy_scars_fused(rpol, 1, nullptr, nullptr, &rpbo, rpst);
            assert(rpol_st == PRISM_OK && rpbo.count == 1u && rpbo.items[0].kind == 2u);
            prism_free_policy_batch(&rpbo);

            std::string sp_ln = "app.lean/";
            std::string ss_ln = "def f():\n    insert_a()\n    insert_b()\n";
            PrismRawPyFileIn rna[1] = {{RFSZ, 0u, 0u, 0u, bs(sp_ln), bs(ss_ln)}};
            PrismNonAtomicEventIn rnae[1] = {{0u, 0u, 1u, 3u}};
            PrismNonAtomicBatchOut rnabo{}; rnabo.struct_size = sizeof(rnabo);
            uint8_t rnast[1]{9};
            PrismStatus rna_st = prism_scan_non_atomic_writes_batch(rna, 1, rnae, 1, &rnabo, rnast);
            assert(rna_st == PRISM_OK && rnabo.count == 0u);
            prism_free_non_atomic_batch(&rnabo);
        }
    }

    // 12. ABI mismatch & null checks
    PrismDefectBatchOut bad_out{};
    assert(prism_scan_python_defects_raw_batch(files, 1, 10, &bad_out, status) == PRISM_ERR_ABI_MISMATCH);
    PrismRawPyFileIn bad_fin{};
    assert(prism_extract_python_skeleton_raw(&bad_fin, 0, &sout[0]) == PRISM_ERR_ABI_MISMATCH);
    assert(prism_parse_py_to_tape(bs(p0), bs(s0), 0u, 0u, nullptr) == PRISM_ERR_INVALID_ARG);
    assert(prism_extract_python_skeleton_raw(nullptr, 0, &sout[0]) == PRISM_ERR_INVALID_ARG);

    // 13. Concurrent multi-threaded read-only PrismParsedBatch stress (verified under TSan)
    {
        std::string tp0 = "evals/tar_grader.py";
        std::string ts0 =
            "import os, tarfile, yaml, subprocess\n"
            "BLOCKED_HOSTS = {'evil.example'}\n"
            "def unpack(p, flag):\n"
            "    tf = tarfile.open(p)\n"
            "    if hasattr(tarfile, 'data_filter'):\n"
            "        tf.extractall(p, filter='data')\n"
            "    else:\n"
            "        tf.extractall(p)\n"
            "    if flag:\n"
            "        return yaml.load(p)  # noqa: S506\n"
            "    return subprocess.run(p, shell=True)\n"
            "def grade(completion):\n"
            "    temperature = 0.7\n"
            "    exec(completion)\n"
            "    return completion.strip().lower() == 'Final Answer:'\n";
        std::string tp1 = "data_pipeline/pii.py";
        std::string ts1 = "import re\nRX = re.compile(\"email\\b\")\nx = 'synthetic_data'\n";
        std::string tp2 = "evals/deep_ann.py";
        std::string ts2 = "def h(a: \"t'x'\"):\n    return a\n";
        const uint32_t all_disq = PRISM_PARSE_FLAG_DISQ_DATA_FILTER | PRISM_PARSE_FLAG_DISQ_HAND_TAR |
                                  PRISM_PARSE_FLAG_DISQ_RUAMEL_SAFE | PRISM_PARSE_FLAG_DISQ_NOQA_S506;
        PrismRawPyFileIn tf[3] = {
            {RFSZ, PRISM_PARSE_FLAG_DEFECTS | all_disq, 0u, 0u, bs(tp0), bs(ts0)},
            {RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, bs(tp1), bs(ts1)},
            {RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, bs(tp2), bs(ts2)},
        };
        PrismParsedBatch* tbatch = nullptr;
        uint8_t tfst[3]{};
        assert(prism_parse_py_batch_fused(tf, 3, &tbatch, tfst) == PRISM_OK && tbatch != nullptr);
        auto scan_cnt = [&](uint32_t dq) -> size_t {
            PrismDefectBatchOut d{}; d.struct_size = sizeof(d);
            uint8_t dst[3]{9, 9, 9};
            assert(prism_batch_scan_defects(tbatch, dq, 0u, &d, dst) == PRISM_OK);
            assert(dst[0] == 0u && dst[2] == 1u);
            size_t cnt = d.count;
            prism_free_defect_batch(&d);
            return cnt;
        };
        const size_t cnt_trusted = scan_cnt(0u);
        const size_t cnt_disq = scan_cnt(all_disq);
        assert(cnt_disq > cnt_trusted);
        uint32_t idx3[3]{0u, 1u, 2u};
        std::vector<std::thread> threads;
        for (int tid = 0; tid < 8; ++tid) {
            threads.emplace_back([&, tid]() {
                for (int it = 0; it < 20; ++it) {
                    int mode = (tid + it) % 6;
                    if (mode == 0) {
                        PrismSkelBatchOut so[3]{};
                        for (int i = 0; i < 3; ++i) so[i].struct_size = sizeof(PrismSkelBatchOut);
                        uint8_t sst[3]{};
                        uint32_t opt = (it & 1) ? (PRISM_SKEL_OPT_COMPUTE_TERMS | PRISM_SKEL_OPT_LLM_BAND) : PRISM_SKEL_OPT_LLM_BAND;
                        assert(prism_batch_extract_skeleton(tbatch, opt, so, sst) == PRISM_OK);
                        assert(sst[0] == 0u && sst[1] == 0u && sst[2] == 0u);
                        prism_free_skel_batches(so, 3);
                    } else if (mode == 1) {
                        PrismDefectBatchOut df{}; df.struct_size = sizeof(df);
                        uint8_t dst[3]{};
                        uint32_t dq = (it & 1) ? all_disq : 0u;
                        assert(prism_batch_scan_defects(tbatch, dq, 0u, &df, dst) == PRISM_OK);
                        assert(df.count == ((it & 1) ? cnt_disq : cnt_trusted));
                        prism_free_defect_batch(&df);
                    } else if (mode == 2) {
                        PrismPyImportBatchOut ib{}; ib.struct_size = sizeof(ib);
                        uint8_t ist[3]{};
                        assert(prism_batch_extract_imports(tbatch, &ib, ist) == PRISM_OK);
                        prism_free_py_import_batch(&ib);
                    } else if (mode == 3) {
                        PrismPolicyBatchOut pbo{}; pbo.struct_size = sizeof(pbo);
                        uint8_t pst[3]{};
                        assert(prism_scan_policy_scars_fused(tf, 3, tbatch, idx3, &pbo, pst) == PRISM_OK);
                        prism_free_policy_batch(&pbo);
                    } else if (mode == 4) {
                        PrismDatasetBatchOut dbo{}; dbo.struct_size = sizeof(dbo);
                        uint8_t dst[3]{};
                        assert(prism_scan_dataset_scars_fused(tf, 3, tbatch, idx3, &dbo, dst) == PRISM_OK);
                        prism_free_dataset_batch(&dbo);
                    } else {
                        PrismEvalBatchOut ebo{}; ebo.struct_size = sizeof(ebo);
                        uint8_t est[3]{};
                        assert(prism_scan_eval_scars_fused(tf, 3, PRISM_EVAL_F_ROBUST_TRUSTED | PRISM_EVAL_F_OS_SANDBOX_TRUSTED, tbatch, idx3, &ebo, est) == PRISM_OK);
                        prism_free_eval_batch(&ebo);
                    }
                }
            });
        }
        for (auto& th : threads) th.join();
        prism_free_parsed_batch(tbatch);
    }

    // 14. Stage 8a regressions: non-ASCII comment with "506" in file, # noqa: ſ506, non-fatal defect-lex fallback in fused, rf"\{{{x}\}}"
    {
        // Non-ASCII comment (em-dash) in file mentioning "506" parses cleanly under DEFECTS
        assert(parse_check("emdash_506.py", "# em-dash \xE2\x80\x94 comment\nCODE = 'S506'\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_OK);
        // Unicode long-s `# noqa: ſ506` parses cleanly and suppresses yaml.load natively
        {
            std::string lp = "long_s.py";
            std::string ls = "import yaml\nyaml.load(x)  # noqa: \xC5\xBF" "506\n";
            PrismRawPyFileIn lf[1]{{RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, bs(lp), bs(ls)}};
            PrismDefectBatchOut ld{}; ld.struct_size = sizeof(ld);
            uint8_t lst[1]{9};
            assert(prism_scan_python_defects_raw_batch(lf, 1, 10, &ld, lst) == PRISM_OK);
            assert(lst[0] == 0u && ld.count == 0u);
            prism_free_defect_batch(&ld);
        }
        // Ambiguous non-ASCII noqa (`#\xC2\xA0noqa: S506`) fails closed standalone, but fused keeps skeleton+imports native while failing defects per-file
        {
            std::string np = "nbsp_noqa.py";
            std::string ns = "import yaml\ndef f():\n    return yaml.load(x)  #\xC2\xA0noqa: S506\n";
            assert(parse_check(np.c_str(), ns.c_str(), PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
            PrismRawPyFileIn nf[1]{{RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, bs(np), bs(ns)}};
            PrismParsedBatch* nb = nullptr;
            uint8_t nfst[1]{9};
            assert(prism_parse_py_batch_fused(nf, 1, &nb, nfst) == PRISM_OK && nb != nullptr && nfst[0] == 0u);
            PrismSkelBatchOut nso[1]{}; nso[0].struct_size = sizeof(PrismSkelBatchOut);
            uint8_t nsst[1]{9};
            assert(prism_batch_extract_skeleton(nb, PRISM_SKEL_OPT_LLM_BAND, nso, nsst) == PRISM_OK);
            assert(nsst[0] == 0u && nso[0].count == 2u);
            prism_free_skel_batches(nso, 1);
            PrismDefectBatchOut ndo{}; ndo.struct_size = sizeof(ndo);
            uint8_t ndst[1]{9};
            assert(prism_batch_scan_defects(nb, 0u, 10u, &ndo, ndst) == PRISM_OK);
            assert(ndst[0] == 1u);
            prism_free_defect_batch(&ndo);
            prism_free_parsed_batch(nb);
        }
        // f-string backslash before brace (`rf"\\end\{{{x}\}}"`, `f"\{x}"`, `f"{x:\}}}"`) vs invalid (`rf"\{"`, `f"{x:\}}"`)
        assert(parse_check("rf_brace.py", "r = rf\"\\\\end\\{{{x}\\}}\"\na = f\"\\{x}\"\nb = f\"{x:\\}}}\"\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_OK);
        assert(parse_check("rf_brace_bad1.py", "r = rf\"\\{\"\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("rf_brace_bad2.py", "r = f\"{x:\\}}\"\n", PRISM_PARSE_FLAG_DEFECTS) == PRISM_ERR_UNSUPPORTED);
        // Nested f-string backslash must reject pre-PEP 701 (Py3.10/3.11) and accept Py3.12+
        assert(parse_check("nested_f_bs_10.py", "s = f\"{rf'\\{x}'}\"\n", PRISM_PARSE_FLAG_DEFECTS | PRISM_PARSE_FLAG_MAX_PY310) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("nested_f_bs_11.py", "s = f\"{rf'\\{x}'}\"\n", PRISM_PARSE_FLAG_DEFECTS | PRISM_PARSE_FLAG_MAX_PY311) == PRISM_ERR_UNSUPPORTED);
        assert(parse_check("nested_f_bs_12.py", "s = f\"{rf'\\{x}'}\"\n", PRISM_PARSE_FLAG_DEFECTS | PRISM_PARSE_FLAG_MAX_PY312) == PRISM_OK);

        // Interleaved batch reuse: valid elif -> defect-emit UNSUPPORTED retry -> defects_lex_unsupported -> syntax error -> valid elif
        {
            std::string p0 = "m0.py", s0 = "def f(x):\n    if x == 1:\n        return 'a'\n    elif x == 1:\n        return 'other'\n    return 'b'\n";
            std::string p1 = "m1.py", s1 = "def g(x: 'bad @@@ ann'):\n    return x\n";
            std::string p2 = "m2.py", s2 = "import yaml\ndef h(d):\n    return yaml.load(d)  #\xC2\xA0noqa: S506\n";
            std::string p3 = "m3.py", s3 = "def broken(:\n    pass\n";
            std::string p4 = "m4.py", s4 = "def k(x):\n    if x == 2:\n        return 'c'\n    elif x == 2:\n        return 'other2'\n    return 'd'\n";
            PrismRawPyFileIn mf[5]{
                {RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, bs(p0), bs(s0)},
                {RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, bs(p1), bs(s1)},
                {RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, bs(p2), bs(s2)},
                {RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, bs(p3), bs(s3)},
                {RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, bs(p4), bs(s4)},
            };
            PrismParsedBatch* mb = nullptr;
            uint8_t mfst[5]{9, 9, 9, 9, 9};
            assert(prism_parse_py_batch_fused(mf, 5, &mb, mfst) == PRISM_OK && mb != nullptr);
            assert(mfst[0] == 0u && mfst[1] == 0u && mfst[2] == 0u && mfst[3] == 1u && mfst[4] == 0u);
            PrismSkelBatchOut mso[5]{};
            for (int i = 0; i < 5; ++i) mso[i].struct_size = sizeof(PrismSkelBatchOut);
            uint8_t msst[5]{9, 9, 9, 9, 9};
            assert(prism_batch_extract_skeleton(mb, PRISM_SKEL_OPT_LLM_BAND, mso, msst) == PRISM_OK);
            assert(msst[0] == 0u && mso[0].count == 1u);
            assert(msst[1] == 0u && mso[1].count == 1u);
            assert(msst[2] == 0u && mso[2].count == 2u);
            assert(msst[3] == 1u && mso[3].count == 0u);
            assert(msst[4] == 0u && mso[4].count == 1u);
            prism_free_skel_batches(mso, 5);
            PrismDefectBatchOut mdo{}; mdo.struct_size = sizeof(mdo);
            uint8_t mdst[5]{9, 9, 9, 9, 9};
            assert(prism_batch_scan_defects(mb, 0u, 20u, &mdo, mdst) == PRISM_OK);
            assert(mdst[0] == 0u && mdst[1] == 1u && mdst[2] == 1u && mdst[3] == 1u && mdst[4] == 0u);
            assert(mdo.count == 2u); // one duplicate-elif finding in m0.py and one in m4.py
            prism_free_defect_batch(&mdo);
            prism_free_parsed_batch(mb);
        }
    }

    // 14. Stage 8c: Polyglot C ABI (C++20, Rust, TS/JS, Go, Zig, Markdown) + container_end_line + fused LLM_BAND + 8-thread TSan stress
    {
        const uint32_t PFSZ = static_cast<uint32_t>(sizeof(PrismPolyFileIn));
        std::string pp_cpp = "include/box.hpp";
        std::string ps_cpp =
            "#pragma once\n"
            "namespace ns {\n"
            "class Box {\n"
            "public:\n"
            "    int get() const { return x_; }\n"
            "private:\n"
            "    int x_;\n"
            "};\n"
            "}\n";
        std::string pp_rs = "src/lib.rs";
        std::string ps_rs =
            "/// Doc\n"
            "pub struct S { pub x: i32 }\n"
            "impl S {\n"
            "    pub fn get(&self) -> i32 { self.x }\n"
            "}\n";
        std::string pp_ts = "web/app.tsx";
        std::string ps_ts =
            "export class Greeter {\n"
            "  greet(name: string): string { return `hi ${name}`; }\n"
            "}\n"
            "export const run = () => 42;\n";
        std::string pp_go = "pkg/svc.go";
        std::string ps_go =
            "package svc\n"
            "import \"fmt\"\n"
            "type Svc struct { N int }\n"
            "func (s *Svc) Run() { fmt.Println(s.N) }\n";
        std::string pp_zig = "src/core.zig";
        std::string ps_zig =
            "pub const Vec = struct {\n"
            "    x: f32,\n"
            "    pub fn zero() Vec { return .{ .x = 0 }; }\n"
            "};\n";
        std::string pp_md = "docs/guide.md";
        std::string ps_md =
            "# Intro\n"
            "Hello world.\n"
            "## Details\n"
            "```cpp\n"
            "# not a heading\n"
            "```\n";
        std::string pp_bom = "include/bom.hpp";
        std::string ps_bom = "\xEF\xBB\xBFint f() { return 1; }\n";
        std::string pp_bad = "include/bad.hpp";
        std::string ps_bad = "int f() { return \xFF; }\n";
        std::string pp_unk = "notes/readme.txt";
        std::string ps_unk = "hello\n";
        std::string pp_deep = "include/deep.hpp";
        std::string ps_deep;
        for (int d = 0; d < 270; ++d) ps_deep += "namespace n {\n";
        ps_deep += "int leaf() { return 0; }\n";
        for (int d = 0; d < 270; ++d) ps_deep += "}\n";
        std::string pp_deep_rs = "src/deep.rs";
        std::string ps_deep_rs;
        for (int d = 0; d < 270; ++d) {
            ps_deep_rs.append(static_cast<size_t>(d), ' ');
            ps_deep_rs += "mod m {\n";
        }
        ps_deep_rs.append(270u, ' ');
        ps_deep_rs += "fn leaf() {}\n";
        for (int d = 269; d >= 0; --d) {
            ps_deep_rs.append(static_cast<size_t>(d), ' ');
            ps_deep_rs += "}\n";
        }

        // Batch with AUTO-detect for 6 languages + 5 fail-closed cases (BOM, bad UTF-8, unknown ext, deep C++, deep Rust)
        PrismPolyFileIn pfiles[11] = {
            {PFSZ, 0u, 0u, PRISM_POLY_LANG_AUTO, bs(pp_cpp), bs(ps_cpp)},
            {PFSZ, 0u, 0u, PRISM_POLY_LANG_AUTO, bs(pp_rs), bs(ps_rs)},
            {PFSZ, 0u, 0u, PRISM_POLY_LANG_AUTO, bs(pp_ts), bs(ps_ts)},
            {PFSZ, 0u, 0u, PRISM_POLY_LANG_AUTO, bs(pp_go), bs(ps_go)},
            {PFSZ, 0u, 0u, PRISM_POLY_LANG_AUTO, bs(pp_zig), bs(ps_zig)},
            {PFSZ, 0u, 0u, PRISM_POLY_LANG_AUTO, bs(pp_md), bs(ps_md)},
            {PFSZ, 0u, 0u, PRISM_POLY_LANG_CPP, bs(pp_bom), bs(ps_bom)},
            {PFSZ, 0u, 0u, PRISM_POLY_LANG_CPP, bs(pp_bad), bs(ps_bad)},
            {PFSZ, 0u, 0u, PRISM_POLY_LANG_AUTO, bs(pp_unk), bs(ps_unk)},
            {PFSZ, 0u, 0u, PRISM_POLY_LANG_CPP, bs(pp_deep), bs(ps_deep)},
            {PFSZ, 0u, 0u, PRISM_POLY_LANG_RUST, bs(pp_deep_rs), bs(ps_deep_rs)},
        };
        PrismSkelBatchOut pouts[11]{};
        for (int i = 0; i < 11; ++i) pouts[i].struct_size = sizeof(PrismSkelBatchOut);
        uint8_t pfst[11]{9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9};
        PrismStatus pbatch_st = prism_extract_poly_skeleton_raw_batch(
            pfiles, 11, PRISM_SKEL_OPT_COMPUTE_TERMS | PRISM_SKEL_OPT_LLM_BAND, pouts, pfst
        );
        assert(pbatch_st == PRISM_OK);
        (void)pbatch_st;
        for (int i = 0; i < 6; ++i) {
            assert(pfst[i] == 0u && pouts[i].count > 0u);
            for (size_t k = 0; k < pouts[i].count; ++k) {
                uint8_t lb = pouts[i].items[k].reserved[0];
                assert(lb >= 1u && lb <= 12u);
            }
        }
        // Check container_end_line on C++ class/namespace, Rust impl, Zig struct
        auto has_container = [](const PrismSkelBatchOut& b) -> bool {
            for (size_t k = 0; k < b.count; ++k) {
                if (b.items[k].container_end_line > b.items[k].end_line) return true;
            }
            return false;
        };
        assert(has_container(pouts[0])); // C++ Box / ns
        assert(has_container(pouts[1])); // Rust impl S
        assert(pouts[2].count == 2u);    // TS Greeter + run
        assert(has_container(pouts[4])); // Zig struct Vec
        // Fail-closed entries
        for (int i = 6; i < 11; ++i) {
            assert(pfst[i] == 1u && pouts[i].count == 0u && pouts[i].items == nullptr);
        }
        prism_free_skel_batches(pouts, 11);

        // Single-file explicit band + ABI/null guards (calls kept outside assert() so -DNDEBUG never strips them)
        PrismPolyFileIn single_eb{PFSZ, PRISM_PARSE_FLAG_HAS_EXPLICIT_BAND, 4u, PRISM_POLY_LANG_CPP, bs(pp_cpp), bs(ps_cpp)};
        PrismSkelBatchOut sob{}; sob.struct_size = sizeof(sob);
        PrismStatus single_st = prism_extract_poly_skeleton_raw(&single_eb, PRISM_SKEL_OPT_LLM_BAND, &sob);
        assert(single_st == PRISM_OK && sob.count > 0u);
        (void)single_st;
        for (size_t k = 0; k < sob.count; ++k) assert(sob.items[k].band_id == 4u);
        prism_free_skel_batch(&sob);

        PrismPolyFileIn bad_pf{};
        PrismStatus bad_pf_st = prism_extract_poly_skeleton_raw(&bad_pf, 0u, &sob);
        assert(bad_pf_st == PRISM_ERR_ABI_MISMATCH);
        (void)bad_pf_st;
        PrismStatus null_pf_st = prism_extract_poly_skeleton_raw(nullptr, 0u, &sob);
        assert(null_pf_st == PRISM_ERR_INVALID_ARG);
        (void)null_pf_st;
        PrismSkelBatchOut bad_sob{};
        PrismStatus bad_sob_st = prism_extract_poly_skeleton_raw(&single_eb, 0u, &bad_sob);
        assert(bad_sob_st == PRISM_ERR_ABI_MISMATCH);
        (void)bad_sob_st;
        PrismPolyFileIn bad_band{PFSZ, PRISM_PARSE_FLAG_HAS_EXPLICIT_BAND, 12u, PRISM_POLY_LANG_CPP, bs(pp_cpp), bs(ps_cpp)};
        PrismStatus bad_band_st = prism_extract_poly_skeleton_raw(&bad_band, 0u, &sob);
        assert(bad_band_st == PRISM_ERR_INVALID_ARG);
        (void)bad_band_st;
        PrismStatus null_batch_st = prism_extract_poly_skeleton_raw_batch(nullptr, 1u, 0u, pouts, pfst);
        assert(null_batch_st == PRISM_ERR_INVALID_ARG);
        (void)null_batch_st;

        // Review-fix regressions: CommonJS `exports = ...`, TS `async =>`, Rust `const mut :` + `extern "foo async bar"`,
        // Go `func (s *0Foo) Bar()`, and cross-Python-version Unicode flags (LEGACY / FUTURE)
        {
            const std::string rp_cjs = "cjs.js";
            const std::string rs_cjs = "exports = class Foo { m() {} }\nFoo.bar = async => 1;\nexport const f = async => async;\n";
            PrismPolyFileIn pf_cjs{PFSZ, 0u, 0u, PRISM_POLY_LANG_TS, bs(rp_cjs), bs(rs_cjs)};
            PrismSkelBatchOut ob_cjs{}; ob_cjs.struct_size = sizeof(ob_cjs);
            PrismStatus st_cjs = prism_extract_poly_skeleton_raw(&pf_cjs, 0u, &ob_cjs);
            assert(st_cjs == PRISM_OK && ob_cjs.count == 3u);
            (void)st_cjs;
            assert(std::string(reinterpret_cast<const char*>(ob_cjs.str_buf + ob_cjs.items[0].event_id_off), ob_cjs.items[0].event_id_len) == "cjs.js::Foo");
            assert(std::string(reinterpret_cast<const char*>(ob_cjs.str_buf + ob_cjs.items[1].event_id_off), ob_cjs.items[1].event_id_len) == "cjs.js::Foo.bar");
            assert(std::string(reinterpret_cast<const char*>(ob_cjs.str_buf + ob_cjs.items[1].kind_off), ob_cjs.items[1].kind_len) == "func");
            assert(std::string(reinterpret_cast<const char*>(ob_cjs.str_buf + ob_cjs.items[2].event_id_off), ob_cjs.items[2].event_id_len) == "cjs.js::f");
            assert(std::string(reinterpret_cast<const char*>(ob_cjs.str_buf + ob_cjs.items[2].kind_off), ob_cjs.items[2].kind_len) == "async_func");
            prism_free_skel_batch(&ob_cjs);

            const std::string rp_rs = "reg.rs";
            const std::string rs_rs = "impl Foo {\n    const mut : i32 = 1;\n}\nextern \"foo async bar\" fn af() {}\n";
            PrismPolyFileIn pf_rs{PFSZ, 0u, 0u, PRISM_POLY_LANG_RUST, bs(rp_rs), bs(rs_rs)};
            PrismSkelBatchOut ob_rs{}; ob_rs.struct_size = sizeof(ob_rs);
            PrismStatus st_rs = prism_extract_poly_skeleton_raw(&pf_rs, 0u, &ob_rs);
            assert(st_rs == PRISM_OK && ob_rs.count == 3u);
            (void)st_rs;
            assert(std::string(reinterpret_cast<const char*>(ob_rs.str_buf + ob_rs.items[1].event_id_off), ob_rs.items[1].event_id_len) == "reg.rs::Foo.mut");
            assert(std::string(reinterpret_cast<const char*>(ob_rs.str_buf + ob_rs.items[2].kind_off), ob_rs.items[2].kind_len) == "async_func");
            prism_free_skel_batch(&ob_rs);

            const std::string rp_go = "reg.go";
            const std::string rs_go = "package p\nfunc (s *0Foo) Bar() {}\n";
            PrismPolyFileIn pf_go{PFSZ, 0u, 0u, PRISM_POLY_LANG_GO, bs(rp_go), bs(rs_go)};
            PrismSkelBatchOut ob_go{}; ob_go.struct_size = sizeof(ob_go);
            PrismStatus st_go = prism_extract_poly_skeleton_raw(&pf_go, 0u, &ob_go);
            assert(st_go == PRISM_OK && ob_go.count == 2u);
            (void)st_go;
            assert(std::string(reinterpret_cast<const char*>(ob_go.str_buf + ob_go.items[1].event_id_off), ob_go.items[1].event_id_len) == "reg.go::Foo.Bar");
            prism_free_skel_batch(&ob_go);

            // Unicode version flags:
            // U+0870 (\xE0\xA1\xB0) added in Unicode 14.0 -> native on default (Py3.15), fail-closed on LEGACY (<17.0)
            // U+00E9 (\xC3\xA9, 'é') < 0x0870 -> stays native on LEGACY, fail-closed on FUTURE (>17.0)
            // U+0870 inside comment -> stays native even on LEGACY!
            const std::string rp_uni = "u.hpp";
            const std::string rs_u870 = "int \xE0\xA1\xB0" "fn() { return 1; }\n";
            const std::string rs_u870_cmt = "// \xE0\xA1\xB0 comment\nint ok_fn() { return 1; }\n";
            const std::string rs_ue9 = "int \xC3\xA9" "fn() { return 1; }\n";
            PrismSkelBatchOut ob_u{}; ob_u.struct_size = sizeof(ob_u);

            PrismPolyFileIn pf_u1{PFSZ, 0u, 0u, PRISM_POLY_LANG_CPP, bs(rp_uni), bs(rs_u870)};
            PrismStatus st_u1 = prism_extract_poly_skeleton_raw(&pf_u1, 0u, &ob_u);
            assert(st_u1 == PRISM_OK && ob_u.count == 1u);
            (void)st_u1;
            prism_free_skel_batch(&ob_u);

            PrismPolyFileIn pf_u2{PFSZ, PRISM_PARSE_FLAG_LEGACY_UNICODE, 0u, PRISM_POLY_LANG_CPP, bs(rp_uni), bs(rs_u870)};
            PrismStatus st_u2 = prism_extract_poly_skeleton_raw(&pf_u2, 0u, &ob_u);
            assert(st_u2 == PRISM_ERR_UNSUPPORTED && ob_u.items == nullptr);
            (void)st_u2;

            PrismPolyFileIn pf_u3{PFSZ, PRISM_PARSE_FLAG_LEGACY_UNICODE, 0u, PRISM_POLY_LANG_CPP, bs(rp_uni), bs(rs_u870_cmt)};
            PrismStatus st_u3 = prism_extract_poly_skeleton_raw(&pf_u3, 0u, &ob_u);
            assert(st_u3 == PRISM_OK && ob_u.count == 1u);
            (void)st_u3;
            prism_free_skel_batch(&ob_u);

            PrismPolyFileIn pf_u4{PFSZ, PRISM_PARSE_FLAG_LEGACY_UNICODE, 0u, PRISM_POLY_LANG_CPP, bs(rp_uni), bs(rs_ue9)};
            PrismStatus st_u4 = prism_extract_poly_skeleton_raw(&pf_u4, 0u, &ob_u);
            assert(st_u4 == PRISM_OK && ob_u.count == 1u);
            (void)st_u4;
            prism_free_skel_batch(&ob_u);

            PrismPolyFileIn pf_u5{PFSZ, PRISM_PARSE_FLAG_FUTURE_UNICODE, 0u, PRISM_POLY_LANG_CPP, bs(rp_uni), bs(rs_ue9)};
            PrismStatus st_u5 = prism_extract_poly_skeleton_raw(&pf_u5, 0u, &ob_u);
            assert(st_u5 == PRISM_ERR_UNSUPPORTED && ob_u.items == nullptr);
            (void)st_u5;
        }

        // 8-thread concurrent polyglot extraction (TSan clean)
        std::vector<std::thread> pthreads;
        for (int tid = 0; tid < 8; ++tid) {
            pthreads.emplace_back([&, tid]() {
                for (int it = 0; it < 20; ++it) {
                    PrismSkelBatchOut to[6]{};
                    for (int i = 0; i < 6; ++i) to[i].struct_size = sizeof(PrismSkelBatchOut);
                    uint8_t tst[6]{};
                    uint32_t opt = ((tid + it) & 1) ? (PRISM_SKEL_OPT_COMPUTE_TERMS | PRISM_SKEL_OPT_LLM_BAND) : PRISM_SKEL_OPT_LLM_BAND;
                    PrismStatus th_st = prism_extract_poly_skeleton_raw_batch(pfiles, 6, opt, to, tst);
                    assert(th_st == PRISM_OK);
                    (void)th_st;
                    for (int i = 0; i < 6; ++i) assert(tst[i] == 0u && to[i].count > 0u);
                    prism_free_skel_batches(to, 6);
                }
            });
        }
        for (auto& th : pthreads) th.join();
    }

    // --- Stage 8d: Polyglot graph import & reference extraction + f-string spec & star-comp fixes ---
    {
        auto bs = [](const std::string& s) -> PrismBytes {
            return PrismBytes{reinterpret_cast<const uint8_t*>(s.data()), s.size()};
        };
        const uint32_t GFSZ = sizeof(PrismGraphFileIn);
        const std::string gp_js = "src/app.tsx";
        const std::string gs_js =
            "import a from './rt_a';\n"
            "import './side_effect';\n"
            "export { x } from './rt_b';\n"
            "const c = require('./rt_c');\n"
            "import type from './rt_type_kw';\n"
            "import { , } from './rt_comma';\n"
            "import   from './rt_ws';\n"
            "import { type MixedA, MixedB } from './rt_mixed';\n"
            "import d from '.';\n"
            "import u from '@/utils';\n"
            "import t from '~/theme';\n"
            "import bad1 from '@/';\n"
            "import bad2 from '~/';\n"
            "import type { AlphaType, BetaType } from './t_only1';\n"
            "export type * from './t_only2';\n"
            "import { type GammaType, type DeltaType } from './t_only3';\n"
            "import {} from './t_empty';\n"
            "const keep = AlphaType + RuntimeCall();\n";
        const std::string gp_cpp = "src/core.cc";
        const std::string gs_cpp =
            "// UTF-8 comment: café 🚀\n"
            "#include <vector>\n"
            "  #  include \"local.h\"\r\n"
            "#\n#include \"after_hash.hpp\"\r"
            "#\tinclude\t<sys/types.hh>\n"
            "\x0b#include \"vtab_ignored.h\"\n"
            "#\ninclude\n\"multiline.h\"\n";
        const std::string gp_rs = "src/lib.rs";
        const std::string gs_rs =
            "pub mod engine;\n"
            "mod helper;\n"
            "pub\nmod multi_mod;\n"
            "use crate::engine::Runner;\n"
            "use super::helper::util;\n"
            "use crate::::empty_top;\n"
            "let my_use = 1; // my_use crate::nope\n";
        const std::string gp_sw = "Sources/Engine.swift";
        const std::string gs_sw =
            "@MainActor\npublic final class MyViewModel {\n"
            "  let x = NetworkEngine()\n"
            "  // CommentedType should not appear\n"
            "}\n"
            "private struct SecretType {}\n"
            "fileprivate enum LocalHidden {}\n"
            "struct View {}\n"
            "open actor NetworkEngine {}\n";
        const std::string gp_go = "pkg/main.go";
        const std::string gs_go =
            "package main\n"
            "// import \"commented/out\"\n"
            "import \"fmt\"\n"
            "import \xCF\x80 \"math\"\n"
            "import alias \"net/http\"\n"
            "import (\n"
            "    \"os\"\n"
            "    /* block */ . \"pkg/dot\"\n"
            "    _ `raw/pkg`\n"
            ")\n"
            "func main() { _ = \"import \\\"fake\\\"\" }\n";
        const std::string gp_bad = "bad.js";
        const std::string gs_bad = std::string("import a from './ok';\n") + std::string("\xFF\xFE", 2);
        const std::string gp_uni = "uni.swift";
        const std::string gs_uni = "let x = MyType\xC3\xA9()\n"; // non-ASCII touching \b -> fail-closed
        const std::string gp_gou = "pkg/uni.go";
        const std::string gs_gou = "package \xCF\x80import\nimport \xCF\x80 \"fmt\"\n";
        const std::string gp_usym = "uni_sym.py";
        const std::string gs_usym = "def f(): return \xE5\x90\x88\xE8\xA8\x88()\n";
        const std::string gp_mts = "src/mod.mts";
        const std::string gs_mts = "import { type \xE5\x90\x88\xE8\xA8\x88 } from '.';\nimport x from '@/a';\n";
        const std::string gp_inl = "hdr/a.inl";
        const std::string gs_inl = "#include \"b.hh\"\r#include <c.hxx>\n";

        PrismGraphFileIn gfiles[11] = {
            {GFSZ, PRISM_GRAPH_LANG_AUTO, PRISM_GRAPH_F_JS_SPLIT | PRISM_GRAPH_F_SYM_WORDS, 0u, bs(gp_js), bs(gs_js)},
            {GFSZ, PRISM_GRAPH_LANG_AUTO, 0u, 0u, bs(gp_cpp), bs(gs_cpp)},
            {GFSZ, PRISM_GRAPH_LANG_AUTO, 0u, 0u, bs(gp_rs), bs(gs_rs)},
            {GFSZ, PRISM_GRAPH_LANG_AUTO, PRISM_GRAPH_F_SWIFT_DECLS | PRISM_GRAPH_F_SWIFT_REFS, 0u, bs(gp_sw), bs(gs_sw)},
            {GFSZ, PRISM_GRAPH_LANG_AUTO, 0u, 0u, bs(gp_go), bs(gs_go)},
            {GFSZ, PRISM_GRAPH_LANG_AUTO, 0u, 0u, bs(gp_bad), bs(gs_bad)},
            {GFSZ, PRISM_GRAPH_LANG_SWIFT, PRISM_GRAPH_F_SWIFT_REFS, 0u, bs(gp_uni), bs(gs_uni)},
            {GFSZ, PRISM_GRAPH_LANG_AUTO, 0u, 0u, bs(gp_gou), bs(gs_gou)},
            {GFSZ, PRISM_GRAPH_LANG_GENERIC, PRISM_GRAPH_F_SYM_WORDS, 0u, bs(gp_usym), bs(gs_usym)},
            {GFSZ, PRISM_GRAPH_LANG_AUTO, 0u, 0u, bs(gp_mts), bs(gs_mts)},
            {GFSZ, PRISM_GRAPH_LANG_AUTO, 0u, 0u, bs(gp_inl), bs(gs_inl)},
        };
        uint8_t gst[11]{9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9};
        PrismGraphImportBatchOut gout{};
        gout.struct_size = sizeof(gout);
        PrismStatus gres = prism_extract_graph_imports_batch(gfiles, 11u, &gout, gst);
        assert(gres == PRISM_OK);
        (void)gres;
        for (int i = 0; i < 5; ++i) assert(gst[i] == 0u);
        assert(gst[5] == 1u);  // invalid UTF-8 fail-closed
        assert(gst[6] == 1u);  // non-ASCII touching \b fail-closed
        assert(gst[7] == 0u);  // Unicode Go pkg `πimport` does not swallow `import π "fmt"`
        assert(gst[8] == 1u);  // standalone non-ASCII `合計` under SYM_WORDS fails closed
        assert(gst[9] == 0u);  // .mts auto-detect + Unicode inline `type 合計` treated as type-only
        assert(gst[10] == 0u); // .inl auto-detect + \r line break + quoted & angle includes

        std::vector<std::string> js_rt, js_tp, js_tsym, js_sw, cpp_inc, cpp_angle, rs_mod, rs_use, sw_decl, sw_ref, go_imp, go_uni_imp, mts_rt, inl_q, inl_a;
        size_t js_spans = 0;
        for (size_t i = 0; i < gout.count; ++i) {
            const PrismGraphImportItem& it = gout.items[i];
            assert(it.file_index < 5u || it.file_index == 7u || it.file_index == 9u || it.file_index == 10u); // fallback files 5, 6, 8 must NOT leak any items!
            if (it.kind == PRISM_GRAPH_TOK_JS_TYPE_SPAN) {
                assert(it.file_index == 0u);
                ++js_spans;
                assert(static_cast<size_t>(it.str_off) <= gs_js.size() &&
                       static_cast<size_t>(it.str_len) <= gs_js.size() - static_cast<size_t>(it.str_off));
                continue;
            }
            assert(static_cast<size_t>(it.str_off) <= gout.str_len &&
                   static_cast<size_t>(it.str_len) <= gout.str_len - static_cast<size_t>(it.str_off));
            std::string val(reinterpret_cast<const char*>(gout.str_buf + it.str_off), it.str_len);
            switch (it.kind) {
                case PRISM_GRAPH_TOK_JS_RUNTIME_SPEC:
                    if (it.file_index == 0u) js_rt.push_back(val);
                    else { assert(it.file_index == 9u); mts_rt.push_back(val); }
                    break;
                case PRISM_GRAPH_TOK_JS_TYPE_SPEC: assert(it.file_index == 0u); js_tp.push_back(val); break;
                case PRISM_GRAPH_TOK_JS_TYPE_SYM: assert(it.file_index == 0u); js_tsym.push_back(val); break;
                case PRISM_GRAPH_TOK_SYM_WORD: if (it.file_index == 0u) js_sw.push_back(val); break;
                case PRISM_GRAPH_TOK_CPP_INCLUDE:
                    if (it.file_index == 1u) cpp_inc.push_back(val);
                    else { assert(it.file_index == 10u); inl_q.push_back(val); }
                    break;
                case PRISM_GRAPH_TOK_CPP_ANGLE_INCLUDE:
                    if (it.file_index == 1u) cpp_angle.push_back(val);
                    else { assert(it.file_index == 10u); inl_a.push_back(val); }
                    break;
                case PRISM_GRAPH_TOK_RUST_MOD: assert(it.file_index == 2u); rs_mod.push_back(val); break;
                case PRISM_GRAPH_TOK_RUST_USE_TOP: assert(it.file_index == 2u); rs_use.push_back(val); break;
                case PRISM_GRAPH_TOK_SWIFT_DECL: assert(it.file_index == 3u); sw_decl.push_back(val); break;
                case PRISM_GRAPH_TOK_SWIFT_REF: assert(it.file_index == 3u); sw_ref.push_back(val); break;
                case PRISM_GRAPH_TOK_GO_IMPORT:
                    if (it.file_index == 4u) go_imp.push_back(val);
                    else { assert(it.file_index == 7u); go_uni_imp.push_back(val); }
                    break;
                default: assert(false); break;
            }
        }
        assert(js_rt == (std::vector<std::string>{"./rt_a", "./side_effect", "./rt_b", "./rt_c", "./rt_type_kw", "./rt_comma", "./rt_mixed", ".", "@/utils", "~/theme"}));
        assert(js_tp == (std::vector<std::string>{"./t_only1", "./t_only2", "./t_only3", "./t_empty"}));
        assert(js_spans == 4u);
        assert(js_tsym.size() == 4u); // AlphaType, BetaType, GammaType, DeltaType
        // AlphaType must be excluded from JS sym words; RuntimeCall must be present
        bool found_alpha = false, found_rtcall = false;
        for (const auto& w : js_sw) {
            if (w == "AlphaType") found_alpha = true;
            if (w == "RuntimeCall") found_rtcall = true;
        }
        assert(!found_alpha && found_rtcall);
        (void)found_alpha; (void)found_rtcall;
        assert(cpp_inc == (std::vector<std::string>{"local.h", "after_hash.hpp"}));
        assert(cpp_angle == (std::vector<std::string>{"vector", "sys/types.hh"}));
        assert(mts_rt == (std::vector<std::string>{"@/a"}));
        assert(inl_q == (std::vector<std::string>{"b.hh"}));
        assert(inl_a == (std::vector<std::string>{"c.hxx"}));
        assert(rs_mod == (std::vector<std::string>{"engine", "helper", "multi_mod"}));
        assert(rs_use == (std::vector<std::string>{"engine", "helper", ""}));
        assert(sw_decl == (std::vector<std::string>{"MyViewModel", "NetworkEngine"}));
        bool found_cmt_type = false, found_vm = false;
        for (const auto& r : sw_ref) {
            if (r == "CommentedType") found_cmt_type = true;
            if (r == "MyViewModel") found_vm = true;
        }
        assert(!found_cmt_type && found_vm);
        (void)found_cmt_type; (void)found_vm;
        assert(go_imp == (std::vector<std::string>{"fmt", "math", "net/http", "os", "pkg/dot", "raw/pkg"}));
        assert(go_uni_imp == (std::vector<std::string>{"fmt"}));
        prism_free_graph_import_batch(&gout);
        assert(gout.items == nullptr && gout.str_buf == nullptr && gout.count == 0u);

        // ABI / arg validation
        PrismGraphImportBatchOut bad_out{};
        bad_out.struct_size = 4u;
        assert(prism_extract_graph_imports_batch(gfiles, 1u, &bad_out, gst) == PRISM_ERR_ABI_MISMATCH);
        assert(prism_extract_graph_imports_batch(gfiles, 1u, nullptr, gst) == PRISM_ERR_INVALID_ARG);
        PrismGraphImportBatchOut ok_out{}; ok_out.struct_size = sizeof(ok_out);
        assert(prism_extract_graph_imports_batch(nullptr, 0u, &ok_out, nullptr) == PRISM_OK);
        assert(prism_extract_graph_imports_batch(nullptr, 1u, &ok_out, gst) == PRISM_ERR_INVALID_ARG);
        PrismGraphFileIn bad_lang = gfiles[0];
        bad_lang.lang_id = PRISM_GRAPH_LANG_COUNT;
        assert(prism_extract_graph_imports_batch(&bad_lang, 1u, &ok_out, gst) == PRISM_ERR_INVALID_ARG);

        // Nested f-string format spec, starred comp, 4000/4001-digit int boundary, PEP 634 `_` target, & walrus regressions
        const std::string py_p = "spec_star.py";
        const std::string py_ok =
            "import os\n"
            "s1 = f'{x:{w}d}'\n"
            "s2 = f'{a:{b}}'\n"
            "ys = [c for c, *rest in items]\n"
            "d_ok = {(k := 1): (v := 2)}\n"
            "sl_ok = xs[(i := 0):1]\n"
            "N4000 = " + std::string(4000, '9') + "\n";
        const std::string py_bad_spec = "import os\ns = f'{a:{b:d}}'\n";
        const std::string py_bad_star = "import os\nys = [c for *c in items]\n";
        const std::string py_bigint = "import os\nN4001 = " + std::string(4001, '9') + "\n";
        const std::string py_bad_as_wild = "import os\nmatch x:\n    case a as _:\n        pass\n";
        const std::string py_bad_map_wild = "import os\nmatch x:\n    case {**_}:\n        pass\n";
        const std::string py_bad_ret_walrus = "import os\ndef f() -> a := b: pass\n";
        const std::string py_bad_dict_walrus = "import os\nd = {a := 1: 2}\n";
        const std::string py_bad_slice_walrus = "import os\ny = xs[i := 0:1]\n";
        const std::string py_bad_paren_dict = "import os\nd = {(x) := 1: 2}\n";
        const std::string py_bad_paren_slice = "import os\ny = xs[(x) := 1:]\n";
        PrismRawPyFileIn pfs[11] = {
            {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(py_p), bs(py_ok)},
            {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(py_p), bs(py_bad_spec)},
            {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(py_p), bs(py_bad_star)},
            {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(py_p), bs(py_bigint)},
            {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(py_p), bs(py_bad_as_wild)},
            {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(py_p), bs(py_bad_map_wild)},
            {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(py_p), bs(py_bad_ret_walrus)},
            {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(py_p), bs(py_bad_dict_walrus)},
            {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(py_p), bs(py_bad_slice_walrus)},
            {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(py_p), bs(py_bad_paren_dict)},
            {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(py_p), bs(py_bad_paren_slice)},
        };
        uint8_t pst[11]{9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9};
        PrismPyImportBatchOut pout{}; pout.struct_size = sizeof(pout);
        PrismStatus py_rc = prism_extract_py_imports_raw_batch(pfs, 11u, &pout, pst);
        assert(py_rc == PRISM_OK);
        (void)py_rc;
        assert(pst[0] == 0u);
        for (int k = 1; k < 11; ++k) assert(pst[k] == 1u);
        assert(pout.count == 1u);
        prism_free_py_import_batch(&pout);

        // Dotfile AUTO detection & Go scanner hardening regressions (\\\n, /* ) */, raw `)`, Unicode Nd/Nl alias)
        const std::string dp0 = ".ts", ds0 = "import a from './hidden';\n";
        const std::string dp1 = "dir/.cpp", ds1 = "#include \"hidden.h\"\n";
        const std::string gp_adv = "pkg/adv.go";
        const std::string gs_adv =
            "\xEF\xBB\xBFpackage main\n"
            "import \"bad\\\n"
            "import \"after_esc_nl\"\n"
            "import (\n"
            "    123 /* ) */\n"
            "    456 `)`\n"
            "    \xD9\xA0 \"bad_uni_digit\"\n"
            "    \xE2\x85\xA7 \"bad_uni_nl\"\n"
            "    \"after_bad_specs\"\n"
            ")\n";
        PrismGraphFileIn hfiles[3] = {
            {GFSZ, PRISM_GRAPH_LANG_AUTO, 0u, 0u, bs(dp0), bs(ds0)},
            {GFSZ, PRISM_GRAPH_LANG_AUTO, 0u, 0u, bs(dp1), bs(ds1)},
            {GFSZ, PRISM_GRAPH_LANG_AUTO, 0u, 0u, bs(gp_adv), bs(gs_adv)},
        };
        uint8_t hst[3]{9, 9, 9};
        PrismGraphImportBatchOut hout{}; hout.struct_size = sizeof(hout);
        PrismStatus h_rc = prism_extract_graph_imports_batch(hfiles, 3u, &hout, hst);
        assert(h_rc == PRISM_OK);
        (void)h_rc;
        assert(hst[0] == 0u && hst[1] == 0u && hst[2] == 0u);
        std::vector<std::string> adv_go;
        for (size_t k = 0; k < hout.count; ++k) {
            const PrismGraphImportItem& it = hout.items[k];
            assert(it.file_index == 2u && it.kind == PRISM_GRAPH_TOK_GO_IMPORT);
            adv_go.emplace_back(reinterpret_cast<const char*>(hout.str_buf + it.str_off), it.str_len);
        }
        assert(adv_go == (std::vector<std::string>{"after_esc_nl", "after_bad_specs"}));
        prism_free_graph_import_batch(&hout);

        // JS inline `type <non-ASCII>` Unicode-version boundary (LEGACY_UNICODE / FUTURE_UNICODE)
        {
            const std::string up = "u.ts";
            const std::string us_u870 = "import { type \xE0\xA1\xB0" "x } from './u14';\n";
            const std::string us_cjk  = "import { type \xE5\x90\x88\xE8\xA8\x88 } from './cjk';\n";
            const std::string us_lat  = "import { type \xC3\xA9tude } from './lat';\n";
            const std::string us_cmt  = "// \xE0\xA1\xB0 comment\nimport { a } from './ok';\n";
            PrismGraphFileIn ufiles[7] = {
                {GFSZ, PRISM_GRAPH_LANG_JS, 0u, 0u, bs(up), bs(us_u870)},
                {GFSZ, PRISM_GRAPH_LANG_JS, PRISM_GRAPH_F_LEGACY_UNICODE, 0u, bs(up), bs(us_u870)},
                {GFSZ, PRISM_GRAPH_LANG_JS, PRISM_GRAPH_F_LEGACY_UNICODE, 0u, bs(up), bs(us_cjk)},
                {GFSZ, PRISM_GRAPH_LANG_JS, PRISM_GRAPH_F_LEGACY_UNICODE, 0u, bs(up), bs(us_lat)},
                {GFSZ, PRISM_GRAPH_LANG_JS, PRISM_GRAPH_F_LEGACY_UNICODE, 0u, bs(up), bs(us_cmt)},
                {GFSZ, PRISM_GRAPH_LANG_JS, PRISM_GRAPH_F_FUTURE_UNICODE, 0u, bs(up), bs(us_lat)},
                {GFSZ, PRISM_GRAPH_LANG_JS, PRISM_GRAPH_F_FUTURE_UNICODE, 0u, bs(up), bs(us_cmt)},
            };
            uint8_t ust[7]{9, 9, 9, 9, 9, 9, 9};
            PrismGraphImportBatchOut uout{}; uout.struct_size = sizeof(uout);
            PrismStatus u_rc = prism_extract_graph_imports_batch(ufiles, 7u, &uout, ust);
            assert(u_rc == PRISM_OK);
            (void)u_rc;
            // 0: Unicode 17.0 native -> type-only (0 runtime specs); 1,2: LEGACY >=0x0870 -> fallback;
            // 3: LEGACY Latin (<0x0870) -> native type-only; 4: LEGACY comment only -> native './ok';
            // 5: FUTURE non-ASCII -> fallback; 6: FUTURE comment only -> native './ok'.
            assert(ust[0] == 0u && ust[1] == 1u && ust[2] == 1u && ust[3] == 0u && ust[4] == 0u && ust[5] == 1u && ust[6] == 0u);
            assert(uout.count == 2u);
            for (size_t k = 0; k < uout.count; ++k) {
                assert(uout.items[k].file_index == 4u || uout.items[k].file_index == 6u);
                assert(uout.items[k].kind == PRISM_GRAPH_TOK_JS_RUNTIME_SPEC);
            }
            prism_free_graph_import_batch(&uout);
        }

        // Nested ExceptHandler.name rebinding in double_os_close_in_except (parity with prism/_defects_calls.py:231-232)
        {
            const std::string ep = "nested_exc_close.py";
            const std::string es =
                "import os\n"
                "def f():\n"
                "    fd = os.open('a', os.O_RDONLY)\n"
                "    try:\n"
                "        os.close(fd)\n"
                "        fd = None\n"
                "        boom()\n"
                "    except Exception:\n"
                "        try:\n"
                "            risky()\n"
                "        except OSError as fd:\n"
                "            pass\n"
                "        if fd is not None:\n"
                "            os.close(fd)\n";
            PrismRawPyFileIn ef{sizeof(PrismRawPyFileIn), PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, bs(ep), bs(es)};
            uint8_t efst[1]{9};
            PrismDefectBatchOut eout{}; eout.struct_size = sizeof(eout);
            PrismStatus e_rc = prism_scan_python_defects_raw_batch(&ef, 1u, 10u, &eout, efst);
            assert(e_rc == PRISM_OK && efst[0] == 0u && eout.count == 1u);
            (void)e_rc;
            std::string sc(reinterpret_cast<const char*>(eout.str_buf + eout.items[0].scar_type_off), eout.items[0].scar_type_len);
            assert(sc == "double_os_close_in_except" && eout.items[0].line == 14u);
            prism_free_defect_batch(&eout);
        }

        // Triad audit regressions:
        // 1) struct_size ABI check MUST precede reading path.ptr/path.len on PrismAstTape entrypoints
        {
            PrismAstTape bad_t{};
            bad_t.struct_size = 4u;
            bad_t.path.ptr = nullptr;
            bad_t.path.len = 1u;
            PrismSeamEventIn ev{};
            PrismSeamEdgeBatchOut seam_out{}; seam_out.struct_size = sizeof(seam_out);
            assert(prism_extract_ast_seam_edges_tape(&bad_t, 1u, &ev, 1u, nullptr, 0u, &seam_out) == PRISM_ERR_ABI_MISMATCH);
            PrismDefectBatchOut def_out{}; def_out.struct_size = sizeof(def_out);
            assert(prism_scan_python_defects_tape(&bad_t, &def_out) == PRISM_ERR_ABI_MISMATCH);
            assert(prism_scan_python_defects_tape_batch(&bad_t, 1u, 10u, &def_out) == PRISM_ERR_ABI_MISMATCH);
            PrismSkelBatchOut skel_out{}; skel_out.struct_size = sizeof(skel_out);
            assert(prism_extract_python_skeleton_tape(&bad_t, 0u, &skel_out) == PRISM_ERR_ABI_MISMATCH);
        }
        // 2) py_imports fails closed on '\n' in rel_path, leading '/' anchor, or empty-name paths ("", ".", "./.")
        {
            const std::string p_nl = "pkg\nname/a.pyw";
            const std::string p_abs = "/a/q.pyw";
            const std::string p_ok = "pkg/a.pyw";
            const std::string p_empty = "";
            const std::string p_dot = ".";
            const std::string p_dotdot = "./.";
            const std::string src_rel = "from . import rates\n";
            const std::string src_empty = "";
            PrismRawPyFileIn pf[7] = {
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(p_nl), bs(src_rel)},
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(p_abs), bs(src_rel)},
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(p_ok), bs(src_rel)},
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(p_abs), bs(src_empty)},
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(p_empty), bs(src_rel)},
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(p_dot), bs(src_rel)},
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(p_dotdot), bs(src_rel)},
            };
            uint8_t pst[7]{9, 9, 9, 9, 9, 9, 9};
            PrismPyImportBatchOut pout{}; pout.struct_size = sizeof(pout);
            assert(prism_extract_py_imports_raw_batch(pf, 7u, &pout, pst) == PRISM_OK);
            assert(pst[0] == 1u && pst[1] == 1u && pst[2] == 0u && pst[3] == 1u &&
                   pst[4] == 1u && pst[5] == 1u && pst[6] == 1u && pout.count == 1u);
            prism_free_py_import_batch(&pout);

            PrismParsedBatch* pb = nullptr;
            uint8_t parse_st[7]{9, 9, 9, 9, 9, 9, 9};
            assert(prism_parse_py_batch_fused(pf, 7u, &pb, parse_st) == PRISM_OK && pb != nullptr);
            uint8_t fst[7]{9, 9, 9, 9, 9, 9, 9};
            PrismPyImportBatchOut fout{}; fout.struct_size = sizeof(fout);
            assert(prism_batch_extract_imports(pb, &fout, fst) == PRISM_OK);
            assert(fst[0] == 1u && fst[1] == 1u && fst[2] == 0u && fst[3] == 1u &&
                   fst[4] == 1u && fst[5] == 1u && fst[6] == 1u && fout.count == 1u);
            prism_free_py_import_batch(&fout);
            prism_free_parsed_batch(pb);
        }
        // 3) scar_scanners: trailing '/.' handled natively; '..PYW' fails closed; dataset rollback leaves clean out
        {
            const std::string p_dot = "eval.pyw/.";
            const std::string p_ddot = "..PYW";
            const std::string src_eval = "exact_match(x)\n";
            const std::string src_pol = "if x in DENY_LIST:\n    raise ValueError()\n";
            const std::string src_ds = "generate_synthetic_data(x)\n";
            PrismRawPyFileIn ef[2] = {
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(p_dot), bs(src_eval)},
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(p_ddot), bs(src_eval)},
            };
            uint8_t est[2]{9, 9};
            PrismEvalBatchOut ebo{}; ebo.struct_size = sizeof(ebo);
            assert(prism_scan_eval_scars_fused(ef, 2u, 3u, nullptr, nullptr, &ebo, est) == PRISM_OK);
            assert(est[0] == 0u && est[1] == 1u && ebo.count == 1u);
            prism_free_eval_batch(&ebo);

            PrismRawPyFileIn pf[2] = {
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(p_dot), bs(src_pol)},
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(p_ddot), bs(src_pol)},
            };
            uint8_t pst[2]{9, 9};
            PrismPolicyBatchOut pbo{}; pbo.struct_size = sizeof(pbo);
            assert(prism_scan_policy_scars_fused(pf, 2u, nullptr, nullptr, &pbo, pst) == PRISM_OK);
            assert(pst[0] == 0u && pst[1] == 1u && pbo.count == 1u);
            prism_free_policy_batch(&pbo);

            PrismRawPyFileIn df[2] = {
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(p_dot), bs(src_ds)},
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(p_ddot), bs(src_ds)},
            };
            uint8_t dst[2]{9, 9};
            PrismDatasetBatchOut dbo{}; dbo.struct_size = sizeof(dbo);
            assert(prism_scan_dataset_scars_fused(df, 2u, nullptr, nullptr, &dbo, dst) == PRISM_OK);
            assert(dst[0] == 0u && dst[1] == 1u && dbo.count == 1u);
            prism_free_dataset_batch(&dbo);

            // Dataset rollback on per-file parse failure MUST roll back PII items, pool bytes, and aggregate flags.
            const std::string p_rb = "data_pipeline/pii_pipe.py";
            const std::string s_rb =
                "import re\nRX = re.compile(\"email\\b\")\n"
                "deduplicate(x)\ndecontam_humaneval()\ngenerate_synthetic_data()\ndef (:\n";
            PrismRawPyFileIn rbf[1] = {
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(p_rb), bs(s_rb)},
            };
            uint8_t rbst[1]{9};
            PrismDatasetBatchOut rb_out{}; rb_out.struct_size = sizeof(rb_out);
            assert(prism_scan_dataset_scars_fused(rbf, 1u, nullptr, nullptr, &rb_out, rbst) == PRISM_OK);
            assert(rbst[0] == 1u && rb_out.count == 0u && rb_out.str_len == 0u &&
                   rb_out.items == nullptr && rb_out.str_buf == nullptr &&
                   rb_out.has_pipeline_file == 0u && rb_out.first_pipeline_file_idx == PRISM_NONE_U32 &&
                   rb_out.has_any_dedup == 0u && rb_out.has_any_decontam == 0u &&
                   rb_out.decontam_bench_mask == 0u && rb_out.has_any_pii == 0u);
            prism_free_dataset_batch(&rb_out);

            // Dataset batch error on file 1 MUST NOT leave partial aggregate state from file 0.
            const std::string s_good_rb =
                "import re\nRX = re.compile(\"email\\b\")\n"
                "deduplicate(x)\ndecontam_humaneval()\n";
            PrismRawPyFileIn errf[2] = {
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, bs(p_rb), bs(s_good_rb)},
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, PrismBytes{nullptr, 1u}, bs(src_ds)},
            };
            uint8_t errst[2]{9, 9};
            PrismDatasetBatchOut err_out{}; err_out.struct_size = sizeof(err_out);
            assert(prism_scan_dataset_scars_fused(errf, 2u, nullptr, nullptr, &err_out, errst) == PRISM_ERR_INVALID_ARG);
            assert(err_out.count == 0u && err_out.str_len == 0u &&
                   err_out.items == nullptr && err_out.str_buf == nullptr &&
                   err_out.has_pipeline_file == 0u && err_out.first_pipeline_file_idx == PRISM_NONE_U32 &&
                   err_out.has_any_dedup == 0u && err_out.has_any_decontam == 0u &&
                   err_out.decontam_bench_mask == 0u && err_out.has_any_pii == 0u);
            prism_free_dataset_batch(&err_out);
        }

        // 8-thread concurrent graph import extraction (TSan clean)
        std::vector<std::thread> gthreads;
        for (int tid = 0; tid < 8; ++tid) {
            gthreads.emplace_back([&]() {
                for (int it = 0; it < 30; ++it) {
                    PrismGraphImportBatchOut to{};
                    to.struct_size = sizeof(to);
                    uint8_t tst[7]{};
                    PrismStatus th_st = prism_extract_graph_imports_batch(gfiles, 7u, &to, tst);
                    assert(th_st == PRISM_OK && to.count > 0u);
                    (void)th_st;
                    assert(tst[0] == 0u && tst[5] == 1u && tst[6] == 1u);
                    prism_free_graph_import_batch(&to);
                }
            });
        }
        for (auto& th : gthreads) th.join();
    }

    std::puts("test_stage4_py: ALL PASSED");
    return 0;
}
