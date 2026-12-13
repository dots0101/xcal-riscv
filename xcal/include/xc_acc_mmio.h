/* SPDX-License-Identifier: MIT */
#ifndef XC_ACC_MMIO_H
#define XC_ACC_MMIO_H
#include <stdint.h>
#include <stddef.h>
#ifndef XCAL_MMIO_BASE
#define XCAL_MMIO_BASE UINT32_C(0x60000000)
#endif
/* Device writes complete only after the requested operation. A platform with
 * posted writes must supply an MMIO barrier/readback in its access layer. */
typedef struct {
    volatile uint32_t *registers;
} xc_acc_mmio;
static inline xc_acc_mmio xc_mmio_device(void) {
    return (xc_acc_mmio){(volatile uint32_t *)(uintptr_t)XCAL_MMIO_BASE};
}
/* Like the CUSTOM-1 API, this consumes the peripheral's complete context.
 * The caller must serialize other users (including interrupt handlers).
 * n=0 accepts null inputs; arbitrary positive/negative/zero strides work. */
double xc_dot64_mmio(const double *x, ptrdiff_t sx, const double *y, ptrdiff_t sy, size_t n,
                     unsigned *flags);
static inline void xc_mmio_command(xc_acc_mmio d, unsigned command) {
    d.registers[0] = command;
#ifdef __riscv
    __asm__ volatile("fence iorw,iorw" ::: "memory");
#endif
    /* AXI B is withheld until the command completes. With the required device
     * mapping and I/O fence, polling busy here only repeats that handshake. */
}
static inline void xc_mmio_clear(xc_acc_mmio d) { xc_mmio_command(d, 0); }
static inline uint32_t xc_mmio_imac(xc_acc_mmio d, uint32_t a, uint32_t b, uint32_t c, int start) {
    d.registers[2] = a;
    d.registers[4] = b;
    d.registers[11] = c;
    xc_mmio_command(d, start ? 6 : 5);
    return d.registers[6];
}
static inline void xc_mmio_product(xc_acc_mmio d, uint64_t a, uint64_t b) {
    d.registers[2] = (uint32_t)a;
    d.registers[3] = (uint32_t)(a >> 32);
    d.registers[4] = (uint32_t)b;
    d.registers[5] = (uint32_t)(b >> 32);
    xc_mmio_command(d, 1);
}
static inline uint64_t xc_mmio_round(xc_acc_mmio d, unsigned mode, unsigned *flags) {
    xc_mmio_command(d, 2 | (mode << 4));
    if (flags)
        *flags = d.registers[8];
    return (uint64_t)d.registers[7] << 32 | d.registers[6];
}
#endif
