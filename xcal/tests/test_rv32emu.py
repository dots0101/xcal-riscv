# SPDX-License-Identifier: MIT
"""Interpreter validation, including executable differential checks with QEMU."""
import importlib.util
from fractions import Fraction
from pathlib import Path
import random
import shutil
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("xcal_rv32emu", ROOT / "tools" / "rv32emu.py")
emu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(emu)


def rtype(f7=0, f3=0, rd=5, rs1=1, rs2=2, opcode=0x33):
    return f7 << 25 | rs2 << 20 | rs1 << 15 | f3 << 12 | rd << 7 | opcode


def custom(op, fmt, rd=5, rs1=1, rs2=2, rs3=3):
    return rs3 << 27 | fmt << 25 | rs2 << 20 | rs1 << 15 | op << 12 | rd << 7 | 0x0b


def put(vm, insn):
    vm.pc = 0
    vm.write(0, 4, insn, 4)


class Instructions(unittest.TestCase):
    def setUp(self):
        self.vm = emu.RV32(memory_size=1024, stack=512)

    def single(self, insn, a=0, b=0, c=0):
        self.vm.x[1:4] = [a & emu.MASK, b & emu.MASK, c & emu.MASK]
        put(self.vm, insn)
        self.vm.step()
        return self.vm.x[(insn >> 7) & 31]

    def test_m_extremes(self):
        pairs = [(0, 0), (1, 0), (0xffffffff, 0), (0x80000000, 0xffffffff),
                 (0x80000000, 1), (0x80000000, 0x80000000), (7, 0xfffffffd),
                 (0xfffffff9, 3), (0xfffffff9, 0xfffffffd), (0x7fffffff, 0xffffffff)]
        for a, b in pairs:
            sa, sb = emu.signed(a), emu.signed(b)
            if b:
                q = int(Fraction(sa, sb))
                sq, sr, uq, ur = q, sa - q * sb, a // b, a % b
            else:
                sq, sr, uq, ur = -1, sa, 0xffffffff, a
            values = (a*b, (sa*sb) >> 32, (sa*b) >> 32, (a*b) >> 32, sq, uq, sr, ur)
            for f3, expected in enumerate(values):
                self.assertEqual(self.single(rtype(f7=1, f3=f3), a, b), expected & emu.MASK)

    def test_shift_mask_and_signed_comparison(self):
        self.assertEqual(self.single(rtype(f3=1), 1, 33), 2)
        self.assertEqual(self.single(rtype(f3=5), 0x80000000, 63), 1)
        self.assertEqual(self.single(rtype(f7=32, f3=5), 0x80000000, 63), emu.MASK)
        self.assertEqual(self.single(rtype(f3=2), 0xffffffff, 1), 1)
        self.assertEqual(self.single(rtype(f3=3), 0xffffffff, 1), 0)

    def test_x0_and_aliases(self):
        insn = custom(0, 0, rd=1)
        self.assertEqual(self.single(insn, 256, 512, 768), 1280)
        self.assertEqual(self.single(custom(1, 0, rd=2), 512, 256, 128), 128)
        self.assertEqual(self.single(custom(2, 0, rd=3), 512, 256, 128), 192)
        self.vm.x[0] = 999
        self.single(custom(0, 0, rd=0), 256, 256, 0)
        self.assertEqual(self.vm.x[0], 0)
        self.assertEqual(self.single(custom(0, 0, rd=4, rs1=0), 999, 256, 5), 5)

    def test_custom_fraction_oracle(self):
        rng = random.Random(0x5ca1)
        corners = [0, 1, -1, 0x7fffffff, -0x80000000, 128, -128]
        vectors = [(a, b, c) for a in corners for b in corners for c in corners]
        vectors.extend(tuple(rng.randrange(-2**31, 2**31) for _ in range(3)) for _ in range(500))
        for fmt, frac in enumerate(emu.FORMATS):
            scale = 2**frac
            for a, b, c in vectors:
                equations = (Fraction(a*b, scale) + c, Fraction((a-b)*c, scale), Fraction((a+b)*c, 2*scale))
                for op, exact in enumerate(equations):
                    expected = max(-2**31, min(2**31-1, round(exact))) & emu.MASK
                    self.assertEqual(self.single(custom(op, fmt), a, b, c), expected)
            for a in [0, 1, 2, 3, 255, 65535, 2**31, 2**32-1] + [rng.getrandbits(32) for _ in range(500)]:
                result = self.single(custom(3, fmt, rs2=0, rs3=0), a)
                # Algebraic interval certifies floor(sqrt), independent of algorithm.
                self.assertLessEqual(result * result, a * scale)
                self.assertGreater((result+1) * (result+1), a * scale)

    def test_unsigned_limb_mac(self):
        rng=random.Random(0x11ab)
        corners=[0,1,0x7fffffff,0x80000000,0xffffffff]
        cases=[(a,b,c) for a in corners for b in corners for c in corners]
        cases += [tuple(rng.getrandbits(32) for _ in range(3)) for _ in range(5000)]
        for a,b,c in cases:
            v=a*b+c
            self.assertEqual(self.single(custom(4,0,rd=1),a,b,c),v&emu.MASK)
            self.assertEqual(self.single(custom(5,0,rd=3),a,b,c),v>>32)

    def test_invalid_custom_does_not_retire_or_write(self):
        for insn in [custom(op, 0) for op in range(6, 8)] + [custom(op,fmt) for op in (4,5) for fmt in (1,2,3)] + [custom(3, 0, rs2=1, rs3=0), custom(3, 0, rs2=0, rs3=1)]:
            self.vm.x[5] = 123
            put(self.vm, insn)
            old = self.vm.retired
            with self.assertRaises(emu.Trap):
                self.vm.step()
            self.assertEqual(self.vm.retired, old)
            self.assertEqual(self.vm.model_cycles, 0)
            self.assertEqual(self.vm.x[5], 123)
            self.assertEqual(self.vm.pc, 0)

    def test_strict_integer_decode(self):
        for insn in [rtype(f7=2), rtype(f7=32, f3=7), rtype(f7=1, f3=1, opcode=0x13),
                     0x00001067, 0x0000200f, 0x0000100f, 0x00000000]:
            put(self.vm, insn)
            with self.assertRaises(emu.Trap):
                self.vm.step()
            self.assertEqual(self.vm.retired, 0)

    def test_memory_faults_and_sign_extension(self):
        self.vm.write(100, 4, 0x800080ff)
        self.assertEqual(self.single((0 << 20) | (1 << 15) | (0 << 12) | (5 << 7) | 3, 100), 0xffffffff)
        self.assertEqual(self.single((0 << 20) | (1 << 15) | (4 << 12) | (5 << 7) | 3, 100), 255)
        self.assertEqual(self.single((2 << 20) | (1 << 15) | (1 << 12) | (5 << 7) | 3, 100), 0xffff8000)
        for addr in (101, 1023, 0xffffffff):
            with self.assertRaises(emu.Trap):
                self.single((1 << 15) | (2 << 12) | (5 << 7) | 3, addr)
        # load x0 still faults.
        with self.assertRaises(emu.Trap):
            self.single((1 << 15) | (2 << 12) | 3, 101)

    def test_jalr_alias_and_alignment(self):
        self.assertEqual(self.single((1 << 15) | (1 << 7) | 0x67, 17), 4)
        self.assertEqual(self.vm.pc, 16)
        self.vm.x[5] = 123
        with self.assertRaises(emu.Trap):
            self.single((1 << 15) | (5 << 7) | 0x67, 2)
        self.assertEqual(self.vm.x[5], 123)

    def test_cycle_and_retirement_model(self):
        self.single(rtype(), 1, 2)
        self.single(rtype(f7=1), 3, 4)
        self.single(rtype(f7=1, f3=4), 3, 4)
        self.single(custom(0, 0), 3, 4)
        self.single(custom(3, 3, rs2=0, rs3=0), 4)
        self.assertEqual(self.vm.retired, 5)
        self.assertEqual(self.vm.custom_count, 2)
        self.assertEqual(self.vm.model_cycles, 1+3+32+3+32)
        self.assertEqual(self.single((0xc02 << 20) | (2 << 12) | (5 << 7) | 0x73), 5)
        self.assertEqual(self.vm.retired, 6)
        with self.assertRaises(emu.Trap):
            self.single((0xc00 << 20) | (1 << 12) | (5 << 7) | 0x73)

    def test_ebreak_and_step_limit(self):
        put(self.vm, 0x00100073)
        with self.assertRaises(emu.Trap):
            self.vm.step()
        self.assertEqual(self.vm.retired, 0)
        put(self.vm, 0x0000006f)  # jal x0, 0
        with self.assertRaises(emu.Trap):
            self.vm.run(10)
        self.assertEqual(self.vm.retired, 10)

    def test_serviced_ecall_is_executed_but_does_not_retire(self):
        self.vm.x[17]=64
        self.vm.x[10]=1
        self.vm.x[11]=64
        self.vm.x[12]=0
        put(self.vm,0x00000073)
        self.vm.step()
        self.assertEqual(self.vm.retired,0)
        self.assertEqual(self.vm.executed,1)
        self.assertEqual(self.vm.serviced_ecalls,1)
        self.assertEqual(self.vm.histogram['ecall'],1)
        # Architectural CSR reads see the retirement count, not the EEI count.
        self.assertEqual(self.single((0xc02<<20)|(2<<12)|(5<<7)|0x73),0)
        self.assertEqual(self.vm.retired,1)


