/* SPDX-License-Identifier: MIT */
#ifndef XCAL_TARGET_IO_H
#define XCAL_TARGET_IO_H
#include <stddef.h>
#include <stdint.h>
static inline long target_write(const void *data, size_t size) {
    register long a0 __asm__("a0") = 1;
    register const void *a1 __asm__("a1") = data;
    register size_t a2 __asm__("a2") = size;
    register long a7 __asm__("a7") = 64;
    __asm__ volatile("ecall" : "+r"(a0) : "r"(a1), "r"(a2), "r"(a7) : "memory");
    return a0;
}
#endif
