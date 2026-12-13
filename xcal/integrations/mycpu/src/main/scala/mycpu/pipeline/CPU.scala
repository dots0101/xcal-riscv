// SPDX-License-Identifier: MIT
// MyCPU is freely redistributable under the MIT License. See the file
// "LICENSE" for information on usage and redistribution of this file.

package mycpu.pipeline

import chisel3._
import chisel3.util._
import mycpu.common.{MemMap, TrapRetire}
import mycpu.csrtrap.{
  CsrFile,
  CsrOp,
  CycleStatus,
  ExceptionCauses,
  HpmClassifier,
  HpmEvents,
  InstructionDecode,
  InterruptLines,
  SystemControl
}
import mycpu.rv32im.{Decode, Execute, MulDivControl, ResultSource}
import mycpu.singlecycle.{DecodedInst, MemoryAccess, RdSource, WriteBack}
import riscv.{ASel, AluOp, BSel, HaltCause}

/** What ID hands to EX: the decoded instruction, the operands read in ID, whether the fetch
  * failed, and for the `EarlyBranch` variant the outcome of a branch or jump resolved in ID.
  */
class IdEx extends Bundle {
  val pc          = UInt(32.W)
  val inst        = UInt(32.W)
  val d           = new DecodedInst
  val m           = new MulDivControl
  val sys         = new SystemControl
  val serializing = Bool()
  val xacc        = Bool()
  val fault       = Bool()
  val rs1_data    = UInt(32.W)
  val rs2_data    = UInt(32.W)
  val rs3_data    = UInt(32.W)
  // resolved in ID (EarlyBranch only)
  val taken      = Bool()
  val target     = UInt(32.W)
  val misaligned = Bool()
}

/** What EX hands to MEM: the instruction, what EX computed for `rd` (`result`), the address and
  * data of an access, the CSR operand, a branch's outcome, and the causes of an
  * exception found so far.
  */
class ExMem extends Bundle {
  val pc          = UInt(32.W)
  val inst        = UInt(32.W)
  val d           = new DecodedInst
  val sys         = new SystemControl
  val serializing = Bool()
  val xacc        = Bool()
  val forwardable = Bool()
  val fault       = Bool()
  val result      = UInt(32.W)
  val addr        = UInt(32.W)
  val store_data  = UInt(32.W)
  val rs1_data    = UInt(32.W)
  val rs3_data    = UInt(32.W)
  val taken       = Bool()
  val target      = UInt(32.W) // of a jump or branch, also a misaligned one
  val misaligned  = Bool()     // the target of a jump or taken branch is misaligned
}

/** Five-stage RV32IM machine-mode pipeline: IF, ID, EX, MEM and WB.
  *
  * MEM commits in program order. Loads, stores, CSR updates and XACC context
  * changes issue only from this oldest instruction. WB writes the committed
  * result to the register file and supplies forwarding.
  *
  * Instruction and data memory use decoupled requests with ordered responses
  * of arbitrary latency. A data request cannot be canceled after presentation;
  * its instruction finishes before a pending interrupt is taken. Otherwise
  * interrupts select the oldest uncommitted PC, and traps discard all younger
  * work, including a division in progress.
  *
  * CSR instructions, MRET, WFI and FENCE.I serialize the pipeline. FENCE.I
  * waits for older stores, discards prefetched words and restarts at PC+4.
  * Every cycle is attributed to retirement or one mutually exclusive stall
  * event, allowing application cycle counts to be explained from the core.
  *
  * @param resetPc first instruction address
  * @param config forwarding/branch variant, divider latency and fetch depth
  * @param csrFile CSR module factory, also used by fault-injection tests
  * @param flushUnit redirect module factory, also used by fault-injection tests
  * @param enableXacc enable the native exact-reduction and integer-carry unit
  */
