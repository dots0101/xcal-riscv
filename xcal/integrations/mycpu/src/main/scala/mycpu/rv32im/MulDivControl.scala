// SPDX-License-Identifier: MIT
package mycpu.rv32im

import chisel3._
class MulDivControl extends Bundle {
  val rd_source = ResultSource()
  val div       = Bool() // the instruction needs the divider
  val mul_op    = MulOp()
  val div_op    = DivOp()
}
