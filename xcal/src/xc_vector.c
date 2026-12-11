/* SPDX-License-Identifier: MIT */
#include "xc_vector.h"
#include "xc_quadrature_internal.h"
#include <float.h>
#include <limits.h>
static double maximum(double a, double b) { return a > b ? a : b; }
static int size_ok(size_t rows, size_t stride, size_t cols) {
    return cols <= (size_t)PTRDIFF_MAX && stride >= cols && stride &&
           (!rows || (rows - 1) <= ((size_t)PTRDIFF_MAX - cols) / stride);
}
enum xc_status xc_gemv(size_t rows, size_t cols, const double *a, size_t lda, const double *x,
                       double *y) {
    if (!a || !x || !y || !cols || !size_ok(rows, lda, cols))
        return XC_BAD_ARGUMENT;
    for (size_t i = 0; i < rows; ++i) {
        y[i] = xc_dot64(a + i * lda, 1, x, 1, cols, 0);
        if (!xc_finite(y[i]))
            return XC_DOMAIN;
    }
    return XC_OK;
}
enum xc_status xc_gemm(size_t rows, size_t cols, size_t inner, const double *a, size_t lda,
                       const double *b, size_t ldb, double *c, size_t ldc) {
    if (!a || !b || !c || !cols || !inner || !size_ok(rows, lda, inner) ||
        !size_ok(inner, ldb, cols) || !size_ok(rows, ldc, cols))
        return XC_BAD_ARGUMENT;
    for (size_t i = 0; i < rows; ++i)
        for (size_t j = 0; j < cols; ++j) {
            c[i * ldc + j] = xc_dot64(a + i * lda, 1, b + j, (ptrdiff_t)ldb, inner, 0);
            if (!xc_finite(c[i * ldc + j]))
                return XC_DOMAIN;
        }
    return XC_OK;
}
static enum xc_status ad_eval(xc_ad_function f, void *ctx, size_t n, size_t m, xc_dual *w,
                              double *v) {
    enum xc_status st = f(w, n, w + n, m, ctx);
    if (st)
        return st;
    for (size_t i = 0; i < m; ++i) {
        if (!xc_finite(w[n + i].v) || !xc_finite(w[n + i].d))
            return XC_DOMAIN;
        v[i] = w[n + i].v;
    }
    return XC_OK;
}
enum xc_status xc_jvp(xc_ad_function f, void *ctx, const double *x, const double *d, size_t n,
                      size_t m, double *v, double *jvp, xc_dual *w, size_t count) {
    if (!f || !x || !d || !v || !jvp || !w || !n || !m || n > count || m > count - n)
        return XC_BAD_ARGUMENT;
    for (size_t i = 0; i < n; ++i) {
        if (!xc_finite(x[i]) || !xc_finite(d[i]))
            return XC_BAD_ARGUMENT;
        w[i] = xd_make(x[i], d[i]);
    }
    enum xc_status st = ad_eval(f, ctx, n, m, w, v);
    if (st)
        return st;
    for (size_t i = 0; i < m; ++i)
        jvp[i] = w[n + i].d;
    return XC_OK;
}
enum xc_status xc_jacobian(xc_ad_function f, void *ctx, const double *x, size_t n, size_t m,
                           double *v, double *jac, xc_dual *w, size_t count) {
    if (!f || !x || !v || !jac || !w || !n || !m || n > count || m > count - n || m > SIZE_MAX / n)
        return XC_BAD_ARGUMENT;
    for (size_t j = 0; j < n; ++j) {
        for (size_t i = 0; i < n; ++i) {
            if (!xc_finite(x[i]))
                return XC_BAD_ARGUMENT;
            w[i] = xd_make(x[i], i == j ? 1 : 0);
        }
        enum xc_status st = ad_eval(f, ctx, n, m, w, v);
        if (st)
            return st;
        for (size_t i = 0; i < m; ++i)
            jac[i * n + j] = w[n + i].d;
    }
    return XC_OK;
}
double xc_divergence(const double *jac, size_t n) {
    if (!jac || n > (size_t)PTRDIFF_MAX - 1)
        return xc_bits_double(UINT64_C(0x7ff8000000000000));
    return xc_sum64(jac, (ptrdiff_t)(n + 1), n, 0);
}
void xc_curl3(const double j[9], double c[3]) {
    c[0] = j[7] - j[5];
    c[1] = j[2] - j[6];
    c[2] = j[3] - j[1];
}

