// C++ test lobe verifying ALL Stage 2 kernels bit-identically against frozen Stage 0 oracle JSON,
// plus error-path checks and concurrent thread-safety stress (for TSan).
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <limits>
#include <map>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#include "mini_json.hpp"
#include "prism_kernels.h"
#include "wasm_rt.hpp"

namespace {

static const char* kBandNames[12] = {
    "MODEL", "TYPES", "CONTROLLER", "CONTRACT", "VIEW", "INTERACTION",
    "INTEGRATION", "UNIT", "DOMAIN", "ARCH", "PROCESS", "DEVOPS",
};
static const char* kPoleNames[12] = {
    "ENT", "SET", "BND", "GEN", "TRN", "END", "LNK", "SEP", "ORD", "MAG", "TRU", "ERR",
};
static const char* kTierNames[3] = {"low", "elevated", "high"};
static const char* kPresetNames[3] = {"lean_pocket", "seam_shield", "decompressed_focus"};
static const char* kPairStatusNames[4] = {"dark", "open_major_only", "minor_only", "closed"};
static const char* kPairKeys[6] = {
    "MODEL/TYPES", "CONTROLLER/CONTRACT", "VIEW/INTERACTION",
    "INTEGRATION/UNIT", "DOMAIN/ARCH", "PROCESS/DEVOPS",
};

PrismBytes as_bytes(const std::string& s) {
    return PrismBytes{reinterpret_cast<const uint8_t*>(s.data()), s.size()};
}

void assert_near(double got, double exp, double tol, const char* ctx) {
    if (std::fabs(got - exp) > tol) {
        std::fprintf(stderr, "FAIL %s: got=%.12g exp=%.12g (diff=%.3e > %.3e)\n", ctx, got, exp, std::fabs(got - exp), tol);
        std::abort();
    }
}

void run_oracle_checks(const mini_json::Value& root) {
    // 0. ABI check
    PrismAbiInfo info{};
    info.struct_size = sizeof(PrismAbiInfo);
    assert(prism_abi_get_info(&info) == PRISM_OK);
    assert(info.abi_version == PRISM_ABI_VERSION);
    assert((info.flags & PRISM_ABI_FLAG_HAS_KERNELS) != 0u);
    assert((info.flags & PRISM_ABI_FLAG_NO_EXCEPTIONS) != 0u);
    assert((info.flags & PRISM_ABI_FLAG_LIBC_ONLY) != 0u);

    // 1. estimate_tokens
    {
        const auto& arr = root.at("estimate_tokens").as_arr();
        std::vector<PrismBytes> ins;
        std::vector<uint32_t> outs(arr.size(), 0);
        for (const auto& row : arr) ins.push_back(as_bytes(row.at("text").as_str()));
        assert(prism_estimate_tokens_batch(ins.data(), ins.size(), outs.data()) == PRISM_OK);
        for (size_t i = 0; i < arr.size(); ++i) {
            assert(outs[i] == static_cast<uint32_t>(arr[i].at("tokens").as_i64()));
        }
    }

    // 2. split_lines_lf
    for (const auto& row : root.at("split_lines_lf").as_arr()) {
        const std::string& txt = row.at("text").as_str();
        const auto& exp = row.at("lines").as_arr();
        size_t needed = 0;
        PrismStatus st = prism_split_lines_lf(as_bytes(txt), nullptr, nullptr, 0, &needed);
        assert(st == PRISM_OK);
        assert(needed == exp.size());
        std::vector<size_t> starts(needed + 1, 0), ends(needed + 1, 0);
        st = prism_split_lines_lf(as_bytes(txt), starts.data(), ends.data(), needed, &needed);
        assert(st == PRISM_OK);
        for (size_t i = 0; i < needed; ++i) {
            std::string got = txt.substr(starts[i], ends[i] - starts[i]);
            assert(got == exp[i].as_str());
        }
        if (needed > 0) {
            size_t cnt = 0;
            assert(prism_split_lines_lf(as_bytes(txt), starts.data(), ends.data(), needed - 1, &cnt) == PRISM_ERR_BUFFER_TOO_SMALL);
            assert(cnt == needed);
        }
    }

    // 3. stem
    for (const auto& row : root.at("stem").as_arr()) {
        const std::string& w = row.at("word").as_str();
        const std::string& exp = row.at("stem").as_str();
        std::vector<uint8_t> buf(w.size() + 8, 0);
        PrismOutBuf ob{buf.data(), 0, buf.size()};
        assert(prism_stem_word(as_bytes(w), &ob) == PRISM_OK);
        std::string got(reinterpret_cast<char*>(buf.data()), ob.len);
        if (got != exp) {
            std::fprintf(stderr, "FAIL stem(%s): got=%s exp=%s\n", w.c_str(), got.c_str(), exp.c_str());
            std::abort();
        }
    }

    // 4. novelty_crest
    {
        const auto& arr = root.at("novelty_crest").as_arr();
        std::vector<PrismBytes> ins;
        std::vector<double> outs(arr.size(), 0.0);
        for (const auto& row : arr) ins.push_back(as_bytes(row.at("text").as_str()));
        assert(prism_novelty_crest_batch(ins.data(), ins.size(), outs.data()) == PRISM_OK);
        for (size_t i = 0; i < arr.size(); ++i) {
            assert_near(outs[i], arr[i].at("crest").as_num(), 1e-12, "novelty_crest");
        }
    }

    // 5. terms (ASCII native, non-ASCII fail-closed PRISM_ERR_UNSUPPORTED for Unicode plain_words parity)
    for (const auto& row : root.at("terms").as_arr()) {
        const std::string& txt = row.at("text").as_str();
        const auto& exp = row.at("terms").as_arr();
        bool all_ascii = true;
        for (unsigned char ch : txt) {
            if (ch >= 0x80u) { all_ascii = false; break; }
        }
        std::vector<uint8_t> buf(txt.size() * 4 + 64, 0);
        PrismOutBuf ob{buf.data(), 0, buf.size()};
        PrismStatus st = prism_extract_terms(as_bytes(txt), &ob);
        if (!all_ascii) {
            assert(st == PRISM_ERR_UNSUPPORTED);
            continue;
        }
        assert(st == PRISM_OK);
        std::string joined(reinterpret_cast<char*>(buf.data()), ob.len);
        std::vector<std::string> got;
        if (!joined.empty()) {
            size_t pos = 0;
            while (pos <= joined.size()) {
                size_t nl = joined.find('\n', pos);
                if (nl == std::string::npos) { got.push_back(joined.substr(pos)); break; }
                got.push_back(joined.substr(pos, nl - pos));
                pos = nl + 1;
            }
        }
        assert(got.size() == exp.size());
        for (size_t i = 0; i < got.size(); ++i) assert(got[i] == exp[i].as_str());
    }

    // 6. infer_se_band
    {
        const auto& arr = root.at("infer_se_band").as_arr();
        std::vector<PrismBytes> ps, ss;
        std::vector<uint8_t> out(arr.size(), 255);
        for (const auto& row : arr) {
            ps.push_back(as_bytes(row.at("path").as_str()));
            ss.push_back(as_bytes(row.at("signature").as_str()));
        }
        assert(prism_infer_se_band_batch(ps.data(), ss.data(), arr.size(), out.data()) == PRISM_OK);
        for (size_t i = 0; i < arr.size(); ++i) {
            std::string got = kBandNames[out[i]];
            std::string exp = arr[i].at("band").as_str();
            if (got != exp) {
                std::fprintf(stderr, "FAIL infer_se_band(%s): got=%s exp=%s\n",
                             arr[i].at("path").as_str().c_str(), got.c_str(), exp.c_str());
                std::abort();
            }
        }
    }

    // 7. classify_pole
    for (const auto& row : root.at("classify_pole").as_arr()) {
        uint8_t pid = 255;
        assert(prism_classify_pole(as_bytes(row.at("tok").as_str()), &pid) == PRISM_OK);
        std::string got = kPoleNames[pid];
        std::string exp = row.at("pole").as_str();
        if (got != exp) {
            std::fprintf(stderr, "FAIL classify_pole(%s): got=%s exp=%s\n",
                         row.at("tok").as_str().c_str(), got.c_str(), exp.c_str());
            std::abort();
        }
    }

    // 8. compute_text_spectrum
    for (const auto& row : root.at("compute_text_spectrum").as_arr()) {
        const std::string& path = row.at("path").as_str();
        const std::string& text = row.at("text").as_str();
        const auto& exp = row.at("spectrum");
        PrismSpectrumResult res{};
        res.struct_size = sizeof(res);
        assert(prism_compute_text_spectrum(as_bytes(text), as_bytes(path), &res) == PRISM_OK);
        assert(res.lex_tokens == static_cast<uint32_t>(exp.at("lex_tokens").as_i64()));
        assert(res.semantic_tokens == static_cast<uint32_t>(exp.at("semantic_tokens").as_i64()));
        assert_near(res.shannon_entropy_h, exp.at("shannon_entropy_h").as_num(), 1e-12, path.c_str());
        assert_near(res.bnd_pct, exp.at("bnd_pct").as_num(), 1e-12, path.c_str());
        assert_near(res.pressure_pct, exp.at("pressure_pct").as_num(), 1e-12, path.c_str());
        assert_near(res.tru_mag_pct, exp.at("tru_mag_pct").as_num(), 1e-12, path.c_str());
        assert_near(res.rework_risk_r, exp.at("rework_risk_r").as_num(), 1e-12, path.c_str());
        assert_near(res.risk_score, exp.at("risk_score").as_num(), 1e-12, path.c_str());
        assert_near(res.est_rework_prob, exp.at("est_rework_prob").as_num(), 1e-12, path.c_str());
        assert(std::string(kTierNames[res.risk_tier]) == exp.at("risk_tier").as_str());
        assert(std::string(kPresetNames[res.recommended_preset]) == exp.at("recommended_preset").as_str());
        for (int p = 0; p < 12; ++p) {
            assert_near(res.pole_shares[p], exp.at("pole_shares").at(kPoleNames[p]).as_num(), 1e-12, kPoleNames[p]);
        }
    }

    // 9. assess_security_posture
    for (const auto& row : root.at("assess_security_posture").as_arr()) {
        const std::string& name = row.at("name").as_str();
        const auto& sources = row.at("sources").as_obj();
        const auto& defects = row.at("defects").as_arr();
        const uint32_t cycles = static_cast<uint32_t>(row.at("cycles").as_i64());
        const auto& exp = row.at("posture");

        std::vector<std::string> path_strs, src_strs;
        std::map<std::string, uint32_t> def_cnt;
        for (const auto& d : defects) def_cnt[d.at("file").as_str()] += 1;
        std::vector<PrismBytes> ps, ss;
        std::vector<uint32_t> fdefs;
        for (const auto& [k, v] : sources) {
            path_strs.push_back(k);
            src_strs.push_back(v.as_str());
            fdefs.push_back(def_cnt[k]);
        }
        for (size_t i = 0; i < path_strs.size(); ++i) {
            ps.push_back(as_bytes(path_strs[i]));
            ss.push_back(as_bytes(src_strs[i]));
        }
        PrismPostureResult out{};
        out.struct_size = sizeof(out);
        PrismPostureHotspot hs[16]{}, tbhs[16]{};
        assert(prism_assess_security_posture(
                   ps.data(), ss.data(), fdefs.data(), ps.size(),
                   static_cast<uint32_t>(defects.size()), cycles, 5,
                   &out, hs, 16, tbhs, 16) == PRISM_OK);
        assert(out.white_light_score == exp.at("white_light_score").as_i64());
        assert(out.trust_boundary_score == exp.at("trust_boundary_score").as_i64());
        assert(out.structural_integrity_score == exp.at("structural_integrity_score").as_i64());
        assert(std::string(1, static_cast<char>(out.white_light_grade)) == exp.at("white_light_grade").as_str());
        assert(std::string(1, static_cast<char>(out.trust_boundary_grade)) == exp.at("trust_boundary_grade").as_str());
        assert(std::string(1, static_cast<char>(out.structural_integrity_grade)) == exp.at("structural_integrity_grade").as_str());
        assert(out.trust_boundary_files == static_cast<uint32_t>(exp.at("trust_boundary_files").as_i64()));
        assert(out.prod_files == static_cast<uint32_t>(exp.at("prod_files").as_i64()));
        assert_near(out.major_band_pct, exp.at("major_band_pct").as_num(), 1e-12, name.c_str());
        assert_near(out.minor_band_pct, exp.at("minor_band_pct").as_num(), 1e-12, name.c_str());
        assert_near(out.unit_band_pct, exp.at("unit_band_pct").as_num(), 1e-12, name.c_str());
        assert_near(out.bnd_pct, exp.at("bnd_pct").as_num(), 1e-12, name.c_str());
        assert_near(out.pressure_pct, exp.at("pressure_pct").as_num(), 1e-12, name.c_str());
        assert_near(out.pressure_to_bnd_r, exp.at("pressure_to_bnd_r").as_num(), 1e-12, name.c_str());
        assert_near(out.shannon_entropy_h, exp.at("shannon_entropy_h").as_num(), 1e-12, name.c_str());
        assert_near(out.mean_risk_score, exp.at("mean_risk_score").as_num(), 1e-12, name.c_str());
        assert_near(out.trust_boundary_bnd_pct, exp.at("trust_boundary_bnd_pct").as_num(), 1e-12, name.c_str());
        assert_near(out.trust_boundary_r, exp.at("trust_boundary_r").as_num(), 1e-12, name.c_str());
        assert_near(out.trust_boundary_tru_err_pct, exp.at("trust_boundary_tru_err_pct").as_num(), 1e-12, name.c_str());
        for (int b = 0; b < 12; ++b) {
            assert_near(out.se_band_pcts[b], exp.at("se_band_pcts").at(kBandNames[b]).as_num(), 1e-12, kBandNames[b]);
        }
        for (int p = 0; p < 12; ++p) {
            assert_near(out.poles_12_pct[p], exp.at("poles_12_pct").at(kPoleNames[p]).as_num(), 1e-12, kPoleNames[p]);
        }
        for (int pi = 0; pi < 6; ++pi) {
            const auto& pe = exp.at("chromatic_pairs").at(kPairKeys[pi]);
            assert(std::string(kPairStatusNames[out.chromatic_pairs[pi].status]) == pe.at("status").as_str());
            assert(out.chromatic_pairs[pi].major_files == static_cast<uint32_t>(pe.at("major_files").as_i64()));
            assert(out.chromatic_pairs[pi].minor_files == static_cast<uint32_t>(pe.at("minor_files").as_i64()));
            assert(out.chromatic_pairs[pi].defects == static_cast<uint32_t>(pe.at("defects").as_i64()));
            assert_near(out.chromatic_pairs[pi].bnd_pct, pe.at("bnd_pct").as_num(), 1e-12, kPairKeys[pi]);
            assert_near(out.chromatic_pairs[pi].pressure_to_bnd_r, pe.at("pressure_to_bnd_r").as_num(), 1e-12, kPairKeys[pi]);
        }
        const auto& exp_hs = exp.at("hotspots").as_arr();
        assert(out.hotspot_count == exp_hs.size());
        for (size_t i = 0; i < exp_hs.size(); ++i) {
            assert(path_strs[hs[i].file_index] == exp_hs[i].at("file").as_str());
        }
    }

    // 10. infer_llm_band + content hits
    for (const auto& row : root.at("infer_llm_band").as_arr()) {
        const std::string& p = row.at("path").as_str();
        const std::string& s = row.at("source").as_str();
        const std::string& t = row.at("title").as_str();
        const std::string& v = row.at("vertex_hint").as_str();
        PrismBytes pb = as_bytes(p), sb = as_bytes(s), tb = as_bytes(t), vb = as_bytes(v);
        uint8_t bid = 255;
        assert(prism_infer_llm_band_batch(&pb, &sb, &tb, &vb, 1, &bid) == PRISM_OK);
        std::string got = kBandNames[bid];
        std::string exp = row.at("band").as_str();
        if (got != exp) {
            std::fprintf(stderr, "FAIL infer_llm_band(%s, title=%s): got=%s exp=%s\n",
                         p.c_str(), t.c_str(), got.c_str(), exp.c_str());
            std::abort();
        }
    }

    // 11. eigh + tridiag_ql
    for (const auto& row : root.at("eigh").as_arr()) {
        const std::string& name = row.at("name").as_str();
        const auto& mat_j = row.at("mat").as_arr();
        const auto& exp_ev = row.at("evals").as_arr();
        const size_t n = mat_j.size();
        std::vector<double> mat(n * n), ev(n), V(n * n);
        for (size_t r = 0; r < n; ++r) {
            for (size_t c = 0; c < n; ++c) mat[r * n + c] = mat_j[r][c].as_num();
        }
        assert(prism_eigh(n, mat.data(), ev.data(), V.data()) == PRISM_OK);
        assert(ev.size() == exp_ev.size());
        for (size_t i = 0; i < n; ++i) assert_near(ev[i], exp_ev[i].as_num(), 1e-10, name.c_str());
        for (size_t col = 0; col < n; ++col) {
            double max_res = 0.0;
            for (size_t r = 0; r < n; ++r) {
                double acc = 0.0;
                for (size_t k = 0; k < n; ++k) acc += mat[r * n + k] * V[k * n + col];
                double res = std::fabs(acc - ev[col] * V[r * n + col]);
                if (res > max_res) max_res = res;
            }
            assert(max_res < 1e-10);
        }
    }
    for (const auto& row : root.at("tridiag_ql").as_arr()) {
        const std::string& name = row.at("name").as_str();
        const auto& d_j = row.at("diag").as_arr();
        const auto& o_j = row.at("off").as_arr();
        const auto& exp_ev = row.at("evals").as_arr();
        const size_t n = d_j.size();
        int32_t max_iter = row.has("max_iter") ? static_cast<int32_t>(row.at("max_iter").as_i64()) : 60;
        std::vector<double> d(n), o(o_j.size()), ev(n), V(n * n);
        for (size_t i = 0; i < n; ++i) d[i] = d_j[i].as_num();
        for (size_t i = 0; i < o_j.size(); ++i) o[i] = o_j[i].as_num();
        assert(prism_tridiag_ql_eigh(n, d.data(), o.data(), nullptr, max_iter, ev.data(), V.data()) == PRISM_OK);
        for (size_t i = 0; i < n; ++i) assert_near(ev[i], exp_ev[i].as_num(), 1e-10, name.c_str());
    }

    // 12. tarjan_sccs
    for (const auto& row : root.at("tarjan").as_arr()) {
        const size_t n = static_cast<size_t>(row.at("n").as_i64());
        std::vector<std::vector<uint32_t>> adj(n);
        for (const auto& e : row.at("edges").as_arr()) {
            adj[static_cast<size_t>(e[0].as_i64())].push_back(static_cast<uint32_t>(e[1].as_i64()));
        }
        std::vector<uint32_t> row_ptr(n + 1, 0), col_idx;
        for (size_t u = 0; u < n; ++u) {
            row_ptr[u] = static_cast<uint32_t>(col_idx.size());
            for (uint32_t v : adj[u]) col_idx.push_back(v);
        }
        row_ptr[n] = static_cast<uint32_t>(col_idx.size());
        std::vector<uint32_t> out_nodes(n + 1, 0), out_off(n + 2, 0);
        size_t num_sccs = 0;
        assert(prism_tarjan_sccs(n, row_ptr.data(), col_idx.data(), out_nodes.data(), n, out_off.data(), n + 1, &num_sccs) == PRISM_OK);
        const auto& exp = row.at("sccs").as_arr();
        assert(num_sccs == exp.size());
        for (size_t i = 0; i < num_sccs; ++i) {
            const uint32_t a = out_off[i], b = out_off[i + 1];
            const auto& ec = exp[i].as_arr();
            assert((b - a) == ec.size());
            for (size_t j = 0; j < ec.size(); ++j) {
                assert(out_nodes[a + j] == static_cast<uint32_t>(ec[j].as_i64()));
            }
        }
    }
}

void run_error_checks() {
    assert(prism_estimate_tokens_batch(nullptr, 1, nullptr) == PRISM_ERR_INVALID_ARG);
    PrismSpectrumResult tiny{};
    tiny.struct_size = 4;
    assert(prism_compute_text_spectrum(PrismBytes{nullptr, 0}, PrismBytes{nullptr, 0}, &tiny) == PRISM_ERR_ABI_MISMATCH);
    PrismPostureResult ptiny{};
    ptiny.struct_size = 4;
    assert(prism_assess_security_posture(nullptr, nullptr, nullptr, 0, 0, 0, 5, &ptiny, nullptr, 0, nullptr, 0) == PRISM_ERR_ABI_MISMATCH);
    assert(prism_tarjan_sccs(1, nullptr, nullptr, nullptr, 0, nullptr, 0, nullptr) == PRISM_ERR_INVALID_ARG);
    uint32_t bad_rp[2] = {2, 1};
    uint32_t dummy_c[2] = {0, 0}, dummy_n[2] = {0, 0}, dummy_o[3] = {0, 0, 0};
    size_t ns = 0;
    assert(prism_tarjan_sccs(1, bad_rp, dummy_c, dummy_n, 2, dummy_o, 3, &ns) == PRISM_ERR_INVALID_ARG);
    uint32_t nonzero_rp[2] = {1, 1};
    assert(prism_tarjan_sccs(1, nonzero_rp, dummy_c, dummy_n, 2, dummy_o, 3, &ns) == PRISM_ERR_INVALID_ARG);
    PrismBytes bad_el[1] = {PrismBytes{nullptr, 4}};
    PrismPostureResult pr_ok{};
    pr_ok.struct_size = sizeof(pr_ok);
    assert(prism_assess_security_posture(bad_el, bad_el, nullptr, 1, 0, 0, 5, &pr_ok, nullptr, 0, nullptr, 0) == PRISM_ERR_INVALID_ARG);
}

void run_regression_checks() {
    // 1. tridiag_ql_eigh diagonal overflow regression (|d[m]| + |d[m+1]| > DBL_MAX)
    {
        for (double off : {1e300, 1e295}) {
            const double d[2] = {1e308, 1e308};
            const double e[1] = {off};
            double ev[2] = {0.0, 0.0};
            double V[4] = {0.0, 0.0, 0.0, 0.0};
            assert(prism_tridiag_ql_eigh(2, d, e, nullptr, 60, ev, V) == PRISM_OK);
            assert(std::isfinite(ev[0]) && std::isfinite(ev[1]));
            assert(ev[0] < 1e308 && ev[1] > 1e308);
            assert_near(ev[0], 1e308 - off, 1e293, "tridiag_ql_overflow_ev0");
            assert_near(ev[1], 1e308 + off, 1e293, "tridiag_ql_overflow_ev1");
            // Must rotate eigenvectors (~ +-1/sqrt(2)), not falsely deflate to identity.
            assert(std::fabs(V[0]) > 0.7 && std::fabs(V[1]) > 0.7);
            assert(std::fabs(V[2]) > 0.7 && std::fabs(V[3]) > 0.7);
        }
        // Genuine under-epsilon off-diagonal still deflates to identity.
        {
            const double d[2] = {1e308, 1e308};
            const double e[1] = {1e290};
            double ev[2] = {0.0, 0.0};
            double V[4] = {0.0, 0.0, 0.0, 0.0};
            assert(prism_tridiag_ql_eigh(2, d, e, nullptr, 60, ev, V) == PRISM_OK);
            assert(ev[0] == 1e308 && ev[1] == 1e308);
            assert(V[0] == 1.0 && V[1] == 0.0 && V[2] == 0.0 && V[3] == 1.0);
        }
        // Distinct huge diagonals with non-negligible off-diagonal.
        {
            const double d[2] = {1e308, 1.5e308};
            const double e[1] = {1e300};
            double ev[2] = {0.0, 0.0};
            double V[4] = {0.0, 0.0, 0.0, 0.0};
            assert(prism_tridiag_ql_eigh(2, d, e, nullptr, 60, ev, V) == PRISM_OK);
            assert(std::isfinite(ev[0]) && std::isfinite(ev[1]));
            assert_near(ev[0], 1e308, 1e294, "tridiag_ql_distinct_ev0");
            assert_near(ev[1], 1.5e308, 1e294, "tridiag_ql_distinct_ev1");
            assert(std::fabs(V[1]) > 1e-9 && std::fabs(V[2]) > 1e-9);
        }
        // Opposite-sign huge diagonals and DBL_MAX entries (must not produce NaN or wrong +-inf).
        {
            const double dmax = std::numeric_limits<double>::max();
            {
                const double d[2] = {-1e308, 1e308};
                const double e[1] = {1e300};
                double ev[2] = {0.0, 0.0};
                double V[4] = {0.0, 0.0, 0.0, 0.0};
                assert(prism_tridiag_ql_eigh(2, d, e, nullptr, 60, ev, V) == PRISM_OK);
                assert(std::isfinite(ev[0]) && std::isfinite(ev[1]));
                assert_near(ev[0], -1e308, 1e294, "tridiag_ql_opp_ev0");
                assert_near(ev[1], 1e308, 1e294, "tridiag_ql_opp_ev1");
                assert(std::isfinite(V[0]) && std::isfinite(V[1]) && std::isfinite(V[2]) && std::isfinite(V[3]));
                assert(std::fabs(V[0]) > 0.99 && std::fabs(V[3]) > 0.99);
            }
            {
                const double d[2] = {-1e308, 1e308};
                const double e[1] = {1e308};
                double ev[2] = {0.0, 0.0};
                double V[4] = {0.0, 0.0, 0.0, 0.0};
                const double s2 = std::sqrt(2.0) * 1e308;
                assert(prism_tridiag_ql_eigh(2, d, e, nullptr, 60, ev, V) == PRISM_OK);
                assert(std::isfinite(ev[0]) && std::isfinite(ev[1]));
                assert_near(ev[0], -s2, 1e294, "tridiag_ql_opp_big_e_ev0");
                assert_near(ev[1], s2, 1e294, "tridiag_ql_opp_big_e_ev1");
            }
            {
                const double d[2] = {1e308, 1e308};
                const double e[1] = {1e308};
                double ev[2] = {0.0, 0.0};
                double V[4] = {0.0, 0.0, 0.0, 0.0};
                assert(prism_tridiag_ql_eigh(2, d, e, nullptr, 60, ev, V) == PRISM_OK);
                assert(std::isfinite(ev[0]) && std::fabs(ev[0]) <= 1e293);
                assert(std::isinf(ev[1]) && ev[1] > 0.0);
            }
            {
                const double d[2] = {dmax, dmax};
                const double e[1] = {1.79e308};
                double ev[2] = {0.0, 0.0};
                double V[4] = {0.0, 0.0, 0.0, 0.0};
                assert(prism_tridiag_ql_eigh(2, d, e, nullptr, 60, ev, V) == PRISM_OK);
                assert(std::isfinite(ev[0]));
                assert_near(ev[0], dmax - 1.79e308, 1e294, "tridiag_ql_dblmax_ev0");
                assert(std::isinf(ev[1]) && ev[1] > 0.0);
            }
            {
                const double d[2] = {-dmax, dmax};
                const double e[1] = {1e300};
                double ev[2] = {0.0, 0.0};
                double V[4] = {0.0, 0.0, 0.0, 0.0};
                assert(prism_tridiag_ql_eigh(2, d, e, nullptr, 60, ev, V) == PRISM_OK);
                assert(std::isfinite(ev[0]) && std::isfinite(ev[1]));
                assert_near(ev[0], -dmax, 1e294, "tridiag_ql_opp_dblmax_ev0");
                assert_near(ev[1], dmax, 1e294, "tridiag_ql_opp_dblmax_ev1");
            }
            {
                const double d[3] = {1e308, -1e308, 1e308};
                const double e[2] = {1e300, 1e300};
                double ev[3] = {0.0, 0.0, 0.0};
                double V[9] = {};
                assert(prism_tridiag_ql_eigh(3, d, e, nullptr, 60, ev, V) == PRISM_OK);
                for (double val : ev) assert(std::isfinite(val));
                assert_near(ev[0], -1e308, 1e294, "tridiag_ql_3x3_ev0");
                assert_near(ev[1], 1e308, 1e294, "tridiag_ql_3x3_ev1");
                assert_near(ev[2], 1e308, 1e294, "tridiag_ql_3x3_ev2");
            }
            {
                const double d[3] = {1e308, 1e308, 1e308};
                const double e[2] = {1e308, 1e308};
                double ev[3] = {0.0, 0.0, 0.0};
                double V[9] = {};
                assert(prism_tridiag_ql_eigh(3, d, e, nullptr, 60, ev, V) == PRISM_OK);
                assert(std::isfinite(ev[0]) && std::isfinite(ev[1]));
                assert_near(ev[0], (1.0 - std::sqrt(2.0)) * 1e308, 1e294, "tridiag_ql_3x3_big_ev0");
                assert_near(ev[1], 1e308, 1e294, "tridiag_ql_3x3_big_ev1");
                assert(std::isinf(ev[2]) && ev[2] > 0.0);
            }
        }
        // Subnormal + huge block scaling regression (kDown must not flush e[l] to 0.0 -> 0/0 NaN).
        {
            auto check_subnormal_case = [](const std::vector<double>& d,
                                           const std::vector<double>& e,
                                           const std::vector<double>& exp_ev,
                                           const char* label) {
                const size_t n = d.size();
                std::vector<double> ev(n, 0.0), V(n * n, 0.0);
                assert(prism_tridiag_ql_eigh(n, d.data(), e.data(), nullptr, 60, ev.data(), V.data()) == PRISM_OK);
                for (size_t i = 0; i < n; ++i) {
                    assert(std::isfinite(ev[i]));
                    assert(!std::isnan(ev[i]));
                    const double tol = std::fabs(exp_ev[i]) > 1.0 ? std::fabs(exp_ev[i]) * 1e-12 : 0.0;
                    assert_near(ev[i], exp_ev[i], tol, label);
                }
                for (size_t i = 0; i < n; ++i) {
                    for (size_t j = 0; j < n; ++j) {
                        double dot = 0.0;
                        for (size_t r = 0; r < n; ++r) {
                            assert(std::isfinite(V[r * n + i]));
                            dot += V[r * n + i] * V[r * n + j];
                        }
                        assert_near(dot, (i == j) ? 1.0 : 0.0, 1e-12, label);
                    }
                }
            };
            const double sub = 5e-324;
            const double dmax = std::numeric_limits<double>::max();
            check_subnormal_case({sub, 0.0, 0.0}, {sub, 1e301}, {-1e301, sub, 1e301}, "sub_5e324_0_0");
            check_subnormal_case({sub, sub, 0.0}, {sub, 1e301}, {-1e301, sub, 1e301}, "sub_5e324_5e324_0");
            check_subnormal_case({0.0, sub, 0.0}, {sub, 1e301}, {-1e301, 0.0, 1e301}, "sub_0_5e324_0");
            check_subnormal_case({sub, 0.0, 0.0}, {-sub, -1e301}, {-1e301, sub, 1e301}, "sub_neg_off");
            check_subnormal_case({1e-320, 0.0, 0.0}, {sub, 1e301}, {-1e301, 1e-320, 1e301}, "sub_1e320_0_0");
            check_subnormal_case({sub, 0.0, 0.0}, {6e-322, 1e301}, {-1e301, sub, 1e301}, "sub_6e322_flush");
            check_subnormal_case({sub, 0.0, 0.0}, {1e-321, 1e301}, {-1e301, 0.0, 1e301}, "sub_1e321_noflush");
            check_subnormal_case({sub, 0.0, 0.0}, {sub, dmax}, {-dmax, sub, dmax}, "sub_dblmax");
            check_subnormal_case({sub, sub, 0.0, 0.0}, {sub, 1e-322, 1e301}, {-1e301, 0.0, 2.0 * sub, 1e301}, "sub_pair_left");
            check_subnormal_case({0.0, 0.0, sub, sub}, {1e301, 1e-322, sub}, {-1e301, 0.0, 2.0 * sub, 1e301}, "sub_pair_right");
            check_subnormal_case({0.0, 0.0, sub, sub, 0.0, 0.0}, {1e301, 1e-322, sub, 1e-322, 1e301}, {-1e301, -1e301, 0.0, 2.0 * sub, 1e301, 1e301}, "sub_island_mid");
            check_subnormal_case({0.0, 0.0, 0.0, 0.0}, {1e301, sub, 1e301}, {-1e301, -1e301, 1e301, 1e301}, "sub_between_huge");
            // Non-null Q_cols (Householder reflection) with subnormal + huge block scaling.
            {
                const double d[3] = {sub, 0.0, 0.0};
                const double e[2] = {sub, 1e301};
                const double u[3] = {1.0, -2.0, 3.0};
                double q_cols[9] = {};
                for (size_t c = 0; c < 3; ++c) {
                    for (size_t r = 0; r < 3; ++r) {
                        q_cols[c * 3 + r] = ((r == c) ? 1.0 : 0.0) - 2.0 * u[r] * u[c] / 14.0;
                    }
                }
                double ev[3] = {}, V[9] = {};
                assert(prism_tridiag_ql_eigh(3, d, e, q_cols, 60, ev, V) == PRISM_OK);
                assert_near(ev[0], -1e301, 1e289, "sub_qcols_ev0");
                assert_near(ev[1], sub, 0.0, "sub_qcols_ev1");
                assert_near(ev[2], 1e301, 1e289, "sub_qcols_ev2");
                for (size_t i = 0; i < 3; ++i) {
                    for (size_t j = 0; j < 3; ++j) {
                        double dot = 0.0;
                        for (size_t r = 0; r < 3; ++r) {
                            assert(std::isfinite(V[r * 3 + i]));
                            dot += V[r * 3 + i] * V[r * 3 + j];
                        }
                        assert_near(dot, (i == j) ? 1.0 : 0.0, 1e-12, "sub_qcols_ortho");
                    }
                }
            }
            // Scaled Jacobi fallback (QL hits max_iter when s=f/g underflows to 0.0).
            {
                auto check_normwise_case = [](const std::vector<double>& d,
                                              const std::vector<double>& e,
                                              const std::vector<double>& exp_ev,
                                              double norm_tol,
                                              const char* label) {
                    const size_t n = d.size();
                    std::vector<double> ev(n, 0.0), V(n * n, 0.0);
                    assert(prism_tridiag_ql_eigh(n, d.data(), e.data(), nullptr, 60, ev.data(), V.data()) == PRISM_OK);
                    for (size_t i = 0; i < n; ++i) {
                        assert(std::isfinite(ev[i]));
                        assert_near(ev[i], exp_ev[i], norm_tol, label);
                    }
                    for (size_t i = 0; i < n; ++i) {
                        for (size_t j = 0; j < n; ++j) {
                            double dot = 0.0;
                            for (size_t r = 0; r < n; ++r) {
                                assert(std::isfinite(V[r * n + i]));
                                dot += V[r * n + i] * V[r * n + j];
                            }
                            assert_near(dot, (i == j) ? 1.0 : 0.0, 1e-12, label);
                        }
                    }
                };
                check_normwise_case(
                    {1e308, 0.0, -1e308, 0.0, 0.0},
                    {1e307, 1e308, 1e307, 1e-50},
                    {-1.6235449477036254e308, -9.997980815643938e303, 0.0, 6.044696635906865e307, 1.0191752639210953e308},
                    1e308 * 1e-12, "ql_fallback_finite_1e308_a");
                check_normwise_case(
                    {-1.2e308, 0.0, 1.2e308, 0.0, 0.0},
                    {1e300, 1e308, 1e300, 1e-200},
                    {-1.2e308, -5.661903789690602e307, 0.0, 0.0, 1.7661903789690602e308},
                    1.2e308 * 1e-12, "ql_fallback_finite_1e308_b");
            }
            // Extreme ±DBL_MAX fallback cases: zero NaNs and orthonormal V (true > DBL_MAX evals become ±inf).
            {
                auto check_no_nan_ortho = [](const std::vector<double>& d,
                                             const std::vector<double>& e,
                                             int32_t max_iter,
                                             const char* label) {
                    const size_t n = d.size();
                    std::vector<double> ev(n, 0.0), V(n * n, 0.0);
                    assert(prism_tridiag_ql_eigh(n, d.data(), e.data(), nullptr, max_iter, ev.data(), V.data()) == PRISM_OK);
                    for (size_t i = 0; i < n; ++i) assert(!std::isnan(ev[i]));
                    for (size_t i = 0; i < n; ++i) {
                        for (size_t j = 0; j < n; ++j) {
                            double dot = 0.0;
                            for (size_t r = 0; r < n; ++r) {
                                assert(std::isfinite(V[r * n + i]));
                                dot += V[r * n + i] * V[r * n + j];
                            }
                            assert_near(dot, (i == j) ? 1.0 : 0.0, 1e-12, label);
                        }
                    }
                };
                check_no_nan_ortho(
                    {-dmax, 1e-320, 1e300, -dmax, -1e-300, -sub},
                    {1e301, dmax, 1e308, -dmax, 1e-300},
                    60, "ql_fallback_dblmax_p1");
                check_no_nan_ortho(
                    {6e-322, 0.0, dmax, 1e-308, 1e-300, -dmax},
                    {1e301, -dmax, dmax, 1e-308, sub},
                    60, "ql_fallback_dblmax_p2");
                check_no_nan_ortho(
                    {1e307, 1e-301, 1e-300, -1e301, -0.0, 1e-301, -0.0, -sub, 1e-320, 1e-16},
                    {1e-306, 1e-306, -1e308, dmax, 1e307, 1e-310, 2.2250738585072014e-308, 2.2250738585072014e-308, sub},
                    60, "ql_fallback_dblmax_d0");
                check_no_nan_ortho({1e308, -1e308, 0.0}, {1e308, 1e-200}, 1, "ql_fallback_mi1");
                // Earlier converged block overflows to ±inf; subsequent block with ±DBL_MAX must stay isolated & NaN-free.
                check_no_nan_ortho(
                    {1e-299, -dmax, sub, 1.000001e300, 1e-306, 1e-299, 1e-323, 1e-322, -sub, 0.0, 1e308, -1e308, 1e-321, 1e-310, dmax, -1e301},
                    {-1e307, 1e-321, 1e307, 1e-301, 1e308, -sub, 1e-299, -sub, 1e300, 1e-322, 1.0, 1e308, sub, 1e-299, -1e308},
                    1, "ql_fallback_inf_poison_1");
                check_no_nan_ortho(
                    {-1e307, 1e-300, 2.2250738585072014e-308, 6.37e-322, dmax, sub, 1e-300, 2.2250738585072014e-308, -1e300, 1e300, -dmax, 6.37e-322, -1e308, dmax, 1e-322, 1e-322},
                    {6.37e-322, 1e308, 1e-321, 1e307, sub, 1e-300, 2.2250738585072014e-308, 1e-321, 1e-301, -1e308, 1e-323, 1e-323, -dmax, 1.0, -0.0},
                    1, "ql_fallback_inf_poison_2");
            }
            // Full prism_eigh (n=6 -> householder_tridiag + tridiag_ql_eigh) on subnormal + 1e301.
            {
                const size_t n = 6;
                const double d[6] = {sub, 0.0, 0.0, sub, sub, 0.0};
                const double e[5] = {sub, 1e301, 1e-322, sub, 1e301};
                double mat[36] = {};
                for (size_t i = 0; i < n; ++i) {
                    mat[i * n + i] = d[i];
                    if (i + 1 < n) {
                        mat[i * n + i + 1] = e[i];
                        mat[(i + 1) * n + i] = e[i];
                    }
                }
                double ev[6] = {}, V[36] = {};
                assert(prism_eigh(n, mat, ev, V) == PRISM_OK);
                for (size_t i = 0; i < n; ++i) assert(std::isfinite(ev[i]));
                for (size_t i = 0; i < n; ++i) {
                    for (size_t j = 0; j < n; ++j) {
                        double dot = 0.0;
                        for (size_t r = 0; r < n; ++r) {
                            assert(std::isfinite(V[r * n + i]));
                            dot += V[r * n + i] * V[r * n + j];
                        }
                        assert_near(dot, (i == j) ? 1.0 : 0.0, 1e-12, "eigh_n6_sub_huge");
                    }
                }
                assert_near(ev[0], -1e301, 1e289, "eigh_n6_ev0");
                assert_near(ev[1], -1e301, 1e289, "eigh_n6_ev1");
                // Subnormal Householder quantization shifts the tiny eigenvalue by ~2e-323 (<< eps * 1e301).
                assert_near(ev[2], 0.0, 1e-320, "eigh_n6_ev2");
                assert_near(ev[3], sub, 1e-320, "eigh_n6_ev3");
                assert_near(ev[4], 1e301, 1e289, "eigh_n6_ev4");
                assert_near(ev[5], 1e301, 1e289, "eigh_n6_ev5");
            }
            // Scaled Jacobi tol regression: scaling A by scale_down must also scale tol.
            {
                const double mat[9] = {
                    1e301, 0.0, 0.0,
                    0.0, 0.0, 1e-8,
                    0.0, 1e-8, 0.0,
                };
                double ev[3] = {}, V[9] = {};
                assert(prism_eigh(3, mat, ev, V) == PRISM_OK);
                assert_near(ev[0], -1e-8, 1e-22, "jacobi_scaled_tol_ev0");
                assert_near(ev[1], 1e-8, 1e-22, "jacobi_scaled_tol_ev1");
                assert_near(ev[2], 1e301, 1e289, "jacobi_scaled_tol_ev2");
                assert(std::fabs(V[1 * 3 + 0]) > 0.7 && std::fabs(V[2 * 3 + 0]) > 0.7);
                assert(std::fabs(V[1 * 3 + 1]) > 0.7 && std::fabs(V[2 * 3 + 1]) > 0.7);
                assert_near(std::fabs(V[0 * 3 + 2]), 1.0, 1e-12, "jacobi_scaled_tol_v02");
                for (size_t i = 0; i < 3; ++i) {
                    for (size_t j = 0; j < 3; ++j) {
                        double dot = 0.0;
                        for (size_t r = 0; r < 3; ++r) {
                            assert(std::isfinite(V[r * 3 + i]));
                            dot += V[r * 3 + i] * V[r * 3 + j];
                        }
                        assert_near(dot, (i == j) ? 1.0 : 0.0, 1e-12, "jacobi_scaled_tol_ortho");
                    }
                }
            }
            // Pre-scaled QL block fallback must also pass tol * kDown into jacobi_eigh_dense
            // (hits default max_iter=60 in both prism_tridiag_ql_eigh and prism_eigh(6), plus sn=65 double-scaling).
            {
                auto check_ql_tol = [](const std::vector<double>& d,
                                       const std::vector<double>& e,
                                       int32_t max_iter,
                                       const std::vector<double>& exp_ev,
                                       const std::vector<double>& tols,
                                       const char* label) {
                    const size_t n = d.size();
                    std::vector<double> ev(n, 0.0), V(n * n, 0.0);
                    assert(prism_tridiag_ql_eigh(n, d.data(), e.data(), nullptr, max_iter, ev.data(), V.data()) == PRISM_OK);
                    for (size_t i = 0; i < n; ++i) {
                        assert(std::isfinite(ev[i]));
                        assert_near(ev[i], exp_ev[i], tols[i], label);
                    }
                    for (size_t i = 0; i < n; ++i) {
                        for (size_t j = 0; j < n; ++j) {
                            double dot = 0.0;
                            for (size_t r = 0; r < n; ++r) {
                                assert(std::isfinite(V[r * n + i]));
                                dot += V[r * n + i] * V[r * n + j];
                            }
                            assert_near(dot, (i == j) ? 1.0 : 0.0, 1e-12, label);
                        }
                    }
                };
                check_ql_tol(
                    {1e303, 0.0, 0.0, 0.0}, {1e303, 1e-9, 1e-9}, 60,
                    {-6.180339887498948e302, -1e-9, 1e-9, 1.618033988749895e303},
                    {1e291, 1e-22, 1e-22, 1e291}, "ql_block_scaled_tol_mi60_1e303");
                check_ql_tol(
                    {1e303, 0.0, 0.0, 0.0}, {1e292, 1e-10, 1e-10}, 60,
                    {-1e281, -1e-10, 1e-10, 1e303},
                    {1e269, 1e-23, 1e-23, 1e291}, "ql_block_scaled_tol_mi60_1e292");
                check_ql_tol(
                    {1e308, 0.0, 0.0, 0.0}, {1e296, 1e-9, 1e-9}, 60,
                    {-1e284, -1e-9, 1e-9, 1e308},
                    {1e272, 1e-22, 1e-22, 1e296}, "ql_block_scaled_tol_mi60_1e308");
                check_ql_tol(
                    {1e301, 0.0, 0.0, 0.0}, {1e301, 1e-10, 1e-10}, 60,
                    {-6.180339887498948e300, -1e-10, 1e-10, 1.618033988749895e301},
                    {1e289, 1e-23, 1e-23, 1e289}, "ql_block_scaled_tol_mi60_1e301");
                check_ql_tol(
                    {1e303, 0.0, 0.0, 0.0}, {1e292, 1e-9, 1e-9}, 1,
                    {-1e281, -1e-9, 1e-9, 1e303},
                    {1e269, 1e-22, 1e-22, 1e291}, "ql_block_scaled_tol_mi1");
                // sn=65 double-scaling path (kDown=1/256 then jacobi scale_down=1/16384).
                {
                    constexpr size_t kN65 = 65;
                    std::vector<double> d65(kN65, 0.0), e65(kN65 - 1, 1e-12), ev65(kN65, 0.0), V65(kN65 * kN65, 0.0);
                    d65[0] = 1e303;
                    e65[0] = 1e292;
                    e65[kN65 - 2] = 1e-9;
                    assert(prism_tridiag_ql_eigh(kN65, d65.data(), e65.data(), nullptr, 1, ev65.data(), V65.data()) == PRISM_OK);
                    assert_near(ev65[0], -1e281, 1e269, "ql_block_scaled_n65_ev0");
                    assert_near(ev65[1], -1e-9, 1e-14, "ql_block_scaled_n65_ev1");
                    assert_near(ev65[kN65 - 2], 1e-9, 1e-14, "ql_block_scaled_n65_ev63");
                    assert_near(ev65[kN65 - 1], 1e303, 1e291, "ql_block_scaled_n65_ev64");
                    for (size_t i = 0; i < kN65; ++i) assert(std::isfinite(ev65[i]));
                    for (size_t i = 0; i < kN65; ++i) {
                        for (size_t j = 0; j < kN65; ++j) {
                            double dot = 0.0;
                            for (size_t r = 0; r < kN65; ++r) {
                                assert(std::isfinite(V65[r * kN65 + i]));
                                dot += V65[r * kN65 + i] * V65[r * kN65 + j];
                            }
                            assert_near(dot, (i == j) ? 1.0 : 0.0, 1e-12, "ql_block_scaled_n65_ortho");
                        }
                    }
                }
                // Full prism_eigh(6) default path hitting block_scaled fallback at max_iter=60.
                {
                    constexpr size_t kN6 = 6;
                    double mat6[kN6 * kN6] = {};
                    mat6[0] = 1e303;
                    mat6[0 * kN6 + 1] = mat6[1 * kN6 + 0] = 1e303;
                    mat6[1 * kN6 + 2] = mat6[2 * kN6 + 1] = 1e-9;
                    mat6[2 * kN6 + 3] = mat6[3 * kN6 + 2] = 1e-9;
                    double ev6[kN6] = {}, V6[kN6 * kN6] = {};
                    assert(prism_eigh(kN6, mat6, ev6, V6) == PRISM_OK);
                    const double exp6[kN6] = {-6.180339887498948e302, -1e-9, 0.0, 0.0, 1e-9, 1.618033988749895e303};
                    const double tol6[kN6] = {1e291, 1e-22, 1e-22, 1e-22, 1e-22, 1e291};
                    for (size_t i = 0; i < kN6; ++i) {
                        assert(std::isfinite(ev6[i]));
                        assert_near(ev6[i], exp6[i], tol6[i], "eigh_n6_block_scaled_tol");
                    }
                    for (size_t i = 0; i < kN6; ++i) {
                        for (size_t j = 0; j < kN6; ++j) {
                            double dot = 0.0;
                            for (size_t r = 0; r < kN6; ++r) {
                                assert(std::isfinite(V6[r * kN6 + i]));
                                dot += V6[r * kN6 + i] * V6[r * kN6 + j];
                            }
                            assert_near(dot, (i == j) ? 1.0 : 0.0, 1e-12, "eigh_n6_block_scaled_tol_ortho");
                        }
                    }
                }
            }
        }
    }

    // 2. IEEE-754 hypot_d edge cases (host std::hypot branch; WASM branch verified in test_wasm_smoke.mjs).
    {
        const double inf = std::numeric_limits<double>::infinity();
        const double nan = std::numeric_limits<double>::quiet_NaN();
        assert(std::isnan(prism::rt::hypot_d(0.0, nan)));
        assert(std::isnan(prism::rt::hypot_d(nan, 0.0)));
        assert(std::isnan(prism::rt::hypot_d(nan, nan)));
        assert(std::isinf(prism::rt::hypot_d(inf, nan)) && prism::rt::hypot_d(inf, nan) > 0.0);
        assert(std::isinf(prism::rt::hypot_d(-inf, nan)) && prism::rt::hypot_d(-inf, nan) > 0.0);
        assert(std::isinf(prism::rt::hypot_d(nan, -inf)) && prism::rt::hypot_d(nan, -inf) > 0.0);
        assert(std::isinf(prism::rt::hypot_d(inf, inf)) && prism::rt::hypot_d(inf, inf) > 0.0);
        assert(std::isinf(prism::rt::hypot_d(-inf, inf)) && prism::rt::hypot_d(-inf, inf) > 0.0);
        const double z = prism::rt::hypot_d(-0.0, -0.0);
        assert(z == 0.0 && !std::signbit(z));
        assert(prism::rt::hypot_d(3.0, 4.0) == 5.0);
    }

    // 3. Duplicate-path hotspot sort stability in assess_security_posture (20 identical paths).
    {
        constexpr size_t kN = 20;
        const std::string p_str = "server.py";
        std::string src_str;
        for (int k = 0; k < 25; ++k) src_str += "alpha_" + std::to_string(k) + " = " + std::to_string(k) + "\n";
        std::vector<PrismBytes> ps(kN, as_bytes(p_str)), ss(kN, as_bytes(src_str));
        std::vector<uint32_t> fdefs(kN, 0u);
        PrismPostureResult pr{};
        pr.struct_size = sizeof(pr);
        PrismPostureHotspot hs[kN]{}, tbhs[kN]{};
        assert(prism_assess_security_posture(
                   ps.data(), ss.data(), fdefs.data(), kN, 0, 0, static_cast<uint32_t>(kN),
                   &pr, hs, kN, tbhs, kN) == PRISM_OK);
        assert(pr.hotspot_count == kN);
        assert(pr.tb_hotspot_count == kN);
        for (size_t i = 0; i < kN; ++i) {
            assert(hs[i].file_index == static_cast<uint32_t>(i));
            assert(tbhs[i].file_index == static_cast<uint32_t>(i));
        }
    }

    // 4. uint32_t defect count overflow guards in assess_security_posture (same band, pair, tb_defects).
    {
        const std::string src = "def compute_value():\n    return 42\n";
        const uint32_t max_u32 = std::numeric_limits<uint32_t>::max();
        const uint32_t f_ok[2] = {max_u32, 0u};
        const uint32_t f_ovf[2] = {max_u32, 1u};
        const PrismBytes ss[2] = {as_bytes(src), as_bytes(src)};
        PrismPostureResult pr{};
        pr.struct_size = sizeof(pr);

        // Same band (MODEL + MODEL) -> per_band_defects overflow (out left untouched)
        {
            const std::string p0 = "a.py", p1 = "b.py";
            const PrismBytes ps[2] = {as_bytes(p0), as_bytes(p1)};
            assert(prism_assess_security_posture(ps, ss, f_ok, 2, max_u32, 0, 5, &pr, nullptr, 0, nullptr, 0) == PRISM_OK);
            assert(pr.chromatic_pairs[0].defects == max_u32);
            pr.white_light_score = 77;
            assert(prism_assess_security_posture(ps, ss, f_ovf, 2, max_u32, 0, 5, &pr, nullptr, 0, nullptr, 0) == PRISM_ERR_OVERFLOW);
            assert(pr.white_light_score == 77);
        }
        // Major + minor pair (MODEL + TYPES) -> pair_defects overflow (out left untouched)
        {
            const std::string p0 = "a.py", p1 = "types.py";
            const PrismBytes ps[2] = {as_bytes(p0), as_bytes(p1)};
            assert(prism_assess_security_posture(ps, ss, f_ok, 2, max_u32, 0, 5, &pr, nullptr, 0, nullptr, 0) == PRISM_OK);
            assert(pr.chromatic_pairs[0].defects == max_u32);
            pr.white_light_score = 77;
            assert(prism_assess_security_posture(ps, ss, f_ovf, 2, max_u32, 0, 5, &pr, nullptr, 0, nullptr, 0) == PRISM_ERR_OVERFLOW);
            assert(pr.white_light_score == 77);
        }
        // Distinct non-paired trust-boundary bands (CONTROLLER + ARCH) -> tb_defects overflow (out left untouched)
        {
            const std::string p0 = "server.py", p1 = "arch.md";
            const PrismBytes ps[2] = {as_bytes(p0), as_bytes(p1)};
            assert(prism_assess_security_posture(ps, ss, f_ok, 2, max_u32, 0, 5, &pr, nullptr, 0, nullptr, 0) == PRISM_OK);
            pr.white_light_score = 77;
            assert(prism_assess_security_posture(ps, ss, f_ovf, 2, max_u32, 0, 5, &pr, nullptr, 0, nullptr, 0) == PRISM_ERR_OVERFLOW);
            assert(pr.white_light_score == 77);
        }
    }
}

} // namespace

int main(int argc, char** argv) {
    const char* path = argc > 1 ? argv[1] : "tests/_refactor_oracle_abc/goldens/kernels_p.json";
    std::ifstream ifs(path);
    if (!ifs) {
        std::fprintf(stderr, "Cannot open oracle JSON: %s\n", path);
        return 2;
    }
    std::ostringstream oss;
    oss << ifs.rdbuf();
    mini_json::Value root = mini_json::parse(oss.str());

    run_oracle_checks(root);
    run_error_checks();
    run_regression_checks();

    // Multi-threaded concurrent execution stress (TSan gate)
    std::vector<std::thread> threads;
    for (int t = 0; t < 4; ++t) {
        threads.emplace_back([&]() {
            for (int iter = 0; iter < 5; ++iter) {
                run_oracle_checks(root);
            }
        });
    }
    for (auto& th : threads) th.join();

    std::printf("test_kernels_oracle: PASS (all 12 kernel groups + error paths + 4-thread stress)\n");
    return 0;
}
