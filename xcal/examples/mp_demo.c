/* SPDX-License-Identifier: MIT */
#include "xc_mp.h"
#include <stdint.h>
#include <stddef.h>
#ifndef XC_MP_BITS
#define XC_MP_BITS 256
#endif
#ifdef __riscv
#include "target_io.h"
static void emit(const char *s) {
    size_t n = 0;
    while (s[n])
        n++;
    target_write(s, n);
}
#else
#include <stdio.h>
static void emit(const char *s) { fputs(s, stdout); }
#endif
static void emit_u(uint64_t n) {
    char b[32];
    unsigned i = 0;
    do {
        b[i++] = (char)('0' + n % 10);
        n /= 10;
    } while (n);
    char r[33];
    unsigned j = 0;
    while (i)
        r[j++] = b[--i];
    r[j] = 0;
    emit(r);
}
static void emit_bf(xc_mp_context *c, const bf_t *x, unsigned digits) {
    size_t n;
    char *s = bf_ftoa(&n, x, 10, digits, BF_RNDN | BF_FTOA_FORMAT_FIXED);
    if (!s) {
        emit("allocation-failed");
        return;
    }
    emit(s);
    bf_free(&c->bf, s);
}
static int gauss(xc_mp_context *c, bf_t *r, const bf_t *x, limb_t p, void *opaque) {
    (void)opaque;
    bf_t t;
    bf_init(&c->bf, &t);
    int s = bf_mul(&t, x, x, p + 32, BF_RNDN);
    bf_neg(&t);
    s |= bf_exp(r, &t, p, BF_RNDN);
    bf_delete(&t);
    return s;
}
int main(void) {
    xc_mp_context c;
    xc_mp_init(&c);
    bf_t root, res, a, b, integral, gamma;
    bf_init(&c.bf, &root);
    bf_init(&c.bf, &res);
    bf_init(&c.bf, &a);
    bf_init(&c.bf, &b);
    bf_init(&c.bf, &integral);
    bf_init(&c.bf, &gamma);
    unsigned it = 0, p = XC_MP_BITS, digits = p * 301 / 1000 - 6;
    int s = xc_mp_li_root(&c, &root, p, &it);
    s |= xc_mp_li(&c, &res, &root, p + 16);
    uint64_t li_calls = c.quadrature_calls, li_evals = c.function_evaluations;
    bf_set_zero(&a, 0);
    bf_set_ui(&b, 1);
    s |= xc_mp_integrate(&c, &integral, gauss, 0, &a, &b, p);
    s |= xc_mp_gamma(&c, &gamma, p);
    emit("{\"precision_bits\":");
    emit_u(p);
    emit(",\"li_root\":\"");
    emit_bf(&c, &root, digits);
    emit("\",\"li_residual\":\"");
    emit_bf(&c, &res, 12);
    emit("\",\"gaussian_integral\":\"");
    emit_bf(&c, &integral, digits);
    emit("\",\"euler_gamma\":\"");
    emit_bf(&c, &gamma, digits);
    emit("\",\"root_iterations\":");
    emit_u(it);
    emit(",\"li_quadrature_calls\":");
    emit_u(li_calls);
    emit(",\"li_integrand_evaluations\":");
    emit_u(li_evals);
    emit(",\"total_quadrature_calls\":");
    emit_u(c.quadrature_calls);
    emit(",\"total_integrand_evaluations\":");
    emit_u(c.function_evaluations);
    emit(",\"generated_nodes\":");
    emit_u(c.generated_nodes);
    emit(",\"reused_nodes\":");
    emit_u(c.reused_nodes);
    emit(",\"cache_evictions\":");
    emit_u(c.cache_evictions);
    emit(",\"status\":");
    emit_u((unsigned)s);
    emit("}\n");
    bf_delete(&root);
    bf_delete(&res);
    bf_delete(&a);
    bf_delete(&b);
    bf_delete(&integral);
    bf_delete(&gamma);
    xc_mp_end(&c);
    return (s & ~BF_ST_INEXACT) ? 1 : 0;
}
