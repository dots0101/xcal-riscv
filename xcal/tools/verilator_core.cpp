// SPDX-License-Identifier: MIT
// Zero-initialized 16 MiB target memory with write/exit ECALL handling.
#include "Vcore.h"
#include "verilated.h"
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <string>
#include <vector>
#include <stdexcept>
// Compatibility hook for Verilator builds with the legacy time API enabled.
// This synchronous design uses its own RTL cycle counter, not $time.
double sc_time_stamp() { return 0.0; }
int main(int argc, char **argv) {
    VerilatedContext context;
    context.commandArgs(argc, argv);
    Vcore core(&context);
    std::string image, output;
    uint64_t max_cycles = 100000000;
    unsigned wait = 0;
    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg.rfind("+image=", 0) == 0)
            image = arg.substr(7);
        else if (arg.rfind("+output=", 0) == 0)
            output = arg.substr(8);
        else if (arg.rfind("+max_cycles=", 0) == 0)
            max_cycles = std::stoull(arg.substr(12));
        else if (arg.rfind("+memory_wait=", 0) == 0)
            wait = std::stoul(arg.substr(13));
        else if (arg == "+reset_state=-1") {
        } else
            throw std::runtime_error("unsupported harness argument: " + arg);
    }
    std::vector<uint32_t> memory(16777216 / 4, 0);
    std::ifstream input(image);
    std::string token;
    size_t address = 0;
    if (!input)
        throw std::runtime_error("image open failed");
    while (input >> token) {
        if (token[0] == '@')
            address = std::stoull(token.substr(1), nullptr, 16);
        else {
            if (address >= memory.size())
                throw std::runtime_error("image out of bounds");
            memory[address++] = uint32_t(std::stoull(token, nullptr, 16));
        }
    }
    FILE *file = std::fopen(output.c_str(), "wb");
    if (!file)
        throw std::runtime_error("output open failed");
    core.reset = 1;
    core.clk = 0;
    core.mem_ready = 0;
    core.mem_fault = 0;
    core.mem_rdata = 0;
    core.trap_resume = 0;
    core.trap_return_value = 0;
    core.eval();
    for (int i = 0; i < 3; ++i) {
        core.clk = 1;
        core.eval();
        core.clk = 0;
        core.eval();
    }
    core.reset = 0;
    core.eval();
    unsigned ecalls = 0;
    bool was_stalled = false;
    uint32_t old_addr = 0, old_data = 0;
    unsigned old_strobes = 0, old_write = 0;
    for (;;) {
        core.mem_fault = core.mem_addr >= 16777216;
        core.mem_rdata = core.mem_fault ? 0 : memory[core.mem_addr >> 2];
        core.mem_ready =
            core.mem_valid && (wait == 0 || core.cycle_count % (uint64_t(wait) + 1) == 0);
        core.eval();
        if (was_stalled &&
            (!core.mem_valid || core.mem_addr != old_addr || core.mem_wdata != old_data ||
             core.mem_wstrb != old_strobes || core.mem_write != old_write))
            throw std::runtime_error("memory request changed under backpressure");
        was_stalled = core.mem_valid && !core.mem_ready;
        old_addr = core.mem_addr;
        old_data = core.mem_wdata;
        old_strobes = core.mem_wstrb;
        old_write = core.mem_write;
        bool store = core.mem_valid && core.mem_ready && core.mem_write && !core.mem_fault;
        if (core.cycle_count >= max_cycles)
            throw std::runtime_error("cycle limit");
        core.clk = 1;
        core.eval();
        if (store)
            for (unsigned byte = 0; byte < 4; ++byte)
                if (old_strobes & (1u << byte)) {
                    uint32_t mask = 255u << (byte * 8);
                    memory[old_addr >> 2] = (memory[old_addr >> 2] & ~mask) | (old_data & mask);
                }
        core.clk = 0;
        core.eval();
        core.trap_resume = 0;
        if (core.trap_valid) {
            if (core.trap_cause != 11)
                throw std::runtime_error("CPU trap " + std::to_string(core.trap_cause));
            ++ecalls;
            if (core.debug_a7 == 93) {
                std::fclose(file);
                std::printf("CORE_RESULT exit=%u cycles=%llu instret=%llu ecalls=%u\n",
                            unsigned(core.debug_a0), (unsigned long long)core.cycle_count,
                            (unsigned long long)core.instret_count, ecalls);
                core.final();
                return 0;
            }
            if (core.debug_a7 != 64)
                throw std::runtime_error("unsupported ECALL");
            uint32_t addr = core.debug_a1, count = core.debug_a2;
            if (core.debug_a0 != 1 && core.debug_a0 != 2)
                core.trap_return_value = uint32_t(-9);
            else if (addr >= 16777216 || count > 16777216 - addr)
                core.trap_return_value = uint32_t(-14);
            else {
                for (uint32_t i = 0; i < count; ++i)
                    std::fputc((memory[(addr + i) >> 2] >> (((addr + i) & 3) * 8)) & 255, file);
                core.trap_return_value = count;
            }
            core.trap_resume = 1;
        }
        core.eval();
    }
}
