// SPDX-License-Identifier: MIT
// RNE binary64 scalar operations and FMA reduction on pinned upstream CVFPU.
// The original CUSTOM-2 funct7=0 ABI is preserved. With funct3=2, funct7 is
// 1:add, 2:subtract, 3:multiply, 4:divide, 5:sqrt(A). Operand A is loaded by
// op=1, B comes from rs2:rs1. The result is read by op=3/4, flags by op=6.
// This is an integer-register custom interface, not the RISC-V D extension.
module xc_fp_unit(
 input logic clk,reset,flush,
 input logic req_valid, output logic req_ready,
 input logic [31:0] req_insn,req_a,req_b,
 output logic resp_valid, input logic resp_ready,
 output logic [31:0] resp_result, output logic resp_illegal
);
 logic [63:0] operand_a,accumulator;
 logic [4:0] flags;
 logic waiting,waiting_div,fma_ready,fma_valid,div_ready,div_valid;
 logic [63:0] fma_result,div_result;
 fpnew_pkg::status_t fma_status,div_status;
 wire [2:0] op=req_insn[14:12];
 wire [6:0] kind=req_insn[31:25];
 wire arithmetic=op==2;
 wire divide=kind==4 || kind==5;
 wire legal=req_insn[6:0]==7'h5b && op!=7 &&
   ((arithmetic && kind<=5) || (!arithmetic && kind==0)) &&
   (!((op==0)||(op==3)||(op==4)||(op==6)) || req_insn[24:15]==0);
 assign req_ready=!reset&&!flush&&!waiting&&!resp_valid &&
   (!arithmetic || !legal || (divide?div_ready:fma_ready));
 fpnew_pkg::operation_e fma_op;
 logic [2:0][63:0] fma_operands;
 always_comb begin
   fma_op=fpnew_pkg::FMADD;
   fma_operands={accumulator,req_b,req_a,operand_a};
   if(kind==1 || kind==2)begin
     fma_op=fpnew_pkg::ADD;
     fma_operands={{req_b,req_a},operand_a,64'd0};
   end else if(kind==3) fma_op=fpnew_pkg::MUL;
 end
 fpnew_fma #(.FpFormat(fpnew_pkg::FP64),.NumPipeRegs(3),.PipeConfig(fpnew_pkg::DISTRIBUTED)) fma(
   .clk_i(clk),.rst_ni(!reset),.operands_i(fma_operands),
   .is_boxed_i(3'b111),.rnd_mode_i(fpnew_pkg::RNE),.op_i(fma_op),.op_mod_i(kind==2),
   .tag_i(1'b0),.mask_i(1'b1),.aux_i(1'b0),
   .in_valid_i(req_valid&&!waiting&&!resp_valid&&!reset&&!flush&&legal&&arithmetic&&!divide),
   .in_ready_o(fma_ready),.flush_i(flush),.result_o(fma_result),.status_o(fma_status),
   .extension_bit_o(),.tag_o(),.mask_o(),.aux_o(),.out_valid_o(fma_valid),.out_ready_i(1'b1),
   .busy_o(),.reg_ena_i(3'b000),.early_out_valid_o());
 fpnew_divsqrt_th_64_multi #(.FpFmtConfig(5'b01000),.NumPipeRegs(0)) divsqrt(
   .clk_i(clk),.rst_ni(!reset),.operands_i({req_b,req_a,operand_a}),.is_boxed_i('1),
   .rnd_mode_i(fpnew_pkg::RNE),.op_i(kind==4?fpnew_pkg::DIV:fpnew_pkg::SQRT),
   .dst_fmt_i(fpnew_pkg::FP64),.tag_i(1'b0),.mask_i(1'b1),.aux_i(1'b0),.vectorial_op_i(1'b0),
   .in_valid_i(req_valid&&!waiting&&!resp_valid&&!reset&&!flush&&legal&&arithmetic&&divide),.in_ready_o(div_ready),
   // No SIMD peers: completion is determined by this scalar unit's own done.
   .divsqrt_done_o(),.simd_synch_done_i(1'b0),.divsqrt_ready_o(),.simd_synch_rdy_i(1'b0),
   .flush_i(flush),.result_o(div_result),.status_o(div_status),.extension_bit_o(),
   .tag_o(),.mask_o(),.aux_o(),.out_valid_o(div_valid),.out_ready_i(1'b1),
   .busy_o(),.reg_ena_i(1'b0),.early_out_valid_o());
 always_ff @(posedge clk) begin
   if(reset||flush)begin operand_a<=0;accumulator<=0;flags<=0;waiting<=0;waiting_div<=0;
     resp_valid<=0;resp_result<=0;resp_illegal<=0;end
   else begin
     if(resp_valid&&resp_ready)resp_valid<=0;
     if(waiting&&(waiting_div?div_valid:fma_valid))begin
       accumulator<=waiting_div?div_result:fma_result;
       flags<=flags|(waiting_div?div_status:fma_status);
       waiting<=0;resp_valid<=1;resp_result<=0;resp_illegal<=0;
     end
     if(req_valid&&req_ready)begin
       resp_result<=0;resp_illegal<=!legal;resp_valid<=1;
       if(legal)case(op)
         0:begin operand_a<=0;accumulator<=0;flags<=0;end
         1:operand_a<={req_b,req_a};
         2:begin waiting<=1;waiting_div<=divide;resp_valid<=0;end
         3:resp_result<=accumulator[31:0];
         4:resp_result<=accumulator[63:32];
         5:accumulator<={req_b,req_a};
         6:resp_result<={27'd0,flags};
         default:resp_illegal<=1;
       endcase
     end
   end
 end
endmodule
