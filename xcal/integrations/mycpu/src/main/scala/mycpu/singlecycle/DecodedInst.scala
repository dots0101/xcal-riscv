// SPDX-License-Identifier: MIT
package mycpu.singlecycle

import chisel3._
import riscv.{ASel, AluOp, BSel}
object RdSource extends ChiselEnum {
  val Alu, Load, Link = Value
}

class DecodedInst extends Bundle {
  val legal     = Bool()
  val rs1       = UInt(5.W)
  val rs2       = UInt(5.W)
  val rd        = UInt(5.W)
  val funct3    = UInt(3.W)
  val imm       = UInt(32.W)
  val alu_op    = AluOp()
  val op_a_sel  = ASel()
  val op_b_sel  = BSel()
  val load      = Bool()
  val store     = Bool()
  val branch    = Bool()
  val jal       = Bool()
  val jalr      = Bool()
  val ecall     = Bool()
  val ebreak    = Bool()
  val rd_write  = Bool() // the instruction writes register `rd` (which may be x0)
  val rd_source = RdSource()
}
