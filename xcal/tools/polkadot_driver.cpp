// SPDX-License-Identifier: MIT
#include "Vpolka.h"
#include "verilated.h"
#include <fstream>
#include <iostream>
#include <cstdint>
double sc_time_stamp() { return 0.0; }
int main(int argc, char **argv) {
    if (argc != 3)
        return 2;
    VerilatedContext context;
    context.commandArgs(argc, argv);
    Vpolka dut(&context);
    std::ifstream in(argv[1]);
    std::ofstream out(argv[2]);
    unsigned count;
    while (in >> std::dec >> count) {
        dut.clk = 0;
        dut.rst_n = 0;
        dut.valid = 0;
        dut.clear = 0;
        dut.sat = 0;
        dut.rmode = 0;
        dut.a = 0;
        dut.b = 0;
        dut.eval();
        dut.clk = 1;
        dut.eval();
        dut.clk = 0;
        dut.rst_n = 1;
        dut.eval();
        for (unsigned i = 0; i < count; ++i) {
            uint64_t a, b;
            in >> std::hex >> a >> b;
            dut.a = a;
            dut.b = b;
            dut.clear = i == 0;
            dut.valid = 1;
            dut.eval();
            dut.clk = 1;
            dut.eval();
            dut.clk = 0;
            dut.eval();
        }
        dut.valid = 0;
        dut.clear = 0;
        for (unsigned mode = 0; mode < 5; ++mode) {
            dut.rmode = mode;
            dut.eval();
            unsigned flags =
                dut.inexact | (dut.underflow << 1) | (dut.overflow << 2) | (dut.invalid << 4);
            out << std::hex << uint64_t(dut.y) << " " << flags << "\n";
        }
    }
    dut.final();
    return 0;
}
