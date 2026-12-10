// SPDX-License-Identifier: MIT
// Cost ablation: implement only CUSTOM-0 XUMAC.LO/HI, same handshake/latency.
module xcal_umac_unit(
    input wire clk,reset,flush,req_valid,output wire req_ready,
    input wire [31:0] req_insn,req_a,req_b,req_c,
    output wire resp_valid,input wire resp_ready,
    output reg [31:0] resp_result,output reg resp_illegal
);
    localparam [1:0] IDLE=0,MULTIPLY=1,ADD=2,RESPONSE=3;
    reg [1:0] state;reg [31:0] a,b,c;reg [63:0] product;reg high;
    wire legal=req_insn[6:0]==7'h0b && req_insn[26:25]==0 &&
        (req_insn[14:12]==4 || req_insn[14:12]==5);
    wire unused_register_fields=&{1'b0,req_insn[31:27],req_insn[24:15],req_insn[11:7]};
    wire [63:0] sum=product+{32'd0,c};
    assign req_ready=state==IDLE&&!reset&&!flush;
    assign resp_valid=state==RESPONSE&&!reset&&!flush;
    always @(posedge clk)begin
        if(reset||flush)begin state<=IDLE;a<=0;b<=0;c<=0;product<=0;high<=0;resp_result<=0;resp_illegal<=0;end
        else case(state)
        IDLE:if(req_valid)begin
            resp_illegal<=!legal;resp_result<=0;
            if(legal)begin a<=req_a;b<=req_b;c<=req_c;high<=req_insn[12];state<=MULTIPLY;end
            else state<=RESPONSE;
        end
        MULTIPLY:begin product<=a*b;state<=ADD;end
        ADD:begin resp_result<=high?sum[63:32]:sum[31:0];state<=RESPONSE;end
        RESPONSE:if(resp_ready)state<=IDLE;
        default:state<=IDLE;
        endcase
    end
endmodule
