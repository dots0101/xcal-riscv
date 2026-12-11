/* SPDX-License-Identifier: MIT */
#ifndef XCALCULUS_H
#define XCALCULUS_H
#include <stddef.h>
#include <stdint.h>
#include "xc_math.h"
#include "xcal.h"
enum xc_status {
    XC_OK = 0,
    XC_DOMAIN = 1,
    XC_BAD_ARGUMENT = 2,
    XC_CAPACITY = 3,
    XC_NO_BRACKET = 4,
    XC_PRECISION = 5
};
typedef double (*xc_function)(double x, void *context);
typedef struct {
    double a, b, value, error;
} xc_interval;
typedef struct {
    double value, error;
    size_t evaluations, intervals;
    enum xc_status status;
} xc_integral_result;
typedef struct {
    double value, lower, upper, residual;
    size_t evaluations, iterations;
    enum xc_status status;
} xc_root_result;
int xc_finite(double x);
enum xc_status xc_integrate(xc_function f, void *context, double a, double b, double abs_tol,
                            double rel_tol, xc_interval *workspace, size_t capacity,
                            size_t max_evaluations, xc_integral_result *result);
/* Infinite bound flags: -1 = -infinity, 0 = finite, +1 = +infinity. */
enum xc_status xc_integrate_improper(xc_function f, void *context, double a, int a_infinite,
                                     double b, int b_infinite, double abs_tol, double rel_tol,
                                     xc_interval *workspace, size_t capacity,
                                     size_t max_evaluations, xc_integral_result *result);
/* Symmetric PV at infinity: limit_R integral_{-R}^R f(x) dx.
 * Any finite poles must already be regularized by the caller. */
enum xc_status xc_principal_value_infinite(xc_function f, void *context, double abs_tol,
                                           double rel_tol, xc_interval *workspace, size_t capacity,
                                           size_t max_evaluations, xc_integral_result *result);
/* Cauchy PV for numerator(x)/(x-pole). The optional numerator derivative
 * supplies the removable value at pole. All pole information is explicit. */
enum xc_status xc_principal_value(xc_function numerator, xc_function derivative, void *context,
                                  double a, double b, double pole, double abs_tol, double rel_tol,
                                  xc_interval *workspace, size_t capacity, size_t max_evaluations,
                                  xc_integral_result *result);
/* General simple-pole decomposition g(x)+sum residue[i]/(x-pole[i]). */
enum xc_status xc_principal_value_parts(xc_function regular_part, void *context, double a, double b,
                                        const double *poles, const double *residues,
                                        size_t pole_count, double abs_tol, double rel_tol,
                                        xc_interval *workspace, size_t capacity,
                                        size_t max_evaluations, xc_integral_result *result);
/* Canonical Laurent decomposition: regular + sum coefficient/(x-pole)^order.
 * Coefficients at a repeated (pole,order) must be combined by the caller.
 * Odd orders have a Cauchy PV; a nonzero even order >=2 is rejected. */
enum xc_status xc_principal_value_laurent(xc_function regular_part, void *context, double a,
                                          double b, const double *poles, const double *coefficients,
                                          const unsigned *orders, size_t term_count, double abs_tol,
                                          double rel_tol, xc_interval *workspace, size_t capacity,
                                          size_t max_evaluations, xc_integral_result *result);
enum xc_status xc_root(xc_function f, xc_function derivative, void *context, double lower,
                       double upper, double tolerance, size_t max_iterations,
                       xc_root_result *result);
double xc_li_integral(double x, void *unused);
double xc_li_derivative(double x, void *unused);

/* Dense coefficients are supplied in descending power order. One MAC per
 * coefficient. The derivative recurrence uses the old polynomial value. */
void xcal_poly_value_derivative(const int32_t *coefficients, size_t count, int32_t x,
                                unsigned format, int32_t *value, int32_t *derivative);
/* Nonuniform sampled-data integration: each area has one correctly rounded
 * Xcal result and areas accumulate in int64_t without per-step saturation.
 * out is a raw QF value. Maximum count is constrained by int64_t accumulation. */
enum xc_status xcal_integrate_samples(const int32_t *x, const int32_t *y, size_t count,
                                      unsigned format, int64_t *out);

/* Forward automatic differentiation. Expressions are ordinary C compositions
 * of these operations, with no finite-difference step or repeated f(x). */
typedef struct {
    double v, d;
    unsigned active;
} xc_dual;
static inline xc_dual xd_make(double v, double d) {
    xc_dual r = {v, d, 1};
    return r;
}
static inline xc_dual xd_with(double v, double d, unsigned active) {
    xc_dual r = {v, d, active};
    return r;
}
static inline xc_dual xd_const(double x) { return xd_with(x, 0, 0); }
static inline xc_dual xd_var(double x) { return xd_make(x, 1); }
static inline xc_dual xd_add(xc_dual a, xc_dual b) {
    return xd_with(a.v + b.v, a.d + b.d, a.active | b.active);
}
static inline xc_dual xd_sub(xc_dual a, xc_dual b) {
    return xd_with(a.v - b.v, a.d - b.d, a.active | b.active);
}
static inline xc_dual xd_neg(xc_dual a) { return xd_with(-a.v, -a.d, a.active); }
static inline xc_dual xd_mul(xc_dual a, xc_dual b) {
    return xd_with(a.v * b.v, a.d * b.v + a.v * b.d, a.active | b.active);
}
static inline xc_dual xd_div(xc_dual a, xc_dual b) {
    double v = a.v / b.v;
    return xd_with(v, (a.d - v * b.d) / b.v, a.active | b.active);
}
#define XD_UNARY(NAME, VALUE, SLOPE)                                                               \
    static inline xc_dual xd_##NAME(xc_dual a) {                                                   \
        double v = (VALUE);                                                                        \
        return xd_with(v, a.active ? a.d * (SLOPE) : 0, a.active);                                 \
    }
