/* SPDX-License-Identifier: MIT */
#ifndef XC_MP_H
#define XC_MP_H
#include <stddef.h>
#include <stdint.h>
/* This archive has a stable 32-bit-limb ABI on both host and RV32.
 * Keep the compiler's unrelated __int128 capability visible after inclusion. */
#if defined(__SIZEOF_INT128__)
#pragma push_macro("__SIZEOF_INT128__")
#undef __SIZEOF_INT128__
#define XC_MP_RESTORE_INT128 1
#endif
#include "libbf.h"
#ifdef XC_MP_RESTORE_INT128
#pragma pop_macro("__SIZEOF_INT128__")
#undef XC_MP_RESTORE_INT128
#endif
#if LIMB_BITS != 32
#error "Include xc_mp.h before a separately configured libbf.h; Xcal uses 32-bit limbs."
#endif
#define XC_MP_NO_CONVERGENCE (1u << 24)
#define XC_MP_NO_TAIL_BOUND (1u << 25)
/* Certified APIs use interval width as the error measure. MIXED requires both
 * 2^-bits absolute and relative width when zero is excluded, and absolute width
 * otherwise. RELATIVE/BOTH accept a zero-containing interval only if it is [0,0]. */
enum xc_mp_accuracy { XC_MP_MIXED, XC_MP_ABSOLUTE, XC_MP_RELATIVE, XC_MP_BOTH };
typedef struct {
    bf_context_t bf;
    bf_t gamma;
    limb_t gamma_precision;
    bf_t gamma_lower, gamma_upper;
    limb_t gamma_enclosure_precision;
    uint64_t quadrature_calls, function_evaluations;
    void *quadrature_cache;
    void *gauss_cache;
    void *elementary_cache;
    void *allocation_cache;
    enum xc_mp_accuracy accuracy;
    uint64_t generated_nodes, reused_nodes, cache_evictions;
    size_t peak_cache_bytes;
    unsigned status, last_levels;
} xc_mp_context;
typedef int (*xc_mp_callback)(xc_mp_context *, bf_t *, const bf_t *, limb_t, void *);
typedef enum {
    XCMP_ADD,
    XCMP_SUB,
    XCMP_MUL,
    XCMP_DIV,
    XCMP_POW,
    XCMP_SQRT,
    XCMP_EXP,
    XCMP_EXP2,
    XCMP_EXPM1,
    XCMP_LOG,
    XCMP_LOG2,
    XCMP_LOG10,
    XCMP_LOG1P,
    XCMP_SIN,
    XCMP_COS,
    XCMP_TAN,
    XCMP_ASIN,
    XCMP_ACOS,
    XCMP_ATAN,
    XCMP_ATAN2,
    XCMP_SINH,
    XCMP_COSH,
    XCMP_TANH,
    XCMP_ASINH,
    XCMP_ACOSH,
    XCMP_ATANH,
    XCMP_SEC,
    XCMP_CSC,
    XCMP_COT,
    XCMP_ASEC,
    XCMP_ACSC,
    XCMP_ACOT,
    XCMP_SECH,
    XCMP_CSCH,
    XCMP_COTH,
    XCMP_ASECH,
    XCMP_ACSCH,
    XCMP_ACOTH
} xc_mp_op;
void xc_mp_init(xc_mp_context *c);
void xc_mp_end(xc_mp_context *c);
int xc_mp_eval(xc_mp_context *c, xc_mp_op op, bf_t *r, const bf_t *a, const bf_t *b, limb_t p);
int xc_mp_rootn(xc_mp_context *c, bf_t *r, const bf_t *a, int32_t n, limb_t p);
int xc_mp_gamma(xc_mp_context *c, bf_t *r, limb_t p);
int xc_mp_integrate(xc_mp_context *c, bf_t *r, xc_mp_callback fn, void *arg, const bf_t *a,
                    const bf_t *b, limb_t p);
/* direction +1: [anchor,+inf), -1: (-inf,anchor], 0: whole real line. */
int xc_mp_integrate_infinite(xc_mp_context *c, bf_t *r, xc_mp_callback fn, void *arg,
                             const bf_t *anchor, int direction, limb_t p);
/* Explicit symmetric infinity PV: integral_0^infinity (fn(t)+fn(-t)) dt. */
int xc_mp_integrate_infinity_pv(xc_mp_context *c, bf_t *r, xc_mp_callback fn, void *arg, limb_t p);
/* PV of fn(x)/(x-pole). Optional stable_quotient computes
 * (fn(x)-fn(pole))/(x-pole), including its continuous value at the pole. */
int xc_mp_integrate_pv(xc_mp_context *c, bf_t *r, xc_mp_callback fn, xc_mp_callback stable_quotient,
                       void *arg, const bf_t *a, const bf_t *b, const bf_t *pole, limb_t p);
typedef struct {
    const bf_t *pole, *coefficient;
    unsigned order;
} xc_mp_laurent_term;
/* Integral of a regular callback plus explicit canonical Laurent terms.
 * Interior odd orders use Cauchy PV; nonzero even orders >=2 are divergent. */
int xc_mp_integrate_laurent_pv(xc_mp_context *c, bf_t *r, xc_mp_callback regular, void *arg,
                               const bf_t *a, const bf_t *b, const xc_mp_laurent_term *terms,
                               size_t count, limb_t p);
/* Bracketed root of fn. A derivative callback enables safeguarded Newton;
 * a null derivative selects bisection. The same user data reaches both. */
int xc_mp_root(xc_mp_context *c, bf_t *r, xc_mp_callback fn, xc_mp_callback derivative, void *arg,
               const bf_t *lo, const bf_t *hi, limb_t p, unsigned *iterations);
int xc_mp_li(xc_mp_context *c, bf_t *r, const bf_t *x, limb_t p);
int xc_mp_li_root(xc_mp_context *c, bf_t *r, limb_t p, unsigned *iterations);
#endif
