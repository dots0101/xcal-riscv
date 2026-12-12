/* SPDX-License-Identifier: MIT */
#ifndef XC_REDUCTION_INTERNAL_H
#define XC_REDUCTION_INTERNAL_H
#include "xc_acc.h"
#if defined(XCAL_DOT_MMIO) && XCAL_DOT_MMIO
#include "xc_acc_mmio.h"
#endif

/* One uninterrupted reduction. No user callback runs while device state is
 * live; hardware callers serialize the device as required by xc_dot64. */
typedef struct {
    xc_acc software;
} xc_reduction;

static inline void xc_reduction_begin(xc_reduction *r) {
#if defined(XCAL_DOT_MMIO) && XCAL_DOT_MMIO
    (void)r;
    xc_mmio_clear(xc_mmio_device());
#elif defined(__riscv) && defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE
    (void)r;
    xc_acc_hw_clear();
#else
    xc_acc_clear(&r->software);
#endif
}
static inline void xc_reduction_product(xc_reduction *r, double a, double b) {
#if defined(XCAL_DOT_MMIO) && XCAL_DOT_MMIO
    (void)r;
    xc_mmio_product(xc_mmio_device(), xc_double_bits(a), xc_double_bits(b));
#elif defined(__riscv) && defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE
    (void)r;
    xc_acc_hw_product(xc_double_bits(a), xc_double_bits(b));
#else
    xc_acc_product_bits(&r->software, xc_double_bits(a), xc_double_bits(b));
#endif
}
static inline double xc_reduction_round(xc_reduction *r, enum xc_round mode) {
#if defined(XCAL_DOT_MMIO) && XCAL_DOT_MMIO
    (void)r;
    return xc_bits_double(xc_mmio_round(xc_mmio_device(), mode, NULL));
#elif defined(__riscv) && defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE
    (void)r;
    uint32_t lo, hi;
    /* The rounding mode is an instruction immediate. */
    if (mode == XC_RDN) {
        __asm__ volatile(".insn r 0x2b,3,2,%0,x0,x0\n\t.insn r 0x2b,4,2,%1,x0,x0"
                         : "=&r"(lo), "=r"(hi)::"memory");
    } else if (mode == XC_RUP) {
        __asm__ volatile(".insn r 0x2b,3,3,%0,x0,x0\n\t.insn r 0x2b,4,3,%1,x0,x0"
                         : "=&r"(lo), "=r"(hi)::"memory");
    } else {
        return xc_bits_double(xc_acc_hw_round());
    }
    return xc_bits_double((uint64_t)hi << 32 | lo);
#else
    return xc_bits_double(xc_acc_round_bits(&r->software, mode));
#endif
}
#endif
