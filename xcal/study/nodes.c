#include <arb.h>
/* Control for FLINT 3.6. A generated, outward-bounded rule rounded to
 * the requested precision. Unlisted orders retain the original path. */
#include <arb_hypgeom.h>
#include <stdio.h>
#include "rules.h"
static unsigned hits, misses;
static void restore(arb_t a, const ulong *row, slong p) {
    slong n = 21;
    while (n && !row[n - 1])
        --n;
    if (!n) {
        arb_zero(a);
        return;
    }
    arf_set_mpn(arb_midref(a), row, n, 0);
    arf_mul_2exp_si(arb_midref(a), arb_midref(a), -640);
    mag_set_ui_2exp_si(arb_radref(a), 1, -640);
    arb_set_round(a, a, p);
}
void __real_arb_hypgeom_legendre_p_ui_root(arb_t, arb_t, ulong, ulong, slong);
void __wrap_arb_hypgeom_legendre_p_ui_root(arb_t x, arb_t w, ulong n, ulong k, slong p) {
    for (unsigned i = 0; i < sizeof(order) / sizeof(order[0]); ++i) {
        if (order[i] == n && k < (n + 1) / 2 && p <= 608 && x && w) {
            ++hits;
            restore(x, rules[start[i] + 2 * k], p);
            restore(w, rules[start[i] + 2 * k + 1], p);
            return;
        }
    }
    ++misses;
    __real_arb_hypgeom_legendre_p_ui_root(x, w, n, k, p);
}
void profile(void) { fprintf(stderr, "TABLE hits=%u misses=%u\n", hits, misses); }
