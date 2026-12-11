/* SPDX-License-Identifier: MIT */
#ifndef XC_FMA_H
#define XC_FMA_H
#include "xc_acc.h"
static inline void xc_fma_clear(void) {
    __asm__ volatile(".insn r 0x5b,0,0,x0,x0,x0" ::: "memory");
}
static inline void xc_fma_set(uint64_t c) {
    __asm__ volatile(".insn r 0x5b,5,0,x0,%0,%1" ::"r"((uint32_t)c), "r"((uint32_t)(c >> 32))
                     : "memory");
}
static inline void xc_fma_product(uint64_t a, uint64_t b) {
    __asm__ volatile(".insn r 0x5b,1,0,x0,%0,%1" ::"r"((uint32_t)a), "r"((uint32_t)(a >> 32))
                     : "memory");
    __asm__ volatile(".insn r 0x5b,2,0,x0,%0,%1" ::"r"((uint32_t)b), "r"((uint32_t)(b >> 32))
                     : "memory");
}
static inline uint64_t xc_fma_read(void) {
    uint32_t l, h;
    __asm__ volatile(".insn r 0x5b,3,0,%0,x0,x0" : "=r"(l)::"memory");
    __asm__ volatile(".insn r 0x5b,4,0,%0,x0,x0" : "=r"(h)::"memory");
    return (uint64_t)h << 32 | l;
}
static inline unsigned xc_fma_flags(void) {
    unsigned f;
    __asm__ volatile(".insn r 0x5b,6,0,%0,x0,x0" : "=r"(f)::"memory");
    return f;
}
#endif
