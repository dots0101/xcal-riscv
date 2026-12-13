// SPDX-License-Identifier: MIT
package mycpu.common

object Csr {
  val Mvendorid     = 0xf11
  val Marchid       = 0xf12
  val Mimpid        = 0xf13
  val Mhartid       = 0xf14
  val Mconfigptr    = 0xf15
  val Mstatus       = 0x300
  val Misa          = 0x301
  val Mie           = 0x304
  val Mtvec         = 0x305
  val Mstatush      = 0x310
  val Mcountinhibit = 0x320
  val Mscratch      = 0x340
  val Mepc          = 0x341
  val Mcause        = 0x342
  val Mtval         = 0x343
  val Mip           = 0x344
  val Mcycle        = 0xb00
  val Minstret      = 0xb02
  val Mcycleh       = 0xb80
  val Minstreth     = 0xb82
  val Cycle         = 0xc00
  val Time          = 0xc01
  val Instret       = 0xc02
  val Cycleh        = 0xc80
  val Timeh         = 0xc81
  val Instreth      = 0xc82

  /** `mhpmcounter<n>` (3 to 31), its high half, and `mhpmevent<n>`. */
  def mhpmcounter(n: Int): Int  = 0xb00 + n
  def mhpmcounterh(n: Int): Int = 0xb80 + n
  def mhpmevent(n: Int): Int    = 0x320 + n

  /** name -> address, for every CSR above and the hpm counters and events. */
  val byName: Map[String, Int] = Map(
    "mvendorid"     -> Mvendorid,
    "marchid"       -> Marchid,
    "mimpid"        -> Mimpid,
    "mhartid"       -> Mhartid,
    "mconfigptr"    -> Mconfigptr,
    "mstatus"       -> Mstatus,
    "misa"          -> Misa,
    "mie"           -> Mie,
    "mtvec"         -> Mtvec,
    "mstatush"      -> Mstatush,
    "mcountinhibit" -> Mcountinhibit,
    "mscratch"      -> Mscratch,
    "mepc"          -> Mepc,
    "mcause"        -> Mcause,
    "mtval"         -> Mtval,
    "mip"           -> Mip,
    "mcycle"        -> Mcycle,
    "minstret"      -> Minstret,
    "mcycleh"       -> Mcycleh,
    "minstreth"     -> Minstreth,
    "cycle"         -> Cycle,
    "time"          -> Time,
    "instret"       -> Instret,
    "cycleh"        -> Cycleh,
    "timeh"         -> Timeh,
    "instreth"      -> Instreth
  ) ++ (3 to 31).flatMap { n =>
    Seq(
      s"mhpmcounter$n"    -> mhpmcounter(n),
      s"mhpmcounter${n}h" -> mhpmcounterh(n),
      s"mhpmevent$n"      -> mhpmevent(n),
      s"hpmcounter$n"     -> (0xc00 + n),
      s"hpmcounter${n}h"  -> (0xc80 + n)
    )
  }

  /** address -> name. */
  val names: Map[Int, String] = byName.map(_.swap)

  /** The name of CSR `addr`, or its address in hex. */
  def name(addr: Int): String = names.getOrElse(addr, f"0x$addr%03x")
}
