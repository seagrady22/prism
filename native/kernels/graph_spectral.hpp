// Stage 2 Leaf Kernel 4: Householder tridiag + Implicit QL eigensolver + iterative Tarjan SCC.
// Exact port of prism/eidophone.py (`_jacobi_eigh_dense`, `_householder_tridiag`, `_tridiag_ql_eigh`,
// `_jacobi_eigh`) and prism/_numeric.py (`tarjan_sccs`).
#ifndef PRISM_NATIVE_KERNELS_GRAPH_SPECTRAL_HPP
#define PRISM_NATIVE_KERNELS_GRAPH_SPECTRAL_HPP

#include <stddef.h>
#include <stdint.h>
#include "common_ds.hpp"
#include "prism_kernels.h"
#include "wasm_rt.hpp"

namespace prism::spectral {

using prism::ds::Buf;

inline PrismStatus jacobi_eigh_dense(
    size_t n,
    const double* mat_rowmajor,
    double* out_evals,
    double* out_evecs_rowmajor,
    int max_sweeps = 80,
    double tol = 1e-10
) noexcept {
    if (n == 0) return PRISM_OK;
    if (!mat_rowmajor || !out_evals || !out_evecs_rowmajor) return PRISM_ERR_INVALID_ARG;
    if (n == 1) {
        out_evals[0] = mat_rowmajor[0];
        out_evecs_rowmajor[0] = 1.0;
        return PRISM_OK;
    }
    if (n > 4096u) return PRISM_ERR_OVERFLOW;
    const size_t nn = n * n;
    Buf<double> A, V;
    if (!A.resize_zero(nn) || !V.resize_zero(nn)) return PRISM_ERR_NOMEM;
    prism::rt::mem_copy(A.data, mat_rowmajor, nn * sizeof(double));
    for (size_t i = 0; i < n; ++i) V[i * n + i] = 1.0;

    static constexpr double kScaleThreshold = 1e300;
    static constexpr double kDblMax = 1.7976931348623157e308;
    const double scale_down = (n <= 64u) ? (1.0 / 256.0) : (1.0 / 16384.0); // exact power-of-2
    const double scale_up = (n <= 64u) ? 256.0 : 16384.0;
    double max_abs = 0.0;
    bool finite_mat = true;
    for (size_t i = 0; i < nn; ++i) {
        const double av = prism::rt::fabs_d(A[i]);
        if (!(av <= kDblMax)) { finite_mat = false; break; }
        if (av > max_abs) max_abs = av;
    }
    const bool scaled = finite_mat && max_abs > kScaleThreshold;
    if (scaled) {
        for (size_t i = 0; i < nn; ++i) A[i] *= scale_down;
    }
    const double eff_tol = scaled ? (tol * scale_down) : tol;

    for (int sw = 0; sw < max_sweeps; ++sw) {
        double max_off = 0.0;
        for (size_t p = 0; p + 1 < n; ++p) {
            for (size_t q = p + 1; q < n; ++q) {
                double val = prism::rt::fabs_d(A[p * n + q]);
                if (val > max_off) max_off = val;
            }
        }
        if (max_off < eff_tol) break;
        for (size_t p = 0; p + 1 < n; ++p) {
            for (size_t q = p + 1; q < n; ++q) {
                double apq = A[p * n + q];
                if (prism::rt::fabs_d(apq) <= eff_tol * 0.1) continue;
                double app = A[p * n + p];
                double aqq = A[q * n + q];
                double tau = (aqq - app) / (2.0 * apq);
                double t = (tau >= 0.0)
                               ? (1.0 / (tau + prism::rt::hypot_d(1.0, tau)))
                               : (-1.0 / (-tau + prism::rt::hypot_d(1.0, tau)));
                double c = 1.0 / prism::rt::hypot_d(1.0, t);
                double s = t * c;

                A[p * n + p] = app - t * apq;
                A[q * n + q] = aqq + t * apq;
                A[p * n + q] = 0.0;
                A[q * n + p] = 0.0;
                for (size_t r = 0; r < n; ++r) {
                    if (r != p && r != q) {
                        double arp = A[r * n + p];
                        double arq = A[r * n + q];
                        double nrp = c * arp - s * arq;
                        double nrq = s * arp + c * arq;
                        A[r * n + p] = nrp;
                        A[p * n + r] = nrp;
                        A[r * n + q] = nrq;
                        A[q * n + r] = nrq;
                    }
                    double vrp = V[r * n + p];
                    double vrq = V[r * n + q];
                    V[r * n + p] = c * vrp - s * vrq;
                    V[r * n + q] = s * vrp + c * vrq;
                }
            }
        }
    }

    Buf<size_t> order;
    if (!order.reserve(n)) return PRISM_ERR_NOMEM;
    for (size_t i = 0; i < n; ++i) order.push(i);
    prism::ds::sort_span(order.span(), [&](size_t a, size_t b) {
        double va = A[a * n + a];
        double vb = A[b * n + b];
        return va < vb || (va == vb && a < b);
    });
    for (size_t i = 0; i < n; ++i) {
        const double val = A[order[i] * n + order[i]];
        out_evals[i] = scaled ? (val * scale_up) : val;
    }
    for (size_t r = 0; r < n; ++r) {
        for (size_t i = 0; i < n; ++i) {
            out_evecs_rowmajor[r * n + i] = V[r * n + order[i]];
        }
    }
    return PRISM_OK;
}

// EISPACK tred2: writes d[n], e[n-1], and Q_cols[n*n] where column c is at out_q_cols[c*n + r].
inline PrismStatus householder_tridiag(
    size_t n,
    const double* mat_rowmajor,
    double* out_d,
    double* out_e,
    double* out_q_cols
) noexcept {
    if (n == 0) return PRISM_OK;
    if (!mat_rowmajor || !out_d || !out_q_cols) return PRISM_ERR_INVALID_ARG;
    if (n > 1 && !out_e) return PRISM_ERR_INVALID_ARG;
    if (n > 4096u) return PRISM_ERR_OVERFLOW;

    const size_t nn = n * n;
    Buf<double> Q, e_full;
    if (!Q.resize_zero(nn) || !e_full.resize_zero(n)) return PRISM_ERR_NOMEM;
    prism::rt::mem_copy(Q.data, mat_rowmajor, nn * sizeof(double));
    for (size_t i = 0; i < n; ++i) out_d[i] = 0.0;

    for (size_t i = n - 1; i >= 1; --i) {
        const size_t l = i - 1;
        double h = 0.0;
        double scale = 0.0;
        double* qi = Q.data + i * n;
        if (l > 0) {
            for (size_t k = 0; k < i; ++k) {
                scale += prism::rt::fabs_d(qi[k]);
            }
            if (scale == 0.0) {
                e_full[i] = qi[l];
            } else {
                for (size_t k = 0; k < i; ++k) {
                    qi[k] /= scale;
                    h += qi[k] * qi[k];
                }
                double f = qi[l];
                double g = (f >= 0.0) ? -prism::rt::sqrt_d(h) : prism::rt::sqrt_d(h);
                e_full[i] = scale * g;
                h -= f * g;
                qi[l] = f - g;
                f = 0.0;
                for (size_t j = 0; j < i; ++j) {
                    Q[j * n + i] = qi[j] / h;
                    double g2 = 0.0;
                    double* qj = Q.data + j * n;
                    for (size_t k = 0; k <= j; ++k) {
                        g2 += qj[k] * qi[k];
                    }
                    for (size_t k = j + 1; k < i; ++k) {
                        g2 += Q[k * n + j] * qi[k];
                    }
                    e_full[j] = g2 / h;
                    f += e_full[j] * qi[j];
                }
                const double hh = f / (h + h);
                for (size_t j = 0; j < i; ++j) {
                    f = qi[j];
                    double g2 = e_full[j] - hh * f;
                    e_full[j] = g2;
                    double* qj = Q.data + j * n;
                    for (size_t k = 0; k <= j; ++k) {
                        qj[k] -= f * e_full[k] + g2 * qi[k];
                    }
                }
            }
        } else {
            e_full[i] = qi[l];
        }
        out_d[i] = h;
    }

    out_d[0] = 0.0;
    e_full[0] = 0.0;
    for (size_t i = 0; i < n; ++i) {
        if (out_d[i] != 0.0) {
            double* qi = Q.data + i * n;
            for (size_t j = 0; j < i; ++j) {
                double g = 0.0;
                for (size_t k = 0; k < i; ++k) g += qi[k] * Q[k * n + j];
                for (size_t k = 0; k < i; ++k) Q[k * n + j] -= g * Q[k * n + i];
            }
        }
        out_d[i] = Q[i * n + i];
        Q[i * n + i] = 1.0;
        for (size_t j = 0; j < i; ++j) {
            Q[i * n + j] = 0.0;
            Q[j * n + i] = 0.0;
        }
    }

    for (size_t c = 0; c < n; ++c) {
        for (size_t r = 0; r < n; ++r) {
            out_q_cols[c * n + r] = Q[r * n + c];
        }
    }
    for (size_t i = 1; i < n; ++i) {
        out_e[i - 1] = e_full[i];
    }
    return PRISM_OK;
}

// EISPACK tql2: exact port of prism.eidophone._tridiag_ql_eigh.
inline PrismStatus tridiag_ql_eigh(
    size_t n,
    const double* diag,
    const double* offdiag,
    const double* q_cols_or_null,
    int32_t max_iter,
    double* out_evals,
    double* out_evecs_rowmajor
) noexcept {
    if (n == 0) return PRISM_OK;
    if (!diag || !out_evals || !out_evecs_rowmajor) return PRISM_ERR_INVALID_ARG;
    if (n > 1 && !offdiag) return PRISM_ERR_INVALID_ARG;
    if (max_iter <= 0) return PRISM_ERR_INVALID_ARG;
    if (n == 1) {
        out_evals[0] = diag[0];
        out_evecs_rowmajor[0] = q_cols_or_null ? q_cols_or_null[0] : 1.0;
        return PRISM_OK;
    }
    if (n > 4096u) return PRISM_ERR_OVERFLOW;

    const size_t nn = n * n;
    Buf<double> d, e, Zt;
    if (!d.resize_zero(n) || !e.resize_zero(n) || !Zt.resize_zero(nn)) return PRISM_ERR_NOMEM;
    for (size_t i = 0; i < n; ++i) d[i] = diag[i];
    for (size_t i = 0; i < n - 1; ++i) e[i] = offdiag[i];
    e[n - 1] = 0.0;
    if (q_cols_or_null) {
        prism::rt::mem_copy(Zt.data, q_cols_or_null, nn * sizeof(double));
    } else {
        for (size_t i = 0; i < n; ++i) Zt[i * n + i] = 1.0;
    }

    static constexpr double kEps = 2.220446049250313e-16;
    static constexpr double kScaleThreshold = 1e307;
    static constexpr double kBlockScaleThreshold = 1e300;
    static constexpr double kDblMax = 1.7976931348623157e308;
    static constexpr double kDown = 1.0 / 256.0; // exact 2^-8 exponent shift
    static constexpr double kUp = 256.0;         // exact 2^+8 exponent shift

    bool has_scaled = false;
    size_t scaled_hi = 0;

    for (size_t l = 0; l < n; ++l) {
        int32_t iters = 0;
        while (true) {
            const double zero_tol = (has_scaled && l <= scaled_hi) ? (1e-300 * kDown) : 1e-300;
            size_t m = l;
            while (m < n - 1) {
                const double a = prism::rt::fabs_d(d[m]);
                const double b = prism::rt::fabs_d(d[m + 1]);
                const double abs_e = prism::rt::fabs_d(e[m]);
                const bool deflate = (a <= kScaleThreshold && b <= kScaleThreshold)
                                         ? (abs_e <= kEps * (a + b) || (a == 0.0 && b == 0.0 && abs_e <= zero_tol))
                                         : (abs_e <= (2.0 * kEps) * (0.5 * a + 0.5 * b));
                if (deflate) {
                    e[m] = 0.0;
                    break;
                }
                ++m;
            }
            if (m == l) {
                if (has_scaled && l <= scaled_hi) {
                    d[l] *= kUp;
                    if (l == scaled_hi) has_scaled = false;
                }
                break;
            }
            if (!has_scaled || l > scaled_hi) {
                double block_max = 0.0;
                bool finite_block = true;
                for (size_t i = l; i <= m; ++i) {
                    const double ad = prism::rt::fabs_d(d[i]);
                    if (!(ad <= kDblMax)) { finite_block = false; break; }
                    if (ad > block_max) block_max = ad;
                    if (i < m) {
                        const double ae = prism::rt::fabs_d(e[i]);
                        if (!(ae <= kDblMax)) { finite_block = false; break; }
                        if (ae > block_max) block_max = ae;
                    }
                }
                if (finite_block && block_max > kBlockScaleThreshold) {
                    // Split off any off-diagonal that would flush to 0 under kDown before scaling,
                    // keeping subnormal subblocks intact and avoiding 0/0 in the initial QL shift.
                    size_t big_pos = l;
                    for (size_t i = l; i <= m; ++i) {
                        if (prism::rt::fabs_d(d[i]) > kBlockScaleThreshold ||
                            (i < m && prism::rt::fabs_d(e[i]) > kBlockScaleThreshold)) {
                            big_pos = i;
                            break;
                        }
                    }
                    bool has_flush = false;
                    size_t split = m;
                    for (size_t i = l; i < m; ++i) {
                        if (e[i] != 0.0 && e[i] * kDown == 0.0) {
                            if (i < big_pos) {
                                has_flush = true;
                                split = i; // largest flushing index left of big_pos
                            } else if (!has_flush) {
                                has_flush = true;
                                split = i; // smallest flushing index at/right of big_pos
                                break;
                            }
                        }
                    }
                    if (has_flush) {
                        e[split] = 0.0;
                        continue;
                    }
                    for (size_t i = l; i <= m; ++i) {
                        d[i] *= kDown;
                        if (i < m) e[i] *= kDown;
                    }
                    has_scaled = true;
                    scaled_hi = m;
                }
            }
            ++iters;
            if (iters > max_iter) {
                const bool block_scaled = (has_scaled && l <= scaled_hi && e[scaled_hi] == 0.0);
                const size_t block_hi = block_scaled ? scaled_hi : m;
                const bool decoupled = (l == 0 || e[l - 1] == 0.0) && e[block_hi] == 0.0;
                if (decoupled) {
                    // Solve only the decoupled block [l..block_hi] (keeping it scaled when
                    // block_scaled is true) so already-converged ±inf eigenvalues outside this
                    // block cannot poison jacobi_eigh_dense's overflow-scaling check.
                    const size_t sn = block_hi - l + 1;
                    Buf<double> T_sub, sub_ev, Q_sub, Z_new;
                    if (!T_sub.resize_zero(sn * sn) || !sub_ev.resize_zero(sn) ||
                        !Q_sub.resize_zero(sn * sn) || !Z_new.resize_zero(sn * n)) {
                        return PRISM_ERR_NOMEM;
                    }
                    for (size_t j = 0; j < sn; ++j) {
                        T_sub[j * sn + j] = d[l + j];
                        if (j + 1 < sn) {
                            T_sub[j * sn + j + 1] = e[l + j];
                            T_sub[(j + 1) * sn + j] = e[l + j];
                        }
                    }
                    PrismStatus st = jacobi_eigh_dense(sn, T_sub.data, sub_ev.data, Q_sub.data, 80, block_scaled ? (1e-10 * kDown) : 1e-10);
                    if (st != PRISM_OK) return st;
                    for (size_t j = 0; j < sn; ++j) {
                        double* dst = Z_new.data + j * n;
                        for (size_t r = 0; r < n; ++r) dst[r] = 0.0;
                        for (size_t k = 0; k < sn; ++k) {
                            const double qkj = Q_sub[k * sn + j];
                            if (qkj != 0.0) {
                                const double* zk = Zt.data + (l + k) * n;
                                for (size_t r = 0; r < n; ++r) dst[r] += zk[r] * qkj;
                            }
                        }
                    }
                    prism::rt::mem_copy(Zt.data + l * n, Z_new.data, sn * n * sizeof(double));
                    for (size_t j = 0; j < sn; ++j) {
                        d[l + j] = block_scaled ? (sub_ev[j] * kUp) : sub_ev[j];
                        if (j + 1 < sn) e[l + j] = 0.0;
                    }
                    if (block_scaled) has_scaled = false;
                    l = block_hi;
                    break;
                }
                if (has_scaled && l <= scaled_hi) {
                    for (size_t i = l; i <= scaled_hi; ++i) {
                        d[i] *= kUp;
                        if (i < scaled_hi) e[i] *= kUp;
                    }
                    has_scaled = false;
                }
                Buf<double> T, Q_fb;
                if (!T.resize_zero(nn) || !Q_fb.resize_zero(nn)) return PRISM_ERR_NOMEM;
                for (size_t i = 0; i < n; ++i) {
                    T[i * n + i] = d[i];
                    if (i < n - 1) {
                        T[i * n + i + 1] = e[i];
                        T[(i + 1) * n + i] = e[i];
                    }
                }
                PrismStatus st = jacobi_eigh_dense(n, T.data, out_evals, Q_fb.data);
                if (st != PRISM_OK) return st;
                for (size_t r = 0; r < n; ++r) {
                    double* orow = out_evecs_rowmajor + r * n;
                    for (size_t c_idx = 0; c_idx < n; ++c_idx) orow[c_idx] = 0.0;
                    for (size_t k = 0; k < n; ++k) {
                        double zk = Zt[k * n + r];
                        if (zk != 0.0) {
                            const double* qk = Q_fb.data + k * n;
                            for (size_t c_idx = 0; c_idx < n; ++c_idx) {
                                orow[c_idx] += zk * qk[c_idx];
                            }
                        }
                    }
                }
                return PRISM_OK;
            }

            double g = (d[l + 1] - d[l]) / (2.0 * e[l]);
            double r = prism::rt::hypot_d(g, 1.0);
            g = d[m] - d[l] + e[l] / (g + prism::rt::copysign_d(r, g));
            double s = 1.0;
            double c = 1.0;
            double p = 0.0;
            bool deflated_early = false;
            for (size_t ii = m; ii > l; --ii) {
                const size_t i = ii - 1;
                double f = s * e[i];
                double b = c * e[i];
                if (f == 0.0 && g == 0.0) {
                    e[i + 1] = 0.0;
                    d[i + 1] -= p;
                    e[m] = 0.0;
                    deflated_early = true;
                    break;
                }
                if (prism::rt::fabs_d(f) >= prism::rt::fabs_d(g)) {
                    c = g / f;
                    r = prism::rt::hypot_d(c, 1.0);
                    e[i + 1] = f * r;
                    s = 1.0 / r;
                    c *= s;
                } else {
                    s = f / g;
                    r = prism::rt::hypot_d(s, 1.0);
                    e[i + 1] = g * r;
                    c = 1.0 / r;
                    s *= c;
                }
                g = d[i + 1] - p;
                r = (d[i] - g) * s + 2.0 * c * b;
                p = s * r;
                d[i + 1] = g + p;
                g = c * r - b;
                double* col_i = Zt.data + i * n;
                double* col_i1 = Zt.data + (i + 1) * n;
                for (size_t k = 0; k < n; ++k) {
                    double z_i = col_i[k];
                    double t = col_i1[k];
                    if (z_i != 0.0 || t != 0.0) {
                        col_i1[k] = s * z_i + c * t;
                        col_i[k] = c * z_i - s * t;
                    }
                }
            }
            if (deflated_early) continue;
            d[l] -= p;
            e[l] = g;
            e[m] = 0.0;
        }
    }

    Buf<size_t> order;
    if (!order.reserve(n)) return PRISM_ERR_NOMEM;
    for (size_t i = 0; i < n; ++i) order.push(i);
    prism::ds::sort_span(order.span(), [&](size_t a, size_t b) {
        return d[a] < d[b] || (d[a] == d[b] && a < b);
    });
    for (size_t i = 0; i < n; ++i) out_evals[i] = d[order[i]];
    for (size_t r = 0; r < n; ++r) {
        for (size_t i = 0; i < n; ++i) {
            out_evecs_rowmajor[r * n + i] = Zt[order[i] * n + r];
        }
    }
    return PRISM_OK;
}

inline PrismStatus eigh(
    size_t n,
    const double* mat_rowmajor,
    double* out_evals,
    double* out_evecs_rowmajor
) noexcept {
    if (n < 6) {
        return jacobi_eigh_dense(n, mat_rowmajor, out_evals, out_evecs_rowmajor);
    }
    if (n > 4096u) return PRISM_ERR_OVERFLOW;
    Buf<double> d, e, q_cols;
    if (!d.resize_zero(n) || !e.resize_zero(n - 1) || !q_cols.resize_zero(n * n)) {
        return PRISM_ERR_NOMEM;
    }
    PrismStatus st = householder_tridiag(n, mat_rowmajor, d.data, e.data, q_cols.data);
    if (st != PRISM_OK) return st;
    return tridiag_ql_eigh(n, d.data, e.data, q_cols.data, 60, out_evals, out_evecs_rowmajor);
}

// Iterative Tarjan SCC matching prism._numeric.tarjan_sccs(n, adj) order exactly.
inline PrismStatus tarjan_sccs(
    size_t n,
    const uint32_t* row_ptr,
    const uint32_t* col_idx,
    uint32_t* out_nodes,
    size_t nodes_cap,
    uint32_t* out_scc_offsets,
    size_t offsets_cap,
    size_t* out_num_sccs
) noexcept {
    if (!out_num_sccs) return PRISM_ERR_INVALID_ARG;
    if (n == 0) {
        *out_num_sccs = 0;
        if (out_scc_offsets && offsets_cap >= 1) out_scc_offsets[0] = 0u;
        return PRISM_OK;
    }
    if (!row_ptr || !out_nodes || !out_scc_offsets) return PRISM_ERR_INVALID_ARG;
    if (n > 2147483647u) return PRISM_ERR_OVERFLOW;
    if (nodes_cap < n || offsets_cap < n + 1) {
        *out_num_sccs = n;
        return PRISM_ERR_BUFFER_TOO_SMALL;
    }

    if (row_ptr[0] != 0u) return PRISM_ERR_INVALID_ARG;
    for (size_t i = 0; i < n; ++i) {
        if (row_ptr[i] > row_ptr[i + 1]) return PRISM_ERR_INVALID_ARG;
    }
    const uint32_t total_edges = row_ptr[n];
    if (total_edges > 0 && !col_idx) return PRISM_ERR_INVALID_ARG;
    for (uint32_t i = 0; i < total_edges; ++i) {
        if (col_idx[i] >= n) return PRISM_ERR_INVALID_ARG;
    }

    Buf<int32_t> disc, low;
    Buf<uint8_t> on_stack;
    Buf<uint32_t> t_stack, cs_node, cs_pos;
    if (!disc.resize_zero(n) || !low.resize_zero(n) || !on_stack.resize_zero(n) ||
        !t_stack.reserve(n) || !cs_node.reserve(n) || !cs_pos.reserve(n)) {
        return PRISM_ERR_NOMEM;
    }
    for (size_t i = 0; i < n; ++i) disc[i] = -1;

    int32_t index = 0;
    size_t write_pos = 0;
    size_t num_sccs = 0;
    out_scc_offsets[0] = 0u;

    for (uint32_t start = 0; start < static_cast<uint32_t>(n); ++start) {
        if (disc[start] != -1) continue;
        cs_node.push(start);
        cs_pos.push(row_ptr[start]);
        disc[start] = low[start] = index++;
        t_stack.push(start);
        on_stack[start] = 1u;

        while (cs_node.len > 0) {
            const size_t top = cs_node.len - 1;
            const uint32_t u = cs_node[top];
            const uint32_t pos = cs_pos[top];
            const uint32_t end = row_ptr[u + 1];
            if (pos < end) {
                cs_pos[top] = pos + 1u;
                const uint32_t v = col_idx[pos];
                if (disc[v] == -1) {
                    disc[v] = low[v] = index++;
                    t_stack.push(v);
                    on_stack[v] = 1u;
                    cs_node.push(v);
                    cs_pos.push(row_ptr[v]);
                } else if (on_stack[v]) {
                    if (disc[v] < low[u]) low[u] = disc[v];
                }
            } else {
                --cs_node.len;
                --cs_pos.len;
                if (cs_node.len > 0) {
                    const uint32_t p = cs_node[cs_node.len - 1];
                    if (low[u] < low[p]) low[p] = low[u];
                }
                if (low[u] == disc[u]) {
                    while (true) {
                        const uint32_t w = t_stack[--t_stack.len];
                        on_stack[w] = 0u;
                        out_nodes[write_pos++] = w;
                        if (w == u) break;
                    }
                    ++num_sccs;
                    out_scc_offsets[num_sccs] = static_cast<uint32_t>(write_pos);
                }
            }
        }
    }
    *out_num_sccs = num_sccs;
    return PRISM_OK;
}

} // namespace prism::spectral

#endif // PRISM_NATIVE_KERNELS_GRAPH_SPECTRAL_HPP
