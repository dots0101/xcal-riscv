// SPDX-License-Identifier: MIT
package mycpu.pipeline

import chisel3._

/** The shared exact binary64 and integer multiply/add/carry execution unit. */
class XaccUnit extends ExtModule {
  override def desiredName: String = "xc_acc_unit"
  val clk                          = IO(Input(Clock()))
  val reset                        = IO(Input(Bool()))
  val flush                        = IO(Input(Bool()))
  val req_valid                    = IO(Input(Bool()))
  val req_ready                    = IO(Output(Bool()))
  val req_insn                     = IO(Input(UInt(32.W)))
  val req_a                        = IO(Input(UInt(32.W)))
  val req_b                        = IO(Input(UInt(32.W)))
  val req_c                        = IO(Input(UInt(32.W)))
  val resp_valid                   = IO(Output(Bool()))
  val resp_ready                   = IO(Input(Bool()))
  val resp_result                  = IO(Output(UInt(32.W)))
  val resp_illegal                 = IO(Output(Bool()))
  addResource("/xc_acc_unit.sv")
}
