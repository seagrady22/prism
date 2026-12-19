// Stage 2 Leaf Kernel 3: LLM 12-band classifier (`prism/llm_anatomy.py`).
// Exact parity for Turkish İ/ı, long-s ſ, prefix rules, 12 residual regexes, path delimiter
// consumption, 3500-codepoint slice, weight/cap rules, and tie-break order.
#ifndef PRISM_NATIVE_KERNELS_LLM_BAND_HPP
#define PRISM_NATIVE_KERNELS_LLM_BAND_HPP

#include <stddef.h>
#include <stdint.h>

#include "common_ds.hpp"
#include "llm_rules_data.hpp"
#include "prism_kernels.h"
#include "wasm_rt.hpp"

namespace prism::llm {

using prism::ds::Buf;
using prism::ds::ByteSpan;
using prism::ds::SpanMap;

inline int bsearch_word_band(ByteSpan w) noexcept {
    constexpr size_t kN = sizeof(prism::llm_data::kContentWords) / sizeof(prism::llm_data::kContentWords[0]);
    static_assert([&]() constexpr {
        for (size_t i = 0; i < kN; ++i) {
            const auto& e = prism::llm_data::kContentWords[i];
            if (e.len < 3u || e.len > 23u) return false;
            const uint8_t c = static_cast<uint8_t>(e.word[0]);
            if (!(c == '_' || (c >= 'a' && c <= 'z'))) return false;
        }
        return true;
    }(), "kContentWords bounds drifted outside bsearch_word_band guard");
    if (w.len < 3u || w.len > 23u) return -1;
    const uint8_t c0 = w.ptr[0];
    if (!(c0 == '_' || (c0 >= 'a' && c0 <= 'z'))) return -1;
    size_t lo = 0, hi = kN;
    while (lo < hi) {
        size_t mid = lo + (hi - lo) / 2u;
        const auto& e = prism::llm_data::kContentWords[mid];
        const size_t ml = e.len < w.len ? e.len : w.len;
        int c = ml ? prism::rt::mem_cmp(e.word, w.ptr, ml) : 0;
        if (c == 0) {
            if (e.len == w.len) return static_cast<int>(e.band_idx);
            c = (e.len < w.len) ? -1 : 1;
        }
        if (c < 0) lo = mid + 1u;
        else hi = mid;
    }
    return -1;
}

// Lowercase UTF-8 with `_RE_ICASE_NONASCII_TRANS` (İ/ı -> i, ſ -> s) plus common Unicode case folds.
// See `prism::ds::fold_py_llm_char` for exact supported code-point blocks.
inline bool fold_utf8(ByteSpan src, Buf<uint8_t>& out, size_t max_codepoints = 0) noexcept {
    out.clear();
    if (!out.reserve(src.len)) return false;
    const uint8_t* p = src.ptr;
    const size_t n = src.len;
    size_t pos = 0;
    size_t cps = 0;
    if (max_codepoints == 0) {
        while (pos < n) {
            const uint8_t b = p[pos];
            if (b < 0x80u) {
                out.data[out.len++] = (b >= 'A' && b <= 'Z') ? static_cast<uint8_t>(b + 32u) : b;
                ++pos;
            } else {
                uint32_t cp = prism::ds::utf8_next(p, n, pos);
                if (!prism::ds::utf8_append(out, prism::ds::fold_py_llm_char(cp))) return false;
                const size_t rem = n - pos;
                if (rem > static_cast<size_t>(-1) - out.len || !out.reserve(out.len + rem)) return false;
            }
        }
    } else {
        while (pos < n && cps < max_codepoints) {
            const uint8_t b = p[pos];
            if (b < 0x80u) {
                out.data[out.len++] = (b >= 'A' && b <= 'Z') ? static_cast<uint8_t>(b + 32u) : b;
                ++pos;
            } else {
                uint32_t cp = prism::ds::utf8_next(p, n, pos);
                if (!prism::ds::utf8_append(out, prism::ds::fold_py_llm_char(cp))) return false;
                const size_t rem = n - pos;
                if (rem > static_cast<size_t>(-1) - out.len || !out.reserve(out.len + rem)) return false;
            }
            ++cps;
        }
    }
    return true;
}

inline bool is_word_at_utf8(const uint8_t* p, size_t len, size_t pos) noexcept {
    if (pos >= len) return false;
    if (p[pos] < 0x80u) return prism::ds::is_ascii_word(p[pos]);
    size_t tmp = pos;
    return prism::ds::is_py_word_cp(prism::ds::utf8_next(p, len, tmp));
}

inline bool is_word_before_utf8(const uint8_t* p, size_t len, size_t pos) noexcept {
    (void)len;
    if (pos == 0) return false;
    if (p[pos - 1] < 0x80u) return prism::ds::is_ascii_word(p[pos - 1]);
    size_t st = pos - 1;
    while (st > 0 && (p[st] & 0xC0u) == 0x80u) --st;
    size_t tmp = st;
    return prism::ds::is_py_word_cp(prism::ds::utf8_next(p, len, tmp));
}

// Match a residual pattern at folded position `pos`; returns match end (>pos) or 0 on miss.
inline size_t match_residual_at(const uint8_t* p, size_t len, size_t pos, int* out_band) noexcept {
    if (is_word_before_utf8(p, len, pos)) return 0;
    const size_t rem = len - pos;
    auto eq = [&](size_t off, const char* lit, size_t l) noexcept {
        return off + l <= len && prism::rt::mem_cmp(p + off, lit, l) == 0;
    };
    auto check_b_end = [&](size_t end) noexcept -> bool {
        return !is_word_at_utf8(p, len, end);
    };

    const uint8_t c = p[pos];
    if (c == 'p' && rem >= 6) {
        if (eq(pos, "pass@10", 7) && check_b_end(pos + 7)) { *out_band = 1; return pos + 7; }
        if (eq(pos, "pass@1", 6) && check_b_end(pos + 6)) { *out_band = 1; return pos + 6; }
        if (eq(pos, "pass@k", 6) && check_b_end(pos + 6)) { *out_band = 0; return pos + 6; }
    } else if (c == 's' && rem >= 8 && eq(pos, "swe", 3)) {
        size_t q = pos + 3;
        if (q < len && (p[q] == '-' || p[q] == '_' || p[q] == ' ')) ++q;
        if (eq(q, "bench", 5) && check_b_end(q + 5)) { *out_band = 1; return q + 5; }
    } else if (c == 'h' && rem >= 9 && eq(pos, "humaneval", 9)) {
        // Optional '+' followed by \b: matches "humaneval+" ONLY if followed by \w (rare),
        // else backtracks to "humaneval" if followed by non-\w!
        if (pos + 9 < len && p[pos + 9] == '+' && is_word_at_utf8(p, len, pos + 10)) {
            *out_band = 1; return pos + 10;
        }
        if (check_b_end(pos + 9)) { *out_band = 1; return pos + 9; }
    } else if (c == 'm' && rem >= 4 && eq(pos, "mbpp", 4)) {
        if (pos + 4 < len && p[pos + 4] == '+' && is_word_at_utf8(p, len, pos + 5)) {
            *out_band = 1; return pos + 5;
        }
        if (check_b_end(pos + 4)) { *out_band = 1; return pos + 4; }
    } else if (c == 'r' && eq(pos, "role", 4)) {
        size_t q = pos + 4;
        while (q < len) {
            if (p[q] < 0x80u) {
                if (prism::ds::is_py_space(p[q])) ++q;
                else break;
            } else {
                size_t tmp = q;
                if (prism::ds::is_py_space(prism::ds::utf8_next(p, len, tmp))) q = tmp;
                else break;
            }
        }
        if (q < len && (p[q] == ':' || p[q] == '=')) {
            ++q;
            while (q < len) {
                if (p[q] < 0x80u) {
                    if (prism::ds::is_py_space(p[q])) ++q;
                    else break;
                } else {
                    size_t tmp = q;
                    if (prism::ds::is_py_space(prism::ds::utf8_next(p, len, tmp))) q = tmp;
                    else break;
                }
            }
            if (q + 8 <= len && (p[q] == '\'' || p[q] == '"') &&
                eq(q + 1, "system", 6) && (p[q + 7] == '\'' || p[q + 7] == '"')) {
                // \b after quote requires next char IS a word char.
                if (is_word_at_utf8(p, len, q + 8)) {
                    *out_band = 4; return q + 8;
                }
            }
        }
    } else if (c == 'j' && rem >= 8 && eq(pos, "jsonl.gz", 8) && check_b_end(pos + 8)) {
        *out_band = 5; return pos + 8;
    } else if (c == 't' && rem >= 10 && eq(pos, "triton.jit", 10) && check_b_end(pos + 10)) {
        *out_band = 8; return pos + 10;
    } else if (c == 'a' && rem >= 10 && eq(pos, "apache", 6)) {
        if (pos + 10 <= len && (p[pos + 6] == '-' || p[pos + 6] == ' ') &&
            eq(pos + 7, "2.0", 3) && check_b_end(pos + 10)) {
            *out_band = 10; return pos + 10;
        }
    } else if (c == 'c' && rem >= 5 && eq(pos, "cc", 2)) {
        if ((p[pos + 2] == '-' || p[pos + 2] == ' ') && eq(pos + 3, "by", 2) && check_b_end(pos + 5)) {
            *out_band = 10; return pos + 5;
        }
    }
    if (c == 'r' && rem >= 7 && eq(pos, "red", 3)) {
        size_t q = pos + 3;
        if (q < len && (p[q] == '-' || p[q] == ' ')) ++q;
        if (eq(q, "team", 4) && check_b_end(q + 4)) { *out_band = 10; return q + 4; }
    }
    return 0;
}

inline PrismStatus count_llm_content_hits_scratch(
    ByteSpan src,
    uint32_t out_counts[12],
    size_t max_codepoints,
    Buf<uint8_t>& low
) noexcept {
    prism::rt::mem_set(out_counts, 0, 12 * sizeof(uint32_t));
    if (src.len == 0) return PRISM_OK;
    if (!src.ptr) return PRISM_ERR_INVALID_ARG;

    if (!fold_utf8(src, low, max_codepoints)) return PRISM_ERR_NOMEM;
    ByteSpan ls{low.data, low.len};

    // Single-pass word scan + inline word-start residual check (zero full-buffer contains() sweeps).
    size_t res_skip_until = 0;
    size_t i = 0;
    while (i < ls.len) {
        size_t next = i;
        uint8_t b0 = ls.ptr[i];
        if (b0 < 0x80u) {
            next = i + 1u;
            if (!prism::ds::is_ascii_word(b0)) { i = next; continue; }
        } else {
            uint32_t cp = prism::ds::utf8_next(ls.ptr, ls.len, next);
            if (!prism::ds::is_py_word_cp(cp)) { i = next; continue; }
        }
        size_t j = next;
        while (j < ls.len) {
            size_t jn = j;
            if (ls.ptr[j] < 0x80u) {
                if (!prism::ds::is_ascii_word(ls.ptr[j])) break;
                j = j + 1u;
            } else {
                uint32_t cj = prism::ds::utf8_next(ls.ptr, ls.len, jn);
                if (!prism::ds::is_py_word_cp(cj)) break;
                j = jn;
            }
        }
        ByteSpan w{ls.ptr + i, j - i};
        int bi = bsearch_word_band(w);
        if (bi >= 0) out_counts[bi] += 1u;
        const uint8_t wc0 = w.ptr[0];
        if (wc0 == 'q' || wc0 == 'd' || wc0 == 'r') {
            for (const auto& pr : prism::llm_data::kContentPrefixes) {
                if (w.starts_with(pr.prefix, pr.len)) {
                    out_counts[pr.band_idx] += 1u;
                    break;
                }
            }
        }
        if (i >= res_skip_until) {
            bool maybe_res = false;
            switch (wc0) {
            case 'p': maybe_res = (w.len == 4u && j < ls.len && ls.ptr[j] == '@' && w.starts_with("pass", 4)); break;
            case 's': maybe_res = (w.len >= 3u && w.starts_with("swe", 3)); break;
            case 'h': maybe_res = (w.len == 9u && w.starts_with("humaneval", 9)); break;
            case 'm': maybe_res = (w.len == 4u && w.starts_with("mbpp", 4)); break;
            case 'r': maybe_res = (w.len == 4u && w.starts_with("role", 4)) || (w.len >= 3u && w.starts_with("red", 3)); break;
            case 'j': maybe_res = (w.len == 5u && w.starts_with("jsonl", 5)); break;
            case 't': maybe_res = (w.len == 6u && w.starts_with("triton", 6)); break;
            case 'a': maybe_res = (w.len == 6u && w.starts_with("apache", 6)); break;
            case 'c': maybe_res = (w.len == 2u && w.starts_with("cc", 2)); break;
            default: break;
            }
            if (maybe_res) {
                int band = -1;
                size_t end = match_residual_at(ls.ptr, ls.len, i, &band);
                if (end > i && band >= 0) {
                    out_counts[band] += 1u;
                    res_skip_until = end;
                }
            }
        }
        i = j;
    }
    return PRISM_OK;
}

inline PrismStatus count_llm_content_hits(ByteSpan src, uint32_t out_counts[12], size_t max_codepoints = 0) noexcept {
    Buf<uint8_t> low;
    return count_llm_content_hits_scratch(src, out_counts, max_codepoints, low);
}

// Helper for exact `_LLM_PATH_RXS` delimiter checks: `(?:^|[/_.-])(?:...)(?:[/_.-]|$)`.
inline bool is_path_delim(uint8_t c) noexcept {
    return c == '/' || c == '_' || c == '.' || c == '-';
}

inline size_t match_alt_word_star(const uint8_t* p, size_t len, size_t pos, const char* stem, size_t slen) noexcept {
    if (pos + slen > len || prism::rt::mem_cmp(p + pos, stem, slen) != 0) return 0;
    size_t q = pos + slen;
    while (q < len) {
        size_t qn = q;
        uint32_t cp = (p[q] < 0x80u) ? (qn = q + 1, p[q]) : prism::ds::utf8_next(p, len, qn);
        if (!prism::ds::is_py_word_cp(cp)) break;
        q = qn;
    }
    return q;
}

// Match inner body of path rule `band_idx` starting at `pos`; returns match end if trailing delim/$ holds.
inline size_t match_path_inner(const uint8_t* p, size_t len, size_t pos, int band_idx) noexcept {
    auto try_lit = [&](const char* s) noexcept -> size_t {
        const size_t sl = prism::rt::c_strlen(s);
        if (pos + sl <= len && prism::rt::mem_cmp(p + pos, s, sl) == 0) {
            const size_t end = pos + sl;
            if (end == len || is_path_delim(p[end])) return (end == len) ? end : end + 1;
        }
        return 0;
    };
    auto try_opt_s = [&](const char* s) noexcept -> size_t {
        const size_t sl = prism::rt::c_strlen(s);
        if (pos + sl <= len && prism::rt::mem_cmp(p + pos, s, sl) == 0) {
            size_t e1 = pos + sl + (pos + sl < len && p[pos + sl] == 's' ? 1 : 0);
            if (e1 == len || is_path_delim(p[e1])) return (e1 == len) ? e1 : e1 + 1;
            size_t e0 = pos + sl;
            if (e0 == len || is_path_delim(p[e0])) return (e0 == len) ? e0 : e0 + 1;
        }
        return 0;
    };
    auto try_opt_u = [&](const char* a, const char* b) noexcept -> size_t {
        const size_t al = prism::rt::c_strlen(a), bl = prism::rt::c_strlen(b);
        if (pos + al <= len && prism::rt::mem_cmp(p + pos, a, al) == 0) {
            size_t q = pos + al;
            if (q < len && p[q] == '_') ++q;
            if (q + bl <= len && prism::rt::mem_cmp(p + q, b, bl) == 0) {
                size_t end = q + bl;
                if (end == len || is_path_delim(p[end])) return (end == len) ? end : end + 1;
            }
        }
        return 0;
    };
    auto try_wstar = [&](const char* stem) noexcept -> size_t {
        size_t slen = prism::rt::c_strlen(stem);
        size_t end = match_alt_word_star(p, len, pos, stem, slen);
        if (end == 0) return 0;
        // Backtrack `\w*` just like Python's regex engine to find the rightmost delimiter or $.
        size_t cur = end;
        while (cur >= pos + slen) {
            if (cur == len || is_path_delim(p[cur])) return (cur == len) ? cur : cur + 1;
            if (cur == pos + slen) break;
            --cur;
            while (cur > pos + slen && p[cur] >= 0x80u && (p[cur] & 0xC0u) == 0x80u) --cur;
        }
        return 0;
    };
    auto try_opt_suf = [&](const char* a, const char* s1, const char* s2) noexcept -> size_t {
        const size_t al = prism::rt::c_strlen(a);
        if (pos + al <= len && prism::rt::mem_cmp(p + pos, a, al) == 0) {
            const char* sufs[2] = {s1, s2};
            for (const char* s : sufs) {
                if (!s) continue;
                const size_t sl = prism::rt::c_strlen(s);
                if (pos + al + sl <= len && prism::rt::mem_cmp(p + pos + al, s, sl) == 0) {
                    size_t end = pos + al + sl;
                    if (end == len || is_path_delim(p[end])) return (end == len) ? end : end + 1;
                }
            }
        }
        return 0;
    };

    size_t r = 0;
    switch (band_idx) {
    case 0: // UNIT
        if ((r = try_opt_suf("grad", "er", "ing"))) return r;
        if ((r = try_opt_suf("scor", "er", "ing"))) return r;
        if ((r = try_opt_s("metric"))) return r;
        if ((r = try_opt_suf("verif", "y", "ier"))) return r;
        if ((r = try_lit("sandbox"))) return r;
        if ((r = try_lit("exec_eval"))) return r;
        if ((r = try_lit("pass_at_k"))) return r;
        if ((r = try_lit("decontaminat"))) return r;
        if ((r = try_lit("canary"))) return r;
        if ((r = try_lit("test_"))) return r;
        if ((r = try_lit("_test.py"))) return r;
        if ((r = try_opt_s("test"))) return r;
        break;
    case 1: // INTEGRATION
        if ((r = try_opt_s("eval"))) return r;
        if ((r = try_opt_s("benchmark"))) return r;
        if ((r = try_lit("harness"))) return r;
        if ((r = try_opt_s("task"))) return r;
        if ((r = try_lit("lm_eval"))) return r;
        if ((r = try_lit("simple_evals"))) return r;
        if ((r = try_lit("swebench"))) return r;
        if ((r = try_lit("swe_bench"))) return r;
        if ((r = try_lit("livecodebench"))) return r;
        if ((r = try_lit("evalplus"))) return r;
        if ((r = try_lit("humaneval"))) return r;
        if ((r = try_lit("mbpp"))) return r;
        if ((r = try_lit("mmlu"))) return r;
        if ((r = try_lit("gsm8k"))) return r;
        if ((r = try_lit("inspect_ai"))) return r;
        break;
    case 2: // TYPES
        if ((r = try_wstar("tokeniz"))) return r;
        if ((r = try_lit("vocab"))) return r;
        if ((r = try_lit("bpe"))) return r;
        if ((r = try_lit("sentencepiece"))) return r;
        if ((r = try_lit("tiktoken"))) return r;
        if ((r = try_wstar("quant"))) return r;
        if ((r = try_lit("gguf"))) return r;
        if ((r = try_opt_s("dtype"))) return r;
        if ((r = try_opt_s("config"))) return r;
        if ((r = try_lit("schema"))) return r;
        if ((r = try_opt_s("type"))) return r;
        break;
    case 3: // MODEL
        if ((r = try_lit("modeling"))) return r;
        if ((r = try_lit("model"))) return r;
        if ((r = try_lit("attention"))) return r;
        if ((r = try_lit("moe"))) return r;
        if ((r = try_lit("rope"))) return r;
        if ((r = try_lit("rotary"))) return r;
        if ((r = try_lit("transformer"))) return r;
        if ((r = try_opt_s("layer"))) return r;
        if ((r = try_lit("mlp"))) return r;
        if ((r = try_lit("swiglu"))) return r;
        if ((r = try_lit("rmsnorm"))) return r;
        if ((r = try_lit("losses"))) return r;
        if ((r = try_lit("loss"))) return r;
        if ((r = try_lit("rlhf"))) return r;
        if ((r = try_lit("dpo"))) return r;
        if ((r = try_lit("grpo"))) return r;
        if ((r = try_lit("ppo"))) return r;
        if ((r = try_lit("sft"))) return r;
        if ((r = try_lit("reward"))) return r;
        if ((r = try_opt_suf("train", "er", "ing"))) return r;
        if ((r = try_lit("train"))) return r;
        if ((r = try_lit("matmul"))) return r;
        if ((r = try_lit("softmax"))) return r;
        if ((r = try_opt_u("flash", "attn"))) return r;
        if ((r = try_lit("layernorm"))) return r;
        if ((r = try_opt_u("cross", "entropy"))) return r;
        break;
    case 4: // CONTRACT
        if ((r = try_opt_s("prompt"))) return r;
        if ((r = try_opt_u("chat", "template"))) return r;
        if ((r = try_opt_s("template"))) return r;
        if ((r = try_opt_u("tool", "call"))) return r;
        if ((r = try_opt_u("tool", "use"))) return r;
        if ((r = try_opt_u("function", "call"))) return r;
        if ((r = try_opt_suf("format", "ter", "ting"))) return r;
        if ((r = try_lit("format"))) return r;
        if ((r = try_lit("protocol"))) return r;
        if ((r = try_lit("openai_api"))) return r;
        if ((r = try_lit("wire"))) return r;
        if ((r = try_lit("codec"))) return r;
        break;
    case 5: // CONTROLLER
        if ((r = try_opt_suf("data", "set", "loader"))) return r;
        if ((r = try_lit("datatrove"))) return r;
        if ((r = try_lit("data"))) return r;
        if ((r = try_lit("dolma"))) return r;
        if ((r = try_lit("pipeline"))) return r;
        if ((r = try_lit("tagger"))) return r;
        if ((r = try_opt_s("filter"))) return r;
        if ((r = try_lit("dedup"))) return r;
        if ((r = try_lit("minhash"))) return r;
        if ((r = try_lit("bloom"))) return r;
        if ((r = try_lit("mixer"))) return r;
        if ((r = try_lit("mixing"))) return r;
        if ((r = try_lit("sampler"))) return r;
        if ((r = try_lit("ingest"))) return r;
        if ((r = try_lit("crawler"))) return r;
        if ((r = try_opt_suf("clean", "er", "ing"))) return r;
        if ((r = try_lit("clean"))) return r;
        if ((r = try_lit("preprocess"))) return r;
        if ((r = try_opt_suf("shard", "er", "ing"))) return r;
        if ((r = try_lit("shard"))) return r;
        if ((r = try_lit("redpajama"))) return r;
        if ((r = try_lit("fineweb"))) return r;
        if ((r = try_lit("stack"))) return r;
        break;
    case 6: { // VIEW
        static constexpr const char* kView[] = {"vision", "visual", "multimodal", "vlm", "image", "video", "audio",
                              "speech", "ocr", "siglip", "clip", "vit", "patch_embed", "projector", "vcot", "render"};
        for (const char* w : kView) {
            if ((r = try_lit(w))) return r;
        }
        break;
    }
    case 7: // INTERACTION
        if ((r = try_lit("agentic"))) return r;
        if ((r = try_opt_s("agent"))) return r;
        if ((r = try_lit("solver"))) return r;
        if ((r = try_opt_u("multi", "turn"))) return r;
        if ((r = try_lit("dialogue"))) return r;
        if ((r = try_lit("dialog"))) return r;
        if ((r = try_lit("conversation"))) return r;
        if ((r = try_lit("environment"))) return r;
        if ((r = try_lit("env"))) return r;
        if ((r = try_lit("trajectory"))) return r;
        if ((r = try_lit("rollout"))) return r;
        if ((r = try_lit("repl"))) return r;
        if ((r = try_lit("browser"))) return r;
        if ((r = try_lit("computer_use"))) return r;
        break;
    case 8: { // ARCH
        static constexpr const char* kArch[] = {"distributed", "parallel", "fsdp", "deepspeed", "megatron", "tensor_parallel",
                              "pipeline_parallel", "expert_parallel", "cuda", "ggml", "backend", "arch",
                              "topology", "allreduce", "nccl"};
        for (const char* w : kArch) {
            if ((r = try_lit(w))) return r;
        }
        if ((r = try_opt_u("kv", "cache"))) return r;
        if ((r = try_opt_u("paged", "attn"))) return r;
        if ((r = try_opt_s("kernel"))) return r;
        break;
    }
    case 9: { // DOMAIN
        static constexpr const char* kDomain[] = {"scaling", "chinchilla", "curriculum", "midtrain", "pretrain",
                              "posttrain", "scheduler", "schedule", "lr_schedule", "abstract", "overview", "theory"};
        for (const char* w : kDomain) {
            if ((r = try_lit(w))) return r;
        }
        if ((r = try_lit("annealing"))) return r;
        if ((r = try_lit("anneal"))) return r;
        break;
    }
    case 10: // PROCESS
        if ((r = try_wstar("licens"))) return r;
        if ((r = try_lit("license"))) return r;
        if ((r = try_lit("pii"))) return r;
        if ((r = try_lit("privacy"))) return r;
        if ((r = try_lit("safety"))) return r;
        if ((r = try_opt_u("red", "team"))) return r;
        if ((r = try_lit("guardrail"))) return r;
        if ((r = try_lit("policy"))) return r;
        if ((r = try_lit("governance"))) return r;
        if ((r = try_lit("ethics"))) return r;
        if ((r = try_lit("datasheet"))) return r;
        if ((r = try_lit("dataset_card"))) return r;
        if ((r = try_lit("model_card"))) return r;
        if ((r = try_lit("security"))) return r;
        if ((r = try_lit("contributing"))) return r;
        if ((r = try_lit("readme"))) return r;
        break;
    case 11: // DEVOPS
        if ((r = try_lit("checkpoint"))) return r;
        if ((r = try_lit("ckpt"))) return r;
        if ((r = try_wstar("reproduc"))) return r;
        if ((r = try_lit("dockerfile"))) return r;
        if ((r = try_lit("docker"))) return r;
        if ((r = try_lit("slurm"))) return r;
        if ((r = try_lit("k8s"))) return r;
        if ((r = try_lit("helm"))) return r;
        if ((r = try_lit("ci"))) return r;
        if ((r = try_lit("github"))) return r;
        if ((r = try_lit("workflow"))) return r;
        if ((r = try_lit("makefile"))) return r;
        if ((r = try_lit("cmake"))) return r;
        if ((r = try_lit("setup"))) return r;
        if ((r = try_lit("pyproject"))) return r;
        if ((r = try_opt_s("script"))) return r;
        if ((r = try_lit("infra"))) return r;
        if ((r = try_lit("cluster"))) return r;
        if ((r = try_lit("deploy"))) return r;
        break;
    default:
        break;
    }
    return 0;
}

inline uint16_t path_first_byte_mask(uint8_t c) noexcept {
    switch (c) {
    case 'a': return (1u<<3)|(1u<<6)|(1u<<7)|(1u<<8)|(1u<<9);
    case 'b': return (1u<<1)|(1u<<2)|(1u<<5)|(1u<<7)|(1u<<8);
    case 'c': return (1u<<0)|(1u<<2)|(1u<<3)|(1u<<4)|(1u<<5)|(1u<<6)|(1u<<7)|(1u<<8)|(1u<<9)|(1u<<10)|(1u<<11);
    case 'd': return (1u<<0)|(1u<<2)|(1u<<3)|(1u<<5)|(1u<<7)|(1u<<8)|(1u<<10)|(1u<<11);
    case 'e': return (1u<<0)|(1u<<1)|(1u<<7)|(1u<<8)|(1u<<10);
    case 'f': return (1u<<3)|(1u<<4)|(1u<<5)|(1u<<8);
    case 'g': return (1u<<0)|(1u<<1)|(1u<<2)|(1u<<3)|(1u<<8)|(1u<<10)|(1u<<11);
    case 'h': return (1u<<1)|(1u<<11);
    case 'i': return (1u<<1)|(1u<<5)|(1u<<6)|(1u<<11);
    case 'k': return (1u<<8)|(1u<<11);
    case 'l': return (1u<<1)|(1u<<3)|(1u<<9)|(1u<<10);
    case 'm': return (1u<<0)|(1u<<1)|(1u<<3)|(1u<<5)|(1u<<6)|(1u<<7)|(1u<<8)|(1u<<9)|(1u<<10)|(1u<<11);
    case 'n': return (1u<<8);
    case 'o': return (1u<<4)|(1u<<6)|(1u<<9);
    case 'p': return (1u<<0)|(1u<<3)|(1u<<4)|(1u<<5)|(1u<<6)|(1u<<8)|(1u<<9)|(1u<<10)|(1u<<11);
    case 'q': return (1u<<2);
    case 'r': return (1u<<3)|(1u<<5)|(1u<<6)|(1u<<7)|(1u<<10)|(1u<<11);
    case 's': return (1u<<0)|(1u<<1)|(1u<<2)|(1u<<3)|(1u<<5)|(1u<<6)|(1u<<7)|(1u<<9)|(1u<<10)|(1u<<11);
    case 't': return (1u<<0)|(1u<<1)|(1u<<2)|(1u<<3)|(1u<<4)|(1u<<5)|(1u<<7)|(1u<<8)|(1u<<9);
    case 'v': return (1u<<0)|(1u<<2)|(1u<<6);
    case 'w': return (1u<<4)|(1u<<11);
    case '_': return (1u<<0);
    default: return 0u;
    }
}

inline void count_all_path_hits(ByteSpan folded, uint32_t out_hits[12]) noexcept {
    prism::rt::mem_set(out_hits, 0, 12u * sizeof(uint32_t));
    if (folded.len == 0) return;
    size_t next_pos[12] = {0};
    {
        uint16_t m0 = path_first_byte_mask(folded.ptr[0]);
        uint16_t m1 = (is_path_delim(folded.ptr[0]) && folded.len > 1u) ? path_first_byte_mask(folded.ptr[1]) : 0u;
        uint16_t m = m0 | m1;
        while (m) {
            int idx = __builtin_ctz(m);
            m &= static_cast<uint16_t>(m - 1u);
            if (m0 & (1u << idx)) {
                size_t end = match_path_inner(folded.ptr, folded.len, 0u, idx);
                if (end > 0u) { ++out_hits[idx]; next_pos[idx] = end; continue; }
            }
            if (m1 & (1u << idx)) {
                size_t end = match_path_inner(folded.ptr, folded.len, 1u, idx);
                if (end > 1u) { ++out_hits[idx]; next_pos[idx] = end; }
            }
        }
    }
    for (size_t pos = 1u; pos + 1u < folded.len; ++pos) {
        if (!is_path_delim(folded.ptr[pos])) continue;
        size_t inner = pos + 1u;
        uint16_t m = path_first_byte_mask(folded.ptr[inner]);
        while (m) {
            int idx = __builtin_ctz(m);
            m &= static_cast<uint16_t>(m - 1u);
            if (pos < next_pos[idx]) continue;
            size_t end = match_path_inner(folded.ptr, folded.len, inner, idx);
            if (end > inner) {
                ++out_hits[idx];
                next_pos[idx] = end;
            }
        }
    }
}

inline uint32_t count_path_hits(ByteSpan folded, int band_idx) noexcept {
    uint32_t hits = 0;
    size_t pos = 0;
    while (pos < folded.len) {
        size_t inner = pos;
        if (pos == 0) {
            size_t end = match_path_inner(folded.ptr, folded.len, 0, band_idx);
            if (end > 0) { ++hits; pos = end; continue; }
            if (is_path_delim(folded.ptr[0])) {
                end = match_path_inner(folded.ptr, folded.len, 1, band_idx);
                if (end > 1) { ++hits; pos = end; continue; }
            }
            ++pos;
            continue;
        }
        if (is_path_delim(folded.ptr[pos])) {
            inner = pos + 1;
            size_t end = match_path_inner(folded.ptr, folded.len, inner, band_idx);
            if (end > inner) {
                ++hits;
                pos = end;
                continue;
            }
        }
        ++pos;
    }
    return hits;
}

struct LlmBandScratch {
    Buf<uint8_t> p_norm;
    Buf<uint8_t> p_fold;
    Buf<uint8_t> t_fold;
    Buf<uint8_t> low;
    Buf<uint8_t> vh;
    Buf<uint8_t> prev_path;
    bool has_prev_path = false;
    uint32_t prev_path_hits[12]{};
};

inline PrismStatus infer_llm_band_one_scratch(
    ByteSpan path,
    ByteSpan src,
    ByteSpan title,
    ByteSpan vertex_hint,
    LlmBandScratch& sc,
    uint8_t* out_band_id
) noexcept {
    if (!out_band_id) return PRISM_ERR_INVALID_ARG;
    const uint32_t* ph_ptr = nullptr;
    if (sc.has_prev_path && path == ByteSpan{sc.prev_path.data, sc.prev_path.len}) {
        ph_ptr = sc.prev_path_hits;
    } else {
        sc.has_prev_path = false;
        sc.p_norm.clear();
        if (!sc.p_norm.reserve(path.len)) return PRISM_ERR_NOMEM;
        for (size_t i = 0; i < path.len; ++i) {
            sc.p_norm.data[i] = (path.ptr[i] == '\\') ? '/' : path.ptr[i];
        }
        sc.p_norm.len = path.len;
        if (!fold_utf8(ByteSpan{sc.p_norm.data, sc.p_norm.len}, sc.p_fold)) return PRISM_ERR_NOMEM;
        count_all_path_hits(ByteSpan{sc.p_fold.data, sc.p_fold.len}, sc.prev_path_hits);
        sc.prev_path.clear();
        if (path.len > 0) {
            if (!sc.prev_path.reserve(path.len)) return PRISM_ERR_NOMEM;
            prism::rt::mem_copy(sc.prev_path.data, path.ptr, path.len);
            sc.prev_path.len = path.len;
        }
        sc.has_prev_path = true;
        ph_ptr = sc.prev_path_hits;
    }

    const bool has_title = title.len > 0;
    const uint32_t path_w = has_title ? 2u : 4u;
    const uint32_t path_cap = has_title ? 2u : 3u;
    const uint32_t title_w = has_title ? 5u : 3u;

    uint32_t scores[12] = {0};
    for (int idx = 0; idx < 12; ++idx) {
        uint32_t ph = ph_ptr[idx];
        if (ph > 0) scores[idx] += path_w * (ph > path_cap ? path_cap : ph);
    }

    if (has_title) {
        uint32_t tc[12] = {0};
        PrismStatus st = count_llm_content_hits_scratch(title, tc, 0, sc.low);
        if (st != PRISM_OK) return st;
        if (!fold_utf8(title, sc.t_fold)) return PRISM_ERR_NOMEM;
        uint32_t tp[12] = {0};
        count_all_path_hits(ByteSpan{sc.t_fold.data, sc.t_fold.len}, tp);
        for (int idx = 0; idx < 12; ++idx) {
            uint32_t th = tc[idx] + tp[idx];
            if (th > 0) scores[idx] += title_w * (th > 3u ? 3u : th);
        }
    }

    if (src.len > 0) {
        uint32_t cc[12] = {0};
        PrismStatus st = count_llm_content_hits_scratch(src, cc, 3500u, sc.low);
        if (st != PRISM_OK) return st;
        for (int idx = 0; idx < 12; ++idx) {
            if (cc[idx] > 0) scores[idx] += (cc[idx] > 6u ? 6u : cc[idx]);
        }
    }

    uint32_t best = 0;
    for (int idx = 0; idx < 12; ++idx) {
        if (scores[idx] > best) best = scores[idx];
    }
    if (best == 0) {
        // UTF-8 code-point aware trim + plain lowercase (NO _RE_ICASE_NONASCII_TRANS;
        // matches Python `vertex_hint.strip().lower() in ("eval", "dataset")`).
        sc.vh.clear();
        if (!sc.vh.reserve(vertex_hint.len + 4u)) return PRISM_ERR_NOMEM;
        size_t pos = 0;
        while (pos < vertex_hint.len) {
            const uint8_t b = vertex_hint.ptr[pos];
            if (b < 0x80u) {
                if (!sc.vh.push(prism::ds::ascii_lower(b))) return PRISM_ERR_NOMEM;
                ++pos;
            } else {
                uint32_t cp = prism::ds::utf8_next(vertex_hint.ptr, vertex_hint.len, pos);
                if (!prism::ds::utf8_append(sc.vh, cp)) return PRISM_ERR_NOMEM;
            }
        }
        size_t s = 0;
        while (s < sc.vh.len) {
            size_t next = s;
            uint32_t cp = (sc.vh.data[s] < 0x80u) ? (next = s + 1, sc.vh.data[s])
                                                  : prism::ds::utf8_next(sc.vh.data, sc.vh.len, next);
            if (prism::ds::is_py_space(cp)) s = next;
            else break;
        }
        size_t e = sc.vh.len;
        while (e > s) {
            size_t st = e - 1;
            if (sc.vh.data[st] >= 0x80u) {
                while (st > s && (sc.vh.data[st] & 0xC0u) == 0x80u) --st;
            }
            size_t tmp = st;
            uint32_t cp = (sc.vh.data[st] < 0x80u) ? (tmp = st + 1, sc.vh.data[st])
                                                   : prism::ds::utf8_next(sc.vh.data, e, tmp);
            if (tmp == e && prism::ds::is_py_space(cp)) e = st;
            else break;
        }
        ByteSpan vhs{sc.vh.data + s, e - s};
        if (vhs == prism::ds::cspan("eval")) { *out_band_id = PRISM_BAND_INTEGRATION; return PRISM_OK; }
        if (vhs == prism::ds::cspan("dataset")) { *out_band_id = PRISM_BAND_CONTROLLER; return PRISM_OK; }
        *out_band_id = PRISM_BAND_MODEL;
        return PRISM_OK;
    }

    for (uint8_t idx : prism::llm_data::kTiebreakIndices) {
        if (scores[idx] == best) {
            *out_band_id = prism::llm_data::kRuleIdxToSeBand[idx];
            return PRISM_OK;
        }
    }
    *out_band_id = PRISM_BAND_MODEL;
    return PRISM_OK;
}

inline PrismStatus infer_llm_band_one(
    ByteSpan path,
    ByteSpan src,
    ByteSpan title,
    ByteSpan vertex_hint,
    uint8_t* out_band_id
) noexcept {
    LlmBandScratch sc;
    return infer_llm_band_one_scratch(path, src, title, vertex_hint, sc, out_band_id);
}

} // namespace prism::llm

#endif // PRISM_NATIVE_KERNELS_LLM_BAND_HPP
