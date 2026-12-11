/* SPDX-License-Identifier: MIT */
/* Freestanding compiler support; compile with -ffreestanding -fno-builtin. */
#include <stddef.h>
void *memset(void *destination, int value, size_t count) {
    unsigned char *p = destination;
    for (size_t i = 0; i < count; ++i)
        p[i] = (unsigned char)value;
    return destination;
}
void *memcpy(void *destination, const void *source, size_t count) {
    unsigned char *p = destination;
    const unsigned char *q = source;
    for (size_t i = 0; i < count; ++i)
        p[i] = q[i];
    return destination;
}