XD_UNARY(exp, xc_exp(a.v), v)
XD_UNARY(exp2, xc_exp2(a.v), v * 0.69314718055994530942)
XD_UNARY(expm1, xc_expm1(a.v), xc_exp(a.v))
XD_UNARY(log, xc_log(a.v), 1 / a.v)
XD_UNARY(log2, xc_log2(a.v), 1 / (a.v * 0.69314718055994530942))
XD_UNARY(log10, xc_log10(a.v), 1 / (a.v * 2.30258509299404568402))
XD_UNARY(log1p, xc_log1p(a.v), 1 / (1 + a.v))
XD_UNARY(sqrt, xc_sqrt(a.v), 0.5 / v)
XD_UNARY(cbrt, xc_cbrt(a.v), 1 / (3 * v * v))
XD_UNARY(sin, xc_sin(a.v), xc_cos(a.v))
XD_UNARY(cos, xc_cos(a.v), -xc_sin(a.v))
XD_UNARY(tan, xc_tan(a.v), 1 + v * v)
XD_UNARY(asin, xc_asin(a.v), 1 / xc_sqrt((1 - a.v) * (1 + a.v)))
XD_UNARY(acos, xc_acos(a.v), -1 / xc_sqrt((1 - a.v) * (1 + a.v)))
XD_UNARY(atan, xc_atan(a.v), 1 / (1 + a.v * a.v))
XD_UNARY(sinh, xc_sinh(a.v), xc_cosh(a.v))
XD_UNARY(cosh, xc_cosh(a.v), xc_sinh(a.v))
XD_UNARY(tanh, xc_tanh(a.v), (1 - v) * (1 + v))
XD_UNARY(asinh, xc_asinh(a.v), 1 / xc_hypot(a.v, 1))
XD_UNARY(acosh, xc_acosh(a.v), 1 / (xc_sqrt(a.v - 1) * xc_sqrt(a.v + 1)))
XD_UNARY(atanh, xc_atanh(a.v), 1 / ((1 - a.v) * (1 + a.v)))
XD_UNARY(sec, xc_sec(a.v), v *xc_tan(a.v))
XD_UNARY(csc, xc_csc(a.v), -v *xc_cot(a.v))
XD_UNARY(cot, xc_cot(a.v), -(1 + v * v))
XD_UNARY(asec, xc_asec(a.v), 1 / (xc_fabs(a.v) * xc_sqrt(a.v * a.v - 1)))
XD_UNARY(acsc, xc_acsc(a.v), -1 / (xc_fabs(a.v) * xc_sqrt(a.v * a.v - 1)))
XD_UNARY(acot, xc_acot(a.v), -1 / (1 + a.v * a.v))
XD_UNARY(sech, xc_sech(a.v), -v *xc_tanh(a.v))
XD_UNARY(csch, xc_csch(a.v), -v *xc_coth(a.v))
XD_UNARY(coth, xc_coth(a.v), 1 - v * v)
XD_UNARY(asech, xc_asech(a.v), -1 / (a.v * xc_sqrt((1 - a.v) * (1 + a.v))))
XD_UNARY(acsch, xc_acsch(a.v), -1 / (xc_fabs(a.v) * xc_hypot(a.v, 1)))
XD_UNARY(acoth, xc_acoth(a.v), 1 / (1 - a.v * a.v))
#undef XD_UNARY
static inline xc_dual xd_pow(xc_dual a, xc_dual b) {
    double v = xc_pow(a.v, b.v), d = 0;
    if (a.active)
        d = b.v == 0 ? 0 : b.v * xc_pow(a.v, b.v - 1) * a.d;
    if (b.active)
        d += v * xc_log(a.v) * b.d;
    return xd_with(v, d, a.active | b.active);
}
static inline xc_dual xd_rootn(xc_dual a, int32_t n) {
    double v = xc_rootn(a.v, n);
    return xd_with(v, a.active ? a.d / (n * xc_pow(v, (double)n - 1)) : 0, a.active);
}
static inline xc_dual xd_atan2(xc_dual y, xc_dual x) {
    double r = xc_hypot(x.v, y.v);
    unsigned active = x.active | y.active;
    return xd_with(xc_atan2(y.v, x.v), active ? ((x.v / r) * y.d - (y.v / r) * x.d) / r : 0,
                   active);
}
static inline xc_dual xd_hypot(xc_dual a, xc_dual b) {
    double r = xc_hypot(a.v, b.v);
    unsigned active = a.active | b.active;
    return xd_with(r, active ? (a.v / r) * a.d + (b.v / r) * b.d : 0, active);
}
#endif
