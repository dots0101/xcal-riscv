/* SPDX-License-Identifier: MIT */
.section .text.start,"ax",@progbits
.globl _start
_start:
  .option push
  .option norelax
  la gp, __global_pointer$
  .option pop
  lw a0, 0(sp)
  addi a1, sp, 4
  call main
  call exit
1: j 1b
