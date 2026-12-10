// SPDX-License-Identifier: MIT
// AXI4-Lite bridge to the Chisel-emitted MyCPU-compatible V4 peripheral.
#include "Vaxi.h"
#include "verilated.h"
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <memory>

double sc_time_stamp() { return 0; }
namespace {
VerilatedContext context;
std::unique_ptr<Vaxi> dut;
uint64_t clocks=0, reads=0, writes=0;
unsigned rng=0;
unsigned delay() {
    if (!rng) return 0;
    rng ^= rng<<13; rng ^= rng>>17; rng ^= rng<<5;
    return rng % 5;
}
[[noreturn]] void fail(const char *message) {
    std::fprintf(stderr, "AXI bridge failure: %s\n", message); std::exit(3);
}
void tick() {
    dut->clk=0; dut->eval(); dut->clk=1; dut->eval();
    dut->clk=0; dut->eval(); ++clocks;
}
}
extern "C" void xcal_bus_init(unsigned seed) {
    rng=seed; context.threads(1); dut=std::make_unique<Vaxi>(&context);
    dut->reset=1; tick(); tick(); dut->reset=0; tick();
}
extern "C" uint32_t xcal_bus_read(uint32_t addr) {
    bool sent=false, held=false; uint32_t held_data=0; unsigned held_resp=0;
    const unsigned stall=delay(); dut->s_araddr=addr;
    for (unsigned age=0;age<10000;++age) {
        dut->s_arvalid=!sent; dut->s_rready=age>=stall; dut->eval();
        if (held && (!dut->s_rvalid || dut->s_rdata!=held_data || dut->s_rresp!=held_resp)) fail("R changed while stalled");
        bool ar=dut->s_arvalid && dut->s_arready, r=dut->s_rvalid && dut->s_rready;
        uint32_t data=dut->s_rdata; unsigned resp=dut->s_rresp;
        held=dut->s_rvalid && !dut->s_rready; held_data=data; held_resp=resp;
        tick(); sent|=ar;
        if (r) {
            if (!sent || resp) fail("read response error");
            dut->s_arvalid=0; dut->s_rready=0; ++reads; return data;
        }
    }
    fail("read timed out");
}
extern "C" void xcal_bus_write(uint32_t addr,uint32_t value,unsigned strobe) {
    bool aw=false,w=false,held=false; unsigned held_resp=0;
    unsigned da=delay(),dw=delay(),stall=delay();
    dut->s_awaddr=addr; dut->s_wdata=value; dut->s_wstrb=strobe;
    for (unsigned age=0;age<10000;++age) {
        dut->s_awvalid=!aw && age>=da; dut->s_wvalid=!w && age>=dw;
        dut->s_bready=age>=stall; dut->eval();
        if (held && (!dut->s_bvalid || dut->s_bresp!=held_resp)) fail("B changed while stalled");
        bool a=dut->s_awvalid && dut->s_awready, b=dut->s_wvalid && dut->s_wready;
        bool response=dut->s_bvalid && dut->s_bready; unsigned code=dut->s_bresp;
        if (response && (!aw || !w)) fail("B before AW/W");
        held=dut->s_bvalid && !dut->s_bready; held_resp=code;
        tick(); aw|=a; w|=b;
        if (response) {
            if (code) fail("write response error");
            dut->s_awvalid=0; dut->s_wvalid=0; dut->s_bready=0; ++writes; return;
        }
    }
    fail("write timed out");
}
extern "C" void xcal_bus_report() {
    std::fprintf(stderr,"XCAL_AXI clocks=%llu reads=%llu writes=%llu\n",
                 (unsigned long long)clocks,(unsigned long long)reads,(unsigned long long)writes);
    dut->final(); dut.reset();
}
