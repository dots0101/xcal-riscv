#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Strict, dependency-free RV32IM + Xcal ELF32 interpreter.

Counts are retired instructions and a *defined hypothetical latency model*.
They are neither measured hardware cycles nor wall-clock speedups.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import struct
import sys
from collections import Counter

MASK = 0xffffffff
FORMATS = (8, 16, 24, 30)


def signed(v: int) -> int:
    v &= MASK
    return v - (1 << 32) if v & (1 << 31) else v


def sext(v: int, bits: int) -> int:
    return v - (1 << bits) if v & (1 << (bits - 1)) else v


def round_even(n: int, shift: int) -> int:
    """Exact signed round-to-nearest, ties-to-even; no floating point."""
    q, r = divmod(n, 1 << shift)
    half = 1 << (shift - 1)
    return q + (r > half or (r == half and (q & 1)))


def xcal_value(insn: int, a: int, b: int, c: int) -> int:
    """Independent integer ISA semantics; rejects malformed custom encoding."""
    if insn & 0x7f != 0x0b:
        raise ValueError("not CUSTOM-0")
    op = (insn >> 12) & 7
    frac = FORMATS[(insn >> 25) & 3]
    if op > 5 or (op >= 4 and ((insn >> 25) & 3) != 0) or (op == 3 and ((insn >> 20) & 31 or (insn >> 27) & 31)):
        raise ValueError("illegal Xcal encoding")
    if op == 3:
        return math.isqrt((a & MASK) << frac)
    if op >= 4:
        v=(a & MASK)*(b & MASK)+(c & MASK)
        return (v if op==4 else v>>32)&MASK
    a, b, c = signed(a), signed(b), signed(c)
    if op == 0:
        raw, shift = a * b + (c << frac), frac
    elif op == 1:
        raw, shift = (a - b) * c, frac
    else:
        raw, shift = (a + b) * c, frac + 1
    return min(2147483647, max(-2147483648, round_even(raw, shift))) & MASK


class Trap(RuntimeError):
    """Architectural exception; the faulting instruction does not retire."""
    def __init__(self, reason: str, pc: int, instruction: int | None = None):
        self.reason, self.pc, self.instruction = reason, pc, instruction
        message = f"{reason} at pc=0x{pc:08x}"
        if instruction is not None:
            message += f" instruction=0x{instruction:08x}"
        super().__init__(message)