@unittest.skipUnless(shutil.which("riscv64-unknown-elf-gcc") and shutil.which("qemu-riscv32"), "RISC-V GCC and QEMU required for independent ELF differential check")
class QemuDifferential(unittest.TestCase):
    def test_compiled_rv32im_binary_matches_qemu(self):
        rng = random.Random(0xC0DEC0DE)
        rows = [(0, 0), (1, 0), (0xffffffff, 0), (0x80000000, 0xffffffff),
                (0x80000000, 1), (0x80000000, 0x80000000)]
        rows += [(rng.getrandbits(32), rng.getrandbits(32)) for _ in range(250)]
        data = ',\n'.join('{%uu,%uu}' % pair for pair in rows)
        source = '''
typedef unsigned int u32;
static const u32 inputs[][2] = { INPUT_DATA };
u32 results[sizeof(inputs)/sizeof(inputs[0])][12];
#define OP(N, MN) __asm__ volatile (MN " %0, %1, %2" : "=r"(results[i][N]) : "r"(a), "r"(b))
void _start(void) {
    for (unsigned i=0; i<sizeof(inputs)/sizeof(inputs[0]); i++) {
        u32 a=inputs[i][0], b=inputs[i][1];
        OP(0,"mul"); OP(1,"mulh"); OP(2,"mulhsu"); OP(3,"mulhu");
        OP(4,"div"); OP(5,"divu"); OP(6,"rem"); OP(7,"remu");
        results[i][8]=(a+b) ^ (a-b);
        results[i][9]=((int)a < (int)b) | ((a<b)<<1);
        results[i][10]=(a<<(b&31)) ^ (a>>(b&31)) ^ ((int)a>>(b&31));
        results[i][11]=(a&b) | (~a&~b);
    }
    register u32 a0 __asm__("a0")=1;
    register u32 a1 __asm__("a1")=(u32)results;
    register u32 a2 __asm__("a2")=sizeof(results);
    register u32 a7 __asm__("a7")=64;
    __asm__ volatile ("ecall" : "+r"(a0) : "r"(a1), "r"(a2), "r"(a7) : "memory");
    a0=0; a7=93;
    __asm__ volatile ("ecall" : : "r"(a0), "r"(a7) : "memory");
    for(;;) {}
}
'''.replace('INPUT_DATA', data)
        with tempfile.TemporaryDirectory(prefix="xcal_elf_test_") as temp:
            src, elf = Path(temp)/'test.c', Path(temp)/'test.elf'
            src.write_text(source)
            subprocess.run(['riscv64-unknown-elf-gcc', '-march=rv32im', '-mabi=ilp32', '-O2', '-ffreestanding', '-fno-builtin', '-nostdlib', '-Wl,-e,_start', '-Wl,--no-relax', '-o', str(elf), str(src)], check=True, capture_output=True)
            reference = subprocess.run(['qemu-riscv32', str(elf)], check=True, capture_output=True)
            vm = emu.RV32().load_elf(elf)
            self.assertEqual(vm.run(), 0)
            self.assertEqual(bytes(vm.stdout), reference.stdout)
            self.assertEqual(len(vm.stdout), len(rows)*12*4)
            self.assertEqual(vm.custom_count, 0)
            self.assertIn('results', vm.symbols)
            self.assertGreater(vm.retired, 1000)

    def test_custom_assembled_elf_aliases_and_output(self):
        source = '''
.section .text
.globl _start
_start:
 li t0, 256
 li t1, 512
 li t2, 768
 .insn r4 0x0b, 0, 0, t0, t0, t1, t2
 la t3, result
 sw t0, 0(t3)
 li t0, 65536
 .insn r4 0x0b, 3, 1, t1, t0, x0, x0
 sw t1, 4(t3)
 li a0, 1
 mv a1, t3
 li a2, 8
 li a7, 64
 ecall
 li a0, 0
 li a7, 93
 ecall
.section .bss
.balign 4
result: .zero 8
'''
        with tempfile.TemporaryDirectory(prefix="xcal_asm_test_") as temp:
            src, elf = Path(temp)/'custom.S', Path(temp)/'custom.elf'
            src.write_text(source)
            subprocess.run(['riscv64-unknown-elf-gcc', '-march=rv32im', '-mabi=ilp32', '-nostdlib', '-Wl,-e,_start', '-Wl,--no-relax', '-o', str(elf), str(src)], check=True, capture_output=True)
            vm = emu.RV32().load_elf(elf)
            self.assertEqual(vm.run(), 0)
            self.assertEqual(bytes(vm.stdout), struct.pack('<II', 1280, 65536))
            self.assertEqual(vm.custom_count, 2)


if __name__ == '__main__':
    unittest.main()
