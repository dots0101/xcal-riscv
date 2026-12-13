// SPDX-License-Identifier: MIT
// Area control for T4. Keep the full CPU decoder, handshake and forwarding.
// Accept unsigned IMAC, START, CLEAR, and GET/SET of the carry word only.
    localparam IDLE=0, MAC=1, RESPONSE=2;
    reg [1:0] state;
    reg [63:0] product;
    reg [31:0] carry_word, addend;
    wire [63:0] sum=product+{32'b0,carry_word}+{32'b0,addend};
    wire [2:0] op=req_insn[14:12];
    wire legal=req_insn[6:0]==7'h2b && (op==7 ? !req_insn[26] :
        req_insn[31:25]==0 && ((op==0 && req_insn[24:15]==0) ||
        (req_a==139 && ((op==5 && req_insn[24:20]==0) || op==6))));
    assign req_ready=state==IDLE && !reset && !flush;
    assign resp_valid=state==RESPONSE && !reset && !flush;
    always @(posedge clk) begin
        if(reset || flush) begin
            state<=IDLE; carry_word<=0; product<=0; addend<=0;
            resp_illegal<=0; resp_result<=0;
        end else case (state)
        IDLE: if(req_valid) begin
            resp_illegal<=!legal; resp_result<=0; state<=RESPONSE;
            if(legal) case(op)
              0: carry_word<=0;
              5: resp_result<=carry_word;
              6: carry_word<=req_b;
              7: begin
                  product<=req_a*req_b;addend<=req_c;
                  if(req_insn[25])carry_word<=0;
                  state<=MAC;
              end
              default: begin end
            endcase
        end
        MAC: begin resp_result<=sum[31:0];carry_word<=sum[63:32];state<=RESPONSE;end
        RESPONSE: if(resp_ready)state<=IDLE;
        default:state<=IDLE;
        endcase
    end
endmodule
