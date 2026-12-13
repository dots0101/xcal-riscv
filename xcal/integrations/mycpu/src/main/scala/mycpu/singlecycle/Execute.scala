// SPDX-License-Identifier: MIT
// MyCPU is freely redistributable under the MIT License. See the file
// "LICENSE" for information on usage and redistribution of this file.

package mycpu.singlecycle

import chisel3._
import chisel3.util._
import riscv.{ASel, AluOp, BSel}

/** Execute: the ALU and the control-transfer decision.
  *
  * The shared ALU computes arithmetic results; `riscv.BranchUnit` compares branch operands. The bootcamp decode table makes the ALU compute the result of an
  * arithmetic instruction, the address of a load or store, and the sum that the target of a
  * branch or jump is made from, so one adder serves all of them.
  *
  *   - `redirect`: valid when the instruction transfers control (a taken branch or a jump) to a
  *     target that is an instruction address, with that address, which may be pc + 4. A transfer
  *     to a misaligned target raises `target_misaligned` instead.
  *   - `target_misaligned`: the instruction raises the ISA's instruction-address-misaligned
  *     exception (there is no C extension). This core halts on it; from T3 on it is a trap.
  *
  * `mutant` injects a known bug for the negative checks (VER-04), one of [[Execute.mutants]]:
  *   - `sra`: an arithmetic right shift is carried out as a logical one;
  *   - `unsigned-cmp`: `slt`, `slti`, `blt` and `bge` compare as their unsigned forms do.
  *
  * It is `None` in every real build.
  */
class Execute(mutant: Option[String] = None) extends Module {
  require(mutant.forall(Execute.mutants.contains), s"unknown mutant ${mutant.getOrElse("")}")
  val io = IO(new Bundle {
    val pc                = Input(UInt(32.W))
    val decoded           = Input(new DecodedInst)
    val rs1_data          = Input(UInt(32.W))
    val rs2_data          = Input(UInt(32.W))
    val alu_result        = Output(UInt(32.W))
    val redirect          = Output(Valid(UInt(32.W)))
    val target_misaligned = Output(Bool())
  })
  val d = io.decoded

  val alu = Module(new riscv.Alu)
  alu.io.op := (mutant match {
    case Some("sra")          => Mux(d.alu_op === AluOp.Sra, AluOp.Srl, d.alu_op)
    case Some("unsigned-cmp") => Mux(d.alu_op === AluOp.Slt, AluOp.Sltu, d.alu_op)
    case _                    => d.alu_op
  })
  alu.io.a      := MuxLookup(d.op_a_sel, io.rs1_data)(Seq(ASel.Pc -> io.pc, ASel.Zero -> 0.U))
  alu.io.b      := Mux(d.op_b_sel === BSel.Imm, d.imm, io.rs2_data)
  io.alu_result := alu.io.out

  // the comparator decides a conditional branch from the two source registers, while the ALU is
  // busy with the sum
  val branch_unit = Module(new riscv.BranchUnit)
  // branch_funct3 is d.funct3, which `unsigned-cmp` changes (blt, bge: 100, 101 -> bltu, bgeu: bit 1 set)
  val branch_funct3 = if (mutant.contains("unsigned-cmp")) d.funct3 | Cat(d.funct3(2), 0.U(1.W)) else d.funct3
  branch_unit.io.funct3 := branch_funct3
  branch_unit.io.a      := io.rs1_data
  branch_unit.io.b      := io.rs2_data
  val transfers = Wire(Bool()) // the ISA says control goes to the target, if the target allows it

  transfers := d.jal || d.jalr || (d.branch && branch_unit.io.taken)
  val target = Mux(d.jalr, alu.io.out & "hfffffffe".U, alu.io.out)
  // Every control-transfer target uses ADD. Its alignment depends on two
  // low sum bits only, not the full ALU result mux or the 32-bit comparison.
  val lowTarget = alu.io.a(1, 0) + alu.io.b(1, 0)
  io.target_misaligned := transfers && (lowTarget(1) || (!d.jalr && lowTarget(0)))
  io.redirect.valid    := transfers && !io.target_misaligned
  io.redirect.bits     := target
}

object Execute {

  /** The bugs `mutant` can inject (VER-04). */
  val mutants: Set[String] = Set("sra", "unsigned-cmp")
}
