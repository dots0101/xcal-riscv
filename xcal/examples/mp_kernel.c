/* SPDX-License-Identifier: MIT */
#include "xc_mp.h"
#include "target_io.h"
#ifndef XC_MP_BITS
#define XC_MP_BITS 256
#endif
int main(void) {
    xc_mp_context ctx;
    xc_mp_init(&ctx);
    bf_t a, b, r;
    bf_init(&ctx.bf, &a);
    bf_init(&ctx.bf, &b);
    bf_init(&ctx.bf, &r);
    int status =
        bf_atof(&a, "1.23456789012345678901234567890123456789", 0, 10, XC_MP_BITS, BF_RNDN);
    status |= bf_atof(&b, "0.987654321098765432109876543210987654321", 0, 10, XC_MP_BITS, BF_RNDN);
    for (unsigned i = 0; i < 8; ++i) {
        status |= bf_mul(&r, &a, &b, XC_MP_BITS, BF_RNDN);
        status |= bf_add(&a, &r, &b, XC_MP_BITS, BF_RNDN);
    }
    double value;
    status |= bf_get_float64(&a, &value, BF_RNDN);
    uint32_t flags[2] = {(uint32_t)status, XC_MP_BITS};
    if (target_write(&value, sizeof value) != sizeof value ||
        target_write(flags, sizeof flags) != sizeof flags)
        return 2;
    bf_delete(&a);
    bf_delete(&b);
    bf_delete(&r);
    xc_mp_end(&ctx);
    return (status & ~BF_ST_INEXACT) ? 1 : 0;
}
