// SPDX-License-Identifier: MIT
// Same combinational observation mux for both T4 configurations.
// All retirement fields remain observable; memory timing is unchanged.
module mycpu_physical_top(
    input wire  clock,
    input wire  reset,
    input wire  io_imem_req_ready,
    output wire  io_imem_req_valid,
    output wire [31:0] io_imem_req_bits_addr,
    output wire [31:0] io_imem_req_bits_wdata,
    output wire [3:0] io_imem_req_bits_wstrb,
    input wire  io_imem_resp_valid,
    input wire [31:0] io_imem_resp_bits_rdata,
    input wire  io_imem_resp_bits_error,
    input wire  io_dmem_req_ready,
    output wire  io_dmem_req_valid,
    output wire [31:0] io_dmem_req_bits_addr,
    output wire [31:0] io_dmem_req_bits_wdata,
    output wire [3:0] io_dmem_req_bits_wstrb,
    input wire  io_dmem_resp_valid,
    input wire [31:0] io_dmem_resp_bits_rdata,
    input wire  io_dmem_resp_bits_error,
    input wire  io_irq_msip,
    input wire  io_irq_mtip,
    input wire  io_irq_meip,
    input wire [63:0] io_irq_time,
    input wire [4:0] monitor_select,
    output reg [31:0] monitor
);
    wire  io_retire_valid;
    wire [31:0] io_retire_bits_pc;
    wire [31:0] io_retire_bits_inst;
    wire [31:0] io_retire_bits_nextPc;
    wire [4:0] io_retire_bits_rd;
    wire [31:0] io_retire_bits_rdValue;
    wire  io_retire_bits_mem_valid;
    wire [31:0] io_retire_bits_mem_bits_addr;
    wire  io_retire_bits_mem_bits_write;
    wire [2:0] io_retire_bits_mem_bits_bytes;
    wire [31:0] io_retire_bits_mem_bits_data;
    wire [2:0] io_retire_bits_halt;
    wire  io_retire_bits_trap;
    wire [31:0] io_retire_bits_cause;
    wire [31:0] io_retire_bits_tval;
    wire  io_retire_bits_csr_valid;
    wire [11:0] io_retire_bits_csr_bits_addr;
    wire [31:0] io_retire_bits_csr_bits_wdata;
    wire [31:0] io_retire_bits_mip;
    wire  io_halted;
    XcalCore cpu(
        .clock(clock),
        .reset(reset),
        .io_imem_req_ready(io_imem_req_ready),
        .io_imem_req_valid(io_imem_req_valid),
        .io_imem_req_bits_addr(io_imem_req_bits_addr),
        .io_imem_req_bits_wdata(io_imem_req_bits_wdata),
        .io_imem_req_bits_wstrb(io_imem_req_bits_wstrb),
        .io_imem_resp_valid(io_imem_resp_valid),
        .io_imem_resp_bits_rdata(io_imem_resp_bits_rdata),
        .io_imem_resp_bits_error(io_imem_resp_bits_error),
        .io_dmem_req_ready(io_dmem_req_ready),
        .io_dmem_req_valid(io_dmem_req_valid),
        .io_dmem_req_bits_addr(io_dmem_req_bits_addr),
        .io_dmem_req_bits_wdata(io_dmem_req_bits_wdata),
        .io_dmem_req_bits_wstrb(io_dmem_req_bits_wstrb),
        .io_dmem_resp_valid(io_dmem_resp_valid),
        .io_dmem_resp_bits_rdata(io_dmem_resp_bits_rdata),
        .io_dmem_resp_bits_error(io_dmem_resp_bits_error),
        .io_irq_msip(io_irq_msip),
        .io_irq_mtip(io_irq_mtip),
        .io_irq_meip(io_irq_meip),
        .io_irq_time(io_irq_time),
        .io_retire_valid(io_retire_valid),
        .io_retire_bits_pc(io_retire_bits_pc),
        .io_retire_bits_inst(io_retire_bits_inst),
        .io_retire_bits_nextPc(io_retire_bits_nextPc),
        .io_retire_bits_rd(io_retire_bits_rd),
        .io_retire_bits_rdValue(io_retire_bits_rdValue),
        .io_retire_bits_mem_valid(io_retire_bits_mem_valid),
        .io_retire_bits_mem_bits_addr(io_retire_bits_mem_bits_addr),
        .io_retire_bits_mem_bits_write(io_retire_bits_mem_bits_write),
        .io_retire_bits_mem_bits_bytes(io_retire_bits_mem_bits_bytes),
        .io_retire_bits_mem_bits_data(io_retire_bits_mem_bits_data),
        .io_retire_bits_halt(io_retire_bits_halt),
        .io_retire_bits_trap(io_retire_bits_trap),
        .io_retire_bits_cause(io_retire_bits_cause),
        .io_retire_bits_tval(io_retire_bits_tval),
        .io_retire_bits_csr_valid(io_retire_bits_csr_valid),
        .io_retire_bits_csr_bits_addr(io_retire_bits_csr_bits_addr),
        .io_retire_bits_csr_bits_wdata(io_retire_bits_csr_bits_wdata),
        .io_retire_bits_mip(io_retire_bits_mip),
        .io_halted(io_halted)
    );
    always @* case (monitor_select)
        5'd0: monitor = {31'd0, io_retire_valid};
        5'd1: monitor = io_retire_bits_pc;
        5'd2: monitor = io_retire_bits_inst;
        5'd3: monitor = io_retire_bits_nextPc;
        5'd4: monitor = {27'd0, io_retire_bits_rd};
        5'd5: monitor = io_retire_bits_rdValue;
        5'd6: monitor = {31'd0, io_retire_bits_mem_valid};
        5'd7: monitor = io_retire_bits_mem_bits_addr;
        5'd8: monitor = {31'd0, io_retire_bits_mem_bits_write};
        5'd9: monitor = {29'd0, io_retire_bits_mem_bits_bytes};
        5'd10: monitor = io_retire_bits_mem_bits_data;
        5'd11: monitor = {29'd0, io_retire_bits_halt};
        5'd12: monitor = {31'd0, io_retire_bits_trap};
        5'd13: monitor = io_retire_bits_cause;
        5'd14: monitor = io_retire_bits_tval;
        5'd15: monitor = {31'd0, io_retire_bits_csr_valid};
        5'd16: monitor = {20'd0, io_retire_bits_csr_bits_addr};
        5'd17: monitor = io_retire_bits_csr_bits_wdata;
        5'd18: monitor = io_retire_bits_mip;
        5'd19: monitor = {31'd0, io_halted};
        default: monitor = 32'd0;
    endcase
endmodule
