// SPDX-License-Identifier: MIT
package mycpu.csrtrap

import chisel3._
import chisel3.util._
import mycpu.common.Trap
class InterruptLines extends Bundle {
  val msip = Input(Bool())
  val mtip = Input(Bool())
  val meip = Input(Bool())
  val time = Input(UInt(64.W))
}

class RaisedException extends Bundle {
  val cause = UInt(5.W)
  val tval  = UInt(32.W)
}

object RaisedException {

  /** The exception with code `cause` and `mtval` value `tval`. */
  def apply(cause: UInt, tval: UInt): RaisedException = {
    val e = Wire(new RaisedException)
    e.cause := cause
    e.tval  := tval
    e
  }
}

class ExceptionCauses extends Bundle {
  val pc                = UInt(32.W)
  val inst              = UInt(32.W)
  val fetch_fault       = Bool()
  val illegal           = Bool()
  val ecall             = Bool()
  val ebreak            = Bool()
  val target_misaligned = Bool()
  val target            = UInt(32.W)
  val misaligned        = Bool()
  val fault             = Bool()
  val store             = Bool()
  val addr              = UInt(32.W)
}

object TrapLogic {

  /** The exception that an instruction with the causes `c` raises, if any. The T3 core and the T4
    * pipeline (which collects the causes of its stages in its commit stage) both use it.
    */
  def exception(c: ExceptionCauses): Valid[RaisedException] = {
    val exception = Wire(Valid(new RaisedException))
    val choices   = Seq(
      c.fetch_fault       -> RaisedException(Trap.InstAccessFault.U, c.pc),
      c.illegal           -> RaisedException(Trap.Illegal.U, c.inst),
      c.ebreak            -> RaisedException(Trap.Breakpoint.U, c.pc),
      c.ecall             -> RaisedException(Trap.EcallM.U, 0.U),
      c.target_misaligned -> RaisedException(Trap.InstMisaligned.U, c.target),
      c.misaligned        -> RaisedException(Mux(c.store, Trap.StoreMisaligned.U, Trap.LoadMisaligned.U), c.addr),
      c.fault             -> RaisedException(Mux(c.store, Trap.StoreAccess.U, Trap.LoadAccessFault.U), c.addr)
    )
    exception.valid := choices.map(_._1).reduce(_ || _)
    exception.bits  := PriorityMux(choices :+ (true.B -> RaisedException(0.U, 0.U)))
    exception
  }
}
