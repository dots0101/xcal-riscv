// SPDX-License-Identifier: Apache-2.0
package riscv

import chisel3._
object HaltCause extends ChiselEnum {
  val Running, Ecall, Ebreak, Illegal, Misaligned, BadAddress = Value
}
