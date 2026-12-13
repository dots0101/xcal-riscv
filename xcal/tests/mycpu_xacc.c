/* SPDX-License-Identifier: MIT */
#include "xc_acc.h"
#include <stdint.h>
#include <stdio.h>

static volatile unsigned interrupts, illegal, failed;
static volatile uint32_t *const interrupt_device = (volatile uint32_t *)0x1000201c;

/* GCC preserves every integer register used here and emits MRET. The XACC
 * context is explicitly saved because an interrupt handler can use it too. */
static void __attribute__((interrupt("machine"), aligned(4))) handler(void) {
    uint32_t cause, pc, value;
    __asm__ volatile("csrr %0,mcause" : "=r"(cause));
    if (cause == 0x8000000b) {
        uint32_t context[XC_ACC_STATE_WORDS];
        *interrupt_device = 0;
        xc_acc_hw_save(context);
        xc_acc_hw_clear();
        if (xc_acc_hw_imac_start(UINT32_MAX, UINT32_MAX, UINT32_MAX) != 0 ||
            xc_acc_hw_get(XC_ACC_CARRY_INDEX) != UINT32_MAX)
            failed = 1;
        xc_acc_hw_restore(context);
        ++interrupts;
    } else if (cause == 2) {
        __asm__ volatile("csrr %0,mtval" : "=r"(value));
        if (value != 0x0400702b)
            failed = 2;
        __asm__ volatile("csrr %0,mepc" : "=r"(pc));
        __asm__ volatile("csrw mepc,%0" ::"r"(pc + 4));
        ++illegal;
    } else {
        failed = cause | 0x100;
        __asm__ volatile("csrw mie,zero");
    }
}

int main(void) {
    uintptr_t previous;
    __asm__ volatile("csrrw %0,mtvec,%1" : "=r"(previous) : "r"(handler));
    __asm__ volatile("csrw mie,%0; csrsi mstatus,8" ::"r"(0x800));
    xc_acc_hw_clear();
    for (unsigned delay = 1; delay <= 64; ++delay) {
        xc_acc_hw_clear();
        xc_acc_hw_product(xc_double_bits(1.5), xc_double_bits(2.0));
        uint32_t carry = 0;
        *interrupt_device = delay;
        for (unsigned i = 0; i < 32; ++i) {
            uint32_t a = 0xfedcba98u + i, b = 0xabcdef01u - i, c = 0x12345678u + i;
            uint64_t expected = (uint64_t)a * b + c + carry;
            uint32_t result = i ? xc_acc_hw_imac(a, b, c) : xc_acc_hw_imac_start(a, b, c);
            carry = expected >> 32;
            if (result != (uint32_t)expected || xc_acc_hw_get(XC_ACC_CARRY_INDEX) != carry)
                failed = 3;
        }
        __asm__ volatile(".word 0x0400702b"); /* reserved IMAC format */
        if (xc_acc_hw_get(XC_ACC_CARRY_INDEX) != carry || xc_acc_hw_round() != xc_double_bits(3.0))
            failed = 4;
    }
    __asm__ volatile("csrci mstatus,8; csrw mie,zero; csrw mtvec,%0" ::"r"(previous));
    printf("MYCPU_XACC_CONTEXT interrupts=%u illegal=%u failed=%u\n", interrupts, illegal, failed);
    return failed || interrupts != 64 || illegal != 64;
}