class RV32:
    def __init__(self, memory_size: int = 16 * 1024 * 1024,
                 stack: int = 0x00800000, output=None):
        if memory_size <= 0 or not 0 <= stack <= memory_size or stack & 15:
            raise ValueError("memory must be positive; stack must be in range and 16-byte aligned")
        self.memory = bytearray(memory_size)
        self.stack = stack
        self.output = output
        self.reset()

    def reset(self):
        self.x = [0] * 32
        self.x[2] = self.stack
        self.pc = 0
        self.retired = 0
        self.executed = 0
        self.serviced_ecalls = 0
        self.model_cycles = 0
        self.histogram = Counter()
        self.custom_count = 0
        self.halted = False
        self.exit_code = None
        self.symbols = {}
        self.stdout = bytearray()
        self.stderr = bytearray()
        self.elf_path = None

    def check_address(self, addr: int, length: int, alignment: int = 1):
        if addr < 0 or length < 0 or addr + length > len(self.memory):
            raise Trap("memory access out of bounds", self.pc)
        if addr % alignment:
            raise Trap("misaligned memory access", self.pc)

    def read(self, addr: int, length: int, alignment: int = 1) -> int:
        self.check_address(addr, length, alignment)
        return int.from_bytes(self.memory[addr:addr + length], "little")

    def write(self, addr: int, length: int, value: int, alignment: int = 1):
        self.check_address(addr, length, alignment)
        self.memory[addr:addr + length] = (value & ((1 << (length * 8)) - 1)).to_bytes(length, "little")

    def load_elf(self, path):
        data = Path(path).read_bytes()
        if len(data) < 52 or data[:7] != b"\x7fELF\x01\x01\x01":
            raise ValueError("requires ELF32 little-endian version 1")
        h = struct.unpack_from("<16sHHIIIIIHHHHHH", data)
        _, etype, machine, version, entry, phoff, shoff, flags, ehsize, phentsize, phnum, shentsize, shnum, _ = h
        if etype != 2 or machine != 243 or version != 1 or ehsize != 52:
            raise ValueError("requires a linked RV32 executable (ET_EXEC, EM_RISCV)")
        if flags & 0x8:
            raise ValueError("RV32E ELF is unsupported")
        if phentsize < 32 or phoff + phnum * phentsize > len(data):
            raise ValueError("invalid ELF program header table")
        self.reset()
        self.memory[:] = bytes(len(self.memory))
        loaded = False
        for i in range(phnum):
            typ, off, va, _, filesz, memsz, _, _ = struct.unpack_from("<IIIIIIII", data, phoff + i * phentsize)
            if typ != 1:
                continue
            if filesz > memsz or off + filesz > len(data):
                raise ValueError("invalid PT_LOAD extent")
            self.check_address(va, memsz)
            self.memory[va:va + filesz] = data[off:off + filesz]
            loaded = True
        if not loaded:
            raise ValueError("ELF has no PT_LOAD segment")
        self.check_address(entry, 4, 4)
        self.pc = entry
        self.elf_path = str(path)
        if shnum:
            if shentsize < 40 or shoff + shnum * shentsize > len(data):
                raise ValueError("invalid ELF section header table")
            sections = [struct.unpack_from("<IIIIIIIIII", data, shoff + i * shentsize) for i in range(shnum)]
            for sh in sections:
                if sh[1] not in (2, 11):
                    continue
                off, size, link, entsize = sh[4], sh[5], sh[6], sh[9]
                if link >= shnum or entsize < 16 or size % entsize or off + size > len(data):
                    raise ValueError("invalid ELF symbol table")
                strings = sections[link]
                so, ss = strings[4], strings[5]
                if so + ss > len(data):
                    raise ValueError("invalid ELF string table")
                string_data = data[so:so + ss]
                for pos in range(off, off + size, entsize):
                    name, val, _, _, _, index = struct.unpack_from("<IIIBBH", data, pos)
                    if name >= len(string_data) or not index:
                        continue
                    end = string_data.find(b"\0", name)
                    if end < 0:
                        raise ValueError("unterminated ELF symbol name")
                    symbol = string_data[name:end].decode("utf-8", errors="replace")
                    if symbol:
                        self.symbols[symbol] = val
        return self

    def _illegal(self, insn: int, reason="illegal instruction"):
        raise Trap(reason, self.pc, insn)

    def _target(self, target: int):
        target &= MASK
        if target & 3:
            raise Trap("misaligned instruction target", self.pc)
        return target

    def step(self):
        if self.halted:
            raise RuntimeError("cannot step halted machine")
        insn = self.read(self.pc, 4, 4)
        op, rd, f3 = insn & 127, (insn >> 7) & 31, (insn >> 12) & 7
        rs1, rs2, f7 = (insn >> 15) & 31, (insn >> 20) & 31, insn >> 25
        # x0 is immutable even if a test or caller changed the backing list.
        self.x[0] = 0
        a, b = self.x[rs1] & MASK, self.x[rs2] & MASK
        sa, sb = signed(a), signed(b)
        imm = sext(insn >> 20, 12)
        next_pc, value, cost = (self.pc + 4) & MASK, None, 1
        name = ""
        if op == 0x37:
            name, value = "lui", insn & 0xfffff000
        elif op == 0x17:
            name, value = "auipc", self.pc + (insn & 0xfffff000)
        elif op == 0x6f:
            off = ((insn >> 31) << 20) | (((insn >> 12) & 255) << 12) | (((insn >> 20) & 1) << 11) | (((insn >> 21) & 1023) << 1)
            next_pc = self._target(self.pc + sext(off, 21))
            name, value = "jal", self.pc + 4
        elif op == 0x67:
            if f3:
                self._illegal(insn)
            next_pc = self._target((a + imm) & ~1)
            name, value = "jalr", self.pc + 4
        elif op == 0x63:
            off = ((insn >> 31) << 12) | (((insn >> 7) & 1) << 11) | (((insn >> 25) & 63) << 5) | (((insn >> 8) & 15) << 1)
            conditions = {0: ("beq", a == b), 1: ("bne", a != b), 4: ("blt", sa < sb), 5: ("bge", sa >= sb), 6: ("bltu", a < b), 7: ("bgeu", a >= b)}
            if f3 not in conditions:
                self._illegal(insn)
            name, taken = conditions[f3]
            if taken:
                next_pc = self._target(self.pc + sext(off, 13))
        elif op == 0x03:
            shapes = {0: ("lb", 1, True), 1: ("lh", 2, True), 2: ("lw", 4, True), 4: ("lbu", 1, False), 5: ("lhu", 2, False)}
            if f3 not in shapes:
                self._illegal(insn)
            name, size, sign = shapes[f3]
            value = self.read((a + imm) & MASK, size, size)
            if sign:
                value = sext(value, size * 8)
        elif op == 0x23:
            if f3 > 2:
                self._illegal(insn)
            off = sext(((insn >> 25) << 5) | ((insn >> 7) & 31), 12)
            size = 1 << f3
            name = ("sb", "sh", "sw")[f3]
            self.write((a + off) & MASK, size, b, size)
        elif op == 0x13:
            if f3 == 0:
                name, value = "addi", a + imm
            elif f3 == 2:
                name, value = "slti", int(sa < imm)
            elif f3 == 3:
                name, value = "sltiu", int(a < (imm & MASK))
            elif f3 == 4:
                name, value = "xori", a ^ (imm & MASK)
            elif f3 == 6:
                name, value = "ori", a | (imm & MASK)
            elif f3 == 7:
                name, value = "andi", a & (imm & MASK)
            elif f3 == 1 and f7 == 0:
                name, value = "slli", a << rs2
            elif f3 == 5 and f7 in (0, 32):
                name, value = ("srai", sa >> rs2) if f7 else ("srli", a >> rs2)
            else:
                self._illegal(insn)
        elif op == 0x33:
            if f7 == 1:
                names = ("mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu")
                name, cost = names[f3], 3 if f3 < 4 else 32
                if f3 == 0:
                    value = a * b
                elif f3 == 1:
                    value = (sa * sb) >> 32
                elif f3 == 2:
                    value = (sa * b) >> 32
                elif f3 == 3:
                    value = (a * b) >> 32
                elif f3 in (4, 6):
                    # ISA division truncates toward zero, unlike Python //.
                    if not sb:
                        value = -1 if f3 == 4 else sa
                    else:
                        q = abs(sa) // abs(sb)
                        if (sa < 0) != (sb < 0):
                            q = -q
                        value = q if f3 == 4 else sa - q * sb
                elif f3 == 5:
                    value = a // b if b else MASK
                else:
                    value = a % b if b else a
            elif f7 == 0:
                name = ("add", "sll", "slt", "sltu", "xor", "srl", "or", "and")[f3]
                value = (a + b, a << (b & 31), int(sa < sb), int(a < b), a ^ b, a >> (b & 31), a | b, a & b)[f3]
            elif f7 == 32 and f3 in (0, 5):
                name, value = ("sub", a - b) if f3 == 0 else ("sra", sa >> (b & 31))
            else:
                self._illegal(insn)
        elif op == 0x0b:
            frac = FORMATS[(insn >> 25) & 3]
            rs3 = (insn >> 27) & 31
            try:
                value = xcal_value(insn, a, b, self.x[rs3])
            except ValueError as exc:
                self._illegal(insn, str(exc))
            name = (f"xsqrt.uq{frac}" if f3==3 else
                    ("xumac.lo" if f3==4 else "xumac.hi") if f3>=4 else
                    ("xmac", "xdiff", "xtrap")[f3] + f".q{frac}")
            cost = (32 + frac) // 2 + 1 if f3 == 3 else 3
        elif op == 0x0f:
            # Base FENCE: reserved rd/rs1 fields are ignored, as required by RV32I.
            # FENCE.I and other funct3 values belong to extensions not enabled here.
            if f3 != 0:
                self._illegal(insn)
            name = "fence"
        elif op == 0x73:
            if insn == 0x73:
                name = "ecall"
                syscall = self.x[17] & MASK
                if syscall in (93, 94):
                    self.exit_code = self.x[10] & 255
                    self.halted = True
                elif syscall == 64:
                    fd, addr, length = self.x[10], self.x[11], self.x[12]
                    if fd not in (1, 2):
                        self.x[10] = (-9) & MASK  # Linux EBADF
                    else:
                        self.check_address(addr, length)
                        payload = bytes(self.memory[addr:addr + length])
                        (self.stdout if fd == 1 else self.stderr).extend(payload)
                        if self.output is not None:
                            self.output(fd, payload)
                        self.x[10] = length & MASK
                else:
                    self._illegal(insn, f"unsupported ecall a7={syscall}")
            elif insn == 0x00100073:
                raise Trap("breakpoint", self.pc, insn)
            elif f3 in (2, 3, 6, 7) and rs1 == 0:
                csr = insn >> 20
                counters = {0xc00: self.model_cycles, 0xc01: self.model_cycles, 0xc02: self.retired,
                            0xc80: self.model_cycles >> 32, 0xc81: self.model_cycles >> 32, 0xc82: self.retired >> 32}
                if csr not in counters:
                    self._illegal(insn, "unsupported CSR")
                name, value = "csr.read", counters[csr]
            else:
                self._illegal(insn, "unsupported or writable CSR/system instruction")
        else:
            self._illegal(insn)
        if value is not None and rd:
            self.x[rd] = value & MASK
        self.x[0] = 0
        self.pc = next_pc
        self.executed += 1
        if name == "ecall":
            self.serviced_ecalls += 1
        else:
            self.retired += 1
        self.model_cycles += cost
        self.histogram[name] += 1
        self.custom_count += op == 0x0b
        return insn

    def run(self, max_steps: int = 50_000_000):
        if max_steps < 0:
            raise ValueError("max_steps must be nonnegative")
        target = self.executed + max_steps
        while not self.halted:
            if self.executed >= target:
                raise Trap("instruction limit exceeded", self.pc)
            self.step()
        return self.exit_code

    def resolve_address(self, expression: str) -> int:
        if expression in self.symbols:
            return self.symbols[expression]
        try:
            return int(expression, 0)
        except ValueError as exc:
            raise ValueError(f"unknown address or symbol: {expression}") from exc

    def report(self):
        return {
            "elf": self.elf_path,
            "exit_code": self.exit_code,
            "halted": self.halted,
            "pc": self.pc,
            "retired_instructions": self.retired,
            "executed_instructions_including_ecall": self.executed,
            "serviced_ecalls": self.serviced_ecalls,
            "retirement_definition": "Architectural instret excludes ECALL traps; the opcode histogram includes serviced ECALL.",
            "model_cycles": self.model_cycles,
            "model_description": "Hypothetical additive latency model, NOT measured hardware cycles: ordinary/load/store=1, M multiply=3, M divide/remainder=32, Xcal arithmetic=3, Xcal sqrt=(32+F)/2+1; no cache, pipeline, port, or syscall timing.",
            "opcode_histogram": dict(sorted(self.histogram.items())),
            "custom_count": self.custom_count,
            "registers": self.x.copy(),
            "symbols": dict(sorted(self.symbols.items())),
        }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("elf")
    p.add_argument("--json", metavar="PATH", help="write statistics even on trap")
    p.add_argument("--max-steps", type=lambda s: int(s, 0), default=50_000_000)
    p.add_argument("--expect-exit", type=lambda s: int(s, 0))
    p.add_argument("--memory-size", type=lambda s: int(s, 0), default=16 * 1024 * 1024)
    p.add_argument("--stack", type=lambda s: int(s, 0), default=0x00800000)
    p.add_argument("--dump-memory", action="append", default=[], metavar="ADDRESS_OR_SYMBOL:LENGTH")
    args = p.parse_args(argv)

    def output(fd, payload):
        stream = sys.stdout.buffer if fd == 1 else sys.stderr.buffer
        stream.write(payload)
        stream.flush()

    try:
        vm = RV32(args.memory_size, args.stack, output=output)
    except ValueError as exc:
        p.error(str(exc))
    failure = None
    status = 0
    try:
        vm.load_elf(args.elf)
        vm.run(args.max_steps)
        if args.expect_exit is not None and vm.exit_code != args.expect_exit:
            failure = f"expected exit {args.expect_exit}, received {vm.exit_code}"
            status = 1
    except (Trap, ValueError, OSError) as exc:
        failure, status = str(exc), 2
    report = vm.report()
    dumps = []
    try:
        for request in args.dump_memory:
            addr_expr, length_expr = request.rsplit(":", 1)
            addr, length = vm.resolve_address(addr_expr), int(length_expr, 0)
            vm.check_address(addr, length)
            payload = bytes(vm.memory[addr:addr + length])
            dump = {"request": request, "address": addr, "length": length, "hex": payload.hex()}
            if length % 4 == 0:
                dump["words_u32"] = list(struct.unpack("<" + "I" * (length // 4), payload))
            dumps.append(dump)
    except (Trap, ValueError) as exc:
        failure, status = str(exc), 2
    report["memory_dumps"] = dumps
    if failure:
        report["error"] = failure
    rendered = json.dumps(report, indent=2) + "\n"
    if args.json:
        Path(args.json).write_text(rendered)
    else:
        sys.stderr.write(rendered)
    if failure:
        print(f"rv32emu: {failure}", file=sys.stderr)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