static enum xc_status vector_panel(xc_vector_function f, void *ctx, size_t m, double a, double b,
                                   double *v, double *e, double *samples, size_t *evaluations) {
    double mid = a * .5 + b * .5, half = b * .5 - a * .5;
    if (mid == a || mid == b || half == 0)
        return XC_PRECISION;
    for (size_t k = 0; k < 15; ++k) {
        double t = xc_gk15_node((unsigned)k, mid, half);
        enum xc_status st = f(t, samples + k * m, m, ctx);
        ++*evaluations;
        if (st)
            return st;
        for (size_t j = 0; j < m; ++j)
            if (!xc_finite(samples[k * m + j]))
                return XC_DOMAIN;
    }
    for (size_t j = 0; j < m; ++j) {
        enum xc_status st = xc_gk15_reduce(samples + j, (ptrdiff_t)m, half, v + j, e + j);
        if (st)
            return st;
    }
    return XC_OK;
}
enum xc_status xc_integrate_vector(xc_vector_function f, void *ctx, size_t m, double a, double b,
                                   const double *at, double rt, size_t budget,
                                   xc_vector_workspace *w, double *v, double *e,
                                   xc_vector_result *r) {
    if (!r)
        return XC_BAD_ARGUMENT;
    *r = (xc_vector_result){0, 0, XC_OK};
    if (!f || !m || !at || !v || !e || !w || !w->interval || !w->data || !w->capacity ||
        w->capacity > (SIZE_MAX - 15) / 2 || m > SIZE_MAX / (2 * w->capacity + 15) ||
        w->data_count < (2 * w->capacity + 15) * m || m > (size_t)PTRDIFF_MAX || budget < 15 ||
        !xc_finite(a) || !xc_finite(b) || !xc_finite(rt) || rt < 0)
        return r->status = XC_BAD_ARGUMENT;
    for (size_t j = 0; j < m; ++j) {
        v[j] = e[j] = 0;
        if (!xc_finite(at[j]) || at[j] < 0 || (!at[j] && !rt))
            return r->status = XC_BAD_ARGUMENT;
    }
    if (a == b)
        return XC_OK;
    double sign = 1;
    if (a > b) {
        double t = a;
        a = b;
        b = t;
        sign = -1;
    }
    double *values = w->data, *errors = values + w->capacity * m,
           *samples = errors + w->capacity * m;
    w->interval[0] = (xc_vector_interval){a, b};
    enum xc_status st = vector_panel(f, ctx, m, a, b, values, errors, samples, &r->evaluations);
    if (st)
        return r->status = st;
    size_t n = 1;
    for (;;) {
        int done = 1;
        for (size_t j = 0; j < m; ++j) {
            v[j] = xc_sum64(values + j, (ptrdiff_t)m, n, 0);
            e[j] = xc_sum64(errors + j, (ptrdiff_t)m, n, 0);
            if (!xc_finite(v[j]) || !xc_finite(e[j])) {
                st = XC_DOMAIN;
                break;
            }
            if (e[j] > maximum(at[j], rt * xc_fabs(v[j])))
                done = 0;
        }
        if (st)
            break;
        if (done)
            break;
        if (n == w->capacity || budget - r->evaluations < 30) {
            st = XC_CAPACITY;
            break;
        }
        size_t selected = 0;
        double worst = -1;
        for (size_t i = 0; i < n; ++i)
            for (size_t j = 0; j < m; ++j) {
                double tol = maximum(at[j], rt * xc_fabs(v[j]));
                double score = errors[i * m + j] / maximum(tol, DBL_MIN);
                if (score > worst) {
                    worst = score;
                    selected = i;
                }
            }
        xc_vector_interval old = w->interval[selected];
        double mid = old.a * .5 + old.b * .5;
        if (mid == old.a || mid == old.b) {
            st = XC_PRECISION;
            break;
        }
        /* On a callback failure the returned totals remain those of the last
         * complete partition; the status prevents treating them as success. */
        st = vector_panel(f, ctx, m, old.a, mid, values + selected * m, errors + selected * m,
                          samples, &r->evaluations);
        if (!st)
            st = vector_panel(f, ctx, m, mid, old.b, values + n * m, errors + n * m, samples,
                              &r->evaluations);
        if (st)
            break;
        w->interval[selected] = (xc_vector_interval){old.a, mid};
        w->interval[n++] = (xc_vector_interval){mid, old.b};
    }
    for (size_t j = 0; j < m; ++j)
        v[j] *= sign;
    r->intervals = n;
    r->status = st;
    return st;
}
typedef struct {
    xc_vector_function f;
    void *ctx;
    double endpoint;
    int sign;
} vector_tail;
static enum xc_status vector_transform(double t, double *y, size_t m, void *opaque) {
    vector_tail *c = opaque;
    double u = 1 - t;
    enum xc_status st = c->f(c->endpoint + c->sign * t / u, y, m, c->ctx);
    if (st)
        return st;
    for (size_t j = 0; j < m; ++j)
        y[j] /= u * u;
    return st;
}
enum xc_status xc_integrate_vector_improper(xc_vector_function f, void *ctx, size_t m, double a,
                                            int ai, double b, int bi, const double *at, double rt,
                                            size_t budget, xc_vector_workspace *w, double *v,
                                            double *e, xc_vector_result *r, double *tmp,
                                            size_t count) {
    if (!r)
        return XC_BAD_ARGUMENT;
    *r = (xc_vector_result){0, 0, XC_BAD_ARGUMENT};
    if (!f || !at || !v || !e || !m)
        return r->status;
    if (!ai && !bi)
        return xc_integrate_vector(f, ctx, m, a, b, at, rt, budget, w, v, e, r);
    vector_tail c = {f, ctx, ai ? b : a, ai ? -1 : 1};
    if (ai == -1 && bi == 1) {
        if (!tmp || m > SIZE_MAX / 3 || count < 3 * m || budget < 30)
            return r->status;
        for (size_t j = 0; j < m; ++j)
            tmp[2 * m + j] = at[j] * .5;
        c.endpoint = 0;
        enum xc_status st = xc_integrate_vector(vector_transform, &c, m, 0, 1, tmp + 2 * m, rt,
                                                budget - 15, w, tmp, tmp + m, r);
        if (st)
            return st;
        xc_vector_result left = *r;
        c.sign = 1;
        st = xc_integrate_vector(vector_transform, &c, m, 0, 1, tmp + 2 * m, rt,
                                 budget - left.evaluations, w, v, e, r);
        for (size_t j = 0; j < m; ++j) {
            v[j] += tmp[j];
            e[j] += tmp[m + j];
            if (!st && e[j] > maximum(at[j], rt * xc_fabs(v[j])))
                st = XC_PRECISION;
        }
        r->evaluations += left.evaluations;
        r->intervals += left.intervals;
        return r->status = st;
    }
    if (!((ai == -1 && bi == 0) || (ai == 0 && bi == 1)))
        return r->status;
    return xc_integrate_vector(vector_transform, &c, m, 0, 1, at, rt, budget, w, v, e, r);
}
enum xc_status xc_integrate_vector_pv(xc_vector_function f, void *ctx, size_t m, double a, double b,
                                      const double *poles, const double *residues, size_t count,
                                      const double *at, double rt, size_t budget,
                                      xc_vector_workspace *w, double *v, double *e,
                                      xc_vector_result *r) {
    if (!r)
        return XC_BAD_ARGUMENT;
    *r = (xc_vector_result){0, 0, XC_BAD_ARGUMENT};
    if (!m || count > SIZE_MAX / m || (count && (!poles || !residues)))
        return r->status;
    for (size_t i = 0; i < count; ++i) {
        if (!xc_finite(poles[i]) ||
            !((a < poles[i] && poles[i] < b) || (b < poles[i] && poles[i] < a)))
            return r->status;
        for (size_t j = 0; j < m; ++j)
            if (!xc_finite(residues[i * m + j]))
                return r->status;
    }
    enum xc_status st = xc_integrate_vector(f, ctx, m, a, b, at, rt, budget, w, v, e, r);
    if (st)
        return st;
    for (size_t j = 0; j < m; ++j) {
        xc_acc s;
        xc_acc_clear(&s);
        xc_acc_product_bits(&s, xc_double_bits(v[j]), xc_double_bits(1));
        double scale = xc_fabs(v[j]);
        for (size_t i = 0; i < count; ++i) {
            double lb = xc_log(xc_fabs(b - poles[i])), la = xc_log(xc_fabs(a - poles[i]));
            xc_acc_product_bits(&s, xc_double_bits(residues[i * m + j]), xc_double_bits(lb));
            xc_acc_product_bits(&s, xc_double_bits(-residues[i * m + j]), xc_double_bits(la));
            scale += xc_fabs(residues[i * m + j]) * (xc_fabs(lb) + xc_fabs(la));
        }
        v[j] = xc_bits_double(xc_acc_round_bits(&s, XC_RNE));
        e[j] += 8 * DBL_EPSILON * scale;
        if (!xc_finite(v[j]) || !xc_finite(e[j]) || e[j] > maximum(at[j], rt * xc_fabs(v[j])))
            st = XC_PRECISION;
    }
    return r->status = st;
}
static void csr_multiply(const xc_csr_matrix *a, const double *x, double *y) {
    /* Gather at most 32 entries so each hardware reduction is independent of
     * callbacks/interrupts. Partial block sums are added exactly in software. */
    for (size_t i = 0; i < a->n; ++i) {
        xc_acc sum;
        xc_acc_clear(&sum);
        double values[32], gather[32];
        size_t used = 0;
        for (size_t k = a->row[i]; k < a->row[i + 1]; ++k) {
            values[used] = a->value[k];
            gather[used++] = x[a->column[k]];
            if (used == 32 || k + 1 == a->row[i + 1]) {
                double part = xc_dot64(values, 1, gather, 1, used, 0);
                used = 0;
                xc_acc_product_bits(&sum, xc_double_bits(part), xc_double_bits(1));
            }
        }
        y[i] = xc_bits_double(xc_acc_round_bits(&sum, XC_RNE));
    }
}
static double norm2(const double *x, size_t n) {
    /* Scale before squaring to avoid overflow/underflow in the norm. */
    double scale = 0;
    for (size_t i = 0; i < n; ++i) {
        if (!xc_finite(x[i]))
            return xc_fabs(x[i]);
        scale = maximum(scale, xc_fabs(x[i]));
    }
    if (!scale)
        return 0;
    if (!xc_finite(scale))
        return scale;
    double sum = 0;
    for (size_t i = 0; i < n; ++i) {
        double z = x[i] / scale;
        sum += z * z;
    }
    return scale * xc_sqrt(sum);
}
enum xc_status xc_pcg(const xc_csr_matrix *a, const double *b, double *x, double at, double rt,
                      size_t limit, double *w, size_t count, xc_solver_result *result) {
    if (!result)
        return XC_BAD_ARGUMENT;
    *result = (xc_solver_result){0, 0, XC_BAD_ARGUMENT};
    if (!a || !b || !x || !w || !a->n || a->n > SIZE_MAX / 6 || count < 6 * a->n || !a->row ||
        !a->column || !a->value || !xc_finite(at) || !xc_finite(rt) || at < 0 || rt < 0 ||
        (!at && !rt) || !limit || a->row[0] || a->row[a->n] != a->nnz)
        return result->status;
    size_t n = a->n;
    double *r = w, *z = r + n, *p = z + n, *ap = p + n, *diag = ap + n, *true_r = diag + n;
    for (size_t i = 0; i < n; ++i) {
        if (a->row[i] > a->row[i + 1] || a->row[i + 1] > a->nnz || !xc_finite(b[i]) ||
            !xc_finite(x[i]))
            return result->status;
        diag[i] = 0;
        for (size_t k = a->row[i]; k < a->row[i + 1]; ++k) {
            if (a->column[k] >= n || !xc_finite(a->value[k]))
                return result->status;
            if (a->column[k] == i)
                diag[i] += a->value[k];
        }
        if (!(diag[i] > 0) || !xc_finite(diag[i]))
            return result->status = XC_DOMAIN;
    }
    double tolerance = maximum(at, rt * norm2(b, n));
    if (!xc_finite(tolerance))
        return result->status = XC_PRECISION;
    csr_multiply(a, x, ap);
    for (size_t i = 0; i < n; ++i) {
        r[i] = b[i] - ap[i];
        z[i] = r[i] / diag[i];
        p[i] = z[i];
    }
    double rho = xc_dot64(r, 1, z, 1, n, 0);
    result->residual = norm2(r, n);
    if (result->residual <= tolerance)
        return result->status = XC_OK;
    for (size_t it = 0; it < limit; ++it) {
        csr_multiply(a, p, ap);
        double curvature = xc_dot64(p, 1, ap, 1, n, 0);
        if (!(curvature > 0) || !xc_finite(curvature) || !xc_finite(rho))
            return result->status = XC_DOMAIN;
        double alpha = rho / curvature;
        for (size_t i = 0; i < n; ++i) {
            x[i] += alpha * p[i];
            r[i] -= alpha * ap[i];
        }
        result->iterations = it + 1;
        double residual = norm2(r, n);
        int restart = ((it + 1) % 32) == 0;
        if (restart || residual <= tolerance || it + 1 == limit) {
            csr_multiply(a, x, ap);
            for (size_t i = 0; i < n; ++i)
                true_r[i] = b[i] - ap[i];
            result->residual = norm2(true_r, n);
            if (!xc_finite(result->residual))
                return result->status = XC_DOMAIN;
            if (result->residual <= tolerance)
                return result->status = XC_OK;
            /* Inspect every 32 iterations without discarding conjugacy
             * when the recursive residual remains accurate. Replace and
             * restart only after significant drift or false convergence. */
            for (size_t i = 0; i < n; ++i)
                ap[i] = true_r[i] - r[i];
            restart = residual <= tolerance || norm2(ap, n) > .1 * result->residual;
            if (restart)
                for (size_t i = 0; i < n; ++i)
                    r[i] = true_r[i];
        }
        for (size_t i = 0; i < n; ++i)
            z[i] = r[i] / diag[i];
        double next = xc_dot64(r, 1, z, 1, n, 0);
        if (!(next > 0) || !xc_finite(next))
            return result->status = XC_PRECISION;
        double beta = restart ? 0 : next / rho;
        for (size_t i = 0; i < n; ++i)
            p[i] = z[i] + beta * p[i];
        rho = next;
    }
    return result->status = XC_CAPACITY;
}
enum xc_status xc_integrate_tanh_sinh(xc_endpoint_function f, void *ctx, double a, double b,
                                      double at, double rt, unsigned levels, size_t budget,
                                      xc_integral_result *r) {
    if (!r)
        return XC_BAD_ARGUMENT;
    *r = (xc_integral_result){0, 0, 0, 0, XC_BAD_ARGUMENT};
    if (!f || !xc_finite(a) || !xc_finite(b) || !xc_finite(at) || !xc_finite(rt) || at < 0 ||
        rt < 0 || (!at && !rt) || levels < 4 || levels > 16 || !budget)
        return r->status;
    if (a == b)
        return r->status = XC_OK;
    double sign = 1;
    if (a > b) {
        double t = a;
        a = b;
        b = t;
        sign = -1;
    }
    double half = b * .5 - a * .5, mid = a * .5 + b * .5, last = 0, last_diff = DBL_MAX;
    if (half == 0 || mid == a || mid == b)
        return r->status = XC_PRECISION;
    for (unsigned level = 0; level <= levels; ++level) {
        double h = 1.0 / (double)(1u << level);
        xc_acc sum;
        xc_acc_clear(&sum);
        double tail = 0, absolute = 0;
        double values[64], weights[64];
        size_t used = 0;
        unsigned stop = (unsigned)(6.5 / h);
        for (unsigned k = 0; k <= stop; ++k) {
            double t = k * h, u = 1.57079632679489661923 * xc_sinh(t), z = xc_exp(-2 * u);
            if (z == 0)
                break;
            double distance = 2 * z / (1 + z), weight = half * 6.28318530717958647692 * xc_cosh(t) *
                                                        z / ((1 + z) * (1 + z)) * h;
            double pair_tail = 0;
            for (unsigned side = 0; side < (k ? 2u : 1u); ++side) {
                if (r->evaluations == budget) {
                    r->status = XC_CAPACITY;
                    return r->status;
                }
                double near = half * distance, far = half * (2 - distance),
                       x = k ? (side ? b - near : a + near) : mid;
                if (near == 0 || weight == 0)
                    return r->status = XC_PRECISION;
                double y = f(x, side ? far : near, side ? near : far, ctx);
                ++r->evaluations;
                if (!xc_finite(y)) {
                    r->status = XC_DOMAIN;
                    return r->status;
                }
                values[used] = y;
                weights[used++] = weight;
                absolute += xc_fabs(y * weight);
                if (used == 64) {
                    double block = xc_dot64(values, 1, weights, 1, used, 0);
                    used = 0;
                    xc_acc_product_bits(&sum, xc_double_bits(block), xc_double_bits(1));
                }
                pair_tail += xc_fabs(y * weight);
            }
            tail = pair_tail;
        }
        if (used) {
            double block = xc_dot64(values, 1, weights, 1, used, 0);
            xc_acc_product_bits(&sum, xc_double_bits(block), xc_double_bits(1));
        }
        double value = xc_bits_double(xc_acc_round_bits(&sum, XC_RNE));
        if (!xc_finite(value))
            return r->status = XC_DOMAIN;
        double diff = xc_fabs(value - last),
               err = maximum(maximum(diff, tail), 32 * DBL_EPSILON * absolute);
        r->value = sign * value;
        r->error = err;
        r->intervals = level + 1;
        double tol = maximum(at, rt * xc_fabs(value));
        if (level >= 4 && err <= tol && last_diff <= tol)
            return r->status = XC_OK;
        last = value;
        last_diff = diff;
    }
    return r->status = XC_CAPACITY;
}