class CPU(
    resetPc: Long = MemMap.ramBase,
    config: PipelineConfig = PipelineConfig(),
    csrFile: () => CsrFile = () => new CsrFile(),
    flushUnit: () => riscv.PipelineFlush = () => new riscv.PipelineFlush,
    enableXacc: Boolean = false
) extends Module {
  val io = IO(new Bundle {
    val imem   = new riscv.MemPort
    val dmem   = new riscv.MemPort
    val irq    = new InterruptLines
    val retire = Output(Valid(new TrapRetire))
    val halted = Output(Bool())
  })

  val variant = config.variant
  val early   = variant == Variant.EarlyBranch // branches resolve in ID
  val active  = !reset.asBool

  val fetch      = Module(new Fetch(resetPc, config.fetchDepth))
  val decode     = Module(new InstructionDecode)
  val regs       = Module(new riscv.RegFile)
  val hazard     = Module(new HazardUnit(variant))
  val flush      = Module(flushUnit())
  val execute    = Module(new Execute(config.divLatency, config.executeMutant))
  val memory     = Module(new MemoryAccess)
  val write_back = Module(new WriteBack)
  val csr        = Module(csrFile())
  val classifier = Module(new HpmClassifier)

  fetch.io.imem <> io.imem
  fetch.io.active := active
  csr.io.msip     := io.irq.msip
  csr.io.mtip     := io.irq.mtip
  csr.io.meip     := io.irq.meip
  csr.io.time     := io.irq.time

  // Signals of the later stages that the earlier ones need, defined further down.
  val trap           = Wire(Bool())                  // a trap is taken in this cycle (MEM's exception, or an interrupt)
  val take_interrupt = Wire(Bool())                  // the trap is an interrupt, on the oldest uncommitted instruction
  val mret_commit    = Wire(Bool())                  // an mret commits in MEM
  val mem_free       = Wire(Bool())                  // MEM can take an instruction at the end of this cycle
  val mem_fwd        = Wire(Valid(new riscv.Result)) // what EX/MEM can forward: the result of the instruction in MEM
  val wb_fwd         = Wire(Valid(new riscv.Result)) // what MEM/WB forwards: the register WB writes

  /** The operand of register `rs` with the value `value` read for it: the newest result for `rs`
    * of an older instruction in MEM (if `from_mem`) or WB (bootcamp 5.7, `Forward`).
    */
  def forwarded(rs: UInt, value: UInt, from_mem: Valid[riscv.Result]): UInt = {
    val f = Module(new riscv.Forward)
    f.io.rs       := rs
    f.io.regValue := value
    f.io.exMem    := from_mem
    f.io.memWb    := wb_fwd
    f.io.value
  }
  val no_result = Wire(Valid(new riscv.Result))
  no_result := 0.U.asTypeOf(no_result)

  // ======== ID: the head of the fetch unit's queue
  val head                     = fetch.io.deq
  val d                        = WireInit(decode.io.decoded)
  val m                        = WireInit(decode.io.m)
  def isXacc(inst: UInt): Bool = enableXacc.B && inst(6, 0) === "h2b".U
  val id_xacc                  = isXacc(head.bits.inst)
  val id_rs3                   = head.bits.inst(31, 27)
  val uses_rs3                 = id_xacc && head.bits.inst(14, 12) === 7.U
  when(id_xacc) {
    d.legal     := true.B // Operand/encoding checks belong to the commit-stage unit.
    d.rd_write  := true.B
    d.rd_source := RdSource.Alu
    d.alu_op    := AluOp.Add
    d.op_a_sel  := ASel.Rs1
    d.op_b_sel  := BSel.Rs2
    m.rd_source := ResultSource.Alu
    m.div       := false.B
  }
  val sys = decode.io.system
  decode.io.inst := head.bits.inst
  // fence.i: the pattern of T2's Zifencei entry (not a copy of it)
  val fencei      = Decode.zifencei.head.bitPat === head.bits.inst
  val serializing = Wire(Bool()) // the instruction waits for every older one, and every younger one for it

  // which registers the instruction reads; a field it does not use may hold anything
  val alu_kind = d.rd_write && decode.io.m.rd_source === ResultSource.Alu && !sys.csr
  val m_kind   =
    d.rd_write && (decode.io.m.rd_source === ResultSource.Mul || decode.io.m.rd_source === ResultSource.Div)
  val uses_rs1 =
    id_xacc || ((alu_kind || d.load || d.store || d.jalr) && d.op_a_sel === ASel.Rs1) || d.branch || m_kind ||
      (sys.csr && !d.funct3(2))
  val uses_rs2 = id_xacc || (alu_kind && d.op_b_sel === BSel.Rs2) || d.branch || d.store || m_kind

  regs.io.rs1 := d.rs1
  regs.io.rs2 := d.rs2
  // The existing third combinational register-file port supplies R4's rs3.
  // With XACC disabled its address is constant and synthesis removes the port.
  regs.io.dbgAddr := (if (enableXacc) id_rs3 else 0.U)
  // the register file is written in WB and read in ID in the same cycle (write-through)
  val id_from_mem = if (early) mem_fwd else no_result
  val id_rs1      = forwarded(d.rs1, regs.io.rs1Data, id_from_mem)
  val id_rs2      = forwarded(d.rs2, regs.io.rs2Data, id_from_mem)
  val id_rs3_data = if (enableXacc) forwarded(id_rs3, regs.io.dbgData, id_from_mem) else 0.U

  // EarlyBranch: the branch decision and the target in ID, with T1's execute stage
  // (the other variants resolve them in EX: no branch decision in ID)
  val id_branch     = Wire(Valid(UInt(32.W))) // the branch or jump in ID is taken, to `bits`
  val id_misaligned = Wire(Bool())            // its target is misaligned
  if (early) {
    val unit = Module(new mycpu.singlecycle.Execute())
    unit.io.pc       := head.bits.pc
    unit.io.decoded  := d
    unit.io.rs1_data := id_rs1
    unit.io.rs2_data := id_rs2
    id_branch        := unit.io.redirect
    id_misaligned    := unit.io.target_misaligned
    assert(
      !unit.io.redirect.valid || unit.io.redirect.bits(31, 2) === unit.io.alu_result(31, 2),
      "ID's target is its ALU's"
    )
  } else {
    id_branch     := 0.U.asTypeOf(id_branch)
    id_misaligned := false.B
  }

  // ======== the stage registers' current contents
  val id_ex_next  = Wire(new Slot(new IdEx))
  val ex_mem_next = Wire(new Slot(new ExMem))
  val ex_next     = Wire(new Slot(new IdEx)) // what EX holds next: ID's slot, or its own instruction
  val id_issue    = Wire(Bool())             // the instruction in ID leaves for EX at the end of this cycle
  val id_bubble   = Wire(UInt(Stage.eventBits.W))

  val flush_id_ex  = Wire(Bool())
  val flush_ex_mem = Wire(Bool())
  val ex           = Stage(ex_next, true.B, flush_id_ex)
  val mem          = Stage(ex_mem_next, mem_free, flush_ex_mem)
  val e            = ex.bits
  val mm           = mem.bits

  // ======== EX
  val ex_rs1 = if (variant == Variant.Stall) e.rs1_data else forwarded(e.d.rs1, e.rs1_data, mem_fwd)
  val ex_rs2 = if (variant == Variant.Stall) e.rs2_data else forwarded(e.d.rs2, e.rs2_data, mem_fwd)

  val ex_rs3 =
    if (!enableXacc) 0.U
    else if (variant == Variant.Stall) e.rs3_data
    else forwarded(e.inst(31, 27), e.rs3_data, mem_fwd)

  // The divider answers once, for one cycle; EX keeps the answer (`div_value`) while it cannot
  // leave yet (an older access waits in MEM), so the division is not started a second time.
  val div_held  = RegInit(false.B)
  val div_value = Reg(UInt(32.W))

  execute.io.valid    := active && ex.valid && !div_held && !trap && !mret_commit
  execute.io.kill     := trap || mret_commit
  execute.io.pc       := e.pc
  execute.io.decoded  := e.d
  execute.io.m        := e.m
  execute.io.rs1_data := ex_rs1
  execute.io.rs2_data := ex_rs2

  // EarlyBranch: EX decides every branch again, with the operands it has, and must agree with ID
  if (early)
    assert(
      !ex.valid || (execute.io.redirect.valid === e.taken && execute.io.target_misaligned === e.misaligned &&
        (!e.taken || execute.io.redirect.bits === e.target)),
      "EX and ID decide a branch differently"
    )
  val ex_done       = execute.io.done || div_held
  val ex_taken      = if (early) e.taken else execute.io.redirect.valid
  val ex_target     = if (early) e.target else execute.io.redirect.bits
  val ex_misaligned = if (early) e.misaligned else execute.io.target_misaligned
  // EX leaves for MEM at the end of this cycle; a redirect from EX takes effect only then
  val ex_moves    = ex.valid && ex_done && mem_free && !(trap || mret_commit)
  val ex_redirect = if (early) false.B else ex_moves && ex_taken
  val ex_free     = !ex.valid || (ex_done && mem_free)
  // while EX holds its instruction, its operands are kept as forwarded: the instructions they
  // came from move on
  ex_next := id_ex_next
  when(!ex_free) {
    ex_next               := ex
    ex_next.bits.rs1_data := ex_rs1
    ex_next.bits.rs2_data := ex_rs2
    ex_next.bits.rs3_data := ex_rs3
  }
  when(trap || ex_moves) {
    div_held := false.B
  }.elsewhen(ex.valid && e.m.div && execute.io.done && !div_held) {
    div_held  := true.B
    div_value := execute.io.result
  }

  val exm = Wire(new ExMem)
  exm.pc          := e.pc
  exm.inst        := e.inst
  exm.d           := e.d
  exm.sys         := e.sys
  exm.serializing := e.serializing
  exm.xacc        := e.xacc
  // Decode before the MEM register: the forwarding-to-branch path must not
  // repeat opcode and result-kind decoding in front of the execute ALU.
  exm.forwardable := e.d.rd_write && !e.d.load && !e.sys.csr && !e.xacc
  exm.fault       := e.fault
  exm.result      := Mux(e.d.rd_source === RdSource.Link, e.pc + 4.U, Mux(div_held, div_value, execute.io.result))
  exm.addr        := execute.io.alu_result
  exm.store_data  := ex_rs2
  exm.rs1_data    := ex_rs1
  exm.rs3_data    := ex_rs3
  exm.taken       := ex_taken
  exm.target      := ex_target
  exm.misaligned  := ex_misaligned
  // a bubble into MEM: EX's own, or one made while the divider holds EX
  ex_mem_next := Slot(ex.valid && ex_done, exm, Mux(ex.valid, HpmEvents.DividerBusy.U, ex.bubble))

  // ======== MEM: the access, the commit, traps
  val mem_waiting = RegInit(false.B)   // MEM's instruction has decided against an interrupt and waits
  val mem_mip     = RegInit(0.U(32.W)) // mip at that decision
  val req_sent    = RegInit(false.B)   // MEM's request was accepted, and its response has not come

  memory.io.enable     := mem.valid && !take_interrupt && !req_sent
  memory.io.load       := mm.d.load
  memory.io.store      := mm.d.store
  memory.io.funct3     := mm.d.funct3
  memory.io.addr       := mm.addr
  memory.io.store_data := mm.store_data
  memory.io.dmem <> io.dmem
  when(io.dmem.resp.valid)(req_sent := false.B).elsewhen(io.dmem.req.fire)(req_sent := true.B)

  // Only the oldest instruction may change XACC context. Once accepted, its
  // response completes before an interrupt; ordinary redirects never clear it.
  val mem_xacc     = mm.xacc
  val xacc_done    = WireDefault(true.B)
  val xacc_result  = WireDefault(0.U(32.W))
  val xacc_illegal = WireDefault(false.B)
  if (enableXacc) {
    val unit   = Module(new XaccUnit)
    val issued = RegInit(false.B)
    unit.clk        := clock
    unit.reset      := reset.asBool
    unit.flush      := false.B
    unit.req_valid  := active && mem.valid && mem_xacc && !mm.fault && !take_interrupt && !issued
    unit.req_insn   := mm.inst
    unit.req_a      := mm.rs1_data
    unit.req_b      := mm.store_data
    unit.req_c      := mm.rs3_data
    unit.resp_ready := true.B
    when(unit.resp_valid) { issued := false.B }
      .elsewhen(unit.req_valid && unit.req_ready) { issued := true.B }
    xacc_done    := !mem_xacc || mm.fault || unit.resp_valid
    xacc_result  := unit.resp_result
    xacc_illegal := mem_xacc && unit.resp_valid && unit.resp_illegal
  }

  val cmd = csr.io.csr.cmd
  cmd.valid   := mem.valid && mm.sys.csr && !take_interrupt
  cmd.bits.op := suppressEnumCastWarning(
    mm.d.funct3(1, 0).asTypeOf(CsrOp())
  ) // means something only for a CSR instruction
  cmd.bits.imm      := mm.d.funct3(2)
  cmd.bits.addr     := mm.inst(31, 20)
  cmd.bits.rs1      := mm.d.rs1
  cmd.bits.rs1_data := mm.rs1_data

  val mem_pc4 = mm.pc + 4.U
  // where MEM's instruction goes on, if it does not trap
  val mem_next_pc = Mux(mm.taken, mm.target, mem_pc4)

  // the causes of an exception, collected by the stages, ranked by T3's rule
  val causes = Wire(new ExceptionCauses)
  causes.pc                := mm.pc
  causes.inst              := mm.inst
  causes.fetch_fault       := mm.fault
  causes.illegal           := !mm.d.legal || csr.io.csr.illegal || xacc_illegal
  causes.ecall             := mm.d.ecall
  causes.ebreak            := mm.d.ebreak
  causes.target_misaligned := mm.misaligned
  causes.target            := mm.target
  causes.misaligned        := memory.io.misaligned
  causes.fault             := memory.io.fault
  causes.store             := mm.d.store
  causes.addr              := mm.addr
  val exception = mycpu.csrtrap.TrapLogic.exception(causes)

  val wake      = csr.io.irq.wake
  val completes = Wire(Bool()) // MEM's instruction is over in this cycle
  val commit    = Wire(Bool()) // it commits

  // the oldest instruction that has not committed, for an interrupt
  val oldest_pc =
    Mux(mem.valid, mm.pc, Mux(ex.valid, e.pc, Mux(head.valid, head.bits.pc, fetch.io.expected_pc)))

  take_interrupt := active && csr.io.irq.valid && !mem_waiting
  when(trap || completes) {
    mem_waiting := false.B
  }.elsewhen(mem.valid && !mem_waiting) {
    mem_waiting := true.B
    mem_mip     := csr.io.mip
  }

  completes   := mem.valid && memory.io.done && xacc_done && (!mm.sys.wfi || wake)
  trap        := take_interrupt || (completes && exception.valid)
  commit      := completes && !trap
  mem_free    := !mem.valid || completes || trap
  mret_commit := commit && mm.sys.mret

  csr.io.trap.interrupt := take_interrupt
  csr.io.trap.exception := trap && !take_interrupt
  csr.io.trap.cause     := exception.bits.cause
  csr.io.trap.epc       := oldest_pc // MEM's pc whenever MEM's instruction traps
  csr.io.trap.tval      := exception.bits.tval
  csr.io.mret.valid     := mret_commit
  csr.io.retired        := commit

  // T1's write-back: what the instruction writes to rd (a CSR instruction the CSR's old value)
  write_back.io.commit     := commit
  write_back.io.rd_write   := mm.d.rd_write
  write_back.io.rd         := mm.d.rd
  write_back.io.rd_source  := mm.d.rd_source
  write_back.io.alu_result := Mux(mm.sys.csr, csr.io.csr.rdata, Mux(mem_xacc, xacc_result, mm.result))
  write_back.io.load_value := memory.io.load_value
  write_back.io.pc_plus4   := mem_pc4

  // what EX/MEM forwards: a result that EX computed (not a load's or a CSR's, which come in MEM)
  mem_fwd.valid      := mem.valid && mm.forwardable && !config.has("no-forward-mem").B
  mem_fwd.bits.rd    := mm.d.rd
  mem_fwd.bits.value := mm.result

  // ======== WB
  val wb = RegNext(
    {
      val r = Wire(Valid(new riscv.Result))
      r.valid      := write_back.io.reg_wen
      r.bits.rd    := mm.d.rd
      r.bits.value := write_back.io.reg_wdata
      r
    },
    0.U.asTypeOf(Valid(new riscv.Result))
  )
  wb_fwd        := wb
  regs.io.wen   := wb.valid
  regs.io.rd    := wb.bits.rd
  regs.io.wdata := wb.bits.value

  // ======== hazards, serialization, issue (ID)
  def producer(valid: Bool, d: DecodedInst, s: SystemControl, waits: Bool, xacc: Bool): HazardProducer = {
    val p = Wire(new HazardProducer)
    p.valid  := valid
    p.writes := d.rd_write
    p.rd     := d.rd
    p.late   := d.load || s.csr || xacc
    p.waits  := waits
    p
  }
  hazard.io.id.valid    := head.valid
  hazard.io.id.rs1      := d.rs1
  hazard.io.id.rs2      := d.rs2
  hazard.io.id.uses_rs1 := uses_rs1
  hazard.io.id.uses_rs2 := uses_rs2
  hazard.io.id.early    := early.B && (d.branch || d.jalr)
  hazard.io.ex          := producer(ex.valid, e.d, e.sys, false.B, e.xacc)
  hazard.io.mem         := producer(mem.valid, mm.d, mm.sys, !completes, mem_xacc)

  val third_stall = if (enableXacc) {
    def reads(p: HazardProducer): Bool = p.valid && p.writes && p.rd =/= 0.U && id_rs3 === p.rd
    head.valid && uses_rs3 && HazardUnit.blocked(
      variant,
      false.B,
      hazard.io.ex,
      hazard.io.mem,
      reads(hazard.io.ex),
      reads(hazard.io.mem)
    )
  } else false.B
  val data_stall = hazard.io.stall || third_stall

  val serial_wait   = Wire(Bool()) // ID's instruction waits for older ones
  val behind_serial = Wire(Bool()) // ID's instruction waits for an older one that serializes
  serializing   := sys.csr || sys.mret || sys.wfi || fencei
  serial_wait   := serializing && (ex.valid || mem.valid)
  behind_serial := (ex.valid && e.serializing) || (mem.valid && mm.serializing)
  id_issue      := head.valid && ex_free && !data_stall && !serial_wait && !behind_serial && !flush_id_ex
  // a cycle that ID would lose to serialization anyway is not one lost to a data hazard
  id_bubble := Mux(
    !head.valid,
    fetch.io.gap,
    Mux(data_stall && !serial_wait && !behind_serial, HpmEvents.LoadUseStall.U, HpmEvents.Other.U)
  )
  head.ready := id_issue

  val ide = Wire(new IdEx)
  ide.pc          := head.bits.pc
  ide.inst        := head.bits.inst
  ide.d           := d
  ide.m           := m
  ide.sys         := sys
  ide.serializing := serializing
  ide.xacc        := id_xacc
  ide.fault       := head.bits.fault
  ide.rs1_data    := id_rs1
  ide.rs2_data    := id_rs2
  ide.rs3_data    := id_rs3_data
  ide.taken       := id_branch.valid
  ide.target      := id_branch.bits
  ide.misaligned  := id_misaligned
  id_ex_next      := Slot(id_issue, ide, id_bubble)

  // ======== redirects and flushes
  val id_taken  = if (early) id_issue && id_branch.valid else false.B
  val id_fencei = Wire(Bool())     // the redirect of a fence.i
  val id_target = Wire(UInt(32.W)) // where a redirect from ID fetches from
  id_fencei := id_issue && fencei
  id_target := Mux(fencei, head.bits.pc + 4.U, id_branch.bits)
  val halt        = trap || mret_commit // every younger instruction is canceled
  val id_redirect = Wire(Bool())        // ID redirects the fetch unit: a branch resolved there, or a fence.i
  flush.io.redirect       := ex_redirect
  flush.io.halt           := halt
  flush_id_ex             := flush.io.flushIdEx
  flush_ex_mem            := flush.io.flushExMem
  id_redirect             := id_taken || id_fencei
  fetch.io.redirect.valid := flush.io.flushIfId || id_redirect
  fetch.io.redirect.bits  := Mux(
    trap,
    csr.io.trap.handler_pc,
    Mux(mret_commit, csr.io.mret.pc, Mux(ex_redirect, ex_target, id_target))
  )

  // ======== the counters' view of the cycle (T3-04)
  val status = classifier.io.status
  val bubble = mem.bubble
  status              := 0.U.asTypeOf(new CycleStatus)
  status.retired      := commit
  status.trap_taken   := trap
  status.taken_branch := commit && mm.taken
  status.data_wait    := mem.valid && !trap && memory.io.access && !memory.io.done
  // a cycle with a bubble in MEM and no trap counts the bubble's event
  def counted(event: Int): Bool = !mem.valid && !trap && bubble === event.U
  status.divider_busy     := counted(HpmEvents.DividerBusy)
  status.load_use_stall   := counted(HpmEvents.LoadUseStall)
  status.flush_bubble     := counted(HpmEvents.FlushBubble)
  status.instruction_wait := counted(HpmEvents.InstructionWait)
  csr.io.events           := classifier.io.events

  // ======== the retire record: an instruction that commits, or a trap
  val record = Wire(new TrapRetire)
  record                := 0.U.asTypeOf(new TrapRetire)
  record.pc             := oldest_pc
  record.inst           := Mux(take_interrupt, 0.U, mm.inst)
  record.nextPc         := Mux(trap, csr.io.trap.handler_pc, Mux(mm.sys.mret, csr.io.mret.pc, mem_next_pc))
  record.rd             := write_back.io.retire_rd
  record.rdValue        := write_back.io.retire_value
  record.mem.valid      := commit && memory.io.access
  record.mem.bits.addr  := mm.addr
  record.mem.bits.write := mm.d.store
  record.mem.bits.bytes := memory.io.access_bytes
  record.mem.bits.data  := memory.io.access_data
  record.halt           := HaltCause.Running
  record.trap           := trap
  record.cause          := Mux(take_interrupt, csr.io.irq.mcause, exception.bits.cause)
  record.tval           := Mux(take_interrupt, 0.U, exception.bits.tval)
  record.csr.valid      := csr.io.csr.write
  record.csr.bits.addr  := cmd.bits.addr
  record.csr.bits.wdata := csr.io.csr.wdata
  record.mip            := Mux(mem_waiting, mem_mip, csr.io.mip)

  io.retire.valid := commit || trap
  io.retire.bits  := record
  io.halted       := false.B

  // the data port has one request in flight at most, and only MEM's
  val asked = Mux(req_sent, true.B, io.dmem.req.fire) // accepted before, or in this cycle
  when(io.dmem.resp.valid)(assert(asked, "a data response without a request"))
}
