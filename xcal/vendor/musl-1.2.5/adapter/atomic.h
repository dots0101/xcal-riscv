/* SPDX-License-Identifier: MIT */
#ifndef XC_MUSL_ATOMIC_H
#define XC_MUSL_ATOMIC_H
#include <stdint.h>
/* fma.c calls this only for a nonzero normalized significand. */
static inline int a_clz_64(uint64_t value) {
    return __builtin_clzll((unsigned long long)value);
}
#endif
