/* SPDX-License-Identifier: MIT */
#include "xc_verify.h"
#include "xc_reduction_internal.h"
#include "xc_sparse_internal.h"
#include <float.h>

static int finite(double v) {
    return (xc_double_bits(v) & UINT64_C(0x7ff0000000000000)) != UINT64_C(0x7ff0000000000000);
}
static double norm(const double *x, size_t n) {
    double scale = 0, sum = 0;
    for (size_t i = 0; i < n; ++i) {
        double v = xc_fabs(x[i]);
        if (!finite(v))
            return v;
        if (v > scale)
            scale = v;
    }
    if (!scale)
        return 0;
    for (size_t i = 0; i < n; ++i) {
        double v = x[i] / scale;
        sum += v * v;
    }
    return scale * xc_sqrt(sum);
}
static int valid_csr(const xc_csr_matrix *a) {
    if (!a || !a->n || !a->row || !a->column || !a->value || a->row[0] || a->row[a->n] != a->nnz)
        return 0;
    for (size_t i = 0; i < a->n; ++i) {
        if (a->row[i] > a->row[i + 1] || a->row[i + 1] > a->nnz ||
            a->row[i + 1] - a->row[i] >= UINT32_MAX)
            return 0;
        for (size_t k = a->row[i]; k < a->row[i + 1]; ++k)
            if (a->column[k] >= a->n || !finite(a->value[k]))
                return 0;
    }
    return 1;
}
static void multiply(const xc_csr_matrix *a, const double *x, double *y) {
    for (size_t i = 0; i < a->n; ++i) {
        xc_reduction sum;
        xc_reduction_begin(&sum);
        for (size_t k = a->row[i]; k < a->row[i + 1]; ++k)
            xc_reduction_product(&sum, a->value[k], x[a->column[k]]);
        y[i] = xc_reduction_round(&sum, XC_RNE);
    }
}
enum xc_status xc_spmv_exact(const xc_csr_matrix *a, const double *x, double *y) {
    if (!valid_csr(a) || !x || !y)
        return XC_BAD_ARGUMENT;
    multiply(a, x, y);
    return XC_OK;
}
static int ic0(const xc_csr_matrix *a, double *factor, double *diag) {
    for (size_t i = 0; i < a->n; ++i) {
        size_t end = a->row[i + 1];
        for (size_t k = a->row[i]; k < end && a->column[k] < i; ++k) {
            size_t j = a->column[k], p = a->row[i], q = a->row[j];
            xc_reduction s;
            xc_reduction_begin(&s);
            xc_reduction_product(&s, a->value[k], 1);
            while (p < k && q < a->row[j + 1] && a->column[q] < j) {
                size_t ip = a->column[p], iq = a->column[q];
                if (ip == iq) {
                    xc_reduction_product(&s, -factor[p], factor[q]);
                    ++p;
                    ++q;
                } else if (ip < iq)
                    ++p;
                else
                    ++q;
            }
            factor[k] = xc_reduction_round(&s, XC_RNE) / diag[j];
            if (!finite(factor[k]))
                return 0;
        }
        xc_reduction s;
        xc_reduction_begin(&s);
        xc_reduction_product(&s, diag[i], 1);
        for (size_t k = a->row[i]; k < end && a->column[k] < i; ++k)
            xc_reduction_product(&s, -factor[k], factor[k]);
        double pivot = xc_reduction_round(&s, XC_RNE);
        if (!(pivot > 0) || !finite(pivot))
            return 0;
        diag[i] = xc_sqrt(pivot);
    }
    return 1;
}
static void apply(const xc_csr_matrix *a, const double *factor, const double *diag,
                  enum xc_preconditioner mode, const double *r, double *z) {
    if (mode == XC_JACOBI) {
        for (size_t i = 0; i < a->n; ++i)
            z[i] = r[i] / diag[i];
        return;
    }
    for (size_t i = 0; i < a->n; ++i) {
        xc_reduction s;
        xc_reduction_begin(&s);
        xc_reduction_product(&s, r[i], 1);
        for (size_t k = a->row[i]; k < a->row[i + 1] && a->column[k] < i; ++k)
            xc_reduction_product(&s, -factor[k], z[a->column[k]]);
        z[i] = xc_reduction_round(&s, XC_RNE) / diag[i];
    }
    /* L^T solve by backwards scatter. Updates are ordinary binary64; this is
     * a preconditioner, not a promise of exact triangular-system solutions. */
    for (size_t i = a->n; i-- > 0;) {
        z[i] /= diag[i];
        for (size_t k = a->row[i]; k < a->row[i + 1] && a->column[k] < i; ++k)
            z[a->column[k]] -= factor[k] * z[i];
    }
}
static enum xc_status pcg(const xc_csr_matrix *a, const double *b, double *x,
                          enum xc_preconditioner mode, double at, double rt, size_t limit,
                          double *w, size_t count, xc_solver_result *result,
                          double backward_tolerance, xc_solution_certificate *certificate,
                          int reuse_preconditioner) {
    if (!result)
        return XC_BAD_ARGUMENT;
    *result = (xc_solver_result){0, 0, XC_BAD_ARGUMENT};
    size_t factor_count = a && mode == XC_IC0 ? a->nnz : 0;
    if ((!reuse_preconditioner && !valid_csr(a)) || !b || !x || !w || a->n > UINT32_MAX ||
        a->n > (SIZE_MAX - factor_count) / 6 || count < 6 * a->n + factor_count ||
        (mode != XC_JACOBI && mode != XC_IC0) || !limit || !finite(at) || !finite(rt) || at < 0 ||
        rt < 0 || (!at && !rt))
        return result->status;
    size_t n = a->n;
    double *r = w, *z = r + n, *p = z + n, *ap = p + n, *diag = ap + n, *true_r = diag + n,
           *factor = true_r + n;
    for (size_t i = 0; i < n; ++i) {
        unsigned found = 0;
        xc_reduction diagonal;
        if (!finite(b[i]) || !finite(x[i]))
            return result->status;
        /* Refinement changes only the RHS and initial guess. A, diag and
         * the IC(0) factors remain in the same caller-owned workspace. */
        if (reuse_preconditioner)
            continue;
        for (size_t k = a->row[i]; k < a->row[i + 1]; ++k) {
            if (mode == XC_IC0 && k > a->row[i] && a->column[k - 1] >= a->column[k])
                return result->status;
            if (a->column[k] == i) {
                /* The common single-entry row pays no accumulator setup.
                 * Repeated Jacobi entries must be as order independent as
                 * the SpMV that uses the same row. */
                if (!found)
                    diag[i] = a->value[k];
                else {
                    if (found == 1) {
                        xc_reduction_begin(&diagonal);
                        xc_reduction_product(&diagonal, diag[i], 1);
                    }
                    xc_reduction_product(&diagonal, a->value[k], 1);
                }
                ++found;
            }
        }
        if (found > 1)
            diag[i] = xc_reduction_round(&diagonal, XC_RNE);
        if (!found || !(diag[i] > 0) || !finite(diag[i]))
            return result->status = XC_DOMAIN;
    }
    if (!reuse_preconditioner && mode == XC_IC0 && !ic0(a, factor, diag))
        return result->status = XC_DOMAIN;
    double tolerance = rt * norm(b, n);
    if (at > tolerance)
        tolerance = at;
    if (!finite(tolerance))
        return result->status = XC_PRECISION;
    multiply(a, x, ap);
    for (size_t i = 0; i < n; ++i)
        r[i] = b[i] - ap[i];
    if (certificate &&
        xc_verify_solution_bounded_validated(a, b, x, backward_tolerance, certificate))
        return result->status = XC_OK;
    result->residual = norm(r, n);
    if (result->residual <= tolerance) {
        if (certificate)
            xc_verify_solution_validated(a, b, x, certificate);
        return result->status = XC_OK;
    }
    apply(a, factor, diag, mode, r, z);
    for (size_t i = 0; i < n; ++i)
        p[i] = z[i];
    double rho = xc_dot64(r, 1, z, 1, n, 0);
    for (size_t it = 0; it < limit; ++it) {
        multiply(a, p, ap);
        double curvature = xc_dot64(p, 1, ap, 1, n, 0);
        if (!(curvature > 0) || !(rho > 0) || !finite(curvature) || !finite(rho))
            return result->status = XC_DOMAIN;
        double alpha = rho / curvature;
        result->iterations = it + 1;
        for (size_t i = 0; i < n; ++i) {
            x[i] += alpha * p[i];
            r[i] -= alpha * ap[i];
            if (certificate && !finite(x[i]))
                return result->status = XC_DOMAIN;
        }
        double residual = norm(r, n);
        int restart = 0;
        /* Check the promised backward error at every iterate. A failing row
         * ends the check; a successful result still includes every row. */
        if (certificate &&
            xc_verify_solution_bounded_validated(a, b, x, backward_tolerance, certificate))
            return result->status = XC_OK;
        if ((it + 1) % 32 == 0 || residual <= tolerance || it + 1 == limit) {
            multiply(a, x, ap);
            for (size_t i = 0; i < n; ++i)
                true_r[i] = b[i] - ap[i];
            result->residual = norm(true_r, n);
            if (!finite(result->residual))
                return result->status = XC_DOMAIN;
            if (result->residual <= tolerance) {
                if (certificate)
                    xc_verify_solution_validated(a, b, x, certificate);
                return result->status = XC_OK;
            }
            for (size_t i = 0; i < n; ++i)
                ap[i] = true_r[i] - r[i];
            restart = residual <= tolerance || norm(ap, n) > .1 * result->residual;
            if (restart)
                for (size_t i = 0; i < n; ++i)
                    r[i] = true_r[i];
        }
        apply(a, factor, diag, mode, r, z);
        double next = xc_dot64(r, 1, z, 1, n, 0);
        if (!(next > 0) || !finite(next))
            return result->status = XC_PRECISION;
        double beta = restart ? 0 : next / rho;
        for (size_t i = 0; i < n; ++i)
            p[i] = z[i] + beta * p[i];
        rho = next;
    }
    if (certificate)
        xc_verify_solution_validated(a, b, x, certificate);
    return result->status = XC_CAPACITY;
}

