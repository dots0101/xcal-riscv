/* SPDX-License-Identifier: MIT */
#ifndef XC_ACC_H
#define XC_ACC_H
#include <stddef.h>
#include <stdint.h>

/* Exact binary64 sum of products, in units of 2^-2148. No allocation.
 * All finite IEEE binary64 operands, including subnormals, are accepted.
 * Up to UINT32_MAX products fit without intermediate overflow. */
#define XC_ACC_WORDS 134u
#define XC_ACC_STATE_WORDS (XC_ACC_WORDS + 5u)
enum xc_round { XC_RNE = 0, XC_RTZ = 1, XC_RDN = 2, XC_RUP = 3, XC_RMM = 4 };
enum xc_fp_flag { XC_NX = 1, XC_UF = 2, XC_OF = 4, XC_DZ = 8, XC_NV = 16 };
typedef struct {
    uint32_t word[XC_ACC_WORDS];
    uint32_t count, special, flags, operand_lo, operand_hi;
} xc_acc;

void xc_acc_clear(xc_acc *acc);
int xc_acc_product_bits(xc_acc *acc, uint64_t a, uint64_t b);
uint64_t xc_acc_round_bits(xc_acc *acc, enum xc_round mode);
/* The executor is a software reference for CUSTOM-1, not a timing model. */
int xc_acc_execute(xc_acc *acc, uint32_t insn, uint32_t a, uint32_t b, uint32_t *result);
double xc_dot64(const double *x, ptrdiff_t sx, const double *y, ptrdiff_t sy, size_t n,
                unsigned *flags);
double xc_dot64_sw(const double *x, ptrdiff_t sx, const double *y, ptrdiff_t sy, size_t n,
                   unsigned *flags);
double xc_sum64(const double *x, ptrdiff_t stride, size_t n, unsigned *flags);

static inline uint64_t xc_double_bits(double x) {
    union {
        double d;
        uint64_t u;
    } v = {.d = x};
    return v.u;
}
static inline double xc_bits_double(uint64_t x) {
    union {
        uint64_t u;
        double d;
    } v = {.u = x};
    return v.d;
}

#if defined(__riscv) && defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE
static inline void xc_acc_hw_clear(void) {
    __asm__ volatile(".insn r 0x2b,0,0,x0,x0,x0" ::: "memory");
}
static inline void xc_acc_hw_product(uint64_t a, uint64_t b) {
    __asm__ volatile(".insn r 0x2b,1,0,x0,%0,%1\n\t"
                     ".insn r 0x2b,2,0,x0,%2,%3" ::"r"((uint32_t)a),
                     "r"((uint32_t)(a >> 32)), "r"((uint32_t)b), "r"((uint32_t)(b >> 32))
                     : "memory");
}
static inline uint64_t xc_acc_hw_round(void) {
    uint32_t lo, hi;
    __asm__ volatile(".insn r 0x2b,3,0,%0,x0,x0\n\t"
                     ".insn r 0x2b,4,0,%1,x0,x0"
                     : "=&r"(lo), "=r"(hi)::"memory");
    return (uint64_t)hi << 32 | lo;
}
static inline uint32_t xc_acc_hw_get(uint32_t index) {
    uint32_t out;
    __asm__ volatile(".insn r 0x2b,5,0,%0,%1,x0" : "=r"(out) : "r"(index) : "memory");
    return out;
}
static inline void xc_acc_hw_set(uint32_t index, uint32_t value) {
    __asm__ volatile(".insn r 0x2b,6,0,x0,%0,%1" ::"r"(index), "r"(value) : "memory");
}
static inline void xc_acc_hw_save(uint32_t state[XC_ACC_STATE_WORDS]) {
    for (unsigned i = 0; i < XC_ACC_STATE_WORDS; ++i)
        state[i] = xc_acc_hw_get(i);
}
static inline void xc_acc_hw_restore(const uint32_t state[XC_ACC_STATE_WORDS]) {
    for (unsigned i = 0; i < XC_ACC_STATE_WORDS; ++i)
        xc_acc_hw_set(i, state[i]);
}
#endif
#endif
