// Stage 2 Leaf Kernel 2: 12-pole spectrum (`prism/bands.py`) + White-Light Security Refraction
// (`prism/defects.py::assess_security_posture`). Libc-only C++20, -fno-exceptions -fno-rtti.
#ifndef PRISM_NATIVE_KERNELS_BANDS_POSTURE_HPP
#define PRISM_NATIVE_KERNELS_BANDS_POSTURE_HPP

#include <stddef.h>
#include <stdint.h>
#include "bands_data.hpp"
#include "common_ds.hpp"
#include "prism_kernels.h"
#include "skeleton_leaf.hpp"
#include "wasm_rt.hpp"

namespace prism::bands {

using prism::ds::Buf;
using prism::ds::ByteSpan;
using prism::ds::SpanMap;

template <typename Entry>
inline const Entry* bsearch_str_table(const Entry* arr, size_t n, ByteSpan key) noexcept {
    size_t lo = 0, hi = n;
    while (lo < hi) {
        size_t mid = lo + (hi - lo) / 2u;
        const Entry& e = arr[mid];
        const size_t min_len = e.key_len < key.len ? e.key_len : key.len;
        int c = min_len ? prism::rt::mem_cmp(e.key, key.ptr, min_len) : 0;
        if (c == 0) {
            if (e.key_len == key.len) return &e;
            c = (e.key_len < key.len) ? -1 : 1;
        }
        if (c < 0) lo = mid + 1u;
        else hi = mid;
    }
    return nullptr;
}

inline uint8_t classify_pole(ByteSpan tok) noexcept {
    if (tok.len == 0) return PRISM_POLE_ENT;
    const uint8_t c0 = tok.ptr[0];
    if (c0 == '\\') {
        if (tok.len == 1) return PRISM_POLE_BND;
        if (auto* e = bsearch_str_table(prism::bands_data::kLatexPoleMap, sizeof(prism::bands_data::kLatexPoleMap) / sizeof(prism::bands_data::kLatexPoleMap[0]), tok)) {
            return e->pole;
        }
        size_t rlen = tok.len;
        while (rlen > 0 && tok.ptr[rlen - 1] == '*') --rlen;
        uint8_t low_buf[64];
        if (rlen <= sizeof(low_buf)) {
            for (size_t i = 0; i < rlen; ++i) low_buf[i] = prism::ds::ascii_lower(tok.ptr[i]);
            ByteSpan rlow{low_buf, rlen};
            if (auto* e = bsearch_str_table(prism::bands_data::kLatexPoleMap, sizeof(prism::bands_data::kLatexPoleMap) / sizeof(prism::bands_data::kLatexPoleMap[0]), rlow)) {
                return e->pole;
            }
        }
        ByteSpan rtok{tok.ptr, rlen};
        constexpr size_t kLayN = sizeof(prism::bands_data::kLatexLayout) / sizeof(prism::bands_data::kLatexLayout[0]);
        if (bsearch_str_table(prism::bands_data::kLatexLayout, kLayN, tok) ||
            bsearch_str_table(prism::bands_data::kLatexLayout, kLayN, rtok)) {
            return PRISM_POLE_BND;
        }
        size_t lstart = 0;
        while (lstart < rlen && tok.ptr[lstart] == '\\') ++lstart;
        if (rlen - lstart <= sizeof(low_buf)) {
            for (size_t i = lstart; i < rlen; ++i) low_buf[i - lstart] = prism::ds::ascii_lower(tok.ptr[i]);
            ByteSpan stem{low_buf, rlen - lstart};
            constexpr size_t kAnomN = sizeof(prism::bands_data::kAnomalyWords) / sizeof(prism::bands_data::kAnomalyWords[0]);
            if (bsearch_str_table(prism::bands_data::kAnomalyWords, kAnomN, stem)) {
                return PRISM_POLE_ERR;
            }
        }
        return PRISM_POLE_BND;
    }
    if (c0 == '\n') return PRISM_POLE_BND;
    if (c0 < 0x80u) {
        if (prism::ds::is_ascii_digit(c0)) return PRISM_POLE_MAG;
    } else {
        size_t p0 = 0;
        if (prism::ds::is_py_isdigit_cp(prism::ds::utf8_next(tok.ptr, tok.len, p0))) return PRISM_POLE_MAG;
    }
    constexpr size_t kPunctN = sizeof(prism::bands_data::kPunctPole) / sizeof(prism::bands_data::kPunctPole[0]);
    if (auto* pe = bsearch_str_table(prism::bands_data::kPunctPole, kPunctN, tok)) {
        return pe->pole;
    }

    // Word lookup (stack fast path for <= 128 bytes)
    uint8_t stack_low[128];
    Buf<uint8_t> heap_low;
    uint8_t* low_ptr = stack_low;
    if (tok.len > sizeof(stack_low)) {
        if (!heap_low.reserve(tok.len)) return PRISM_POLE_ENT;
        low_ptr = heap_low.data;
    }
    bool has_sep = false;
    for (size_t i = 0; i < tok.len; ++i) {
        uint8_t c = prism::ds::ascii_lower(tok.ptr[i]);
        low_ptr[i] = c;
        if (c == '_' || c == '-') has_sep = true;
    }
    ByteSpan low{low_ptr, tok.len};
    constexpr size_t kWordN = sizeof(prism::bands_data::kWordRankPole) / sizeof(prism::bands_data::kWordRankPole[0]);
    if (auto* we = bsearch_str_table(prism::bands_data::kWordRankPole, kWordN, low)) {
        return we->pole;
    }
    if (has_sep) {
        uint8_t best_rank = 99u;
        uint8_t best_pole = 255u;
        size_t i = 0;
        while (i < low.len) {
            while (i < low.len && (low.ptr[i] == '_' || low.ptr[i] == '-')) ++i;
            size_t j = i;
            while (j < low.len && low.ptr[j] != '_' && low.ptr[j] != '-') ++j;
            if (j > i) {
                if (auto* pe = bsearch_str_table(prism::bands_data::kWordRankPole, kWordN, ByteSpan{low.ptr + i, j - i})) {
                    if (pe->rank < best_rank) {
                        best_rank = pe->rank;
                        best_pole = pe->pole;
                    }
                }
            }
            i = j;
        }
        if (best_pole != 255u) return best_pole;
    }
    if (tok.len >= 2 && prism::ds::is_ascii_upper(c0)) {
        for (size_t i = 1; i < tok.len; ++i) {
            if (prism::ds::is_ascii_lower(tok.ptr[i])) return PRISM_POLE_BND;
        }
    }
    return PRISM_POLE_ENT;
}

inline bool is_latex_layout_tok(ByteSpan tok) noexcept {
    if (tok.len == 0 || tok.ptr[0] != '\\') return false;
    constexpr size_t kLayN = sizeof(prism::bands_data::kLatexLayout) / sizeof(prism::bands_data::kLatexLayout[0]);
    if (bsearch_str_table(prism::bands_data::kLatexLayout, kLayN, tok)) return true;
    size_t rlen = tok.len;
    while (rlen > 0 && tok.ptr[rlen - 1] == '*') --rlen;
    return rlen != tok.len && bsearch_str_table(prism::bands_data::kLatexLayout, kLayN, ByteSpan{tok.ptr, rlen}) != nullptr;
}

inline PrismStatus compute_text_spectrum(ByteSpan src, ByteSpan path, PrismSpectrumResult* out) noexcept {
    if (!out) return PRISM_ERR_INVALID_ARG;
    if (out->struct_size < sizeof(PrismSpectrumResult)) return PRISM_ERR_ABI_MISMATCH;
    if (src.len > 0 && !src.ptr) return PRISM_ERR_INVALID_ARG;
    if (path.len > 0 && !path.ptr) return PRISM_ERR_INVALID_ARG;

    SpanMap<uint64_t> tok_counts;
    if (!tok_counts.init(256u)) return PRISM_ERR_NOMEM;

    uint64_t lex_tokens = 0;
    size_t i = 0;
    while (i < src.len) {
        const uint8_t b = src.ptr[i];
        size_t tstart = i;
        size_t tend = i;
        bool emit = false;
        if (prism::ds::is_ascii_alpha(b) || b == '_') {
            tend = i + 1;
            while (tend < src.len && prism::ds::is_ascii_word(src.ptr[tend])) ++tend;
            emit = true;
        } else if (b == '\n') {
            tend = i + 1;
            while (tend < src.len && (src.ptr[tend] == ' ' || src.ptr[tend] == '\t')) ++tend;
            emit = true;
        } else if (prism::ds::is_ascii_digit(b)) {
            tend = i + 1;
            while (tend < src.len) {
                if (src.ptr[tend] < 0x80u) {
                    if (prism::ds::is_ascii_digit(src.ptr[tend])) ++tend;
                    else break;
                } else {
                    size_t tmp = tend;
                    if (prism::ds::is_py_decimal_cp(prism::ds::utf8_next(src.ptr, src.len, tmp))) tend = tmp;
                    else break;
                }
            }
            if (tend + 1 < src.len && src.ptr[tend] == '.') {
                size_t dp = tend + 1;
                bool has_dig = false;
                if (src.ptr[dp] < 0x80u) {
                    if (prism::ds::is_ascii_digit(src.ptr[dp])) { has_dig = true; ++dp; }
                } else {
                    size_t tmp = dp;
                    if (prism::ds::is_py_decimal_cp(prism::ds::utf8_next(src.ptr, src.len, tmp))) { has_dig = true; dp = tmp; }
                }
                if (has_dig) {
                    tend = dp;
                    while (tend < src.len) {
                        if (src.ptr[tend] < 0x80u) {
                            if (prism::ds::is_ascii_digit(src.ptr[tend])) ++tend;
                            else break;
                        } else {
                            size_t tmp = tend;
                            if (prism::ds::is_py_decimal_cp(prism::ds::utf8_next(src.ptr, src.len, tmp))) tend = tmp;
                            else break;
                        }
                    }
                }
            }
            emit = true;
        } else if (b == '\\') {
            size_t j = i + 1;
            while (j < src.len && prism::ds::is_ascii_alpha(src.ptr[j])) ++j;
            if (j - (i + 1) >= 2u) {
                if (j < src.len && src.ptr[j] == '*') ++j;
                tend = j;
                emit = true;
            } else {
                tend = i + 1;
                emit = true; // matches [^\sA-Za-z0-9_]
            }
        } else if (i + 1 < src.len &&
                   ((b == '=' && src.ptr[i + 1] == '=') ||
                    (b == '!' && src.ptr[i + 1] == '=') ||
                    (b == '<' && src.ptr[i + 1] == '=') ||
                    (b == '>' && src.ptr[i + 1] == '=') ||
                    (b == '-' && src.ptr[i + 1] == '>') ||
                    (b == ':' && src.ptr[i + 1] == '=') ||
                    (b == '*' && src.ptr[i + 1] == '*') ||
                    (b == '/' && src.ptr[i + 1] == '/'))) {
            tend = i + 2;
            emit = true;
        } else if (b < 0x80u) {
            if (!prism::ds::is_py_space(b)) {
                tend = i + 1;
                emit = true;
            } else {
                tend = i + 1;
            }
        } else {
            size_t next = i;
            uint32_t cp = prism::ds::utf8_next(src.ptr, src.len, next);
            if (prism::ds::is_py_decimal_cp(cp)) {
                tend = next;
                while (tend < src.len) {
                    if (src.ptr[tend] < 0x80u) {
                        if (prism::ds::is_ascii_digit(src.ptr[tend])) ++tend;
                        else break;
                    } else {
                        size_t tmp = tend;
                        if (prism::ds::is_py_decimal_cp(prism::ds::utf8_next(src.ptr, src.len, tmp))) tend = tmp;
                        else break;
                    }
                }
                if (tend + 1 < src.len && src.ptr[tend] == '.') {
                    size_t dp = tend + 1;
                    bool has_dig = false;
                    if (src.ptr[dp] < 0x80u) {
                        if (prism::ds::is_ascii_digit(src.ptr[dp])) { has_dig = true; ++dp; }
                    } else {
                        size_t tmp = dp;
                        if (prism::ds::is_py_decimal_cp(prism::ds::utf8_next(src.ptr, src.len, tmp))) { has_dig = true; dp = tmp; }
                    }
                    if (has_dig) {
                        tend = dp;
                        while (tend < src.len) {
                            if (src.ptr[tend] < 0x80u) {
                                if (prism::ds::is_ascii_digit(src.ptr[tend])) ++tend;
                                else break;
                            } else {
                                size_t tmp = tend;
                                if (prism::ds::is_py_decimal_cp(prism::ds::utf8_next(src.ptr, src.len, tmp))) tend = tmp;
                                else break;
                            }
                        }
                    }
                }
                emit = true;
            } else {
                tend = next;
                if (!prism::ds::is_py_space(cp)) {
                    emit = true;
                }
            }
        }

        if (emit) {
            uint64_t* slot = tok_counts.upsert(src.ptr + tstart, tend - tstart);
            if (!slot) return PRISM_ERR_NOMEM;
            *slot += 1u;
            ++lex_tokens;
            if (*slot > static_cast<uint64_t>(UINT32_MAX) ||
                lex_tokens > static_cast<uint64_t>(UINT32_MAX)) {
                return PRISM_ERR_OVERFLOW;
            }
        }
        i = tend;
    }

    // Shannon entropy H
    double h_sum = 0.0;
    if (lex_tokens > 0) {
        const double tot = static_cast<double>(lex_tokens);
        for (size_t s = 0; s < tok_counts.cap; ++s) {
            if (!tok_counts.table[s].used) continue;
            const double p = static_cast<double>(tok_counts.table[s].val) / tot;
            h_sum += p * prism::rt::log2_d(p);
        }
    }
    const double h_bits = (lex_tokens > 0) ? prism::rt::round_ndigits(-h_sum, 3) : 0.0;

    // Semantic pole counting
    uint64_t bc[12] = {0};
    uint64_t n_sem = 0;
    for (size_t s = 0; s < tok_counts.cap; ++s) {
        if (!tok_counts.table[s].used) continue;
        const ByteSpan tok{tok_counts.table[s].ptr, tok_counts.table[s].len};
        const uint64_t cnt = tok_counts.table[s].val;
        const uint8_t c0 = tok.ptr[0];
        bool is_sem = false;
        if (prism::ds::is_ascii_alpha(c0) || c0 == '_' || prism::ds::is_ascii_digit(c0)) {
            is_sem = true;
        } else if (c0 == '\\' && tok.len >= 3) {
            is_sem = true;
        } else if (c0 >= 0x80u) {
            size_t p0 = 0;
            if (prism::ds::is_py_decimal_cp(prism::ds::utf8_next(tok.ptr, tok.len, p0))) {
                is_sem = true;
            }
        }
        if (!is_sem) continue;
        if (c0 == '\\' && is_latex_layout_tok(tok)) continue;
        if (n_sem > static_cast<uint64_t>(UINT32_MAX) - cnt) return PRISM_ERR_OVERFLOW;
        n_sem += cnt;
        const uint8_t pole = classify_pole(tok);
        if (bc[pole] > static_cast<uint64_t>(UINT32_MAX) - cnt) return PRISM_ERR_OVERFLOW;
        bc[pole] += cnt;
    }

    prism::rt::mem_set(out, 0, sizeof(PrismSpectrumResult));
    out->struct_size = static_cast<uint32_t>(sizeof(PrismSpectrumResult));
    out->lex_tokens = static_cast<uint32_t>(lex_tokens);
    out->semantic_tokens = static_cast<uint32_t>(n_sem);
    out->shannon_entropy_h = h_bits;

    if (n_sem == 0) {
        out->risk_tier = PRISM_RISK_LOW;
        out->est_rework_prob = 0.15;
        out->recommended_preset = PRISM_PRESET_LEAN_POCKET;
        return PRISM_OK;
    }

    const double dn = static_cast<double>(n_sem);
    for (size_t p = 0; p < 12; ++p) {
        out->pole_shares[p] = prism::rt::round_ndigits(static_cast<double>(bc[p]) / dn, 4);
    }
    const double bnd = out->pole_shares[PRISM_POLE_BND];
    const double pressure = out->pole_shares[PRISM_POLE_SEP] + out->pole_shares[PRISM_POLE_ORD] + out->pole_shares[PRISM_POLE_END];
    const double ratio = prism::rt::round_ndigits(pressure / (bnd + 0.01), 3);
    const double mag_tru = prism::rt::round_ndigits(out->pole_shares[PRISM_POLE_MAG] + out->pole_shares[PRISM_POLE_TRU], 4);
    const bool mag_tru_deficit = (n_sem >= 40u) && (mag_tru < 0.055);

    // Check frontend suffixes (.ts, .tsx, .js, .jsx, .css, .html), case-insensitive ASCII.
    bool is_fe = false;
    static constexpr const char* kFe[6] = {".ts", ".tsx", ".js", ".jsx", ".css", ".html"};
    for (const char* ext : kFe) {
        const size_t elen = prism::rt::c_strlen(ext);
        if (path.len >= elen) {
            bool match = true;
            for (size_t k = 0; k < elen; ++k) {
                if (prism::ds::ascii_lower(path.ptr[path.len - elen + k]) != static_cast<uint8_t>(ext[k])) {
                    match = false;
                    break;
                }
            }
            if (match) { is_fe = true; break; }
        }
    }
    const double elev_th = is_fe ? 0.30 : 0.75;
    const double high_th = is_fe ? 0.60 : 1.35;
    double raw_score = ratio / (high_th * 1.35 > 0.1 ? high_th * 1.35 : 0.1);
    if (mag_tru_deficit) raw_score += 0.14;
    if (raw_score < 0.0) raw_score = 0.0;
    if (raw_score > 1.0) raw_score = 1.0;
    const double risk_score = prism::rt::round_ndigits(raw_score, 3);

    uint8_t tier = PRISM_RISK_LOW;
    if (ratio >= high_th || risk_score >= 0.72) tier = PRISM_RISK_HIGH;
    else if (ratio >= elev_th || mag_tru_deficit || risk_score >= 0.42) tier = PRISM_RISK_ELEVATED;

    double ep = 0.16 + 0.56 * risk_score;
    if (ep < 0.14) ep = 0.14;
    if (ep > 0.75) ep = 0.75;
    const double est_prob = prism::rt::round_ndigits(ep, 3);

    uint8_t preset = PRISM_PRESET_LEAN_POCKET;
    if (tier == PRISM_RISK_HIGH) preset = (n_sem >= 600u) ? PRISM_PRESET_DECOMPRESSED_FOCUS : PRISM_PRESET_SEAM_SHIELD;
    else if (tier == PRISM_RISK_ELEVATED) preset = PRISM_PRESET_SEAM_SHIELD;

    out->risk_tier = tier;
    out->recommended_preset = preset;
    out->bnd_pct = prism::rt::round_ndigits(bnd * 100.0, 1);
    out->pressure_pct = prism::rt::round_ndigits(prism::rt::round_ndigits(pressure, 4) * 100.0, 1);
    out->tru_mag_pct = prism::rt::round_ndigits(mag_tru * 100.0, 1);
    out->rework_risk_r = ratio;
    out->risk_score = risk_score;
    out->est_rework_prob = est_prob;
    return PRISM_OK;
}

// Exact port of prism.defects._TRUST_BOUNDARY_CODE_RX.search(src) (case-sensitive).
// Uses first-byte dispatch + compile-time pattern lengths for O(N) fast scanning.
inline bool has_trust_boundary_code(ByteSpan src) noexcept {
    struct Pat { const char* s; uint8_t len; uint8_t last_w; };
    auto is_w_at = [&](size_t pos) noexcept -> bool {
        if (pos >= src.len) return false;
        const uint8_t c = src.ptr[pos];
        if (c < 0x80u) return prism::ds::is_ascii_word(c);
        size_t tmp = pos;
        return prism::ds::is_py_word_cp(prism::ds::utf8_next(src.ptr, src.len, tmp));
    };
    auto is_w_before = [&](size_t pos) noexcept -> bool {
        if (pos == 0) return false;
        const uint8_t prev = src.ptr[pos - 1];
        if (prev < 0x80u) return prism::ds::is_ascii_word(prev);
        size_t st = pos - 1;
        while (st > 0 && (src.ptr[st] & 0xC0u) == 0x80u) --st;
        size_t tmp = st;
        return prism::ds::is_py_word_cp(prism::ds::utf8_next(src.ptr, src.len, tmp));
    };
    auto check_list = [&](size_t i, const Pat* list, size_t n) noexcept -> bool {
        const size_t rem = src.len - i;
        for (size_t k = 0; k < n; ++k) {
            if (rem >= list[k].len &&
                prism::rt::mem_cmp(src.ptr + i, list[k].s, list[k].len) == 0) {
                const bool after_w = is_w_at(i + list[k].len);
                if (static_cast<bool>(list[k].last_w) != after_w) return true;
            }
        }
        return false;
    };

    static constexpr Pat kA[] = {{"aiohttp", 7, 1}};
    static constexpr Pat kC[] = {{"chmod", 5, 1}, {"cors", 4, 1}, {"cryptography", 12, 1}, {"csrf", 4, 1}, {"cursor.execute", 14, 1}};
    static constexpr Pat kE[] = {{"eval(", 5, 0}, {"exec(", 5, 0}, {"extractall", 10, 1}};
    static constexpr Pat kF[] = {{"fernet", 6, 1}};
    static constexpr Pat kH[] = {{"hashlib", 7, 1}, {"hmac.", 5, 0}, {"httpx", 5, 1}};
    static constexpr Pat kJ[] = {{"jwt", 3, 1}};
    static constexpr Pat kM[] = {{"marshal.loads", 13, 1}};
    static constexpr Pat kO[] = {{"oauth", 5, 1}, {"os.open", 7, 1}, {"os.popen", 8, 1}, {"os.rename", 9, 1}, {"os.replace", 10, 1}, {"os.system", 9, 1}};
    static constexpr Pat kP[] = {{"pickle.loads", 12, 1}, {"pickle.load", 11, 1}, {"psycopg", 7, 1}};
    static constexpr Pat kR[] = {{"requests.", 9, 0}};
    static constexpr Pat kS[] = {{"sandbox", 7, 1}, {"seccomp", 7, 1}, {"secrets.", 8, 0}, {"shelve", 6, 1},
                                 {"shutil.unpack_archive", 21, 1}, {"socket.", 7, 0}, {"sqlalchemy", 10, 1},
                                 {"sqlite3", 7, 1}, {"ssl.", 4, 0}, {"subprocess", 10, 1}};
    static constexpr Pat kT[] = {{"tarfile", 7, 1}, {"tempfile.mkstemp", 16, 1}, {"tls", 3, 1}};
    static constexpr Pat kU[] = {{"urllib.", 7, 0}};
    static constexpr Pat kY[] = {{"yaml.load", 9, 1}, {"yaml.safe_load", 14, 1}};
    static constexpr Pat kZ[] = {{"zipfile", 7, 1}};

    for (size_t i = 0; i < src.len; ++i) {
        const uint8_t c = src.ptr[i];
        if (c < 'a' || c > 'z') continue;
        bool hit = false;
        switch (c) {
        case 'a': if (!is_w_before(i)) hit = check_list(i, kA, 1); break;
        case 'c': if (!is_w_before(i)) hit = check_list(i, kC, 5); break;
        case 'e': if (!is_w_before(i)) hit = check_list(i, kE, 3); break;
        case 'f': if (!is_w_before(i)) hit = check_list(i, kF, 1); break;
        case 'h': if (!is_w_before(i)) hit = check_list(i, kH, 3); break;
        case 'j': if (!is_w_before(i)) hit = check_list(i, kJ, 1); break;
        case 'm': if (!is_w_before(i)) hit = check_list(i, kM, 1); break;
        case 'o': if (!is_w_before(i)) hit = check_list(i, kO, 6); break;
        case 'p': if (!is_w_before(i)) hit = check_list(i, kP, 3); break;
        case 'r': if (!is_w_before(i)) hit = check_list(i, kR, 1); break;
        case 's': if (!is_w_before(i)) hit = check_list(i, kS, 10); break;
        case 't': if (!is_w_before(i)) hit = check_list(i, kT, 3); break;
        case 'u': if (!is_w_before(i)) hit = check_list(i, kU, 1); break;
        case 'y': if (!is_w_before(i)) hit = check_list(i, kY, 2); break;
        case 'z': if (!is_w_before(i)) hit = check_list(i, kZ, 1); break;
        default: break;
        }
        if (hit) return true;
    }
    return false;
}

inline uint8_t score_to_grade(int32_t score) noexcept {
    if (score >= 85) return 'A';
    if (score >= 72) return 'B';
    if (score >= 58) return 'C';
    if (score >= 42) return 'D';
    return 'F';
}

inline PrismStatus assess_security_posture(
    const PrismBytes* paths,
    const PrismBytes* srcs,
    const uint32_t* file_defect_counts,
    size_t file_count,
    uint32_t total_defects,
    uint32_t dependency_cycles,
    uint32_t top_hotspots,
    PrismPostureResult* out,
    PrismPostureHotspot* out_hotspots,
    size_t hotspots_cap,
    PrismPostureHotspot* out_tb_hotspots,
    size_t tb_hotspots_cap
) noexcept {
    if (!out) return PRISM_ERR_INVALID_ARG;
    if (out->struct_size < sizeof(PrismPostureResult)) return PRISM_ERR_ABI_MISMATCH;
    if (file_count > 0 && (!paths || !srcs)) return PRISM_ERR_INVALID_ARG;
    if (file_count > static_cast<size_t>(UINT32_MAX)) return PRISM_ERR_OVERFLOW;
    for (size_t i = 0; i < file_count; ++i) {
        if (paths[i].len > 0 && !paths[i].ptr) return PRISM_ERR_INVALID_ARG;
        if (srcs[i].len > 0 && !srcs[i].ptr) return PRISM_ERR_INVALID_ARG;
    }

    // Sort file indices by path bytes (matches Python sorted(sources_by_path.items())).
    Buf<uint32_t> order;
    if (!order.reserve(file_count)) return PRISM_ERR_NOMEM;
    for (uint32_t i = 0; i < static_cast<uint32_t>(file_count); ++i) order.push(i);
    prism::ds::sort_span(order.span(), [&](uint32_t a, uint32_t b) {
        const int c = prism::ds::cmp_bytes(
            ByteSpan{paths[a].ptr, paths[a].len}, ByteSpan{paths[b].ptr, paths[b].len});
        if (c != 0) return c < 0;
        return a < b;
    });

    uint64_t per_band_toks[12] = {0};
    uint32_t per_band_files[12] = {0};
    uint64_t per_band_sem[12] = {0};
    double per_band_bnd[12] = {0.0};
    double per_band_press[12] = {0.0};
    uint64_t per_band_defects[12] = {0};

    double pole_totals[12] = {0.0};
    uint64_t total_sem_toks = 0;
    double weighted_h = 0.0;
    double weighted_risk = 0.0;
    uint32_t high_risk_files = 0;
    uint32_t elevated_risk_files = 0;
    uint32_t prod_files = 0;

    uint32_t tb_files = 0;
    uint64_t tb_sem_toks = 0;
    double tb_bnd_toks = 0.0;
    double tb_press_toks = 0.0;
    double tb_tru_err_toks = 0.0;
    uint32_t tb_high_risk = 0;
    uint64_t tb_defects = 0;

    Buf<PrismPostureHotspot> hotspots;
    Buf<PrismPostureHotspot> tb_hotspots;

    for (size_t oi = 0; oi < file_count; ++oi) {
        const uint32_t idx = order[oi];
        const ByteSpan path{paths[idx].ptr, paths[idx].len};
        const ByteSpan src{srcs[idx].ptr, srcs[idx].len};
        if (src.len == 0) continue;

        bool ok = true;
        const uint8_t band = prism::skel::infer_se_band_one(path, ByteSpan{}, &ok);
        if (!ok) return PRISM_ERR_NOMEM;

        // Trap 1 parity: assess_security_posture uses max(1, len(src) // 4) in CODE POINTS!
        const size_t cp_len = prism::ds::utf8_codepoint_len(src.ptr, src.len);
        const uint64_t raw_toks = (cp_len / 4u) >= 1u ? (cp_len / 4u) : 1u;
        const uint32_t f_def = file_defect_counts ? file_defect_counts[idx] : 0u;

        per_band_toks[band] += raw_toks;
        per_band_files[band] += 1u;
        per_band_defects[band] += f_def;
        if (per_band_defects[band] > static_cast<uint64_t>(UINT32_MAX)) return PRISM_ERR_OVERFLOW;

        if (band == PRISM_BAND_UNIT || band == PRISM_BAND_INTEGRATION) continue;

        PrismSpectrumResult sp{};
        sp.struct_size = static_cast<uint32_t>(sizeof(PrismSpectrumResult));
        PrismStatus st = compute_text_spectrum(src, path, &sp);
        if (st != PRISM_OK) return st;
        if (sp.semantic_tokens == 0) continue;

        const double dst = static_cast<double>(sp.semantic_tokens);
        prod_files += 1u;
        total_sem_toks += sp.semantic_tokens;
        weighted_h += sp.shannon_entropy_h * dst;
        weighted_risk += sp.risk_score * dst;
        for (size_t p = 0; p < 12; ++p) pole_totals[p] += sp.pole_shares[p] * dst;

        const double f_bnd = sp.pole_shares[PRISM_POLE_BND] * dst;
        const double f_press = (sp.pole_shares[PRISM_POLE_SEP] + sp.pole_shares[PRISM_POLE_ORD] + sp.pole_shares[PRISM_POLE_END]) * dst;
        const double f_te = (sp.pole_shares[PRISM_POLE_TRU] + sp.pole_shares[PRISM_POLE_ERR]) * dst;

        per_band_sem[band] += sp.semantic_tokens;
        per_band_bnd[band] += f_bnd;
        per_band_press[band] += f_press;

        if (sp.risk_tier == PRISM_RISK_HIGH) high_risk_files += 1u;
        else if (sp.risk_tier == PRISM_RISK_ELEVATED) elevated_risk_files += 1u;

        const bool is_tb = (band == PRISM_BAND_ARCH || band == PRISM_BAND_CONTRACT || band == PRISM_BAND_CONTROLLER) ||
                           has_trust_boundary_code(src);
        if (is_tb) {
            tb_files += 1u;
            tb_sem_toks += sp.semantic_tokens;
            tb_bnd_toks += f_bnd;
            tb_press_toks += f_press;
            tb_tru_err_toks += f_te;
            tb_defects += f_def;
            if (tb_defects > static_cast<uint64_t>(UINT32_MAX)) return PRISM_ERR_OVERFLOW;
            if (sp.risk_tier == PRISM_RISK_HIGH) tb_high_risk += 1u;
        }

        if (sp.semantic_tokens >= 40u) {
            PrismPostureHotspot row{};
            row.file_index = idx;
            row.semantic_tokens = sp.semantic_tokens;
            row.band = band;
            row.is_trust_boundary = is_tb ? 1u : 0u;
            row.risk_score = sp.risk_score;
            row.pressure_to_bnd_r = sp.rework_risk_r;
            row.bnd_pct = sp.bnd_pct;
            row.pressure_pct = sp.pressure_pct;
            if (!hotspots.push(row)) return PRISM_ERR_NOMEM;
            if (is_tb && !tb_hotspots.push(row)) return PRISM_ERR_NOMEM;
        }
    }

    uint64_t sum_band_toks = 0;
    uint64_t major_toks = 0;
    uint64_t minor_toks = 0;
    // Major bands: MODEL(0), CONTROLLER(2), VIEW(4), INTEGRATION(6), DOMAIN(8), PROCESS(10)
    // Minor bands: TYPES(1), CONTRACT(3), INTERACTION(5), UNIT(7), ARCH(9), DEVOPS(11)
    for (size_t b = 0; b < 12; ++b) {
        sum_band_toks += per_band_toks[b];
        if ((b & 1u) == 0u) major_toks += per_band_toks[b];
        else minor_toks += per_band_toks[b];
    }
    const double total_band_toks = static_cast<double>(sum_band_toks > 0 ? sum_band_toks : 1u);

    // Validate chromatic pair defect sums before mutating `out` so errors leave `out` intact.
    for (size_t pair_i = 0; pair_i < 6; ++pair_i) {
        const uint8_t maj = static_cast<uint8_t>(pair_i * 2u);
        const uint8_t min_ = static_cast<uint8_t>(pair_i * 2u + 1u);
        if (per_band_defects[maj] + per_band_defects[min_] > static_cast<uint64_t>(UINT32_MAX)) {
            return PRISM_ERR_OVERFLOW;
        }
    }

    prism::rt::mem_set(out, 0, sizeof(PrismPostureResult));
    out->struct_size = static_cast<uint32_t>(sizeof(PrismPostureResult));
    for (size_t b = 0; b < 12; ++b) {
        out->se_band_pcts[b] = prism::rt::round_ndigits(100.0 * static_cast<double>(per_band_toks[b]) / total_band_toks, 1);
    }
    const double unit_band_pct = prism::rt::round_ndigits(out->se_band_pcts[PRISM_BAND_UNIT] + out->se_band_pcts[PRISM_BAND_INTEGRATION], 1);
    const double major_pct = prism::rt::round_ndigits(100.0 * static_cast<double>(major_toks) / total_band_toks, 1);
    const double minor_pct = prism::rt::round_ndigits(100.0 * static_cast<double>(minor_toks) / total_band_toks, 1);

    const double denom = static_cast<double>(total_sem_toks > 0 ? total_sem_toks : 1u);
    for (size_t p = 0; p < 12; ++p) {
        out->poles_12_pct[p] = prism::rt::round_ndigits(100.0 * pole_totals[p] / denom, 2);
    }
    const double bnd_pct = out->poles_12_pct[PRISM_POLE_BND];
    const double pressure_pct = prism::rt::round_ndigits(
        out->poles_12_pct[PRISM_POLE_SEP] + out->poles_12_pct[PRISM_POLE_ORD] + out->poles_12_pct[PRISM_POLE_END], 2);
    const double tru_pct = out->poles_12_pct[PRISM_POLE_TRU];
    const double err_pct = out->poles_12_pct[PRISM_POLE_ERR];
    const double ord_pct = out->poles_12_pct[PRISM_POLE_ORD];
    const double r_ratio = total_sem_toks ? prism::rt::round_ndigits(pressure_pct / (bnd_pct + 1.0), 3) : 0.0;
    const double prod_denom = static_cast<double>(prod_files > 0 ? prod_files : 1u);
    const double high_risk_pct = prism::rt::round_ndigits(100.0 * static_cast<double>(high_risk_files) / prod_denom, 1);

    double tb_bnd_pct, tb_press_pct, tb_tru_err_pct, tb_r, tb_hi_pct;
    if (tb_sem_toks > 0) {
        const double d = static_cast<double>(tb_sem_toks);
        tb_bnd_pct = prism::rt::round_ndigits(100.0 * tb_bnd_toks / d, 2);
        tb_press_pct = prism::rt::round_ndigits(100.0 * tb_press_toks / d, 2);
        tb_tru_err_pct = prism::rt::round_ndigits(100.0 * tb_tru_err_toks / d, 2);
        tb_r = prism::rt::round_ndigits(tb_press_pct / (tb_bnd_pct + 1.0), 3);
        tb_hi_pct = prism::rt::round_ndigits(100.0 * static_cast<double>(tb_high_risk) / static_cast<double>(tb_files > 0 ? tb_files : 1u), 1);
    } else {
        tb_bnd_pct = bnd_pct;
        tb_press_pct = pressure_pct;
        tb_tru_err_pct = prism::rt::round_ndigits(tru_pct + err_pct, 2);
        tb_r = r_ratio;
        tb_hi_pct = high_risk_pct;
    }

    double tb_score = 100.0;
    if (tb_r > 0.50) { double pen = (tb_r - 0.50) * 45.0; tb_score -= (pen < 35.0 ? pen : 35.0); }
    if (tb_bnd_pct < 13.0 && (tb_sem_toks || total_sem_toks)) { double pen = (13.0 - tb_bnd_pct) * 3.0; tb_score -= (pen < 20.0 ? pen : 20.0); }
    if (tb_hi_pct > 5.0) { double pen = (tb_hi_pct - 5.0) * 0.8; tb_score -= (pen < 20.0 ? pen : 20.0); }
    if (tb_tru_err_pct < 2.0 && (tb_sem_toks || total_sem_toks)) { double pen = (2.0 - tb_tru_err_pct) * 5.0; tb_score -= (pen < 10.0 ? pen : 10.0); }
    if (tb_defects > 0) { double pen = static_cast<double>(tb_defects) * 8.0; tb_score -= (pen < 25.0 ? pen : 25.0); }
    int32_t tb_score_int = static_cast<int32_t>(prism::rt::round_even_d(tb_score));
    if (tb_score_int < 0) tb_score_int = 0;
    if (tb_score_int > 100) tb_score_int = 100;

    double struct_score = 100.0;
    if (unit_band_pct < 30.0 && file_count >= 2u) { double pen = (30.0 - unit_band_pct) * 0.95; struct_score -= (pen < 28.0 ? pen : 28.0); }
    if (minor_pct < 35.0 && file_count >= 2u) { double pen = (35.0 - minor_pct) * 0.5; struct_score -= (pen < 15.0 ? pen : 15.0); }
    if (r_ratio > 0.65) { double pen = (r_ratio - 0.65) * 30.0; struct_score -= (pen < 22.0 ? pen : 22.0); }
    if (high_risk_pct > 10.0) { double pen = (high_risk_pct - 10.0) * 0.6; struct_score -= (pen < 15.0 ? pen : 15.0); }
    if (dependency_cycles > 0) { double pen = static_cast<double>(dependency_cycles) * 6.0; struct_score -= (pen < 15.0 ? pen : 15.0); }
    if (total_defects > 0) { double pen = static_cast<double>(total_defects) * 5.0; struct_score -= (pen < 20.0 ? pen : 20.0); }
    int32_t struct_score_int = static_cast<int32_t>(prism::rt::round_even_d(struct_score));
    if (struct_score_int < 0) struct_score_int = 0;
    if (struct_score_int > 100) struct_score_int = 100;

    const double min_s = static_cast<double>(tb_score_int < struct_score_int ? tb_score_int : struct_score_int);
    const double mean_s = static_cast<double>(tb_score_int + struct_score_int) / 2.0;
    int32_t wl_score_int = static_cast<int32_t>(prism::rt::round_even_d(0.55 * min_s + 0.45 * mean_s));
    if (wl_score_int < 0) wl_score_int = 0;
    if (wl_score_int > 100) wl_score_int = 100;

    for (size_t pair_i = 0; pair_i < 6; ++pair_i) {
        const uint8_t maj = static_cast<uint8_t>(pair_i * 2u);
        const uint8_t min_ = static_cast<uint8_t>(pair_i * 2u + 1u);
        const uint32_t mf = per_band_files[maj];
        const uint32_t nf = per_band_files[min_];
        const uint64_t mt = per_band_toks[maj];
        const uint64_t nt = per_band_toks[min_];
        const uint64_t pt = mt + nt;
        const uint64_t ps = per_band_sem[maj] + per_band_sem[min_];
        const double p_bnd = ps ? prism::rt::round_ndigits(100.0 * (per_band_bnd[maj] + per_band_bnd[min_]) / static_cast<double>(ps), 1) : 0.0;
        const double p_press = ps ? prism::rt::round_ndigits(100.0 * (per_band_press[maj] + per_band_press[min_]) / static_cast<double>(ps), 1) : 0.0;
        const double p_r = ps ? prism::rt::round_ndigits(p_press / (p_bnd + 1.0), 2) : 0.0;
        uint8_t status = PRISM_PAIR_CLOSED;
        if (mf == 0 && nf == 0) status = PRISM_PAIR_DARK;
        else if (mf > 0 && nf == 0) status = PRISM_PAIR_OPEN_MAJOR_ONLY;
        else if (mf == 0 && nf > 0) status = PRISM_PAIR_MINOR_ONLY;
        const uint64_t pair_defects = per_band_defects[maj] + per_band_defects[min_];
        out->chromatic_pairs[pair_i] = PrismChromaticPairResult{
            maj, min_, status, 0,
            mf, nf, static_cast<uint32_t>(pair_defects),
            prism::rt::round_ndigits(100.0 * static_cast<double>(mt) / total_band_toks, 1),
            prism::rt::round_ndigits(100.0 * static_cast<double>(nt) / total_band_toks, 1),
            pt ? prism::rt::round_ndigits(100.0 * static_cast<double>(nt) / static_cast<double>(pt), 1) : 0.0,
            p_bnd, p_r,
        };
    }

    auto hs_less = [&](const PrismPostureHotspot& a, const PrismPostureHotspot& b) {
        const bool a_r_nan = (a.risk_score != a.risk_score);
        const bool b_r_nan = (b.risk_score != b.risk_score);
        if (a_r_nan != b_r_nan) return !a_r_nan;
        if (!a_r_nan && a.risk_score != b.risk_score) return a.risk_score > b.risk_score;
        const bool a_p_nan = (a.pressure_to_bnd_r != a.pressure_to_bnd_r);
        const bool b_p_nan = (b.pressure_to_bnd_r != b.pressure_to_bnd_r);
        if (a_p_nan != b_p_nan) return !a_p_nan;
        if (!a_p_nan && a.pressure_to_bnd_r != b.pressure_to_bnd_r) return a.pressure_to_bnd_r > b.pressure_to_bnd_r;
        const int c = prism::ds::cmp_bytes(
            ByteSpan{paths[a.file_index].ptr, paths[a.file_index].len},
            ByteSpan{paths[b.file_index].ptr, paths[b.file_index].len});
        if (c != 0) return c < 0;
        return a.file_index < b.file_index;
    };
    prism::ds::sort_span(hotspots.span(), hs_less);
    prism::ds::sort_span(tb_hotspots.span(), hs_less);

    const size_t nh = hotspots.len < top_hotspots ? hotspots.len : top_hotspots;
    const size_t ntb = tb_hotspots.len < top_hotspots ? tb_hotspots.len : top_hotspots;
    if (out_hotspots && nh > 0) {
        const size_t copy_n = nh < hotspots_cap ? nh : hotspots_cap;
        prism::rt::mem_copy(out_hotspots, hotspots.data, copy_n * sizeof(PrismPostureHotspot));
    }
    if (out_tb_hotspots && ntb > 0) {
        const size_t copy_n = ntb < tb_hotspots_cap ? ntb : tb_hotspots_cap;
        prism::rt::mem_copy(out_tb_hotspots, tb_hotspots.data, copy_n * sizeof(PrismPostureHotspot));
    }

    out->white_light_score = wl_score_int;
    out->white_light_grade = score_to_grade(wl_score_int);
    out->trust_boundary_score = tb_score_int;
    out->trust_boundary_grade = score_to_grade(tb_score_int);
    out->structural_integrity_score = struct_score_int;
    out->structural_integrity_grade = score_to_grade(struct_score_int);
    out->trust_boundary_files = tb_files;
    out->prod_files = prod_files;
    out->dependency_cycles = dependency_cycles;
    out->hotspot_count = static_cast<uint32_t>(nh);
    out->tb_hotspot_count = static_cast<uint32_t>(ntb);
    out->trust_boundary_bnd_pct = tb_bnd_pct;
    out->trust_boundary_r = tb_r;
    out->trust_boundary_tru_err_pct = tb_tru_err_pct;
    out->major_band_pct = major_pct;
    out->minor_band_pct = minor_pct;
    out->shannon_entropy_h = total_sem_toks ? prism::rt::round_ndigits(weighted_h / denom, 3) : 0.0;
    out->bnd_pct = bnd_pct;
    out->pressure_pct = pressure_pct;
    out->pressure_to_bnd_r = r_ratio;
    out->tru_pct = tru_pct;
    out->err_pct = err_pct;
    out->ord_pct = ord_pct;
    out->mean_risk_score = total_sem_toks ? prism::rt::round_ndigits(weighted_risk / denom, 3) : 0.0;
    out->high_risk_file_pct = high_risk_pct;
    out->elevated_risk_file_pct = prism::rt::round_ndigits(100.0 * static_cast<double>(elevated_risk_files) / prod_denom, 1);
    out->unit_band_pct = unit_band_pct;
    return PRISM_OK;
}

} // namespace prism::bands

#endif // PRISM_NATIVE_KERNELS_BANDS_POSTURE_HPP
