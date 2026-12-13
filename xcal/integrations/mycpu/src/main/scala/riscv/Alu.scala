package riscv

import chisel3._
import chisel3.util._

/** The ALU: `out` is `a op b`. Shifts use the low log2(width) bits of `b`; `Slt` and `Sltu` give 1
  * or 0 (signed and unsigned comparison).
  */
class Alu(width: Int = 32) extends Module {
  val io = IO(new Bundle {
    val op  = Input(AluOp())
    val a   = Input(UInt(width.W))
    val b   = Input(UInt(width.W))
    val out = Output(UInt(width.W))
  })

  val shift = io.b(log2Ceil(width) - 1, 0)
  io.out := MuxLookup(io.op, 0.U)(
    Seq(
      AluOp.Add  -> (io.a + io.b),
      AluOp.Sub  -> (io.a - io.b),
      AluOp.Sll  -> (io.a << shift),
      AluOp.Srl  -> (io.a >> shift),
      AluOp.Sra  -> (io.a.asSInt >> shift).asUInt,
      AluOp.Slt  -> (io.a.asSInt < io.b.asSInt).asUInt,
      AluOp.Sltu -> (io.a < io.b).asUInt,
      AluOp.Xor  -> (io.a ^ io.b),
      AluOp.Or   -> (io.a | io.b),
      AluOp.And  -> (io.a & io.b)
    )
  )
}
