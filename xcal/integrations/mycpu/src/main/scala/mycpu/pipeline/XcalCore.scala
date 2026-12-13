// SPDX-License-Identifier: MIT
package mycpu.pipeline

import circt.stage.ChiselStage
import java.nio.file.{Files, Paths}

/** Same T4 datapath for software and native XACC benchmarks, with external memory. */
class XcalCore(enabled: Boolean) extends CPU(resetPc = 0x10000L, enableXacc = enabled) {
  override def desiredName: String = "XcalCore"
}

object EmitXcal extends App {
  require(args.length == 2, "EmitXcal <directory> <software|xacc>")
  require(Set("software", "xacc").contains(args(1)))
  val dir = Paths.get(args(0))
  Files.createDirectories(dir)
  val source = ChiselStage.emitSystemVerilog(
    new XcalCore(args(1) == "xacc"),
    Array.empty,
    Array("-disable-all-randomization", "-strip-debug-info", "-default-layer-specialization=enable")
  )
  Files.writeString(dir.resolve("XcalCore.sv"), source)
}
