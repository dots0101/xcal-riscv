/* SPDX-License-Identifier: MIT */
#include "xc_verify.h"
#include "xc_acc.h"
#include <float.h>

/* A single reduction lives entirely inside one call, with no callbacks. */
typedef struct {
    xc_acc software;
} reduction;
static void begin(reduction *r) {
#if defined(__riscv) && defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE
    (void)r;
    xc_acc_hw_clear();
#else
    xc_acc_clear(&r->software);
#endif
}
static void product(reduction *r, double a, double b) {
#if defined(__riscv) && defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE
    (void)r;
    xc_acc_hw_product(xc_double_bits(a), xc_double_bits(b));
#else
    xc_acc_product_bits(&r->software, xc_double_bits(a), xc_double_bits(b));
#endif
}
static double finish(reduction *r) {
#if defined(__riscv) && defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE
    (void)r;
    return xc_bits_double(xc_acc_hw_round());
#else
    return xc_bits_double(xc_acc_round_bits(&r->software, XC_RNE));
#endif
}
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
            a->row[i + 1] - a->row[i] > UINT32_MAX)
            return 0;
        for (size_t k = a->row[i]; k < a->row[i + 1]; ++k)
            if (a->column[k] >= a->n || !finite(a->value[k]))
                return 0;
    }
    return 1;
}
static void multiply(const xc_csr_matrix *a, const double *x, double *y) {
    for (size_t i = 0; i < a->n; ++i) {
        reduction sum;
        begin(&sum);
        for (size_t k = a->row[i]; k < a->row[i + 1]; ++k)
            product(&sum, a->value[k], x[a->column[k]]);
        y[i] = finish(&sum);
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
            reduction s;
            begin(&s);
            product(&s, a->value[k], 1);
            while (p < k && q < a->row[j + 1] && a->column[q] < j) {
                size_t ip = a->column[p], iq = a->column[q];
                if (ip == iq) {
                    product(&s, -factor[p], factor[q]);
                    ++p;
                    ++q;
                } else if (ip < iq)
                    ++p;
                else
                    ++q;
            }
            factor[k] = finish(&s) / diag[j];
            if (!finite(factor[k]))
                return 0;
        }
        reduction s;
        begin(&s);
        product(&s, diag[i], 1);
        for (size_t k = a->row[i]; k < end && a->column[k] < i; ++k)
            product(&s, -factor[k], factor[k]);
        double pivot = finish(&s);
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
        reduction s;
        begin(&s);
        product(&s, r[i], 1);
        for (size_t k = a->row[i]; k < a->row[i + 1] && a->column[k] < i; ++k)
            product(&s, -factor[k], z[a->column[k]]);
        z[i] = finish(&s) / diag[i];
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
                          double backward_tolerance, xc_solution_certificate *certificate) {
    if (!result)
        return XC_BAD_ARGUMENT;
    *result = (xc_solver_result){0, 0, XC_BAD_ARGUMENT};
    if (!valid_csr(a) || !b || !x || !w || a->n > UINT32_MAX || a->n > (SIZE_MAX - a->nnz) / 6 ||
        count < 6 * a->n + a->nnz || (mode != XC_JACOBI && mode != XC_IC0) || !limit ||
        !finite(at) || !finite(rt) || at < 0 || rt < 0 || (!at && !rt))
        return result->status;
    size_t n = a->n;
    double *r = w, *z = r + n, *p = z + n, *ap = p + n, *diag = ap + n, *true_r = diag + n,
           *factor = true_r + n;
    for (size_t i = 0; i < n; ++i) {
        int found = 0;
        if (!finite(b[i]) || !finite(x[i]))
            return result->status;
        for (size_t k = a->row[i]; k < a->row[i + 1]; ++k) {
            if (k > a->row[i] && a->column[k - 1] >= a->column[k])
                return result->status;
            if (a->column[k] == i) {
                diag[i] = a->value[k];
                found = 1;
            }
        }
        if (!found || !(diag[i] > 0))
            return result->status = XC_DOMAIN;
    }
    if (mode == XC_IC0 && !ic0(a, factor, diag))
        return result->status = XC_DOMAIN;
    double tolerance = rt * norm(b, n);
    if (at > tolerance)
        tolerance = at;
    if (!finite(tolerance))
        return result->status = XC_PRECISION;
    multiply(a, x, ap);
    for (size_t i = 0; i < n; ++i)
        r[i] = b[i] - ap[i];
    if (certificate) {
        enum xc_status status = xc_verify_solution(a, b, x, certificate);
        if (status != XC_OK)
            return result->status = status;
        if (certificate->componentwise_backward_error_upper <= backward_tolerance)
            return result->status = XC_OK;
    }
    result->residual = norm(r, n);
    if (result->residual <= tolerance)
        return result->status = XC_OK;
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
        for (size_t i = 0; i < n; ++i) {
            x[i] += alpha * p[i];
            r[i] -= alpha * ap[i];
        }
        result->iterations = it + 1;
        double residual = norm(r, n);
        int restart = 0;
        /* The certified API promises a backward-error bound, not a tiny
         * normwise residual relative to b. Check that actual contract before
         * roundoff can force unnecessary restarts or exhaust the budget. */
        if (certificate) {
            enum xc_status status = xc_verify_solution(a, b, x, certificate);
            if (status != XC_OK)
                return result->status = status;
            if (certificate->componentwise_backward_error_upper <= backward_tolerance)
                return result->status = XC_OK;
        }
        if ((it + 1) % 32 == 0 || residual <= tolerance || it + 1 == limit) {
            multiply(a, x, ap);
            for (size_t i = 0; i < n; ++i)
                true_r[i] = b[i] - ap[i];
            result->residual = norm(true_r, n);
            if (!finite(result->residual))
                return result->status = XC_DOMAIN;
            if (result->residual <= tolerance)
                return result->status = XC_OK;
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
    return result->status = XC_CAPACITY;
}

enum xc_status xc_sparse_pcg(const xc_csr_matrix *a, const double *b, double *x,
                             enum xc_preconditioner mode, double at, double rt, size_t limit,
                             double *w, size_t count, xc_solver_result *result) {
    return pcg(a, b, x, mode, at, rt, limit, w, count, result, 0, NULL);
}

enum xc_status xc_sparse_solve_certified(const xc_csr_matrix *a, const double *b, double *x,
                                         enum xc_preconditioner mode, double tolerance,
                                         size_t limit, size_t max_refinements, double *work,
                                         size_t count, xc_certified_result *out) {
    if (!out)
        return XC_BAD_ARGUMENT;
    *out = (xc_certified_result){0};
    out->status = XC_BAD_ARGUMENT;
    if (!a || !a->n || !b || !x || !work || !limit || !xc_finite(tolerance) || !(tolerance > 0) ||
        a->n > (SIZE_MAX - a->nnz) / 8 || count < 8 * a->n + a->nnz)
        return out->status;
    size_t base_count = 6 * a->n + a->nnz;
    double *r = work + base_count, *delta = r + a->n;
    xc_solver_result inner;
    enum xc_status status = pcg(a, b, x, mode, 0, tolerance, limit, work, base_count, &inner,
                                tolerance, &out->certificate);
    out->iterations = inner.iterations;
    out->status = status;
    if (status != XC_OK)
        return status;
    for (size_t step = 0;; ++step) {
        status = xc_verify_solution(a, b, x, &out->certificate);
        if (status != XC_OK)
            return out->status = status;
        if (out->certificate.componentwise_backward_error_upper <= tolerance)
            return out->status = XC_OK;
        if (step >= max_refinements || out->iterations >= limit)
            return out->status = XC_CAPACITY;
        status = xc_residual_exact(a, b, x, r);
        if (status != XC_OK)
            return out->status = status;
        for (size_t i = 0; i < a->n; ++i)
            delta[i] = 0;
        status = pcg(a, r, delta, mode, 0, .1, limit - out->iterations, work, base_count, &inner, 0,
                     NULL);
        out->iterations += inner.iterations;
        if (status != XC_OK)
            return out->status = status;
        int changed = 0;
        for (size_t i = 0; i < a->n; ++i) {
            double next = x[i] + delta[i];
            changed |= next != x[i];
            x[i] = next;
        }
        ++out->refinement_steps;
        if (!changed)
            return out->status = XC_PRECISION;
    }
}
