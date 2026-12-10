// SPDX-License-Identifier: MIT
// Pin-count wrapper. All architectural debug/counter state remains observable
// through a combinational monitor mux. No retiming or extra memory latency.
module rv32_physical_top #(
 parameter ENABLE_XACC=0, parameter ENABLE_FMA=0
)(
 input wire clk,reset,
 output wire mem_valid,mem_write,
 output wire [31:0] mem_addr,mem_wdata,
 output wire [3:0] mem_wstrb,
 input wire mem_ready,mem_fault,input wire [31:0] mem_rdata,
 output wire trap_valid,output wire [31:0] trap_cause,trap_value,
 input wire trap_resume,input wire [31:0] trap_return_value,
 input wire [3:0] monitor_select,output reg [31:0] monitor
);
 wire [31:0] a0,a1,a2,a7,rpc,rinsn,rdata;
 wire [4:0] rd;wire retired;wire [63:0] cycles,instructions;
 rv32_xcal_core #(.ENABLE_XCAL(1),.ENABLE_XACC(ENABLE_XACC),.ENABLE_FMA(ENABLE_FMA)) cpu(
 .clk(clk),.reset(reset),.mem_valid(mem_valid),.mem_write(mem_write),.mem_addr(mem_addr),.mem_wdata(mem_wdata),.mem_wstrb(mem_wstrb),
 .mem_ready(mem_ready),.mem_fault(mem_fault),.mem_rdata(mem_rdata),.trap_valid(trap_valid),.trap_cause(trap_cause),.trap_value(trap_value),
 .trap_resume(trap_resume),.trap_return_value(trap_return_value),.debug_a0(a0),.debug_a1(a1),.debug_a2(a2),.debug_a7(a7),
 .retire_valid(retired),.retire_pc(rpc),.retire_insn(rinsn),.retire_data(rdata),.retire_rd(rd),.cycle_count(cycles),.instret_count(instructions));
 always @* case(monitor_select)
  0:monitor=a0;1:monitor=a1;2:monitor=a2;3:monitor=a7;
  4:monitor=rpc;5:monitor=rinsn;6:monitor=rdata;7:monitor={26'd0,retired,rd};
  8:monitor=cycles[31:0];9:monitor=cycles[63:32];
  10:monitor=instructions[31:0];11:monitor=instructions[63:32];
  default:monitor=0;
 endcase
endmodule
