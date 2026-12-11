/* Benchmark-only guards for unused generic-dispatch entries. Every call
 * terminates the run: no fabricated numerical result or rounding mode. */
#include "fmpz_lll.h"
#include <stdio.h>
#include <stdlib.h>
static void unsupported(void) {
    fputs("UNSUPPORTED_LLL_REACHED\n", stderr);
    fflush(stderr);
    exit(77);
}
void fmpz_lll_context_init(fmpz_lll_t fl, double delta, double eta, rep_type rt, gram_type gt) {
    (void)fl;
    (void)delta;
    (void)eta;
    (void)rt;
    (void)gt;
    unsupported();
}
int fmpz_lll_with_removal_ulll(fmpz_mat_t a, fmpz_mat_t b, slong size, const fmpz_t bound,
                               const fmpz_lll_t fl) {
    (void)a;
    (void)b;
    (void)size;
    (void)bound;
    (void)fl;
    unsupported();
    return 0;
}
void fmpz_lll(fmpz_mat_t a, fmpz_mat_t b, const fmpz_lll_t fl) {
    (void)a;
    (void)b;
    (void)fl;
    unsupported();
}
