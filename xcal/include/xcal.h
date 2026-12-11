/* SPDX-License-Identifier: MIT */
#ifndef XCAL_H
#define XCAL_H
#include <stdint.h>

enum xcal_format { XCAL_Q8 = 0, XCAL_Q16 = 1, XCAL_Q24 = 2, XCAL_Q30 = 3 };
enum xcal_operation {
    XCAL_MAC = 0,
    XCAL_DIFF = 1,
    XCAL_TRAP = 2,
    XCAL_SQRT = 3,
    XCAL_UMAC_LO = 4,
    XCAL_UMAC_HI = 5
};
static inline unsigned xcal_fraction(unsigned fmt) {
    const unsigned f[4] = {8, 16, 24, 30};
    return f[fmt & 3];
}
int32_t xcal_ref_mac(int32_t a, int32_t b, int32_t c, unsigned fmt);
int32_t xcal_ref_diff(int32_t a, int32_t b, int32_t c, unsigned fmt);
int32_t xcal_ref_trap(int32_t a, int32_t b, int32_t c, unsigned fmt);
uint32_t xcal_ref_sqrt(uint32_t a, unsigned fmt);
uint32_t xcal_newton_sqrt(uint32_t a, unsigned fmt);
static inline uint32_t xcal_umac_lo(uint32_t a, uint32_t b, uint32_t c) {
#if defined(__riscv) && defined(XCAL_NATIVE) && XCAL_NATIVE
    uint32_t r;
    __asm__(".insn r4 0x0b,4,0,%0,%1,%2,%3" : "=r"(r) : "r"(a), "r"(b), "r"(c));
    return r;
#else
    return (uint32_t)((uint64_t)a * b + c);
#endif
}
static inline uint32_t xcal_umac_hi(uint32_t a, uint32_t b, uint32_t c) {
#if defined(__riscv) && defined(XCAL_NATIVE) && XCAL_NATIVE
    uint32_t r;
    __asm__(".insn r4 0x0b,5,0,%0,%1,%2,%3" : "=r"(r) : "r"(a), "r"(b), "r"(c));
    return r;
#else
    return (uint32_t)(((uint64_t)a * b + c) >> 32);
#endif
}
static inline uint64_t xcal_umac64(uint32_t a, uint32_t b, uint32_t c) {
#if defined(__riscv) && defined(XCAL_NATIVE) && XCAL_NATIVE
    uint32_t lo = xcal_umac_lo(a, b, c), hi = xcal_umac_hi(a, b, c);
    return ((uint64_t)hi << 32) | lo;
#else
    return (uint64_t)a * b + c;
#endif
}
/* Returns 0 for a legal encoding, -1 for an illegal encoding. */
int xcal_ref_execute(uint32_t insn, uint32_t a, uint32_t b, uint32_t c, uint32_t *out);
static inline uint32_t xcal_encode(unsigned op, unsigned fmt, unsigned rd, unsigned rs1,
                                   unsigned rs2, unsigned rs3) {
    return ((rs3 & 31) << 27) | ((fmt & 3) << 25) | ((rs2 & 31) << 20) | ((rs1 & 31) << 15) |
           ((op & 7) << 12) | ((rd & 31) << 7) | 0x0b;
}

#if defined(__riscv) && defined(XCAL_NATIVE) && XCAL_NATIVE
/* The three input constraints are true sources; rd may alias any source.
 * No memory clobber is needed: instructions have no memory or CSR effects. */
#define XCAL_ASM_CASE(FMT, OP, A, B, C)                                                            \
    case FMT:                                                                                      \
        __asm__(".insn r4 0x0b," #OP "," #FMT ",%0,%1,%2,%3" : "=r"(r) : "r"(A), "r"(B), "r"(C));  \
        break
#define XCAL_ASM_BODY(OP, A, B, C)                                                                 \
    uint32_t r;                                                                                    \
    switch (fmt & 3) {                                                                             \
        XCAL_ASM_CASE(0, OP, A, B, C);                                                             \
        XCAL_ASM_CASE(1, OP, A, B, C);                                                             \
        XCAL_ASM_CASE(2, OP, A, B, C);                                                             \
        XCAL_ASM_CASE(3, OP, A, B, C);                                                             \
    }                                                                                              \
    return r
static inline int32_t xcal_mac(int32_t a, int32_t b, int32_t c, unsigned fmt) {
    XCAL_ASM_BODY(0, a, b, c);
}
static inline int32_t xcal_diff(int32_t a, int32_t b, int32_t c, unsigned fmt) {
    XCAL_ASM_BODY(1, a, b, c);
}
static inline int32_t xcal_trap(int32_t a, int32_t b, int32_t c, unsigned fmt) {
    XCAL_ASM_BODY(2, a, b, c);
}
/* Explicit x0 names are required: zero-valued nonzero registers are not a
 * legal sqrt encoding. */
#define XCAL_SQRT_CASE(FMT)                                                                        \
    case FMT:                                                                                      \
        __asm__(".insn r4 0x0b,3," #FMT ",%0,%1,x0,x0" : "=r"(r) : "r"(a));                        \
        break
static inline uint32_t xcal_sqrt(uint32_t a, unsigned fmt) {
    uint32_t r;
    switch (fmt & 3) {
        XCAL_SQRT_CASE(0);
        XCAL_SQRT_CASE(1);
        XCAL_SQRT_CASE(2);
        XCAL_SQRT_CASE(3);
    }
    return r;
}
#undef XCAL_SQRT_CASE
#undef XCAL_ASM_CASE
#undef XCAL_ASM_BODY
#else
static inline int32_t xcal_mac(int32_t a, int32_t b, int32_t c, unsigned fmt) {
    return xcal_ref_mac(a, b, c, fmt);
}
static inline int32_t xcal_diff(int32_t a, int32_t b, int32_t c, unsigned fmt) {
    return xcal_ref_diff(a, b, c, fmt);
}
static inline int32_t xcal_trap(int32_t a, int32_t b, int32_t c, unsigned fmt) {
    return xcal_ref_trap(a, b, c, fmt);
}
static inline uint32_t xcal_sqrt(uint32_t a, unsigned fmt) { return xcal_ref_sqrt(a, fmt); }
#endif
#endif
