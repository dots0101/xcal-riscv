// SPDX-License-Identifier: MIT
// Benchmark adapter for upstream CVFPU FP64 FMA, RNE, three pipeline stages.
// CUSTOM-2: 0 clear; 1 A=rs2:rs1; 2 C=fma(A,rs2:rs1,C);
// 3/4 read C low/high; 5 C=rs2:rs1; 6 read sticky flags. funct7=0.
module xc_fma_unit(
 input logic clk,reset,flush,
 input logic req_valid, output logic req_ready,
 input logic [31:0] req_insn,req_a,req_b,
 output logic resp_valid, input logic resp_ready,
 output logic [31:0] resp_result, output logic resp_illegal
);
 logic [63:0] operand_a,accumulator;
 logic [4:0] flags;
 logic waiting,fp_ready,fp_valid;
 logic [63:0] fp_result;
 fpnew_pkg::status_t fp_status;
 wire [2:0] op=req_insn[14:12];
 wire legal=req_insn[6:0]==7'h5b && req_insn[31:25]==0 && op!=7 &&
   (!((op==0)||(op==3)||(op==4)||(op==6)) || req_insn[24:15]==0);
 assign req_ready=!waiting&&!resp_valid&&fp_ready;
 fpnew_fma #(.FpFormat(fpnew_pkg::FP64),.NumPipeRegs(3),.PipeConfig(fpnew_pkg::DISTRIBUTED)) fma(
   .clk_i(clk),.rst_ni(!reset),.operands_i({accumulator,req_b,req_a,operand_a}),
   .is_boxed_i(3'b111),.rnd_mode_i(fpnew_pkg::RNE),.op_i(fpnew_pkg::FMADD),.op_mod_i(1'b0),
   .tag_i(1'b0),.mask_i(1'b1),.aux_i(1'b0),.in_valid_i(req_valid&&req_ready&&legal&&op==2),
   .in_ready_o(fp_ready),.flush_i(flush),.result_o(fp_result),.status_o(fp_status),
   .extension_bit_o(),.tag_o(),.mask_o(),.aux_o(),.out_valid_o(fp_valid),.out_ready_i(1'b1),
   .busy_o(),.reg_ena_i(3'b000),.early_out_valid_o());
 always_ff @(posedge clk) begin
   if(reset||flush)begin operand_a<=0;accumulator<=0;flags<=0;waiting<=0;
     resp_valid<=0;resp_result<=0;resp_illegal<=0;end
   else begin
     if(resp_valid&&resp_ready)resp_valid<=0;
     if(waiting&&fp_valid)begin accumulator<=fp_result;flags<=flags|fp_status;
       waiting<=0;resp_valid<=1;resp_result<=0;resp_illegal<=0;end
     if(req_valid&&req_ready)begin
       resp_result<=0;resp_illegal<=!legal;resp_valid<=1;
       if(legal)case(op)
         0:begin operand_a<=0;accumulator<=0;flags<=0;end
         1:operand_a<={req_b,req_a};
         2:begin waiting<=1;resp_valid<=0;end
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
