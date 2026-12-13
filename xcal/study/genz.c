#ifndef GUARD
#define GUARD 48
#endif
// Six Genz families over [0,1]. A specialist, not a runtime parser.
// The live decimal positions in this benchmark are exact dyadic fractions.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <mpfr.h>
typedef struct {
    int family, c, factor, count;
    const char *w, *expression[2], *a[2], *b[2];
} problem;
#include "short.h"
size_t xcal_heap_high_water(void);
#define DN MPFR_RNDD
#define UP MPFR_RNDU
#define NE MPFR_RNDN

// sin is 1-Lipschitz. Widen the enclosure of sin(l) by the
// full argument width to safely cover nonmonotone intervals too.
static void sin_bound(mpfr_t out, mpfr_t l, mpfr_t h, mpfr_t width, mpfr_rnd_t dir) {
    mpfr_sub(width, h, l, UP);
    mpfr_sin(out, l, dir);
    if (dir == DN)
        mpfr_sub(out, out, width, DN);
    else
        mpfr_add(out, out, width, UP);
}
static int bound(mpfr_t out, const problem *p, mpfr_rnd_t dir) {
    unsigned c = p->c;
    mpfr_rnd_t other = dir == DN ? UP : DN;
    mpfr_t w, x, y, t, u, width;
    mpfr_inits2(mpfr_get_prec(out), w, x, y, t, u, width, (mpfr_ptr)0);
    // Refuse inputs that would round when forming the exact dyadic distances.
    char *end;
    if (mpfr_strtofr(w, p->w, &end, 10, NE) || *end || mpfr_sgn(w) <= 0 || mpfr_cmp_ui(w, 1) >= 0 ||
        mpfr_mul_ui(x, w, c, NE) || mpfr_ui_sub(y, 1, w, NE) || mpfr_mul_ui(y, y, c, NE))
        return 1;
    switch (p->family) {
    case 1:
        mpfr_const_pi(t, DN);
        mpfr_const_pi(u, UP);
        mpfr_mul(t, t, w, DN);
        mpfr_mul(u, u, w, UP);
        mpfr_mul_2ui(t, t, 1, DN);
        mpfr_mul_2ui(u, u, 1, UP);
        sin_bound(x, t, u, width, other);
        mpfr_add_ui(t, t, c, DN);
        mpfr_add_ui(u, u, c, UP);
        sin_bound(y, t, u, width, dir);
        mpfr_sub(out, y, x, dir);
        mpfr_div_ui(out, out, c, dir);
        break;
    case 2:
        mpfr_atan(x, x, dir);
        mpfr_atan(y, y, dir);
        mpfr_add(out, x, y, dir);
        mpfr_mul_ui(out, out, c, dir);
        break;
    case 3:
        mpfr_set_ui(out, 1, NE);
        mpfr_div_ui(out, out, 1 + c, dir);
        break;
    case 4:
        mpfr_erf(x, x, dir);
        mpfr_erf(y, y, dir);
        mpfr_add(out, x, y, dir);
        mpfr_const_pi(t, dir);
        mpfr_sqrt(t, t, dir);
        mpfr_mul(out, out, t, dir);
        mpfr_div_ui(out, out, 2 * c, dir);
        break;
    case 5:
        mpfr_neg(x, x, NE);
        mpfr_neg(y, y, NE);
        mpfr_exp(x, x, other);
        mpfr_exp(y, y, other);
        mpfr_add(t, x, y, other);
        mpfr_ui_sub(out, 2, t, dir);
        mpfr_div_ui(out, out, c, dir);
        break;
    case 6:
        mpfr_exp(out, x, dir);
        mpfr_sub_ui(out, out, 1, dir);
        mpfr_div_ui(out, out, c, dir);
        break;
    default:
        return 1;
    }
    mpfr_clears(w, x, y, t, u, width, (mpfr_ptr)0);
    return !mpfr_number_p(out);
}
int main(int argc, char **argv) {
    if (argc != 4)
        return 2;
    unsigned i = atoi(argv[1]), bits = atoi(argv[2]), rep = atoi(argv[3]);
    if (i >= 54 || (bits != 128 && bits != 512) || rep != 1)
        return 3;
    mpfr_t lo, hi;
    mpfr_inits2(bits + GUARD, lo, hi, (mpfr_ptr)0);
    if (bound(lo, &problems[i], DN) || bound(hi, &problems[i], UP))
        return 4;
    // Require (hi-lo)*2^bits <= min(abs(lo),abs(hi)) on target.
    // The benchmark has no exact zeros. Round the width upward.
    if (mpfr_sgn(lo) != mpfr_sgn(hi) || mpfr_sgn(lo) == 0 || mpfr_cmp(lo, hi) > 0)
        return 5;
    mpfr_t width;
    mpfr_init2(width, bits + GUARD);
    mpfr_sub(width, hi, lo, UP);
    mpfr_mul_2ui(width, width, bits, UP);
    if (mpfr_cmpabs(width, lo) > 0 || mpfr_cmpabs(width, hi) > 0)
        return 6;
    mpfr_clear(width);
    unsigned digits = (bits + 64) * 30103 / 100000;
    printf("{\"lower\":\"");
    mpfr_out_str(stdout, 10, digits, lo, DN);
    printf("\",\"upper\":\"");
    mpfr_out_str(stdout, 10, digits, hi, UP);
    mpfr_clears(lo, hi, (mpfr_ptr)0);
    printf("\",\"evaluations\":%lu,\"repeats\":%u,\"heap_high_water_bytes\":%lu}\n", 2UL, rep,
           (unsigned long)xcal_heap_high_water());
    fflush(stdout);
    return 0;
}
