// Direct C-ABI OOM-injection sweep test linking native/src/prism_ast.cpp with -DPRISM_TEST_OOM_HOOK=1.
// Covers prism_parse_py_batch_fused, prism_batch_extract_skeleton (incl. PRISM_SKEL_OPT_LLM_BAND),
// prism_batch_scan_defects, prism_batch_extract_imports, and fused scar scanners.
#define PRISM_TEST_OOM_HOOK 1

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#include "ast_skeleton.hpp"
#include "ast_tape.h"
#include "llm_band.hpp"
#include "poly_skeleton.hpp"
#include "py_emit_tape.hpp"
#include "scar_scanners.hpp"
#include "wasm_rt.hpp"

namespace {

static PrismBytes pb(const std::string& s) {
    return PrismBytes{reinterpret_cast<const uint8_t*>(s.data()), s.size()};
}

static int check_oom_batch_parse(
    const char* label,
    const PrismRawPyFileIn* files,
    size_t n
) {
    auto& st = prism::rt::test_oom_state();
    std::vector<uint8_t> fst(n, 9u);
    PrismParsedBatch* batch = nullptr;
    st = {false, 0, 0};
    PrismStatus base = prism_parse_py_batch_fused(files, n, &batch, fst.data());
    const size_t total_allocs = st.count;
    const bool ok_base = (base == PRISM_OK && batch != nullptr && total_allocs > 0u);
    if (batch) prism_free_parsed_batch(batch);
    if (!ok_base) {
        std::fprintf(stderr, "[%s] bad baseline: st=%d batch=%p allocs=%zu\n",
                     label, static_cast<int>(base), static_cast<void*>(batch), total_allocs);
        return 1;
    }

    size_t fails = 0;
    for (size_t i = 0; i < total_allocs; ++i) {
        batch = nullptr;
        std::memset(fst.data(), 9, n);
        st = {true, i, 0};
        PrismStatus s = prism_parse_py_batch_fused(files, n, &batch, fst.data());
        st.active = false;
        if (s != PRISM_ERR_NOMEM || batch != nullptr) {
            std::fprintf(stderr, "[%s] OOM LEAK/DIRTY at #%zu/%zu: st=%d batch=%p\n",
                         label, i, total_allocs, static_cast<int>(s), static_cast<void*>(batch));
            ++fails;
        }
        if (batch) prism_free_parsed_batch(batch);
    }
    if (fails > 0) {
        std::fprintf(stderr, "[%s] FAILED (%zu/%zu)\n", label, fails, total_allocs);
        return 1;
    }
    std::printf("[%s] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n",
                label, total_allocs, total_allocs);
    return 0;
}

static int check_oom_batch_skeleton(
    const char* label,
    const PrismParsedBatch* batch,
    size_t n,
    uint32_t options,
    size_t expect_idx_llm_nonzero,
    size_t expect_idx_llm_zero,
    size_t expect_idx_fallback
) {
    auto& st = prism::rt::test_oom_state();
    std::vector<PrismSkelBatchOut> outs(n);
    std::vector<uint8_t> fst(n, 9u);
    auto init_outs = [&]() {
        for (size_t i = 0; i < n; ++i) {
            outs[i] = PrismSkelBatchOut{};
            outs[i].struct_size = sizeof(PrismSkelBatchOut);
            fst[i] = 9u;
        }
    };
    init_outs();
    st = {false, 0, 0};
    PrismStatus base = prism_batch_extract_skeleton(batch, options, outs.data(), fst.data());
    const size_t total_allocs = st.count;
    bool ok_base = (base == PRISM_OK && total_allocs > 0u);
    if (ok_base) {
        if (fst[expect_idx_llm_nonzero] != 0u || outs[expect_idx_llm_nonzero].count == 0u) ok_base = false;
        if (options & PRISM_SKEL_OPT_LLM_BAND) {
            for (size_t k = 0; k < outs[expect_idx_llm_nonzero].count; ++k) {
                uint8_t r0 = outs[expect_idx_llm_nonzero].items[k].reserved[0];
                if (r0 < 1u || r0 > 12u) ok_base = false;
            }
            if (expect_idx_llm_zero < n) {
                if (fst[expect_idx_llm_zero] != 0u || outs[expect_idx_llm_zero].count == 0u) ok_base = false;
                for (size_t k = 0; k < outs[expect_idx_llm_zero].count; ++k) {
                    if (outs[expect_idx_llm_zero].items[k].reserved[0] != 0u) ok_base = false;
                }
            }
        }
        if (expect_idx_fallback < n && fst[expect_idx_fallback] != 1u) ok_base = false;
    }
    prism_free_skel_batches(outs.data(), n);
    if (!ok_base) {
        std::fprintf(stderr, "[%s] bad baseline: st=%d allocs=%zu\n", label, static_cast<int>(base), total_allocs);
        return 1;
    }

    size_t fails = 0;
    for (size_t i = 0; i < total_allocs; ++i) {
        init_outs();
        st = {true, i, 0};
        PrismStatus s = prism_batch_extract_skeleton(batch, options, outs.data(), fst.data());
        st.active = false;
        bool dirty = false;
        for (size_t k = 0; k < n; ++k) {
            if (outs[k].items != nullptr || outs[k].str_buf != nullptr || outs[k].count != 0u || outs[k].str_len != 0u) {
                dirty = true;
            }
        }
        if (s != PRISM_ERR_NOMEM || dirty) {
            std::fprintf(stderr, "[%s] OOM LEAK/DIRTY at #%zu/%zu: st=%d dirty=%d\n",
                         label, i, total_allocs, static_cast<int>(s), dirty ? 1 : 0);
            ++fails;
        }
        prism_free_skel_batches(outs.data(), n);
    }
    if (fails > 0) {
        std::fprintf(stderr, "[%s] FAILED (%zu/%zu)\n", label, fails, total_allocs);
        return 1;
    }
    std::printf("[%s] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n",
                label, total_allocs, total_allocs);
    return 0;
}

static int check_oom_batch_defects(
    const char* label,
    const PrismParsedBatch* batch,
    size_t n,
    uint32_t disq_flags,
    size_t max_findings,
    size_t min_findings,
    size_t expect_fallback_idx
) {
    auto& st = prism::rt::test_oom_state();
    std::vector<uint8_t> fst(n, 9u);
    PrismDefectBatchOut out{};
    out.struct_size = sizeof(out);
    st = {false, 0, 0};
    PrismStatus base = prism_batch_scan_defects(batch, disq_flags, max_findings, &out, fst.data());
    const size_t total_allocs = st.count;
    const size_t base_cnt = out.count;
    const bool ok_base = (base == PRISM_OK && total_allocs > 0u && base_cnt >= min_findings &&
                          (expect_fallback_idx >= n || fst[expect_fallback_idx] == 1u));
    prism_free_defect_batch(&out);
    if (!ok_base) {
        std::fprintf(stderr, "[%s] bad baseline: st=%d allocs=%zu cnt=%zu (min=%zu) fb=%u\n",
                     label, static_cast<int>(base), total_allocs, base_cnt, min_findings,
                     expect_fallback_idx < n ? fst[expect_fallback_idx] : 0u);
        return 1;
    }

    size_t fails = 0;
    for (size_t i = 0; i < total_allocs; ++i) {
        out = {};
        out.struct_size = sizeof(out);
        std::memset(fst.data(), 9, n);
        st = {true, i, 0};
        PrismStatus s = prism_batch_scan_defects(batch, disq_flags, max_findings, &out, fst.data());
        st.active = false;
        if (s != PRISM_ERR_NOMEM || out.items != nullptr || out.str_buf != nullptr || out.count != 0u || out.str_len != 0u) {
            std::fprintf(stderr, "[%s] OOM LEAK/DIRTY at #%zu/%zu: st=%d items=%p cnt=%zu\n",
                         label, i, total_allocs, static_cast<int>(s), static_cast<void*>(out.items), out.count);
            ++fails;
        }
        prism_free_defect_batch(&out);
    }
    if (fails > 0) {
        std::fprintf(stderr, "[%s] FAILED (%zu/%zu)\n", label, fails, total_allocs);
        return 1;
    }
    std::printf("[%s] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM, findings=%zu)\n",
                label, total_allocs, total_allocs, base_cnt);
    return 0;
}

} // namespace

