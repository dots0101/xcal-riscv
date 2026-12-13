// SPDX-License-Identifier: MIT
package mycpu.common

import chisel3._
import chisel3.util._
class TrapRetire extends Bundle {
  val pc      = UInt(32.W)
  val inst    = UInt(32.W)
  val nextPc  = UInt(32.W)
  val rd      = UInt(5.W)
  val rdValue = UInt(32.W)
  val mem     = Valid(new Bundle {
    val addr  = UInt(32.W)
    val write = Bool()
    val bytes = UInt(3.W)
    val data  = UInt(32.W)
  })
  val halt  = riscv.HaltCause()
  val trap  = Bool()
  val cause = UInt(32.W)
  val tval  = UInt(32.W)
  val csr   = Valid(new Bundle {
    val addr  = UInt(12.W)
    val wdata = UInt(32.W)
  })
  val mip = UInt(32.W)
}

object MemMap { val ramBase: Long = 0x80000000L }
