// SPDX-License-Identifier: MIT
// Standalone Xcal RV32IM platform, not a solution for the course's CPU exercises.
// AXI peripheral access uses ordinary loads/stores; both custom decoders are off.
module rv32_xcal_mmio(
 input wire clk,reset,
 output wire mem_valid,mem_write,
 output wire [31:0] mem_addr,mem_wdata,
 output wire [3:0] mem_wstrb,
 input wire mem_ready,mem_fault,input wire [31:0] mem_rdata,
 output wire trap_valid,output wire [31:0] trap_cause,trap_value,
 input wire trap_resume,input wire [31:0] trap_return_value,
 output wire [31:0] debug_a0,debug_a1,debug_a2,debug_a7,
 output wire retire_valid,output wire [31:0] retire_pc,retire_insn,retire_data,
 output wire [4:0] retire_rd,output wire [63:0] cycle_count,instret_count
);
 wire c_valid,c_write,c_ready,c_fault;wire [31:0] c_addr,c_data,c_read;wire [3:0] c_strobe;
 // Decode a page; the slave returns SLVERR for holes inside that page.
 wire selected=c_valid&&(c_addr[31:12]==20'h60000);
 wire awready,wready,bvalid,arready,rvalid;wire [1:0] bresp,rresp;wire [31:0] rdata;
 reg aw_sent,w_sent,ar_sent;
 wire awvalid=selected&&c_write&&!aw_sent;
 wire wvalid=selected&&c_write&&!w_sent;
 wire arvalid=selected&&!c_write&&!ar_sent;
 wire bready=selected&&c_write,rready=selected&&!c_write;
 always @(posedge clk)begin
  if(reset)begin aw_sent<=0;w_sent<=0;ar_sent<=0;end
  else begin
   if(awvalid&&awready)aw_sent<=1;
   if(wvalid&&wready)w_sent<=1;
   if(arvalid&&arready)ar_sent<=1;
   if(bvalid&&bready)begin aw_sent<=0;w_sent<=0;end
   if(rvalid&&rready)ar_sent<=0;
  end
 end
 assign mem_valid=c_valid&&!selected;
 assign mem_write=c_write;assign mem_addr=c_addr;assign mem_wdata=c_data;assign mem_wstrb=c_strobe;
 assign c_ready=selected?(c_write?bvalid:rvalid):mem_ready;
 assign c_fault=selected?(c_write?bresp!=0:rresp!=0):mem_fault;
 assign c_read=selected?rdata:mem_rdata;
 rv32_xcal_core #(.ENABLE_XCAL(0),.ENABLE_XACC(0),.ENABLE_FMA(0)) core(
  .clk(clk),.reset(reset),.mem_valid(c_valid),.mem_write(c_write),.mem_addr(c_addr),
  .mem_wdata(c_data),.mem_wstrb(c_strobe),.mem_ready(c_ready),.mem_fault(c_fault),.mem_rdata(c_read),
  .trap_valid(trap_valid),.trap_cause(trap_cause),.trap_value(trap_value),.trap_resume(trap_resume),
  .trap_return_value(trap_return_value),.debug_a0(debug_a0),.debug_a1(debug_a1),.debug_a2(debug_a2),.debug_a7(debug_a7),
  .retire_valid(retire_valid),.retire_pc(retire_pc),.retire_insn(retire_insn),.retire_data(retire_data),.retire_rd(retire_rd),
  .cycle_count(cycle_count),.instret_count(instret_count));
 xc_acc_axi peripheral(.clk(clk),.reset(reset),.s_awaddr(c_addr),.s_awvalid(awvalid),.s_awready(awready),
  .s_wdata(c_data),.s_wstrb(c_strobe),.s_wvalid(wvalid),.s_wready(wready),
  .s_bresp(bresp),.s_bvalid(bvalid),.s_bready(bready),.s_araddr(c_addr),.s_arvalid(arvalid),.s_arready(arready),
  .s_rdata(rdata),.s_rresp(rresp),.s_rvalid(rvalid),.s_rready(rready));
endmodule
