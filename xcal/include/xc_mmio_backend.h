/* SPDX-License-Identifier: MIT */
#ifndef XC_MMIO_BACKEND_H
#define XC_MMIO_BACKEND_H
#include "xc_acc.h"
/* Build-only adapter for the private, non-overlapping reduction lifetimes in
 * xc_sparse.c. It does not replace the public stateful software accumulator:
 * callers can still hold several independent xc_acc objects in software.
 * Select this header only for xc_sparse.c, never for src/xc_acc.c.
 */
void xc_mmio_acc_clear(xc_acc *unused);
int xc_mmio_acc_product_bits(xc_acc *unused,uint64_t a,uint64_t b);
uint64_t xc_mmio_acc_round_bits(xc_acc *unused,enum xc_round mode);
#define xc_acc_clear xc_mmio_acc_clear
#define xc_acc_product_bits xc_mmio_acc_product_bits
#define xc_acc_round_bits xc_mmio_acc_round_bits
#endif
