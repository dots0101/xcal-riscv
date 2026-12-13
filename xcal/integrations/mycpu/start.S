/* SPDX-License-Identifier: MIT */
/* The runtime uses T4's machine CSRs even when the numerical library is
 * compiled for the common RV32IM subset. */
.option arch, +zicsr
.section .text.start,"ax",@progbits
.globl _start
.type _start,@function
_start:
    .option push
    .option norelax
    la gp, __global_pointer$
    .option pop
    la sp, __stack_top
    la t0, .Ltrap
    csrw mtvec, t0
    lw a0, 0(sp)
    addi a1, sp, 4
    call main
    call exit
.Lstop:
    j .Lstop
.size _start,.-_start

/* Machine-mode ECALL bridge. The target handles the trap and MRET itself.
 * The device exposes console/files/exit only; all numerical work stays in T4.
 * Save the scratch registers: ECALL's ABI changes only a0.
 */
.balign 4
.Ltrap:
    addi sp, sp, -16
    sw t0, 0(sp)
    sw t1, 4(sp)
    csrr t0, mcause
    li t1, 11
    bne t0, t1, .Lfault
    li t0, 0x10002000
    sw a0, 0(t0)
    sw a1, 4(t0)
    sw a2, 8(t0)
    sw a7, 12(t0)
    lw a0, 0(t0)
    csrr t0, mepc
    addi t0, t0, 4
    csrw mepc, t0
    lw t0, 0(sp)
    lw t1, 4(sp)
    addi sp, sp, 16
    mret
.Lfault:
    li t1, 0x10002000
    sw t0, 16(t1)
    csrr t0, mepc
    sw t0, 20(t1)
    csrr t0, mtval
    sw t0, 24(t1)
    j .Lstop
