/* SPDX-License-Identifier: MIT */
#ifndef XC_MP_STDLIB_H
#define XC_MP_STDLIB_H
#include <stddef.h>
void *malloc(size_t); void *realloc(void *,size_t); void free(void *); _Noreturn void abort(void);
#endif