enum xc_status xc_sparse_pcg(const xc_csr_matrix *a, const double *b, double *x,
                             enum xc_preconditioner mode, double at, double rt, size_t limit,
                             double *w, size_t count, xc_solver_result *result) {
    return pcg(a, b, x, mode, at, rt, limit, w, count, result, 0, NULL, 0);
}

enum xc_status xc_sparse_solve_certified(const xc_csr_matrix *a, const double *b, double *x,
                                         enum xc_preconditioner mode, double tolerance,
                                         size_t limit, size_t max_refinements, double *work,
                                         size_t count, xc_certified_result *out) {
    if (!out)
        return XC_BAD_ARGUMENT;
    *out = (xc_certified_result){0};
    out->status = XC_BAD_ARGUMENT;
    size_t factor_count = a && mode == XC_IC0 ? a->nnz : 0;
    size_t vectors = max_refinements ? 8 : 6;
    if (!a || !a->n || !b || !x || !work || !limit || !xc_finite(tolerance) || !(tolerance > 0) ||
        a->n > (SIZE_MAX - factor_count) / vectors || count < vectors * a->n + factor_count)
        return out->status;
    size_t base_count = 6 * a->n + factor_count;
    xc_solver_result inner;
    enum xc_status status = pcg(a, b, x, mode, 0, tolerance, limit, work, base_count, &inner,
                                tolerance, &out->certificate, 0);
    out->iterations = inner.iterations;
    out->status = status;
    if (status != XC_OK)
        return status;
    for (size_t step = 0;; ++step) {
        if (out->certificate.componentwise_backward_error_upper <= tolerance)
            return out->status = XC_OK;
        if (step >= max_refinements || out->iterations >= limit)
            return out->status = XC_CAPACITY;
        double *r = work + base_count, *delta = r + a->n;
        status = xc_residual_exact(a, b, x, r);
        if (status != XC_OK)
            return out->status = status;
        for (size_t i = 0; i < a->n; ++i)
            delta[i] = 0;
        status = pcg(a, r, delta, mode, 0, .1, limit - out->iterations, work, base_count, &inner, 0,
                     NULL, 1);
        out->iterations += inner.iterations;
        if (status != XC_OK)
            return out->status = status;
        int changed = 0;
        for (size_t i = 0; i < a->n; ++i) {
            double next = x[i] + delta[i];
            if (!finite(next))
                return out->status = XC_DOMAIN;
            changed |= next != x[i];
            x[i] = next;
        }
        ++out->refinement_steps;
        if (!changed)
            return out->status = XC_PRECISION;
        xc_verify_solution_validated(a, b, x, &out->certificate);
    }
}
