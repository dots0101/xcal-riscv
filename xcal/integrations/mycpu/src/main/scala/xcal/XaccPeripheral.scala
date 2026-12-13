// SPDX-License-Identifier: MIT
package xcal

import chisel3._
import mycpu.soc.Axi4LiteIO

/** XACC register transport on the course's AXI4-Lite bundle. */
class XaccExternal(base: BigInt) extends ExtModule(Map("BASE_ADDR" -> new IntParam(base))) {
  override def desiredName: String = "xc_acc_axi"
  val clk                          = IO(Input(Clock()))
  val reset                        = IO(Input(Bool()))
  val s_awaddr                     = IO(Input(UInt(32.W)))
  val s_awvalid                    = IO(Input(Bool()))
  val s_awready                    = IO(Output(Bool()))
  val s_wdata                      = IO(Input(UInt(32.W)))
  val s_wstrb                      = IO(Input(UInt(4.W)))
  val s_wvalid                     = IO(Input(Bool()))
  val s_wready                     = IO(Output(Bool()))
  val s_bresp                      = IO(Output(UInt(2.W)))
  val s_bvalid                     = IO(Output(Bool()))
  val s_bready                     = IO(Input(Bool()))
  val s_araddr                     = IO(Input(UInt(32.W)))
  val s_arvalid                    = IO(Input(Bool()))
  val s_arready                    = IO(Output(Bool()))
  val s_rdata                      = IO(Output(UInt(32.W)))
  val s_rresp                      = IO(Output(UInt(2.W)))
  val s_rvalid                     = IO(Output(Bool()))
  val s_rready                     = IO(Input(Bool()))
  addResource("/xc_acc_axi.sv")
  addResource("/xc_acc_unit.sv")
}

class XaccPeripheral(base: BigInt = BigInt("60000000", 16)) extends Module {
  require(base >= 0 && base < (BigInt(1) << 32) && (base & 63) == 0)
  val io         = IO(Flipped(new Axi4LiteIO))
  private val hw = Module(new XaccExternal(base))
  hw.clk         := clock
  hw.reset       := reset.asBool
  hw.s_awaddr    := io.aw.bits.addr
  hw.s_awvalid   := io.aw.valid
  io.aw.ready    := hw.s_awready
  hw.s_wdata     := io.w.bits.data
  hw.s_wstrb     := io.w.bits.strb
  hw.s_wvalid    := io.w.valid
  io.w.ready     := hw.s_wready
  io.b.bits.resp := hw.s_bresp
  io.b.valid     := hw.s_bvalid
  hw.s_bready    := io.b.ready
  hw.s_araddr    := io.ar.bits.addr
  hw.s_arvalid   := io.ar.valid
  io.ar.ready    := hw.s_arready
  io.r.bits.data := hw.s_rdata
  io.r.bits.resp := hw.s_rresp
  io.r.valid     := hw.s_rvalid
  hw.s_rready    := io.r.ready
}

object Elaborate extends App {
  import circt.stage.ChiselStage
  import java.nio.file.{Files, Paths}
  Files.createDirectories(Paths.get("build"))
  val fir = ChiselStage.emitCHIRRTL(new XaccPeripheral)
  Files.writeString(Paths.get("build", "XaccPeripheral.fir"), fir)
  println("XACC_MYCPU_ELABORATION_PASS")
}
