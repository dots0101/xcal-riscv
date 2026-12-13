// SPDX-License-Identifier: MIT
package mycpu.pipeline

import chisel3._
import chisel3.simulator.scalatest.ChiselSim
import org.scalatest.flatspec.AnyFlatSpec
import scala.collection.mutable

/** Checks the architectural boundary: R4 forwarding, load-use, aliases, x0,
  * canceled commands and exact floating-point cancellation on the real T4.
  */
class XaccSpec extends AnyFlatSpec with ChiselSim {
  private val mask = BigInt("ffffffff", 16)

  private class Program {
    val words = mutable.ArrayBuffer.empty[Long]
    val expected = mutable.Map.empty[Long, (Int, BigInt)]
    val regs = Array.fill[BigInt](32)(0)
    var carry = BigInt(0)
    def emit(word: Long): Long = {
      val pc = words.size.toLong * 4
      words += word & 0xffffffffL
      pc
    }
    def result(word: Long, rd: Int, value: BigInt): Unit = {
      val pc = emit(word)
      expected(pc) = (rd, if (rd == 0) BigInt(0) else value & mask)
      if (rd != 0) regs(rd) = value & mask
    }
    def li(rd: Int, value: BigInt): Unit = {
      val v = (value & mask).toLong
      emit(((v + 0x800) & 0xfffff000L) | (rd << 7) | 0x37)
      result(((v & 0xfffL) << 20) | (rd << 15) | (rd << 7) | 0x13, rd, value)
    }
    def custom(op: Int, rd: Int, a: Int, b: Int, c: Int = 0, value: BigInt = 0,
        start: Boolean = false): Unit = {
      result((c.toLong << 27) | (if (start) 1L << 25 else 0L) |
        (b << 20) | (a << 15) | (op << 12) | (rd << 7) | 0x2b,
        rd, value)
      if (op == 0) carry = 0
    }
    def imac(rd: Int, a: Int, b: Int, c: Int, start: Boolean = false): Unit = {
      val value = regs(a) * regs(b) + regs(c) + (if (start) BigInt(0) else carry)
      custom(7, rd, a, b, c, value, start)
      carry = value >> 32
    }
    def product(a: Double, b: Double): Unit = {
      val aa = java.lang.Double.doubleToRawLongBits(a)
      val bb = java.lang.Double.doubleToRawLongBits(b)
      li(5, BigInt(aa & 0xffffffffL)); li(6, BigInt(aa >>> 32))
      custom(1, 0, 5, 6)
      li(5, BigInt(bb & 0xffffffffL)); li(6, BigInt(bb >>> 32))
      custom(2, 0, 5, 6)
    }
  }

  private def program(): Program = {
    val p = new Program
    import p._
    custom(0, 0, 0, 0)
    li(8, 139)
    li(9, 0x2000)
    val random = new scala.util.Random(0x58414343L)
    for (i <- 0 until 48) {
      li(5, if (i < 2) mask else BigInt(random.nextLong() & 0xffffffffL))
      li(6, if (i < 2) mask else BigInt(random.nextLong() & 0xffffffffL))
      // rs3 arrives from a load, then from the immediately preceding IMAC.
      result((9 << 15) | (2 << 12) | (7 << 7) | 3, 7, mask)
      imac(7, 5, 6, 7, start = i % 2 == 0)
      imac(Seq(0, 5, 6, 7)(i % 4), 5, 6, 7)
      custom(5, 11, 8, 0, value = carry)
      // A taken branch must cancel clear without touching integer carry.
      emit(0x00000463L)
      emit(0x0000002bL)
      custom(5, 12, 8, 0, value = carry)
      result((1 << 20) | (12 << 15) | (13 << 7) | 0x13, 13, carry + 1)
    }
    custom(0, 0, 0, 0)
    product(math.pow(2, 53), 1)
    product(1, 1)
    product(-math.pow(2, 53), 1)
    custom(3, 14, 0, 0, value = 0)
    custom(4, 15, 0, 0, value = BigInt("3ff00000", 16))
    // Integer carry and exact floating-point context coexist.
    li(5, mask); li(6, mask); li(7, mask)
    imac(7, 5, 6, 7, start = true)
    custom(4, 16, 0, 0, value = BigInt("3ff00000", 16))
    emit(0x00100073L) // EBREAK ends the run with an architectural trap.
    p
  }

  for (variant <- Variant.all)
    s"XACC on $variant T4" should "preserve operands and exact state across stalls and redirects" in {
      val p = program()
      simulate(new CPU(resetPc = 0, config = PipelineConfig(variant), enableXacc = true)) { c =>
        c.io.irq.msip.poke(false.B); c.io.irq.mtip.poke(false.B)
        c.io.irq.meip.poke(false.B); c.io.irq.time.poke(0.U)
        c.io.imem.req.ready.poke(false.B); c.io.dmem.req.ready.poke(false.B)
        c.io.imem.resp.valid.poke(false.B); c.io.dmem.resp.valid.poke(false.B)
        c.io.imem.resp.bits.error.poke(false.B); c.io.dmem.resp.bits.error.poke(false.B)
        c.io.imem.resp.bits.rdata.poke(0.U); c.io.dmem.resp.bits.rdata.poke(0.U)
        c.reset.poke(true.B); c.clock.step(2); c.reset.poke(false.B)
        val iq = mutable.Queue.empty[(Int, Long)]
        val dq = mutable.Queue.empty[(Int, BigInt)]
        var stopped = false
        var cycle = 0
        var checked = 0
        while (!stopped && cycle < 30000) {
          c.io.imem.resp.valid.poke(false.B); c.io.dmem.resp.valid.poke(false.B)
          val ready = cycle % 5 != 4
          c.io.imem.req.ready.poke(ready.B); c.io.dmem.req.ready.poke(ready.B)
          if (ready && c.io.imem.req.valid.peek().litToBoolean) {
            val addr = c.io.imem.req.bits.addr.peek().litValue.toLong
            val word = if (addr / 4 < p.words.size) p.words((addr / 4).toInt) else 0L
            iq.enqueue((cycle + 2, word))
          }
          if (ready && c.io.dmem.req.valid.peek().litToBoolean) {
            assert(c.io.dmem.req.bits.addr.peek().litValue == 0x2000)
            assert(c.io.dmem.req.bits.wstrb.peek().litValue == 0)
            dq.enqueue((cycle + 3, mask))
          }
          if (iq.headOption.exists(_._1 <= cycle)) {
            c.io.imem.resp.valid.poke(true.B)
            c.io.imem.resp.bits.rdata.poke(iq.dequeue()._2.U)
          }
          if (dq.headOption.exists(_._1 <= cycle)) {
            c.io.dmem.resp.valid.poke(true.B)
            c.io.dmem.resp.bits.rdata.poke(dq.dequeue()._2.U)
          }
          if (c.io.retire.valid.peek().litToBoolean) {
            val r = c.io.retire.bits
            val pc = r.pc.peek().litValue.toLong
            if (r.trap.peek().litToBoolean) {
              assert(pc == (p.words.size - 1) * 4L, s"unexpected trap at $pc")
              r.cause.expect(3.U)
              stopped = true
            } else {
              p.expected.remove(pc).foreach { case (rd, value) =>
                withClue(s"pc=$pc cycle=$cycle: ") {
                  r.rd.expect(rd.U); r.rdValue.expect(value.U)
                }
                checked += 1
              }
            }
          }
          c.clock.step()
          cycle += 1
        }
        assert(stopped && p.expected.isEmpty, s"$checked checks in $cycle cycles; ${p.expected.size} missing")
      }
    }
}