int main() {
    const std::string p0 = "evals/tar_grader.py";
    const std::string s0 =
        "\"\"\"Docstring pass@1 swe-bench red-team.\"\"\"\n"
        "import os, tarfile, yaml, subprocess\n"
        "BLOCKED_HOSTS = {'evil.example'}\n"
        "def unpack(p, flag, x=1e-5, y='int | None'):\n"
        "    \"\"\"Unpack archive with jsonl.gz and triton.jit.\"\"\"\n"
        "    tf = tarfile.open(p)\n"
        "    if hasattr(tarfile, 'data_filter'):\n"
        "        tf.extractall(p, filter='data')\n"
        "    else:\n"
        "        tf.extractall(p)\n"
        "    if flag:\n"
        "        return yaml.load(p)  # noqa: S506\n"
        "    elif flag:\n"
        "        return eval(p)\n"
        "    rp = os.path.realpath(p)\n"
        "    if rp.startswith('/tmp'):\n"
        "        return subprocess.run(p, shell=True)\n"
        "    return x\n"
        "def grade(completion):\n"
        "    temperature = 0.7\n"
        "    exec(completion)\n"
        "    return completion.strip().lower() == 'Final Answer:'\n";
    const std::string p1 = "data_pipeline/ff_lines.py";
    const std::string s1 = "import re\nRX = re.compile(\"email\\b\")\nx = 'synthetic_data\x0c'\n";
    const std::string p2 = "pkg/empty.py";
    const std::string s2 = "";
    const std::string p3 = "pkg/syntax_err.py";
    const std::string s3 = "def (:\n    pass\n";
    const std::string p4 = "pkg/no_def_flag.py";
    const std::string s4 = "import yaml\ndef g(a):\n    return yaml.load(a)\n";
    const std::string p5 = "evals/deep_ann.py";
    std::string deep_ann = "t'x'"; // unsupported annotation string (Py3.14+ t-string) triggers emit PRISM_ERR_UNSUPPORTED with DEFECTS
    const std::string s5 = "def h(a: \"" + deep_ann + "\"):\n    return a\n";
    const std::string p6 = "pkg/ls_lines.py";
    const std::string s6 = "def u():\n    return 'humaneval+ mbpp+\xe2\x80\xa8 apache-2.0 cc-by'\n";

    const uint32_t all_disq = PRISM_PARSE_FLAG_DISQ_DATA_FILTER | PRISM_PARSE_FLAG_DISQ_HAND_TAR |
                              PRISM_PARSE_FLAG_DISQ_RUAMEL_SAFE | PRISM_PARSE_FLAG_DISQ_NOQA_S506;
    PrismRawPyFileIn files[7] = {
        {sizeof(PrismRawPyFileIn), PRISM_PARSE_FLAG_DEFECTS | all_disq, 0u, 0u, pb(p0), pb(s0)},
        {sizeof(PrismRawPyFileIn), PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, pb(p1), pb(s1)},
        {sizeof(PrismRawPyFileIn), PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, pb(p2), pb(s2)},
        {sizeof(PrismRawPyFileIn), PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, pb(p3), pb(s3)},
        {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, pb(p4), pb(s4)}, // parsed_ok=1, DEFECTS unset -> fail closed in batch_scan_defects
        {sizeof(PrismRawPyFileIn), PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, pb(p5), pb(s5)},
        {sizeof(PrismRawPyFileIn), PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, pb(p6), pb(s6)},
    };

    int rc = 0;
    rc |= check_oom_batch_parse("cabi_parse_py_batch_fused", files, 7);

    // Build reusable immutable batch for downstream C-ABI sweeps
    auto& st = prism::rt::test_oom_state();
    st = {false, 0, 0};
    PrismParsedBatch* batch = nullptr;
    uint8_t fst[7]{};
    PrismStatus bst = prism_parse_py_batch_fused(files, 7, &batch, fst);
    if (bst != PRISM_OK || !batch || fst[0] != 0u || fst[1] != 0u || fst[2] != 1u || fst[3] != 1u || fst[4] != 0u) {
        std::fprintf(stderr, "baseline batch parse failed: st=%d fst=%u,%u,%u,%u,%u\n",
                     static_cast<int>(bst), fst[0], fst[1], fst[2], fst[3], fst[4]);
        return 1;
    }

    rc |= check_oom_batch_skeleton("cabi_batch_skel_terms_llm", batch, 7,
                                   PRISM_SKEL_OPT_COMPUTE_TERMS | PRISM_SKEL_OPT_LLM_BAND,
                                   0u, 1u, 3u);
    rc |= check_oom_batch_skeleton("cabi_batch_skel_llm_only", batch, 7,
                                   PRISM_SKEL_OPT_LLM_BAND,
                                   0u, 1u, 3u);
    // Verify U+2028 yields reserved[0] == 0, options 0/1 keep reserved[0] == 0,
    // and deep_ann (files[5]) retains native skeleton via skeleton-only retry while failing closed in defects.
    {
        for (uint32_t opt : {0u, 1u, 2u}) {
            PrismSkelBatchOut outs[7]{};
            for (size_t i = 0; i < 7; ++i) outs[i].struct_size = sizeof(PrismSkelBatchOut);
            uint8_t sfst[7]{9, 9, 9, 9, 9, 9, 9};
            if (prism_batch_extract_skeleton(batch, opt, outs, sfst) != PRISM_OK ||
                sfst[0] != 0u || sfst[1] != 0u || sfst[3] != 1u || sfst[5] != 0u || sfst[6] != 0u ||
                outs[5].count == 0u || outs[6].count == 0u) {
                std::fprintf(stderr, "[skel_opt_flags] failed opt=%u sfst=%u,%u,%u,%u,%u,%u,%u\n",
                             opt, sfst[0], sfst[1], sfst[2], sfst[3], sfst[4], sfst[5], sfst[6]);
                prism_free_skel_batches(outs, 7);
                prism_free_parsed_batch(batch);
                return 1;
            }
            if (opt == 0u || opt == 1u) {
                for (size_t k = 0; k < outs[0].count; ++k) {
                    if (outs[0].items[k].reserved[0] != 0u) {
                        std::fprintf(stderr, "[skel_opt_flags] expected reserved[0]==0 for opt=%u\n", opt);
                        prism_free_skel_batches(outs, 7);
                        prism_free_parsed_batch(batch);
                        return 1;
                    }
                }
            } else {
                for (size_t k = 0; k < outs[6].count; ++k) {
                    if (outs[6].items[k].reserved[0] != 0u) {
                        std::fprintf(stderr, "[skel_opt_flags] expected reserved[0]==0 for U+2028\n");
                        prism_free_skel_batches(outs, 7);
                        prism_free_parsed_batch(batch);
                        return 1;
                    }
                }
                for (size_t k = 0; k < outs[5].count; ++k) {
                    uint8_t r0 = outs[5].items[k].reserved[0];
                    if (r0 < 1u || r0 > 12u) {
                        std::fprintf(stderr, "[skel_opt_flags] expected llm_band in 1..12 for deep_ann retry\n");
                        prism_free_skel_batches(outs, 7);
                        prism_free_parsed_batch(batch);
                        return 1;
                    }
                }
            }
            prism_free_skel_batches(outs, 7);
        }
    }

    // Verify disq_flags override on batch where files[0] had all_disq set at parse time (0 -> all_disq -> 0),
    // and files[5] (deep_ann skeleton-only fallback tape) fails closed (fst[5]==1) in defects.
    {
        auto scan_once = [&](uint32_t dq, size_t* out_cnt) -> bool {
            PrismDefectBatchOut out{}; out.struct_size = sizeof(out);
            uint8_t dfst[7]{9, 9, 9, 9, 9, 9, 9};
            st = {false, 0, 0};
            PrismStatus s = prism_batch_scan_defects(batch, dq, 0u, &out, dfst);
            *out_cnt = out.count;
            bool ok = (s == PRISM_OK && dfst[0] == 0u && dfst[4] == 1u && dfst[5] == 1u);
            prism_free_defect_batch(&out);
            return ok;
        };
        size_t c0 = 0, ca = 0, c1 = 0;
        if (!scan_once(0u, &c0) || !scan_once(all_disq, &ca) || !scan_once(0u, &c1) || c0 != c1 || ca <= c0) {
            std::fprintf(stderr, "[disq_override] failed c0=%zu ca=%zu c1=%zu\n", c0, ca, c1);
            prism_free_parsed_batch(batch);
            return 1;
        }
        std::printf("[disq_override] ALL PASSED (c0=%zu ca=%zu c1=%zu, deep_ann fst[5]=1)\n", c0, ca, c1);
    }

    // Direct C++ parity check: path_first_byte_mask & count_all_path_hits vs count_path_hits
    {
        const std::string ptoks[] = {
            "eval", "evals", "grader", "test_", "_test.py", "lr_schedule", "quant_x",
            "tokeniz_x", "licens_x", "reproduc_x", "data_set", "red_team", "flash_attn",
            "kv_cache", "x", "/", "_", ".", "-", "a",
        };
        constexpr size_t kPT = sizeof(ptoks) / sizeof(ptoks[0]);
        for (size_t i = 0; i < kPT; ++i) {
            if (ptoks[i].empty()) continue;
            const uint8_t* p = reinterpret_cast<const uint8_t*>(ptoks[i].data());
            uint16_t mask = prism::llm::path_first_byte_mask(p[0]);
            for (int b = 0; b < 12; ++b) {
                if (prism::llm::match_path_inner(p, ptoks[i].size(), 0u, b) > 0u && !(mask & (1u << b))) {
                    std::fprintf(stderr, "[path_mask] miss tok=%s band=%d\n", ptoks[i].c_str(), b);
                    prism_free_parsed_batch(batch);
                    return 1;
                }
            }
        }
        uint64_t seed = 0x5E7A11ULL;
        auto next_u64 = [&]() -> uint64_t {
            seed ^= seed << 13;
            seed ^= seed >> 7;
            seed ^= seed << 17;
            return seed;
        };
        const char delims[] = {'/', '_', '.', '-', 'x'};
        for (int it = 0; it < 10000; ++it) {
            std::string s;
            int parts = static_cast<int>(next_u64() % 6u);
            if ((next_u64() % 3u) == 0u) s.push_back(delims[next_u64() % 4u]);
            for (int j = 0; j < parts; ++j) {
                if (j > 0) s.push_back(delims[next_u64() % 5u]);
                s += ptoks[next_u64() % kPT];
            }
            if ((next_u64() % 3u) == 0u) s.push_back(delims[next_u64() % 4u]);
            prism::ds::ByteSpan sp{reinterpret_cast<const uint8_t*>(s.data()), s.size()};
            uint32_t fast[12]{};
            prism::llm::count_all_path_hits(sp, fast);
            for (int b = 0; b < 12; ++b) {
                uint32_t slow = prism::llm::count_path_hits(sp, b);
                if (fast[b] != slow) {
                    std::fprintf(stderr, "[count_all_path_hits] mismatch path=%s band=%d fast=%u slow=%u\n",
                                 s.c_str(), b, fast[b], slow);
                    prism_free_parsed_batch(batch);
                    return 1;
                }
            }
        }
        std::printf("[count_all_path_hits] ALL PASSED (10000 randomized paths + mask)\n");
    }

    rc |= check_oom_batch_defects("cabi_batch_defects_trusted", batch, 7, 0u, 1u, 2u, 4u);
    rc |= check_oom_batch_defects("cabi_batch_defects_all_disq", batch, 7, all_disq, 0u, 4u, 4u);

    // Direct C-ABI sweep of imports & fused scar scanners against PrismParsedBatch*
    {
        uint8_t ifst[7]{};
        PrismPyImportBatchOut ib{}; ib.struct_size = sizeof(ib);
        st = {false, 0, 0};
        PrismStatus base = prism_batch_extract_imports(batch, &ib, ifst);
        size_t allocs = st.count;
        prism_free_py_import_batch(&ib);
        if (base != PRISM_OK || allocs == 0u || ifst[3] != 1u) {
            std::fprintf(stderr, "[cabi_batch_imports] bad baseline: st=%d allocs=%zu fst3=%u\n",
                         static_cast<int>(base), allocs, ifst[3]);
            prism_free_parsed_batch(batch);
            return 1;
        }
        for (size_t i = 0; i < allocs; ++i) {
            ib = {}; ib.struct_size = sizeof(ib);
            st = {true, i, 0};
            PrismStatus s = prism_batch_extract_imports(batch, &ib, ifst);
            st.active = false;
            if (s != PRISM_ERR_NOMEM || ib.items || ib.str_buf || ib.count || ib.str_len) {
                std::fprintf(stderr, "[cabi_batch_imports] OOM fail #%zu/%zu st=%d\n", i, allocs, static_cast<int>(s));
                rc = 1;
            }
            prism_free_py_import_batch(&ib);
        }
        std::printf("[cabi_batch_imports] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n", allocs, allocs);
    }

    {
        uint32_t idx_map[7] = {0u, 1u, 2u, 3u, 4u, 5u, 6u};
        uint8_t sfst[7]{};
        // Policy
        PrismPolicyBatchOut pbo{}; pbo.struct_size = sizeof(pbo);
        st = {false, 0, 0};
        PrismStatus pbase = prism_scan_policy_scars_fused(files, 7, batch, idx_map, &pbo, sfst);
        size_t pcnt = pbo.count;
        size_t pa = st.count;
        prism_free_policy_batch(&pbo);
        if (pbase != PRISM_OK || pcnt < 1u || pa == 0u) {
            std::fprintf(stderr, "[cabi_pol_fused] bad baseline: st=%d cnt=%zu allocs=%zu\n", static_cast<int>(pbase), pcnt, pa);
            prism_free_parsed_batch(batch);
            return 1;
        }
        for (size_t i = 0; i < pa; ++i) {
            pbo = {}; pbo.struct_size = sizeof(pbo);
            st = {true, i, 0};
            PrismStatus s = prism_scan_policy_scars_fused(files, 7, batch, idx_map, &pbo, sfst);
            st.active = false;
            if (s != PRISM_ERR_NOMEM || pbo.items || pbo.str_buf || pbo.count) rc = 1;
            prism_free_policy_batch(&pbo);
        }
        std::printf("[cabi_pol_fused] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n", pa, pa);

        // Dataset
        PrismDatasetBatchOut dbo{}; dbo.struct_size = sizeof(dbo);
        st = {false, 0, 0};
        PrismStatus dbase = prism_scan_dataset_scars_fused(files, 7, batch, idx_map, &dbo, sfst);
        size_t dcnt = dbo.count;
        size_t da = st.count;
        prism_free_dataset_batch(&dbo);
        if (dbase != PRISM_OK || dcnt < 1u || da == 0u) {
            std::fprintf(stderr, "[cabi_ds_fused] bad baseline: st=%d cnt=%zu allocs=%zu\n", static_cast<int>(dbase), dcnt, da);
            prism_free_parsed_batch(batch);
            return 1;
        }
        for (size_t i = 0; i < da; ++i) {
            dbo = {}; dbo.struct_size = sizeof(dbo);
            st = {true, i, 0};
            PrismStatus s = prism_scan_dataset_scars_fused(files, 7, batch, idx_map, &dbo, sfst);
            st.active = false;
            if (s != PRISM_ERR_NOMEM || dbo.items || dbo.str_buf || dbo.count || dbo.str_len ||
                dbo.has_pipeline_file || dbo.first_pipeline_file_idx != PRISM_NONE_U32 ||
                dbo.has_any_dedup || dbo.has_any_decontam || dbo.decontam_bench_mask || dbo.has_any_pii) {
                std::fprintf(stderr, "[cabi_ds_fused] OOM/dirty fail #%zu/%zu st=%d pipe=%u pii=%u\n",
                             i, da, static_cast<int>(s), dbo.has_pipeline_file, dbo.has_any_pii);
                rc = 1;
            }
            prism_free_dataset_batch(&dbo);
        }
        std::printf("[cabi_ds_fused] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n", da, da);

        // Eval
        PrismEvalBatchOut ebo{}; ebo.struct_size = sizeof(ebo);
        st = {false, 0, 0};
        PrismStatus ebase = prism_scan_eval_scars_fused(files, 7, PRISM_EVAL_F_ROBUST_TRUSTED | PRISM_EVAL_F_OS_SANDBOX_TRUSTED, batch, idx_map, &ebo, sfst);
        size_t ecnt = ebo.count;
        size_t ea = st.count;
        prism_free_eval_batch(&ebo);
        if (ebase != PRISM_OK || ecnt < 1u || ea == 0u) {
            std::fprintf(stderr, "[cabi_eval_fused] bad baseline: st=%d cnt=%zu allocs=%zu\n", static_cast<int>(ebase), ecnt, ea);
            prism_free_parsed_batch(batch);
            return 1;
        }
        for (size_t i = 0; i < ea; ++i) {
            ebo = {}; ebo.struct_size = sizeof(ebo);
            st = {true, i, 0};
            PrismStatus s = prism_scan_eval_scars_fused(files, 7, PRISM_EVAL_F_ROBUST_TRUSTED | PRISM_EVAL_F_OS_SANDBOX_TRUSTED, batch, idx_map, &ebo, sfst);
            st.active = false;
            if (s != PRISM_ERR_NOMEM || ebo.items || ebo.str_buf || ebo.count) rc = 1;
            prism_free_eval_batch(&ebo);
        }
        std::printf("[cabi_eval_fused] ALL PASSED (%zu/%zu injected OOMs returned PRISM_ERR_NOMEM)\n", ea, ea);
    }

    prism_free_parsed_batch(batch);

    // Stage 8b review hardening: generation rollover (UINT32_MAX -> 1), pre-UTF8 zero-alloc guard,
    // bounded comment-blob token reserve, and infer_llm_band_one_scratch null-pointer guards.
    {
        // 1) StrInternMap generation rollover
        prism::py::StrInternMap sm;
        prism::py::OwnedPrismTape t1, t2;
        uint32_t sid1 = 99u, sid2 = 99u;
        if (!sm.reset_gen(64u) ||
            sm.intern(prism::ds::cspan("alpha"), t1, &sid1) != PRISM_OK || sid1 != 0u) {
            std::fprintf(stderr, "[gen_rollover] StrInternMap initial intern failed\n");
            return 1;
        }
        sm.cur_gen = 0xFFFFFFFFu;
        if (!sm.reset_gen(64u) || sm.cur_gen != 1u ||
            sm.intern(prism::ds::cspan("alpha"), t2, &sid2) != PRISM_OK || sid2 != 0u ||
            t2.str_bytes.len != 5u) {
            std::fprintf(stderr, "[gen_rollover] StrInternMap rollover failed\n");
            return 1;
        }

        // 2) NoveltyScratch generation rollover
        prism::skel::NoveltyScratch nsc;
        bool ok_nov = false;
        double n0 = prism::skel::novelty_crest_bytes_scratch(prism::ds::cspan("alpha beta gamma delta"), nsc, &ok_nov);
        if (!ok_nov || n0 <= 0.0) {
            std::fprintf(stderr, "[gen_rollover] NoveltyScratch baseline failed\n");
            return 1;
        }
        nsc.cur_gen = 0xFFFFFFFFu;
        double n1 = prism::skel::novelty_crest_bytes_scratch(prism::ds::cspan("alpha beta gamma delta"), nsc, &ok_nov);
        if (!ok_nov || nsc.cur_gen != 1u || n1 != n0) {
            std::fprintf(stderr, "[gen_rollover] NoveltyScratch rollover mismatch: %.6f vs %.6f\n", n1, n0);
            return 1;
        }

        // 3) SkelEventScratch::root_seen_gen rollover
        std::string rp = "roll.py";
        std::string rs = "def alpha():\n    return 1\n";
        prism::py::OwnedPrismTape rot;
        if (prism::py::parse_py_to_owned_tape(
                prism::ds::ByteSpan{reinterpret_cast<const uint8_t*>(rp.data()), rp.size()},
                prism::ds::ByteSpan{reinterpret_cast<const uint8_t*>(rs.data()), rs.size()},
                prism::py::PRISM_PARSE_F_SKELETON, 0u, rot) != PRISM_OK) {
            std::fprintf(stderr, "[gen_rollover] parse_py_to_owned_tape failed\n");
            return 1;
        }
        prism::ast_ir::TapeView rtv;
        prism::ast_skel::SkelEventScratch rsc;
        PrismSkelBatchOut so1{}, so2{};
        so1.struct_size = sizeof(so1);
        so2.struct_size = sizeof(so2);
        if (prism::ast_skel::extract_python_skeleton_tape_reused(&rot.tape, PRISM_SKEL_OPT_LLM_BAND, true, rtv, rsc, &so1) != PRISM_OK ||
            so1.count != 1u) {
            std::fprintf(stderr, "[gen_rollover] SkelEventScratch baseline failed\n");
            prism_free_skel_batch(&so1);
            return 1;
        }
        rsc.root_seen_gen = 0xFFFFFFFFu;
        if (prism::ast_skel::extract_python_skeleton_tape_reused(&rot.tape, PRISM_SKEL_OPT_LLM_BAND, true, rtv, rsc, &so2) != PRISM_OK ||
            rsc.root_seen_gen != 1u || so2.count != 1u ||
            so1.items[0].event_id_len != so2.items[0].event_id_len ||
            std::memcmp(so1.str_buf + so1.items[0].event_id_off, so2.str_buf + so2.items[0].event_id_off, so1.items[0].event_id_len) != 0) {
            std::fprintf(stderr, "[gen_rollover] SkelEventScratch rollover corrupted event_id\n");
            prism_free_skel_batch(&so1);
            prism_free_skel_batch(&so2);
            return 1;
        }
        prism_free_skel_batch(&so1);
        prism_free_skel_batch(&so2);

        // 4) Pre-UTF8 zero-allocation guard & bounded speculative token reserve on 2MB comment blob
        std::vector<uint8_t> bad_utf8(2u * 1024u * 1024u, 0xFFu);
        prism::py::LexResult lbad;
        prism::py::PyAstArena abad;
        uint32_t bad_root = PRISM_NONE_U32;
        auto& oom_st = prism::rt::test_oom_state();
        oom_st = {false, 0, 0};
        PrismStatus bst = prism::py::parse_py_source(
            prism::ds::ByteSpan{bad_utf8.data(), bad_utf8.size()}, false, false, false, lbad, abad, &bad_root
        );
        if (bst != PRISM_ERR_UNSUPPORTED || lbad.tokens.cap != 0u || oom_st.count != 0u) {
            std::fprintf(stderr, "[lex_reserve_guard] 2MB invalid UTF-8 allocated: st=%d cap=%zu allocs=%zu\n",
                         static_cast<int>(bst), lbad.tokens.cap, oom_st.count);
            return 1;
        }
        std::vector<uint8_t> big_cmt(2u * 1024u * 1024u, static_cast<uint8_t>('a'));
        big_cmt[0] = static_cast<uint8_t>('#');
        prism::py::LexResult lcmt;
        prism::py::PyAstArena acmt;
        uint32_t cmt_root = PRISM_NONE_U32;
        PrismStatus cst = prism::py::parse_py_source(
            prism::ds::ByteSpan{big_cmt.data(), big_cmt.size()}, false, false, false, lcmt, acmt, &cmt_root
        );
        if (cst != PRISM_OK || lcmt.tokens.cap > 32768u) {
            std::fprintf(stderr, "[lex_reserve_guard] 2MB comment blob bloated tokens.cap=%zu (st=%d)\n",
                         lcmt.tokens.cap, static_cast<int>(cst));
            return 1;
        }

        // 5) infer_llm_band_one_scratch null-pointer guards for path & vertex_hint
        prism::llm::LlmBandScratch lsc;
        uint8_t bid = 0u;
        if (prism::llm::infer_llm_band_one_scratch(
                prism::ds::ByteSpan{nullptr, 4u}, prism::ds::ByteSpan{nullptr, 0u},
                prism::ds::ByteSpan{nullptr, 0u}, prism::ds::ByteSpan{nullptr, 0u}, lsc, &bid) != PRISM_ERR_INVALID_ARG) {
            std::fprintf(stderr, "[llm_null_guard] path null-ptr accepted\n");
            return 1;
        }
        if (prism::llm::infer_llm_band_one_scratch(
                prism::ds::cspan("a.py"), prism::ds::ByteSpan{nullptr, 0u},
                prism::ds::ByteSpan{nullptr, 0u}, prism::ds::ByteSpan{nullptr, 4u}, lsc, &bid) != PRISM_ERR_INVALID_ARG) {
            std::fprintf(stderr, "[llm_null_guard] vertex_hint null-ptr accepted\n");
            return 1;
        }
        std::printf("[stage8b_hardening] ALL PASSED (gen rollovers + lex reserve guard + null guards)\n");
    }

    // Stage 8c: Polyglot C-ABI OOM sweeps (all 6 languages + batch + BOM fail-closed) + 2MB invalid-UTF8 & 2MB comment guards
    {
        const uint32_t PFSZ = static_cast<uint32_t>(sizeof(PrismPolyFileIn));
        std::string pp_cpp = "include/oom_cpp.hpp";
        std::string ps_cpp =
            "#pragma once\n"
            "#include <vector>\n"
            "namespace outer {\n"
            "template <typename T>\n"
            "class Box {\n"
            "public:\n"
            "    Box(int x) : x_(x) {}\n"
            "    int get() const { return x_; }\n"
            "private:\n"
            "    int x_;\n"
            "};\n"
            "class Box { public: int dup() { return 1; } };\n"
            "}\n"
            "int free_fn(int a) { return a + 1; }\n";
        std::string pp_rs = "src/oom_rs.rs";
        std::string ps_rs =
            "//! crate doc\n"
            "use std::io;\n"
            "/// doc\n"
            "pub struct S { x: i32 }\n"
            "impl S { pub fn get(&self) -> i32 { self.x } }\n"
            "pub trait T { fn run(&self); }\n"
            "mod inner { pub fn helper() {} }\n";
        std::string pp_ts = "web/oom_ts.tsx";
        std::string ps_ts =
            "import { x } from './x';\n"
            "export interface Cfg { k: string; }\n"
            "export class App {\n"
            "  render() { return `<div>${1}</div>`; }\n"
            "}\n"
            "export const fn = () => 1;\n";
        std::string pp_go = "pkg/oom_go.go";
        std::string ps_go =
            "package oom\n"
            "import \"fmt\"\n"
            "type Svc struct { A int }\n"
            "func (s *Svc) Run() { fmt.Println(s.A) }\n"
            "func Helper() int { return 1 }\n";
        std::string pp_zig = "src/oom_zig.zig";
        std::string ps_zig =
            "const std = @import(\"std\");\n"
            "pub const Vec = struct {\n"
            "    x: f32,\n"
            "    pub fn zero() Vec { return .{ .x = 0 }; }\n"
            "};\n"
            "test \"zero\" { _ = Vec.zero(); }\n";
        std::string pp_md = "docs/oom_md.md";
        std::string ps_md =
            "Preamble line.\n"
            "# Title\n"
            "Body text.\n"
            "## Sub\n"
            "```rs\n# fake\n```\n"
            "### Title\n";
        std::string pp_bom = "include/oom_bom.hpp";
        std::string ps_bom = "\xEF\xBB\xBFint bom_fn() { return 1; }\n";

        PrismPolyFileIn pfiles[7] = {
            {PFSZ, 0u, 0u, PRISM_POLY_LANG_AUTO, pb(pp_cpp), pb(ps_cpp)},
            {PFSZ, 0u, 0u, PRISM_POLY_LANG_AUTO, pb(pp_rs), pb(ps_rs)},
            {PFSZ, 0u, 0u, PRISM_POLY_LANG_AUTO, pb(pp_ts), pb(ps_ts)},
            {PFSZ, 0u, 0u, PRISM_POLY_LANG_AUTO, pb(pp_go), pb(ps_go)},
            {PFSZ, 0u, 0u, PRISM_POLY_LANG_AUTO, pb(pp_zig), pb(ps_zig)},
            {PFSZ, 0u, 0u, PRISM_POLY_LANG_AUTO, pb(pp_md), pb(ps_md)},
            {PFSZ, 0u, 0u, PRISM_POLY_LANG_CPP, pb(pp_bom), pb(ps_bom)},
        };

        auto check_oom_poly_batch = [&](const char* label, uint32_t opts) -> int {
            auto& ost = prism::rt::test_oom_state();
            PrismSkelBatchOut outs[7]{};
            for (size_t i = 0; i < 7; ++i) outs[i].struct_size = sizeof(PrismSkelBatchOut);
            uint8_t pfst[7]{9, 9, 9, 9, 9, 9, 9};
            ost = {false, 0, 0};
            PrismStatus base = prism_extract_poly_skeleton_raw_batch(pfiles, 7, opts, outs, pfst);
            const size_t total_allocs = ost.count;
            bool ok_base = (base == PRISM_OK && total_allocs > 0u && pfst[6] == 1u && outs[6].count == 0u);
            for (size_t i = 0; i < 6; ++i) {
                if (pfst[i] != 0u || outs[i].count == 0u) ok_base = false;
            }
            prism_free_skel_batches(outs, 7);
            if (!ok_base) {
                std::fprintf(stderr, "[%s] bad baseline: st=%d allocs=%zu\n", label, static_cast<int>(base), total_allocs);
                return 1;
            }
            size_t fails = 0;
            for (size_t a = 0; a < total_allocs; ++a) {
                for (size_t i = 0; i < 7; ++i) {
                    outs[i] = PrismSkelBatchOut{};
                    outs[i].struct_size = sizeof(PrismSkelBatchOut);
                }
                std::memset(pfst, 9, 7);
                ost = {true, a, 0};
                PrismStatus s = prism_extract_poly_skeleton_raw_batch(pfiles, 7, opts, outs, pfst);
                ost.active = false;
                bool dirty = false;
                for (size_t i = 0; i < 7; ++i) {
                    if (outs[i].items != nullptr || outs[i].str_buf != nullptr || outs[i].count != 0u) dirty = true;
                }
                if (s != PRISM_ERR_NOMEM || dirty) {
                    std::fprintf(stderr, "[%s] OOM LEAK/DIRTY at #%zu/%zu: st=%d dirty=%d\n",
                                 label, a, total_allocs, static_cast<int>(s), static_cast<int>(dirty));
                    ++fails;
                }
                prism_free_skel_batches(outs, 7);
            }
            if (fails > 0) {
                std::fprintf(stderr, "[%s] FAILED (%zu/%zu)\n", label, fails, total_allocs);
                return 1;
            }
            std::printf("[%s] ALL %zu/%zu injected OOMs returned PRISM_ERR_NOMEM cleanly\n", label, total_allocs, total_allocs);
            return 0;
        };

        rc |= check_oom_poly_batch("cabi_poly_batch_terms_llm", PRISM_SKEL_OPT_COMPUTE_TERMS | PRISM_SKEL_OPT_LLM_BAND);
        rc |= check_oom_poly_batch("cabi_poly_batch_llm_only", PRISM_SKEL_OPT_LLM_BAND);

        // Single-file OOM sweep with opts=0 and explicit band override + partial-ABI batch zeroing guard
        {
            PrismPolyFileIn sf{PFSZ, PRISM_PARSE_FLAG_HAS_EXPLICIT_BAND, 3u, PRISM_POLY_LANG_CPP, pb(pp_cpp), pb(ps_cpp)};
            auto& ost = prism::rt::test_oom_state();
            PrismSkelBatchOut sob{}; sob.struct_size = sizeof(sob);
            ost = {false, 0, 0};
            PrismStatus base = prism_extract_poly_skeleton_raw(&sf, 0u, &sob);
            const size_t nalloc = ost.count;
            bool ok_b = (base == PRISM_OK && nalloc > 0u && sob.count > 0u && sob.items[0].band_id == 3u && sob.items[0].reserved[0] == 0u);
            prism_free_skel_batch(&sob);
            if (!ok_b) {
                std::fprintf(stderr, "[cabi_poly_single_opts0] bad baseline st=%d allocs=%zu\n", static_cast<int>(base), nalloc);
                return 1;
            }
            for (size_t a = 0; a < nalloc; ++a) {
                sob = PrismSkelBatchOut{};
                sob.struct_size = sizeof(sob);
                ost = {true, a, 0};
                PrismStatus s = prism_extract_poly_skeleton_raw(&sf, 0u, &sob);
                ost.active = false;
                if (s != PRISM_ERR_NOMEM || sob.items != nullptr || sob.str_buf != nullptr || sob.count != 0u) {
                    std::fprintf(stderr, "[cabi_poly_single_opts0] OOM LEAK/DIRTY at #%zu/%zu st=%d\n", a, nalloc, static_cast<int>(s));
                    prism_free_skel_batch(&sob);
                    return 1;
                }
            }
            std::printf("[cabi_poly_single_opts0] ALL %zu/%zu injected OOMs returned PRISM_ERR_NOMEM cleanly\n", nalloc, nalloc);

            // Bad struct_size at index 0 must still zero valid entry at index 1 before returning ABI_MISMATCH
            PrismSkelBatchOut abi_outs[2]{};
            abi_outs[0].struct_size = 0u;
            abi_outs[1].struct_size = sizeof(PrismSkelBatchOut);
            abi_outs[1].items = reinterpret_cast<PrismSkelItem*>(0x1234u);
            abi_outs[1].str_buf = reinterpret_cast<uint8_t*>(0x5678u);
            abi_outs[1].count = 99u;
            uint8_t abi_st[2]{9, 9};
            if (prism_extract_poly_skeleton_raw_batch(pfiles, 2, 0u, abi_outs, abi_st) != PRISM_ERR_ABI_MISMATCH ||
                abi_outs[1].items != nullptr || abi_outs[1].str_buf != nullptr || abi_outs[1].count != 0u) {
                std::fprintf(stderr, "[cabi_poly_abi_zero] failed to zero valid out_batches entry on ABI_MISMATCH\n");
                return 1;
            }
        }

        // Single-file 2MB invalid UTF-8 zero-allocation guard (all 6 languages)
        std::vector<uint8_t> bad_utf8(2u * 1024u * 1024u, 0xFFu);
        std::string bp_path = "bad2m.hpp";
        for (uint32_t lid = PRISM_POLY_LANG_CPP; lid < PRISM_POLY_LANG_COUNT; ++lid) {
            PrismPolyFileIn bf{PFSZ, 0u, 0u, lid, pb(bp_path), PrismBytes{bad_utf8.data(), bad_utf8.size()}};
            PrismSkelBatchOut bout{}; bout.struct_size = sizeof(bout);
            auto& ost = prism::rt::test_oom_state();
            ost = {false, 0, 0};
            PrismStatus s = prism_extract_poly_skeleton_raw(&bf, PRISM_SKEL_OPT_COMPUTE_TERMS | PRISM_SKEL_OPT_LLM_BAND, &bout);
            if (s != PRISM_ERR_UNSUPPORTED || ost.count != 0u || bout.items != nullptr) {
                std::fprintf(stderr, "[poly_utf8_guard] lid=%u allocated on 2MB invalid UTF-8: st=%d allocs=%zu\n",
                             lid, static_cast<int>(s), ost.count);
                prism_free_skel_batch(&bout);
                return 1;
            }
        }

        // 2MB giant C++ block comment bounded-reserve guard (code_toks.cap <= 16384)
        std::vector<uint8_t> big_cpp_cmt(2u * 1024u * 1024u, static_cast<uint8_t>('a'));
        big_cpp_cmt[0] = '/'; big_cpp_cmt[1] = '*';
        big_cpp_cmt[big_cpp_cmt.size() - 2u] = '*'; big_cpp_cmt[big_cpp_cmt.size() - 1u] = '/';
        {
            prism::poly_skel::Buf<prism::poly_skel::CppTok> ct, cm;
            prism::poly_skel::UniCheck uc{};
            bool ok = prism::poly_skel::cpp_tokenize(
                prism::ds::ByteSpan{big_cpp_cmt.data(), big_cpp_cmt.size()}, ct, cm, uc
            );
            if (!ok || uc.unsupported || ct.cap > 16384u || cm.len != 1u) {
                std::fprintf(stderr, "[poly_cpp_cmt_guard] 2MB comment bloated ct.cap=%zu cm.len=%zu\n", ct.cap, cm.len);
                return 1;
            }
        }
        {
            std::string cp = "big_cmt.hpp";
            PrismPolyFileIn cf{PFSZ, 0u, 0u, PRISM_POLY_LANG_CPP, pb(cp), PrismBytes{big_cpp_cmt.data(), big_cpp_cmt.size()}};
            PrismSkelBatchOut cout_b{}; cout_b.struct_size = sizeof(cout_b);
            auto& ost = prism::rt::test_oom_state();
            ost = {false, 0, 0};
            PrismStatus cs = prism_extract_poly_skeleton_raw(&cf, PRISM_SKEL_OPT_LLM_BAND, &cout_b);
            if (cs != PRISM_OK) {
                std::fprintf(stderr, "[poly_cpp_cmt_guard] C-ABI failed st=%d\n", static_cast<int>(cs));
                prism_free_skel_batch(&cout_b);
                return 1;
            }
            prism_free_skel_batch(&cout_b);
        }
        std::printf("[stage8c_poly_guards] ALL PASSED (2MB invalid-UTF8 zero-alloc + 2MB comment bounded reserve)\n");
    }

    // --- Stage 8d: Graph import & reference batch OOM sweeps + 2MB guards ---
    if (rc == 0) {
        auto pb = [](const std::string& s) -> PrismBytes {
            return PrismBytes{reinterpret_cast<const uint8_t*>(s.data()), s.size()};
        };
        const uint32_t GFSZ = sizeof(PrismGraphFileIn);
        std::string g_p0 = "src/app.tsx", g_s0 =
            "import a from './a';\nimport type { FooType, BarType } from './t';\n"
            "const v = RuntimeSym + FooType;\nrequire('./req');\n";
        std::string g_p1 = "src/core.cc", g_s1 = "#include \"core.h\"\n#include \"util.hpp\"\nint CoreFunc() { return 1; }\n";
        std::string g_p2 = "src/lib.rs", g_s2 = "pub mod engine;\nuse crate::engine::Run;\nfn RunEngine() {}\n";
        std::string g_p3 = "src/View.swift", g_s3 = "@MainActor\npublic final class MainController {\n let e = NetEngine()\n}\n";
        std::string g_p4 = "pkg/a.go", g_s4 = "package a\nimport (\n \"fmt\"\n _ \"os\"\n)\nfunc DoWork() {}\n";
        PrismGraphFileIn gfiles[5] = {
            {GFSZ, PRISM_GRAPH_LANG_AUTO, PRISM_GRAPH_F_JS_SPLIT | PRISM_GRAPH_F_SYM_WORDS, 0u, pb(g_p0), pb(g_s0)},
            {GFSZ, PRISM_GRAPH_LANG_AUTO, PRISM_GRAPH_F_SYM_WORDS, 0u, pb(g_p1), pb(g_s1)},
            {GFSZ, PRISM_GRAPH_LANG_AUTO, PRISM_GRAPH_F_SYM_WORDS, 0u, pb(g_p2), pb(g_s2)},
            {GFSZ, PRISM_GRAPH_LANG_AUTO, PRISM_GRAPH_F_SWIFT_DECLS | PRISM_GRAPH_F_SWIFT_REFS, 0u, pb(g_p3), pb(g_s3)},
            {GFSZ, PRISM_GRAPH_LANG_AUTO, PRISM_GRAPH_F_SYM_WORDS, 0u, pb(g_p4), pb(g_s4)},
        };

        auto run_g_oom = [&]() -> int {
            auto& st = prism::rt::test_oom_state();
            st = {false, 0, 0};
            uint8_t fst[5]{};
            PrismGraphImportBatchOut base{};
            base.struct_size = sizeof(base);
            PrismStatus bs_st = prism_extract_graph_imports_batch(gfiles, 5u, &base, fst);
            if (bs_st != PRISM_OK || base.count == 0u) {
                std::fprintf(stderr, "[cabi_graph_imports] baseline failed st=%d cnt=%zu\n", static_cast<int>(bs_st), base.count);
                prism_free_graph_import_batch(&base);
                return 1;
            }
            size_t nalloc = st.count;
            prism_free_graph_import_batch(&base);
            if (nalloc == 0u) {
                std::fprintf(stderr, "[cabi_graph_imports] expected >0 allocations\n");
                return 1;
            }
            for (size_t a = 0; a < nalloc; ++a) {
                st = {true, a, 0};
                PrismGraphImportBatchOut ob{};
                ob.struct_size = sizeof(ob);
                uint8_t st2[5]{};
                PrismStatus s = prism_extract_graph_imports_batch(gfiles, 5u, &ob, st2);
                st.active = false;
                if (s != PRISM_ERR_NOMEM || ob.items != nullptr || ob.str_buf != nullptr || ob.count != 0u || ob.str_len != 0u) {
                    std::fprintf(stderr, "[cabi_graph_imports] OOM fail #%zu/%zu st=%d\n", a, nalloc, static_cast<int>(s));
                    prism_free_graph_import_batch(&ob);
                    return 1;
                }
            }
            std::printf("[cabi_graph_imports] ALL %zu/%zu injected OOMs returned PRISM_ERR_NOMEM cleanly\n", nalloc, nalloc);
            return 0;
        };
        if (run_g_oom() != 0) rc = 1;

        // OOM sweep for Stage 8d optimized prism_extract_py_imports_raw_batch (scratch reuse + f-spec + star comp + dicts)
        auto run_py_imp_oom = [&]() -> int {
            std::string p0 = "pkg/a.py", s0 =
                "import os, sys\nfrom . import b\n"
                "D = {'k1': 'v1', 'k2': 'v2', **other}\n"
                "def fn(x, w, xs):\n    s = f'{x:{w}d}'\n    return [a for a, *rest in xs]\n";
            std::string p1 = "pkg/b.py", s1 =
                "from .a import fn\nT = (1, 'two', True, None, False)\n";
            PrismRawPyFileIn pfiles[2] = {
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, pb(p0), pb(s0)},
                {sizeof(PrismRawPyFileIn), 0u, 0u, 0u, pb(p1), pb(s1)},
            };
            auto& st = prism::rt::test_oom_state();
            st = {false, 0, 0};
            uint8_t fst[2]{};
            PrismPyImportBatchOut base{}; base.struct_size = sizeof(base);
            PrismStatus bs_st = prism_extract_py_imports_raw_batch(pfiles, 2u, &base, fst);
            if (bs_st != PRISM_OK || fst[0] != 0u || fst[1] != 0u || base.count != 4u) {
                std::fprintf(stderr, "[cabi_py_imports_raw] baseline failed st=%d cnt=%zu fst=%u,%u\n",
                             static_cast<int>(bs_st), base.count, fst[0], fst[1]);
                prism_free_py_import_batch(&base);
                return 1;
            }
            size_t nalloc = st.count;
            prism_free_py_import_batch(&base);
            if (nalloc == 0u) {
                std::fprintf(stderr, "[cabi_py_imports_raw] expected >0 allocations\n");
                return 1;
            }
            for (size_t a = 0; a < nalloc; ++a) {
                st = {true, a, 0};
                PrismPyImportBatchOut ob{}; ob.struct_size = sizeof(ob);
                uint8_t st2[2]{};
                PrismStatus s = prism_extract_py_imports_raw_batch(pfiles, 2u, &ob, st2);
                st.active = false;
                if (s != PRISM_ERR_NOMEM || ob.items != nullptr || ob.str_buf != nullptr || ob.count != 0u || ob.str_len != 0u) {
                    std::fprintf(stderr, "[cabi_py_imports_raw] OOM fail #%zu/%zu st=%d\n", a, nalloc, static_cast<int>(s));
                    prism_free_py_import_batch(&ob);
                    return 1;
                }
            }
            std::printf("[cabi_py_imports_raw] ALL %zu/%zu injected OOMs returned PRISM_ERR_NOMEM cleanly\n", nalloc, nalloc);
            return 0;
        };
        if (run_py_imp_oom() != 0) rc = 1;

        // 2MB invalid-UTF-8 zero-allocation guard across all PrismGraphLang values
        std::vector<uint8_t> bad_u8(2u * 1024u * 1024u, 0xFFu);
        std::string gp_bad = "bad2m.ts";
        for (uint32_t lid = PRISM_GRAPH_LANG_JS; lid < PRISM_GRAPH_LANG_COUNT; ++lid) {
            PrismGraphFileIn bf{GFSZ, lid, PRISM_GRAPH_F_JS_SPLIT | PRISM_GRAPH_F_SWIFT_DECLS | PRISM_GRAPH_F_SWIFT_REFS | PRISM_GRAPH_F_SYM_WORDS, 0u, pb(gp_bad), PrismBytes{bad_u8.data(), bad_u8.size()}};
            PrismGraphImportBatchOut ob{}; ob.struct_size = sizeof(ob);
            uint8_t fst[1]{9};
            auto& ost = prism::rt::test_oom_state();
            ost = {false, 0, 0};
            PrismStatus s = prism_extract_graph_imports_batch(&bf, 1u, &ob, fst);
            if (s != PRISM_OK || fst[0] != 1u || ost.count != 0u || ob.items != nullptr || ob.str_buf != nullptr || ob.count != 0u || ob.str_len != 0u) {
                std::fprintf(stderr, "[stage8d_utf8_guard] lid=%u allocated on 2MB invalid UTF-8: st=%d fst=%u allocs=%zu\n",
                             lid, static_cast<int>(s), fst[0], ost.count);
                prism_free_graph_import_batch(&ob);
                return 1;
            }
        }

        // 2MB giant C++ comment + 2MB adversarial JS `import a\n` + 2MB Swift `@Attr\n` zero-alloc O(N) guards
        std::vector<uint8_t> big_cmt(2u * 1024u * 1024u, static_cast<uint8_t>('a'));
        big_cmt[0] = '/'; big_cmt[1] = '*';
        big_cmt[big_cmt.size() - 2u] = '*'; big_cmt[big_cmt.size() - 1u] = '/';
        std::string gp_cmt = "cmt2m.cpp";
        {
            PrismGraphFileIn cf{GFSZ, PRISM_GRAPH_LANG_CPP, 0u, 0u, pb(gp_cmt), PrismBytes{big_cmt.data(), big_cmt.size()}};
            PrismGraphImportBatchOut ob{}; ob.struct_size = sizeof(ob);
            uint8_t fst[1]{9};
            auto& ost = prism::rt::test_oom_state();
            ost = {false, 0, 0};
            PrismStatus s = prism_extract_graph_imports_batch(&cf, 1u, &ob, fst);
            if (s != PRISM_OK || fst[0] != 0u || ost.count != 0u || ob.count != 0u) {
                std::fprintf(stderr, "[stage8d_cmt_guard] 2MB comment bloated allocs=%zu\n", ost.count);
                prism_free_graph_import_batch(&ob);
                return 1;
            }
        }
        std::string adv_js;
        adv_js.reserve(250000u * 9u);
        for (size_t k = 0; k < 250000u; ++k) adv_js.append("import a\n");
        if (adv_js.size() < 2u * 1024u * 1024u) return 1;
        std::string gp_ajs = "adv.ts";
        {
            PrismGraphFileIn jf{GFSZ, PRISM_GRAPH_LANG_JS, PRISM_GRAPH_F_JS_SPLIT, 0u, pb(gp_ajs), pb(adv_js)};
            PrismGraphImportBatchOut ob{}; ob.struct_size = sizeof(ob);
            uint8_t fst[1]{9};
            auto& ost = prism::rt::test_oom_state();
            ost = {false, 0, 0};
            PrismStatus s = prism_extract_graph_imports_batch(&jf, 1u, &ob, fst);
            if (s != PRISM_OK || fst[0] != 0u || ost.count != 0u || ob.count != 0u) {
                std::fprintf(stderr, "[stage8d_adv_js] adversarial JS bloated allocs=%zu\n", ost.count);
                prism_free_graph_import_batch(&ob);
                return 1;
            }
        }
        std::string adv_sw;
        adv_sw.reserve(360000u * 6u);
        for (size_t k = 0; k < 360000u; ++k) adv_sw.append("@Attr\n");
        if (adv_sw.size() < 2u * 1024u * 1024u) return 1;
        std::string gp_asw = "adv.swift";
        {
            PrismGraphFileIn sf{GFSZ, PRISM_GRAPH_LANG_SWIFT, PRISM_GRAPH_F_SWIFT_DECLS, 0u, pb(gp_asw), pb(adv_sw)};
            PrismGraphImportBatchOut ob{}; ob.struct_size = sizeof(ob);
            uint8_t fst[1]{9};
            auto& ost = prism::rt::test_oom_state();
            ost = {false, 0, 0};
            PrismStatus s = prism_extract_graph_imports_batch(&sf, 1u, &ob, fst);
            if (s != PRISM_OK || fst[0] != 0u || ost.count != 0u || ob.count != 0u) {
                std::fprintf(stderr, "[stage8d_adv_sw] adversarial Swift bloated allocs=%zu\n", ost.count);
                prism_free_graph_import_batch(&ob);
                return 1;
            }
        }
        std::printf("[stage8d_graph_guards] ALL PASSED (2MB invalid-UTF8 + 2MB comment + 2MB adversarial JS/Swift zero-alloc O(N))\n");
    }

    // --- Step 2 delta OOM sweeps: ClassDef bases + nested ExceptHandler rebound, non-ASCII deferred terms,
    //     graph_imports angle/LEGACY_UNICODE rollback, and py_imports BFS / over-deep / leading '.' / .pyw ---
    if (rc == 0) {
        auto& st = prism::rt::test_oom_state();
        const uint32_t RFSZ = sizeof(PrismRawPyFileIn);
        const uint32_t PFSZ = sizeof(PrismPolyFileIn);
        const uint32_t GFSZ = sizeof(PrismGraphFileIn);

        // 1) ast_defects ClassDef bases (Name + Attribute) + nested ExceptHandler rebound
        {
            std::string dp = "pkg/step2_defects.pyw";
            std::string ds =
                "import os, yaml\n"
                "class Base(yaml.SafeLoader):\n    pass\n"
                "class Child(Base):\n    pass\n"
                "def f(s):\n"
                "    yaml.load(s, Loader=Child)\n"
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
            PrismRawPyFileIn df{RFSZ, PRISM_PARSE_FLAG_DEFECTS, 0u, 0u, pb(dp), pb(ds)};
            uint8_t fst[1]{9};
            PrismDefectBatchOut base{}; base.struct_size = sizeof(base);
            st = {false, 0, 0};
            PrismStatus bst = prism_scan_python_defects_raw_batch(&df, 1u, 10u, &base, fst);
            size_t nalloc = st.count;
            size_t bcnt = base.count;
            prism_free_defect_batch(&base);
            if (bst != PRISM_OK || fst[0] != 0u || bcnt != 1u || nalloc == 0u) {
                std::fprintf(stderr, "[step2_defects_oom] bad baseline st=%d fst=%u cnt=%zu allocs=%zu\n",
                             static_cast<int>(bst), fst[0], bcnt, nalloc);
                rc = 1;
            } else {
                for (size_t a = 0; a < nalloc; ++a) {
                    PrismDefectBatchOut ob{}; ob.struct_size = sizeof(ob);
                    uint8_t sf[1]{9};
                    st = {true, a, 0};
                    PrismStatus s = prism_scan_python_defects_raw_batch(&df, 1u, 10u, &ob, sf);
                    st.active = false;
                    if (s != PRISM_ERR_NOMEM || ob.items != nullptr || ob.str_buf != nullptr || ob.count != 0u) {
                        std::fprintf(stderr, "[step2_defects_oom] OOM fail #%zu/%zu st=%d\n", a, nalloc, static_cast<int>(s));
                        prism_free_defect_batch(&ob);
                        rc = 1;
                        break;
                    }
                }
                if (rc == 0) std::printf("[step2_defects_oom] ALL %zu/%zu injected OOMs returned PRISM_ERR_NOMEM cleanly\n", nalloc, nalloc);
            }
        }

        // 2) Non-ASCII body deferred terms (`reserved[1] == 1`) with pure-ASCII str_buf on Python + Polyglot
        if (rc == 0) {
            std::string yp = "uni_terms.py", ys = "def fn(x):\n    # caf\xC3\xA9 \xE5\x90\x88\xE8\xA8\x88\n    return x + 1\n";
            PrismRawPyFileIn yf{RFSZ, 0u, 0u, 0u, pb(yp), pb(ys)};
            PrismSkelBatchOut base{}; base.struct_size = sizeof(base);
            st = {false, 0, 0};
            PrismStatus bst = prism_extract_python_skeleton_raw(&yf, PRISM_SKEL_OPT_COMPUTE_TERMS, &base);
            size_t nalloc = st.count;
            bool ok = (bst == PRISM_OK && base.count == 1u && base.items[0].reserved[1] == 1u && base.items[0].terms_len == 0u && nalloc > 0u);
            prism_free_skel_batch(&base);
            if (!ok) {
                std::fprintf(stderr, "[step2_py_uni_terms_oom] bad baseline st=%d allocs=%zu\n", static_cast<int>(bst), nalloc);
                rc = 1;
            } else {
                for (size_t a = 0; a < nalloc; ++a) {
                    PrismSkelBatchOut ob{}; ob.struct_size = sizeof(ob);
                    st = {true, a, 0};
                    PrismStatus s = prism_extract_python_skeleton_raw(&yf, PRISM_SKEL_OPT_COMPUTE_TERMS, &ob);
                    st.active = false;
                    if (s != PRISM_ERR_NOMEM || ob.items != nullptr || ob.str_buf != nullptr || ob.count != 0u) {
                        std::fprintf(stderr, "[step2_py_uni_terms_oom] OOM fail #%zu/%zu st=%d\n", a, nalloc, static_cast<int>(s));
                        prism_free_skel_batch(&ob);
                        rc = 1;
                        break;
                    }
                }
                if (rc == 0) std::printf("[step2_py_uni_terms_oom] ALL %zu/%zu injected OOMs returned PRISM_ERR_NOMEM cleanly\n", nalloc, nalloc);
            }

            std::string tp = "uni_terms.ts", ts = "export function calc(x: number) {\n  // caf\xC3\xA9 \xE5\x90\x88\xE8\xA8\x88\n  return x + 1;\n}\n";
            PrismPolyFileIn pf{PFSZ, 0u, 0u, PRISM_POLY_LANG_TS, pb(tp), pb(ts)};
            PrismSkelBatchOut pbase{}; pbase.struct_size = sizeof(pbase);
            st = {false, 0, 0};
            PrismStatus pbst = prism_extract_poly_skeleton_raw(&pf, PRISM_SKEL_OPT_COMPUTE_TERMS, &pbase);
            size_t pnalloc = st.count;
            bool pok = (pbst == PRISM_OK && pbase.count == 1u && pbase.items[0].reserved[1] == 1u && pbase.items[0].terms_len == 0u && pnalloc > 0u);
            prism_free_skel_batch(&pbase);
            if (!pok) {
                std::fprintf(stderr, "[step2_poly_uni_terms_oom] bad baseline st=%d allocs=%zu\n", static_cast<int>(pbst), pnalloc);
                rc = 1;
            } else {
                for (size_t a = 0; a < pnalloc; ++a) {
                    PrismSkelBatchOut ob{}; ob.struct_size = sizeof(ob);
                    st = {true, a, 0};
                    PrismStatus s = prism_extract_poly_skeleton_raw(&pf, PRISM_SKEL_OPT_COMPUTE_TERMS, &ob);
                    st.active = false;
                    if (s != PRISM_ERR_NOMEM || ob.items != nullptr || ob.str_buf != nullptr || ob.count != 0u) {
                        std::fprintf(stderr, "[step2_poly_uni_terms_oom] OOM fail #%zu/%zu st=%d\n", a, pnalloc, static_cast<int>(s));
                        prism_free_skel_batch(&ob);
                        rc = 1;
                        break;
                    }
                }
                if (rc == 0) std::printf("[step2_poly_uni_terms_oom] ALL %zu/%zu injected OOMs returned PRISM_ERR_NOMEM cleanly\n", pnalloc, pnalloc);
            }
        }

        // 3) graph_imports angle includes + .mts/.inl + LEGACY_UNICODE fallback rollback OOM sweep
        if (rc == 0) {
            std::string gp0 = "a.inl", gs0 = "#include <sys/types.hh>\r#include \"core.hxx\"\r\n";
            std::string gp1 = "b.mts", gs1 = "import { a } from '.';\nimport { type \xE0\xA1\xB0" "x } from './u14';\n";
            PrismGraphFileIn g2[2] = {
                {GFSZ, PRISM_GRAPH_LANG_AUTO, 0u, 0u, pb(gp0), pb(gs0)},
                {GFSZ, PRISM_GRAPH_LANG_AUTO, PRISM_GRAPH_F_LEGACY_UNICODE, 0u, pb(gp1), pb(gs1)},
            };
            uint8_t fst[2]{9, 9};
            PrismGraphImportBatchOut base{}; base.struct_size = sizeof(base);
            st = {false, 0, 0};
            PrismStatus bst = prism_extract_graph_imports_batch(g2, 2u, &base, fst);
            size_t nalloc = st.count;
            bool ok = (bst == PRISM_OK && fst[0] == 0u && fst[1] == 1u && base.count == 2u && nalloc > 0u);
            prism_free_graph_import_batch(&base);
            if (!ok) {
                std::fprintf(stderr, "[step2_graph_oom] bad baseline st=%d fst=%u,%u cnt=%zu allocs=%zu\n",
                             static_cast<int>(bst), fst[0], fst[1], base.count, nalloc);
                rc = 1;
            } else {
                for (size_t a = 0; a < nalloc; ++a) {
                    PrismGraphImportBatchOut ob{}; ob.struct_size = sizeof(ob);
                    uint8_t sf[2]{9, 9};
                    st = {true, a, 0};
                    PrismStatus s = prism_extract_graph_imports_batch(g2, 2u, &ob, sf);
                    st.active = false;
                    if (s != PRISM_ERR_NOMEM || ob.items != nullptr || ob.str_buf != nullptr || ob.count != 0u) {
                        std::fprintf(stderr, "[step2_graph_oom] OOM fail #%zu/%zu st=%d\n", a, nalloc, static_cast<int>(s));
                        prism_free_graph_import_batch(&ob);
                        rc = 1;
                        break;
                    }
                }
                if (rc == 0) std::printf("[step2_graph_oom] ALL %zu/%zu injected OOMs returned PRISM_ERR_NOMEM cleanly\n", nalloc, nalloc);
            }
        }

        // 4) py_imports BFS + over-deep level + leading '.' + .pyw OOM sweep
        if (rc == 0) {
            std::string ip0 = "pkg/mod.pyw", is0 =
                "from . import sib\nfrom ...too_deep import x\n"
                "try:\n    import t_body\nexcept ValueError:\n    import t_exc\nelse:\n    import t_else\nfinally:\n    import t_fin\n"
                "match z:\n    case 1:\n        import m_case\n";
            PrismRawPyFileIn pf{RFSZ, 0u, 0u, 0u, pb(ip0), pb(is0)};
            uint8_t fst[1]{9};
            PrismPyImportBatchOut base{}; base.struct_size = sizeof(base);
            st = {false, 0, 0};
            PrismStatus bst = prism_extract_py_imports_raw_batch(&pf, 1u, &base, fst);
            size_t nalloc = st.count;
            bool ok = (bst == PRISM_OK && fst[0] == 0u && base.count == 6u && nalloc > 0u);
            prism_free_py_import_batch(&base);
            if (!ok) {
                std::fprintf(stderr, "[step2_py_imp_bfs_oom] bad baseline st=%d fst=%u cnt=%zu allocs=%zu\n",
                             static_cast<int>(bst), fst[0], base.count, nalloc);
                rc = 1;
            } else {
                for (size_t a = 0; a < nalloc; ++a) {
                    PrismPyImportBatchOut ob{}; ob.struct_size = sizeof(ob);
                    uint8_t sf[1]{9};
                    st = {true, a, 0};
                    PrismStatus s = prism_extract_py_imports_raw_batch(&pf, 1u, &ob, sf);
                    st.active = false;
                    if (s != PRISM_ERR_NOMEM || ob.items != nullptr || ob.str_buf != nullptr || ob.count != 0u) {
                        std::fprintf(stderr, "[step2_py_imp_bfs_oom] OOM fail #%zu/%zu st=%d\n", a, nalloc, static_cast<int>(s));
                        prism_free_py_import_batch(&ob);
                        rc = 1;
                        break;
                    }
                }
                if (rc == 0) std::printf("[step2_py_imp_bfs_oom] ALL %zu/%zu injected OOMs returned PRISM_ERR_NOMEM cleanly\n", nalloc, nalloc);
            }
        }

        // 5) Windows PureWindowsPath parity check for scar_scanners::path_suffix_lower_impl
        if (rc == 0) {
            struct WinSufCase { const char* path; const char* exp_suf; bool exp_ambig; };
            static constexpr WinSufCase kWinCases[] = {
                {"C:/repo/eval.pyw", ".pyw", false},
                {"C:\\repo\\eval.PYW", ".pyw", false},
                {"C:a.pyw", ".pyw", false},
                {"C:.pyw", "", false},
                {"C:..pyw", "", true},
                {"dir\\.pyw", "", false},
                {"dir\\eval.pyw\\.", ".pyw", false},
                {"dir\\eval.pyw\\", ".pyw", false},
                {"dir\\..pyw", "", true},
                {"\\\\srv\\share.py", "", true},
                {"//srv/share.py", "", true},
                {"a:b.py", ".py", false},
                {"foo:bar.py", "", true},
                {"eval.pyw/.", ".pyw", false},
            };
            prism::ds::Buf<uint8_t> sbuf;
            for (const auto& tc : kWinCases) {
                bool ok = false, amb = false;
                prism::ds::ByteSpan got = prism::scar::path_suffix_lower_impl(
                    prism::ds::cspan(tc.path), sbuf, true, &ok, &amb);
                bool eq_suf = prism::scar::span_eq_cstr(got, tc.exp_suf);
                if (!ok || amb != tc.exp_ambig || (!tc.exp_ambig && !eq_suf)) {
                    std::fprintf(stderr, "[win_path_suffix] FAIL path=%s ok=%d amb=%d(exp=%d) got_len=%zu exp=%s\n",
                                 tc.path, ok ? 1 : 0, amb ? 1 : 0, tc.exp_ambig ? 1 : 0, got.len, tc.exp_suf);
                    rc = 1;
                    break;
                }
            }
            if (rc == 0) std::printf("[win_path_suffix] ALL PASSED (14 Windows PureWindowsPath cases)\n");
        }
    }

    if (rc == 0) std::printf("test_batch_cabi_oom: ALL PASSED\n");
    return rc;
}
