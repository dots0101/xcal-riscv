/* SPDX-License-Identifier: MIT */
/* RV32 ilp32 soft-float ABI helpers backed by the CUSTOM-2 scalar unit.
 * Both inputs arrive in a0:a1 / a2:a3, result returns in a0:a1.
 * Arithmetic helpers leave the sticky hardware flags available to callers.
 * No operand stack or compiler float operation is used in these helpers. */
.section .text
.macro scalar name, kind
.globl \name
.type \name, @function
\name:
 .insn r 0x5b,1,0,x0,a0,a1
 .insn r 0x5b,2,\kind,x0,a2,a3
 .insn r 0x5b,3,0,a0,x0,x0
 .insn r 0x5b,4,0,a1,x0,x0
 ret
.size \name, .-\name
.endm
scalar __adddf3,1
scalar __subdf3,2
scalar __muldf3,3
scalar __divdf3,4
scalar xc_fp_sqrt,5
