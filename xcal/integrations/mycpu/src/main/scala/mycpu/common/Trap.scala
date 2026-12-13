// SPDX-License-Identifier: MIT
package mycpu.common

object Trap {
  // exception codes (Privileged spec, Table 3.6)
  val InstMisaligned  = 0L
  val InstAccessFault = 1L
  val Illegal         = 2L
  val Breakpoint      = 3L
  val LoadMisaligned  = 4L
  val LoadAccessFault = 5L
  val StoreMisaligned = 6L
  val StoreAccess     = 7L
  val EcallM          = 11L
  // interrupt codes, without bit 31
  val Msi = 3
  val Mti = 7
  val Mei = 11

  /** The codes of the interrupts that exist, in numeric order (T3-03 ranks them; the golden
    * model's ranking is the task's, [[IssMachine.interrupt]]).
    */
  val interrupts: Seq[Int] = Seq(Msi, Mti, Mei)

  /** The `mip` and `mie` bits of the interrupts that exist: MSIP, MTIP and MEIP. */
  val pendingMask: Long = interrupts.map(1L << _).sum

  /** The `mcause` of interrupt `code`. */
  def interruptCause(code: Int): Long = (1L << 31) | code

  /** The exception codes this hart raises (T3-02), as a mask with bit `code` set. */
  val raisedExceptions: Long = Seq(
    InstMisaligned,
    InstAccessFault,
    Illegal,
    Breakpoint,
    LoadMisaligned,
    LoadAccessFault,
    StoreMisaligned,
    StoreAccess,
    EcallM
  ).map(1L << _).sum

  /** The exception codes and the interrupt codes that a CSR write can store in `mcause`, as masks
    * with bit `code` set. `mcause` is WARL (T3-01): a write of any other value leaves it as it
    * was. The two sets are what Sail 0.16 stores for an M-mode-only RV32IM hart (found by
    * experiment, see `3-csr-trap/README.md`), which is more than this hart raises: the exceptions
    * 0 to 9, 11 to 13, 15 and 19, and the interrupts 1, 3, 5, 7, 9 and 11.
    */
  val legalExceptions: Long = 0x8bbffL
  val legalInterrupts: Long = 0xaaaL

  /** Whether a CSR write can store the 32-bit value `cause` in `mcause`. */
  def legalCause(cause: Long): Boolean = {
    val code = cause & 0x7fffffffL
    code < 32 && ((if ((cause >> 31 & 1) != 0) legalInterrupts else legalExceptions) >> code & 1) != 0
  }
}

object Counters {

  /** The programmable counters: `mhpmcounter3` to `mhpmcounter10`. */
  val firstHpm     = 3
  val programmable = 8

  /** Whether counter `n` is one of them (the others from 3 to 31 are hardwired 0). */
  def isHpm(n: Int): Boolean = n >= firstHpm && n < firstHpm + programmable

  /** The width of `mhpmevent3..10`: an event ID of 4 bits. */
  val eventBits = 4

  /** The bits of `mcountinhibit` that exist: CY, IR and HPM3 to HPM10 (bit 1 is hardwired 0). */
  val inhibitMask: Long = 0x7fdL
}
