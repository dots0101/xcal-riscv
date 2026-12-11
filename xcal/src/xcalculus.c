/* SPDX-License-Identifier: MIT */
#include "xcalculus.h"
#include "xc_quadrature_internal.h"
#include <float.h>
#include <limits.h>

int xc_finite(double x) {
    union {
        double d;
        uint64_t u;
    } v = {x};
    return ((v.u >> 52) & 2047) != 2047;
}
static double nan_value(void) {
    union {
        uint64_t u;
        double d;
    } v = {UINT64_C(0x7ff8000000000000)};
    return v.d;
}
static double max2(double a, double b) { return a > b ? a : b; }
/* Transformations and analytic PV terms can cancel a large regular integral.
 * Success must refer to the final result, not either component's tolerance. */
static enum xc_status final_tolerance(xc_integral_result *r, double atol, double rtol) {
    if (r->status != XC_OK)
        return r->status;
    if (!xc_finite(r->value) || !xc_finite(r->error) || r->error < 0)
        return r->status = XC_DOMAIN;
    if (r->error > max2(atol, rtol * xc_fabs(r->value)))
        return r->status = XC_PRECISION;
    return XC_OK;
}
static void add_compensated(double term, double *sum, double *correction) {
    double y = term - *correction, t = *sum + y;
    *correction = (t - *sum) - y;
    *sum = t;
}
/* Gather callbacks first: a callback may itself use the accumulator. */
static enum xc_status panel(xc_function f, void *ctx, double a, double b, xc_interval *p,
                            size_t *evals) {
    double mid = a * .5 + b * .5, half = b * .5 - a * .5, samples[15];
    if (mid == a || mid == b || half == 0)
        return XC_PRECISION;
    for (unsigned k = 0; k < 15; ++k) {
        samples[k] = f(xc_gk15_node(k, mid, half), ctx);
        ++*evals;
        if (!xc_finite(samples[k]))
            return XC_DOMAIN;
    }
    p->a = a;
    p->b = b;
    return xc_gk15_reduce(samples, 1, half, &p->value, &p->error);
}
static void heap_push(xc_interval *h, size_t *n, xc_interval item) {
    size_t i = (*n)++;
    while (i) {
        size_t p = (i - 1) / 2;
        if (h[p].error >= item.error)
            break;
        h[i] = h[p];
        i = p;
    }
    h[i] = item;
}
static xc_interval heap_pop(xc_interval *h, size_t *n) {
    xc_interval top = h[0], last = h[--*n];
    size_t i = 0;
    while (2 * i + 1 < *n) {
        size_t j = 2 * i + 1;
        if (j + 1 < *n && h[j + 1].error > h[j].error)
            ++j;
        if (h[j].error <= last.error)
            break;
        h[i] = h[j];
        i = j;
    }
    if (*n)
        h[i] = last;
    return top;
}
enum xc_status xc_integrate(xc_function f, void *ctx, double a, double b, double atol, double rtol,
                            xc_interval *heap, size_t capacity, size_t max_eval,
                            xc_integral_result *r) {
    if (!r)
        return XC_BAD_ARGUMENT;
    *r = (xc_integral_result){0, 0, 0, 0, XC_OK};
    if (!f || !heap || !capacity || !xc_finite(a) || !xc_finite(b) || !xc_finite(atol) ||
        !xc_finite(rtol) || atol < 0 || rtol < 0 || (!atol && !rtol) || max_eval < 15)
        return r->status = XC_BAD_ARGUMENT;
    if (a == b)
        return XC_OK;
    double sign = 1;
    if (b < a) {
        double t = a;
        a = b;
        b = t;
        sign = -1;
    }
    xc_interval first;
    enum xc_status st = panel(f, ctx, a, b, &first, &r->evaluations);
    if (st)
        return r->status = st;
    size_t n = 0;
    heap_push(heap, &n, first);
    double sum = first.value, err = first.error, comp = 0;
    while (err > max2(atol, rtol * xc_fabs(sum))) {
        if (n >= capacity || r->evaluations + 30 > max_eval) {
            st = XC_CAPACITY;
            break;
        }
        xc_interval old = heap_pop(heap, &n), left, right;
        double mid = old.a * .5 + old.b * .5;
        if (mid == old.a || mid == old.b) {
            heap_push(heap, &n, old);
            st = XC_PRECISION;
            break;
        }
        st = panel(f, ctx, old.a, mid, &left, &r->evaluations);
        if (!st)
            st = panel(f, ctx, mid, old.b, &right, &r->evaluations);
        if (st) {
            heap_push(heap, &n, old);
            break;
        }
        add_compensated(-old.value, &sum, &comp);
        add_compensated(left.value, &sum, &comp);
        add_compensated(right.value, &sum, &comp);
        err = max2(0, err - old.error + left.error + right.error);
        heap_push(heap, &n, left);
        heap_push(heap, &n, right);
    }
    r->value = sign * sum;
    r->error = err;
    r->intervals = n;
    r->status = st;
    return st;
}
enum xc_status xc_root(xc_function f, xc_function df, void *ctx, double lo, double hi, double tol,
                       size_t max_iter, xc_root_result *r) {
    if (!r)
        return XC_BAD_ARGUMENT;
    *r = (xc_root_result){0, lo, hi, 0, 0, 0, XC_OK};
    if (!f || !xc_finite(lo) || !xc_finite(hi) || !(lo < hi) || tol < 0 || !xc_finite(tol) ||
        !max_iter)
        return r->status = XC_BAD_ARGUMENT;
    double fl = f(lo, ctx), fh = f(hi, ctx);
    r->evaluations = 2;
    if (!xc_finite(fl) || !xc_finite(fh))
        return r->status = XC_DOMAIN;
    if (fl == 0) {
        r->value = lo;
        r->upper = lo;
        return XC_OK;
    }
    if (fh == 0) {
        r->value = hi;
        r->lower = hi;
        return XC_OK;
    }
    if ((fl < 0) == (fh < 0))
        return r->status = XC_NO_BRACKET;
    double x = lo * .5 + hi * .5, fx = 0;
    for (size_t i = 0; i < max_iter; ++i) {
        fx = f(x, ctx);
        ++r->evaluations;
        r->iterations = i + 1;
        if (!xc_finite(fx))
            return r->status = XC_DOMAIN;
        if (fx == 0) {
            lo = hi = x;
            break;
        }
        if ((fx < 0) == (fl < 0)) {
            lo = x;
            fl = fx;
        } else {
            hi = x;
            fh = fx;
        }
        if (hi - lo <= tol || xc_nextafter(lo, hi) >= hi)
            break;
        double candidate = lo * .5 + hi * .5;
        if (df) {
            double d = df(x, ctx);
            ++r->evaluations;
            if (xc_finite(d) && d != 0) {
                double t = x - fx / d;
                if (t > lo + .1 * (hi - lo) && t < hi - .1 * (hi - lo))
                    candidate = t;
            }
        }
        x = candidate;
    }
    r->lower = lo;
    r->upper = hi;
    r->value = lo == hi ? lo : lo * .5 + hi * .5;
    r->residual = f(r->value, ctx);
    ++r->evaluations;
    if (!xc_finite(r->residual))
        return r->status = XC_DOMAIN;
    if (lo != hi && hi - lo > tol && xc_nextafter(lo, hi) < hi)
        r->status = XC_CAPACITY;
    return r->status;
}
typedef struct {
    xc_function f;
    void *context;
    double endpoint;
    int kind;
} infinity_context;
static double infinity_transform(double t, void *opaque) {
    infinity_context *c = opaque;
    double x, j;
    if (c->kind == 0) {
        double d = (1 - t) * (1 + t);
        x = t / d;
        j = (1 + t * t) / (d * d);
    } else {
        double u = 1 - t;
        x = c->endpoint + c->kind * t / u;
        j = 1 / (u * u);
    }
    return c->f(x, c->context) * j;
}
enum xc_status xc_integrate_improper(xc_function f, void *ctx, double a, int ai, double b, int bi,
                                     double at, double rt, xc_interval *w, size_t cap,
                                     size_t budget, xc_integral_result *r) {
    if (!r)
        return XC_BAD_ARGUMENT;
    if (!f || !w || !cap || budget < 15) {
        *r = (xc_integral_result){0, 0, 0, 0, XC_BAD_ARGUMENT};
        return r->status;
    }
    if (ai == 0 && bi == 0)
        return xc_integrate(f, ctx, a, b, at, rt, w, cap, budget, r);
    infinity_context c = {f, ctx, 0, 0};
    double l = 0, h = 1;
    if (ai == -1 && bi == 1) {
        /* Ordinary convergence requires both tails independently. A symmetric
         * panel must never silently turn a divergent integral into its PV. */
        xc_integral_result left, right;
        c.kind = -1;
        c.endpoint = 0;
        enum xc_status s =
            xc_integrate(infinity_transform, &c, 0, 1, at * .5, rt, w, cap, budget, r);
        if (s)
            return s;
        left = *r;
        if (budget - left.evaluations < 15) {
            r->status = XC_CAPACITY;
            return r->status;
        }
        c.kind = 1;
        s = xc_integrate(infinity_transform, &c, 0, 1, at * .5, rt, w, cap,
                         budget - left.evaluations, &right);
        *r = (xc_integral_result){left.value + right.value, left.error + right.error,
                                  left.evaluations + right.evaluations,
                                  left.intervals + right.intervals, s};
        return final_tolerance(r, at, rt);
    } else if (ai == 0 && bi == 1) {
        c.kind = 1;
        c.endpoint = a;
    } else if (ai == -1 && bi == 0) {
        c.kind = -1;
        c.endpoint = b;
    } else {
        if (r) {
            *r = (xc_integral_result){0, 0, 0, 0, XC_BAD_ARGUMENT};
        }
        return XC_BAD_ARGUMENT;
    }
    return xc_integrate(infinity_transform, &c, l, h, at, rt, w, cap, budget, r);
}
typedef struct {
    xc_function f;
    void *ctx;
} symmetric_context;
static double paired_tail(double x, void *opaque) {
    symmetric_context *c = opaque;
    return c->f(x, c->ctx) + c->f(-x, c->ctx);
}
enum xc_status xc_principal_value_infinite(xc_function f, void *ctx, double at, double rt,
                                           xc_interval *w, size_t cap, size_t budget,
                                           xc_integral_result *r) {
    if (!f) {
        if (r)
            *r = (xc_integral_result){0, 0, 0, 0, XC_BAD_ARGUMENT};
        return XC_BAD_ARGUMENT;
    }
    symmetric_context c = {f, ctx};
    return xc_integrate_improper(paired_tail, &c, 0, 0, 0, 1, at, rt, w, cap, budget, r);
}
typedef struct {
    xc_function f, df;
    void *ctx;
    double pole, residue;
} pole_context;
static double regularized_pole(double x, void *opaque) {
    pole_context *p = opaque;
    double d = x - p->pole;
    if (d == 0)
        return p->df ? p->df(x, p->ctx) : nan_value();
    return (p->f(x, p->ctx) - p->residue) / d;
}
enum xc_status xc_principal_value(xc_function n, xc_function df, void *ctx, double a, double b,
                                  double pole, double at, double rt, xc_interval *w, size_t cap,
                                  size_t budget, xc_integral_result *r) {
    if (!r)
        return XC_BAD_ARGUMENT;
    if (!n || !xc_finite(a) || !xc_finite(b) || !xc_finite(pole) ||
        !((a < pole && pole < b) || (b < pole && pole < a))) {
        *r = (xc_integral_result){0, 0, 0, 0, XC_BAD_ARGUMENT};
        return r->status;
    }
    pole_context c = {n, df, ctx, pole, n(pole, ctx)};
    if (!xc_finite(c.residue)) {
        *r = (xc_integral_result){0, 0, 1, 0, XC_DOMAIN};
        return r->status;
    }
    enum xc_status s = xc_integrate(regularized_pole, &c, a, b, at, rt, w, cap, budget, r);
    ++r->evaluations;
    if (!s)
        r->value += c.residue * (xc_log(xc_fabs(b - pole)) - xc_log(xc_fabs(a - pole)));
    return final_tolerance(r, at, rt);
}
enum xc_status xc_principal_value_parts(xc_function g, void *ctx, double a, double b,
                                        const double *poles, const double *residues, size_t n,
                                        double at, double rt, xc_interval *w, size_t cap,
                                        size_t budget, xc_integral_result *r) {
    if (!r)
        return XC_BAD_ARGUMENT;
    if (!poles || !residues) {
        *r = (xc_integral_result){0, 0, 0, 0, XC_BAD_ARGUMENT};
        return r->status;
    }
    for (size_t i = 0; i < n; ++i)
        if (!xc_finite(poles[i]) || !xc_finite(residues[i]) ||
            !((a < poles[i] && poles[i] < b) || (b < poles[i] && poles[i] < a))) {
            *r = (xc_integral_result){0, 0, 0, 0, XC_BAD_ARGUMENT};
            return r->status;
        }
    enum xc_status s = xc_integrate(g, ctx, a, b, at, rt, w, cap, budget, r);
    if (!s)
        for (size_t i = 0; i < n; ++i)
            r->value +=
                residues[i] * (xc_log(xc_fabs(b - poles[i])) - xc_log(xc_fabs(a - poles[i])));
    return final_tolerance(r, at, rt);
}
enum xc_status xc_principal_value_laurent(xc_function g, void *ctx, double a, double b,
                                          const double *poles, const double *coefficients,
                                          const unsigned *orders, size_t n, double at, double rt,
                                          xc_interval *w, size_t cap, size_t budget,
                                          xc_integral_result *r) {
    if (!r)
        return XC_BAD_ARGUMENT;
    if ((n && (!poles || !coefficients || !orders)) || !xc_finite(a) || !xc_finite(b)) {
        *r = (xc_integral_result){0, 0, 0, 0, XC_BAD_ARGUMENT};
        return r->status;
    }
    for (size_t i = 0; i < n; ++i) {
        if (!xc_finite(poles[i]) || !xc_finite(coefficients[i]) || !orders[i] ||
            orders[i] > INT32_MAX ||
            !((a < poles[i] && poles[i] < b) || (b < poles[i] && poles[i] < a))) {
            *r = (xc_integral_result){0, 0, 0, 0, XC_BAD_ARGUMENT};
            return r->status;
        }
        if (!(orders[i] & 1) && coefficients[i] != 0) {
            *r = (xc_integral_result){0, 0, 0, 0, XC_DOMAIN};
            return r->status;
        }
    }
    enum xc_status s = xc_integrate(g, ctx, a, b, at, rt, w, cap, budget, r);
    if (!s)
        for (size_t i = 0; i < n; ++i) {
            if (coefficients[i] == 0)
                continue;
            double correction;
            if (orders[i] == 1)
                correction = xc_log(xc_fabs(b - poles[i])) - xc_log(xc_fabs(a - poles[i]));
            else {
                int32_t k = 1 - (int32_t)orders[i];
                correction = (xc_powi(b - poles[i], k) - xc_powi(a - poles[i], k)) / k;
            }
            r->value += coefficients[i] * correction;
            if (!xc_finite(r->value)) {
                r->status = XC_PRECISION;
                return r->status;
            }
        }
    return final_tolerance(r, at, rt);
}
static double exprel(double t, void *ctx) {
    (void)ctx;
    return t == 0 ? 1 : xc_expm1(t) / t;
}
static double li_scaled_tail(double u, void *ctx) {
    return xc_exp(-u) / (u - *(const double *)ctx);
}
double xc_li_integral(double x, void *unused) {
    (void)unused;
    if (!(x > 0) || x == 1 || !xc_finite(x))
        return nan_value();
    double z = xc_log(x);
    if (z < -1) {
        /* Stable integral form: li(x)=-x*integral_0^inf exp(-u)/(u-log(x)) du.
         * Both branches use the shared quadrature backend. */
        xc_interval ws[128];
        xc_integral_result r;
        enum xc_status s =
            xc_integrate_improper(li_scaled_tail, &z, 0, 0, 0, 1, 0, 2e-14, ws, 128, 10000, &r);
        return s == XC_OK ? -x * r.value : nan_value();
    }
    xc_interval ws[128];
    xc_integral_result r;
    enum xc_status s = xc_integrate(exprel, 0, 0, z, 1e-15, 2e-14, ws, 128, 10000, &r);
    if (s != XC_OK)
        return nan_value();
    return 0.577215664901532860606512090082402431 + xc_log(xc_fabs(z)) + r.value;
}
double xc_li_derivative(double x, void *unused) {
    (void)unused;
    return 1 / xc_log(x);
}
void xcal_poly_value_derivative(const int32_t *c, size_t n, int32_t x, unsigned fmt, int32_t *v,
                                int32_t *d) {
    int32_t p = 0, dp = 0;
    if (n) {
        p = c[0];
        for (size_t i = 1; i < n; ++i) {
            dp = xcal_mac(dp, x, p, fmt);
            p = xcal_mac(p, x, c[i], fmt);
        }
    }
    *v = p;
    *d = dp;
}
enum xc_status xcal_integrate_samples(const int32_t *x, const int32_t *y, size_t n, unsigned fmt,
                                      int64_t *out) {
    if (!x || !y || !out || n < 2 || fmt > 3)
        return XC_BAD_ARGUMENT;
    int64_t sum = 0;
    for (size_t i = 1; i < n; ++i) {
        int64_t delta = (int64_t)x[i] - x[i - 1];
        if (delta < INT32_MIN || delta > INT32_MAX)
            return XC_DOMAIN;
        int32_t area = xcal_trap(y[i - 1], y[i], (int32_t)delta, fmt);
        if ((area > 0 && sum > INT64_MAX - area) || (area < 0 && sum < INT64_MIN - area))
            return XC_CAPACITY;
        sum += area;
    }
    *out = sum;
    return XC_OK;
}
