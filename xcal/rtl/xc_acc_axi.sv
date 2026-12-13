// SPDX-License-Identifier: MIT
// AXI4-Lite slave: independent AW/W buffering, one outstanding write/read.
// 00 command: 0 clear, 1 product, 2 round (rm in bits 6:4), 3 state read,
//             4 state write, 5 IMAC, 6 IMAC.START. Write response waits for completion.
// 04 status: bit0 busy, bit1 last-command illegal; 08/0c A; 10/14 B;
// 18/1c result low/high; 20 flags; 24 context index; 28 context data; 2c addend.
// Operand/context data writes honor byte strobes; commands need all strobes.
module xc_acc_axi #(parameter [31:0] BASE_ADDR=32'h60000000)(
 input wire clk,reset,
 input wire [31:0] s_awaddr,input wire s_awvalid,output wire s_awready,
 input wire [31:0] s_wdata,input wire [3:0] s_wstrb,input wire s_wvalid,output wire s_wready,
 output reg [1:0] s_bresp,output reg s_bvalid,input wire s_bready,
 input wire [31:0] s_araddr,input wire s_arvalid,output wire s_arready,
 output reg [31:0] s_rdata,output reg [1:0] s_rresp,output reg s_rvalid,input wire s_rready
);
 reg aw_pending,w_pending;
 reg [31:0] address,data;reg [3:0] strobe;
 reg [31:0] alo,ahi,blo,bhi,result_lo,result_hi,flags,context_index,context_data,integer_addend;
 reg last_illegal;
 reg [2:0] command,round_mode,phase;
 reg busy,waiting;
 wire req_ready,resp_valid,resp_illegal;wire [31:0] resp_result;
 reg [2:0] op;reg [31:0] operand1,operand2,operand3,insn;
 assign s_awready=!aw_pending&&!s_bvalid&&!busy;
 assign s_wready=!w_pending&&!s_bvalid&&!busy;
 assign s_arready=!s_rvalid;
 always @* begin
  op=0;operand1=0;operand2=0;operand3=0;
  case(command)
   0:op=0;
   1:if(phase==0)begin op=1;operand1=alo;operand2=ahi;end
     else begin op=2;operand1=blo;operand2=bhi;end
   2:if(phase==0)op=3;else if(phase==1)op=4;else begin op=5;operand1=136;end
   3:begin op=5;operand1=context_index;end
   4:begin op=6;operand1=context_index;operand2=context_data;end
   5,6:begin op=7;operand1=alo;operand2=blo;operand3=integer_addend;end
   default:op=7;
  endcase
  insn=32'h0000002b|({29'd0,op}<<12);
  if(op==1||op==2||op==5||op==6)insn=insn|(32'd5<<15);
  if(op==1||op==2||op==6)insn=insn|(32'd6<<20);
  if(op==3||op==4)insn=insn|({29'd0,round_mode}<<25);
  if(command==6)insn=insn|(32'd1<<25);
 end
 xc_acc_unit accumulator(.clk(clk),.reset(reset),.flush(1'b0),
  .req_valid(busy&&!waiting),.req_ready(req_ready),.req_insn(insn),.req_a(operand1),.req_b(operand2),.req_c(operand3),
  .resp_valid(resp_valid),.resp_ready(waiting),.resp_result(resp_result),.resp_illegal(resp_illegal));
 function automatic [31:0] merge_bytes(input [31:0] old_value,input [31:0] new_value,input [3:0] byte_enable);
  integer i;begin merge_bytes=old_value;
   for(i=0;i<4;i=i+1)if(byte_enable[i])merge_bytes[i*8+:8]=new_value[i*8+:8];
  end
 endfunction
 wire write_address_ok=(address[31:6]==BASE_ADDR[31:6])&&(address[1:0]==0);
 wire read_address_ok=(s_araddr[31:6]==BASE_ADDR[31:6])&&(s_araddr[1:0]==0);
 always @(posedge clk)begin
  if(reset)begin
   aw_pending<=0;w_pending<=0;address<=0;data<=0;strobe<=0;s_bresp<=0;s_bvalid<=0;
   s_rdata<=0;s_rresp<=0;s_rvalid<=0;alo<=0;ahi<=0;blo<=0;bhi<=0;
   result_lo<=0;result_hi<=0;flags<=0;context_index<=0;context_data<=0;
   integer_addend<=0;last_illegal<=0;command<=0;round_mode<=0;phase<=0;busy<=0;waiting<=0;
  end else begin
   if(s_bvalid&&s_bready)s_bvalid<=0;
   if(s_rvalid&&s_rready)s_rvalid<=0;
   if(s_awvalid&&s_awready)begin address<=s_awaddr;aw_pending<=1;end
   if(s_wvalid&&s_wready)begin data<=s_wdata;strobe<=s_wstrb;w_pending<=1;end
   if(aw_pending&&w_pending&&!busy&&!s_bvalid)begin
    aw_pending<=0;w_pending<=0;s_bvalid<=1;s_bresp<=0;
    if(!write_address_ok)s_bresp<=2;
    else if(strobe!=0)case(address[5:2])
     0:if(strobe!=15||data[31:7]!=0||data[3]!=0||data[2:0]>6||
          (data[2:0]==2?data[6:4]>4:data[6:4]!=0))s_bresp<=2;
       else begin command<=data[2:0];round_mode<=data[6:4];phase<=0;busy<=1;waiting<=0;s_bvalid<=0;last_illegal<=0;end
     2:alo<=merge_bytes(alo,data,strobe);
     3:ahi<=merge_bytes(ahi,data,strobe);
     4:blo<=merge_bytes(blo,data,strobe);
     5:bhi<=merge_bytes(bhi,data,strobe);
     9:context_index<=merge_bytes(context_index,data,strobe);
     10:context_data<=merge_bytes(context_data,data,strobe);
     11:integer_addend<=merge_bytes(integer_addend,data,strobe);
     default:s_bresp<=2;
    endcase
   end
   if(busy&&!waiting&&req_ready)waiting<=1;
   if(waiting&&resp_valid)begin
    waiting<=0;
    if(resp_illegal)begin busy<=0;last_illegal<=1;s_bvalid<=1;s_bresp<=2;end
    else begin
     if(command==0)begin result_lo<=0;result_hi<=0;flags<=0;end
     if(command==2)case(phase)
      0:result_lo<=resp_result;1:result_hi<=resp_result;2:flags<=resp_result;default:;
     endcase
     if(command==3)context_data<=resp_result;
     if(command==5||command==6)result_lo<=resp_result;
     if((command==1&&phase==0)||(command==2&&phase<2))phase<=phase+1'b1;
     else begin busy<=0;s_bvalid<=1;s_bresp<=0;end
    end
   end
   if(s_arvalid&&s_arready)begin
    s_rvalid<=1;s_rresp<=0;s_rdata<=0;
    if(!read_address_ok)s_rresp<=2;
    else case(s_araddr[5:2])
     1:s_rdata<={30'd0,last_illegal,busy};
     2:s_rdata<=alo;3:s_rdata<=ahi;4:s_rdata<=blo;5:s_rdata<=bhi;
     6:s_rdata<=result_lo;7:s_rdata<=result_hi;8:s_rdata<=flags;
     9:s_rdata<=context_index;10:s_rdata<=context_data;11:s_rdata<=integer_addend;
     default:s_rresp<=2;
    endcase
   end
  end
 end
endmodule
