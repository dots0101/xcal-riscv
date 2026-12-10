// SPDX-License-Identifier: MIT
// Testbench port naming only; arithmetic and wiring come from the Chisel build.
module xc_acc_chisel_test(
 input wire clk,reset,
 input wire [31:0] s_awaddr,input wire s_awvalid,output wire s_awready,
 input wire [31:0] s_wdata,input wire [3:0] s_wstrb,input wire s_wvalid,output wire s_wready,
 output wire [1:0] s_bresp,output wire s_bvalid,input wire s_bready,
 input wire [31:0] s_araddr,input wire s_arvalid,output wire s_arready,
 output wire [31:0] s_rdata,output wire [1:0] s_rresp,output wire s_rvalid,input wire s_rready
);
 XaccPeripheral dut(.clock(clk),.reset(reset),
  .io_aw_bits_addr(s_awaddr),.io_aw_valid(s_awvalid),.io_aw_ready(s_awready),
  .io_w_bits_data(s_wdata),.io_w_bits_strb(s_wstrb),.io_w_valid(s_wvalid),.io_w_ready(s_wready),
  .io_b_bits_resp(s_bresp),.io_b_valid(s_bvalid),.io_b_ready(s_bready),
  .io_ar_bits_addr(s_araddr),.io_ar_valid(s_arvalid),.io_ar_ready(s_arready),
  .io_r_bits_data(s_rdata),.io_r_bits_resp(s_rresp),.io_r_valid(s_rvalid),.io_r_ready(s_rready));
endmodule
