// SPDX-License-Identifier: MIT
// Single-issue multicycle RV32IM + Xcal. No speculative or privileged state.
module rv32_xcal_core #(
    parameter RESET_PC = 32'h00010000,
    parameter ENABLE_XCAL = 1,
    parameter ENABLE_XACC = 0,
    parameter XCAL_UMAC_ONLY = 0,
    parameter ENABLE_FMA = 0
)(
    input wire clk, reset,
    output reg mem_valid, mem_write,
    output reg [31:0] mem_addr, mem_wdata,
    output reg [3:0] mem_wstrb,
    input wire mem_ready, mem_fault,
    input wire [31:0] mem_rdata,
    output wire trap_valid,
    output reg [31:0] trap_cause, trap_value,
    input wire trap_resume,
    input wire [31:0] trap_return_value,
    output wire [31:0] debug_a0, debug_a1, debug_a2, debug_a7,
    output reg retire_valid,
    output reg [31:0] retire_pc, retire_insn, retire_data,
    output reg [4:0] retire_rd,
    output reg [63:0] cycle_count, instret_count
);
    localparam [3:0] FETCH=0, DECODE=1, EXECUTE=2, MEMORY=3,
        WRITEBACK=4, MULTIPLY=5, DIVIDE=6, XWAIT=7, TRAPPED=8, AWAIT=9, FWAIT=10;
    reg [3:0] state;
    reg [31:0] regs[0:31];
    reg [31:0] pc, ir, ir_pc, next_pc, a, b, c, result;
    reg write_rd, is_store;
    reg [31:0] effective_addr, store_data;
    reg [2:0] memory_kind;
    wire [6:0] opcode=ir[6:0], funct7=ir[31:25];
    wire [2:0] funct3=ir[14:12];
    wire [4:0] rd=ir[11:7], rs1=ir[19:15], rs2=ir[24:20], rs3=ir[31:27];
    wire [31:0] imm_i={{20{ir[31]}},ir[31:20]};
    wire [31:0] imm_s={{20{ir[31]}},ir[31:25],ir[11:7]};
    wire [31:0] imm_b={{19{ir[31]}},ir[31],ir[7],ir[30:25],ir[11:8],1'b0};
    wire [31:0] imm_j={{11{ir[31]}},ir[31],ir[19:12],ir[20],ir[30:21],1'b0};
    wire [31:0] imm_u={ir[31:12],12'd0};
    wire [31:0] load_addr=a+imm_i, store_addr=a+imm_s;
    wire [31:0] branch_target=ir_pc+imm_b, jal_target=ir_pc+imm_j;
    wire [31:0] jalr_target=(a+imm_i)&32'hfffffffe;
    wire [31:0] load_word=mem_rdata >> {effective_addr[1:0],3'b000};
    assign debug_a0=regs[10]; assign debug_a1=regs[11];
    assign debug_a2=regs[12]; assign debug_a7=regs[17];
    assign trap_valid=(state==TRAPPED);
    integer ri;

    // One base-M multiplier handles all signedness combinations. The two
    // explicit extension bits represent signed or unsigned operands exactly.
    reg signed [32:0] m_a, m_b;
    wire signed [65:0] m_product=m_a*m_b;
    reg m_high;

    // Unsigned restoring divide; signs are applied only to final results.
    reg [31:0] d_dividend,d_divisor,d_quotient,d_remainder;
    reg [5:0] d_left;
    reg d_qnegative,d_rnegative,d_want_remainder;
    wire [32:0] d_trial={d_remainder,d_dividend[31]};
    wire [32:0] d_sub=d_trial-{1'b0,d_divisor};
    wire d_take=!d_sub[32];
    wire [31:0] d_next_remainder=d_take?d_sub[31:0]:d_trial[31:0];
    wire [31:0] d_next_quotient={d_quotient[30:0],d_take};

    wire x_ready,x_valid,x_illegal;
    wire [31:0] x_result;
    wire x_request=(state==EXECUTE)&&(opcode==7'h0b)&&ENABLE_XCAL;
    generate if (ENABLE_XCAL && XCAL_UMAC_ONLY) begin: with_umac
        xcal_umac_unit unit(.clk(clk),.reset(reset),.flush(1'b0),
            .req_valid(x_request),.req_ready(x_ready),.req_insn(ir),
            .req_a(a),.req_b(b),.req_c(c),.resp_valid(x_valid),
            .resp_ready(state==XWAIT),.resp_result(x_result),.resp_illegal(x_illegal));
    end else if (ENABLE_XCAL) begin: with_xcal
        xcal_unit unit(.clk(clk),.reset(reset),.flush(1'b0),
            .req_valid(x_request),.req_ready(x_ready),.req_insn(ir),
            .req_a(a),.req_b(b),.req_c(c),.resp_valid(x_valid),
            .resp_ready(state==XWAIT),.resp_result(x_result),.resp_illegal(x_illegal));
    end else begin: without_xcal
        assign x_ready=1'b0; assign x_valid=1'b0;
        assign x_result=32'd0; assign x_illegal=1'b0;
    end endgenerate

    wire acc_ready,acc_valid,acc_illegal;
    wire [31:0] acc_result;
    wire acc_request=(state==EXECUTE)&&(opcode==7'h2b)&&ENABLE_XACC;
    generate if(ENABLE_XACC)begin:with_acc
        xc_acc_v13_unit #(.SERIAL_MUL(0),.CACHE_NORMALIZATION(1),.TRIM_PRODUCT(1)) unit(.clk(clk),.reset(reset),.flush(1'b0),
            .req_valid(acc_request),.req_ready(acc_ready),.req_insn(ir),
            .req_a(a),.req_b(b),.resp_valid(acc_valid),.resp_ready(state==AWAIT),
            .resp_result(acc_result),.resp_illegal(acc_illegal));
    end else begin:without_acc
        assign acc_ready=1'b0;assign acc_valid=1'b0;
        assign acc_result=32'd0;assign acc_illegal=1'b0;
    end endgenerate

    wire fp_ready,fp_valid,fp_illegal;
    wire [31:0] fp_result;
`ifdef XCAL_CVFPU
    generate if(ENABLE_FMA)begin:with_fma
      xc_fp_unit unit(.clk(clk),.reset(reset),.flush(1'b0),
        .req_valid((state==EXECUTE)&&(opcode==7'h5b)),.req_ready(fp_ready),
        .req_insn(ir),.req_a(a),.req_b(b),.resp_valid(fp_valid),
        .resp_ready(state==FWAIT),.resp_result(fp_result),.resp_illegal(fp_illegal));
    end else begin:without_fma
`endif
      assign fp_ready=0;assign fp_valid=0;assign fp_illegal=0;assign fp_result=0;
`ifdef XCAL_CVFPU
    end endgenerate
`endif

    always @* begin
        mem_valid=1'b0; mem_write=1'b0; mem_addr=pc;
        mem_wdata=32'd0; mem_wstrb=4'd0;
        if (!reset) begin
            if (state==FETCH && pc[1:0]==2'b00) begin
                mem_valid=1'b1;
                mem_addr=pc;
            end else if (state==MEMORY) begin
                mem_valid=1'b1;
                mem_write=is_store;
                mem_addr={effective_addr[31:2],2'b00};
                mem_wdata=store_data << {effective_addr[1:0],3'b000};
                if (is_store) begin
                    case(memory_kind)
                        3'd0: mem_wstrb=4'b0001 << effective_addr[1:0];
                        3'd1: mem_wstrb=4'b0011 << effective_addr[1:0];
                        default: mem_wstrb=4'b1111;
                    endcase
                end
            end
        end
    end

    task automatic fault(input [31:0] cause, input [31:0] value);
        begin
            trap_cause<=cause; trap_value<=value; state<=TRAPPED;
            write_rd<=1'b0;
        end
    endtask

    reg branch_taken;
    always @* begin
        case(funct3)
            3'd0: branch_taken=(a==b);
            3'd1: branch_taken=(a!=b);
            3'd4: branch_taken=($signed(a)<$signed(b));
            3'd5: branch_taken=($signed(a)>=$signed(b));
            3'd6: branch_taken=(a<b);
            3'd7: branch_taken=(a>=b);
            default: branch_taken=1'b0;
        endcase
    end

    always @(posedge clk) begin
        if (reset) begin
            state<=FETCH; pc<=RESET_PC; ir<=0; ir_pc<=RESET_PC;
            next_pc<=RESET_PC; a<=0; b<=0; c<=0; result<=0;
            write_rd<=0; is_store<=0; effective_addr<=0;store_data<=0;memory_kind<=0;
            trap_cause<=0;trap_value<=0;retire_valid<=0;
            retire_pc<=0;retire_insn<=0;retire_rd<=0;retire_data<=0;
            cycle_count<=0;instret_count<=0;
            m_a<=0;m_b<=0;m_high<=0;
            d_dividend<=0;d_divisor<=0;d_quotient<=0;d_remainder<=0;d_left<=0;
            d_qnegative<=0;d_rnegative<=0;d_want_remainder<=0;
            for(ri=0;ri<32;ri=ri+1) regs[ri]<=0;
        end else begin
            cycle_count<=cycle_count+64'd1;
            retire_valid<=0;
            regs[0]<=0;
            case(state)
                FETCH: begin
                    if(pc[1:0]!=0) begin ir_pc<=pc;fault(32'd0,pc);end
                    else if(mem_ready) begin
                        if(mem_fault) begin ir_pc<=pc;fault(32'd1,pc);end
                        else begin ir<=mem_rdata;ir_pc<=pc;state<=DECODE;end
                    end
                end
                DECODE: begin
                    a<=rs1==0?32'd0:regs[rs1];
                    b<=rs2==0?32'd0:regs[rs2];
                    c<=rs3==0?32'd0:regs[rs3];
                    next_pc<=ir_pc+32'd4;
                    write_rd<=1'b0;result<=0;state<=EXECUTE;
                end
                EXECUTE: begin
                    case(opcode)
                        7'h37: begin result<=imm_u;write_rd<=1;state<=WRITEBACK;end
                        7'h17: begin result<=ir_pc+imm_u;write_rd<=1;state<=WRITEBACK;end
                        7'h6f: begin
                            if(jal_target[1:0]!=0) fault(0,jal_target);
                            else begin result<=ir_pc+4;write_rd<=1;next_pc<=jal_target;state<=WRITEBACK;end
                        end
                        7'h67: begin
                            if(funct3!=0) fault(2,ir);
                            else if(jalr_target[1:0]!=0) fault(0,jalr_target);
                            else begin result<=ir_pc+4;write_rd<=1;next_pc<=jalr_target;state<=WRITEBACK;end
                        end
                        7'h63: begin
                            if(funct3==2 || funct3==3) fault(2,ir);
                            else if(branch_taken && branch_target[1:0]!=0) fault(0,branch_target);
                            else begin if(branch_taken) next_pc<=branch_target;state<=WRITEBACK;end
                        end
                        7'h13: begin
                            write_rd<=1;state<=WRITEBACK;
                            case(funct3)
                                0: result<=a+imm_i;
                                2: result<=($signed(a)<$signed(imm_i))?32'd1:32'd0;
                                3: result<=(a<imm_i)?32'd1:32'd0;
                                4: result<=a^imm_i;
                                6: result<=a|imm_i;
                                7: result<=a&imm_i;
                                1: if(funct7==0) result<=a<<ir[24:20];else fault(2,ir);
                                5: if(funct7==0) result<=a>>ir[24:20];
                                   else if(funct7==7'h20) result<=$signed(a)>>>ir[24:20];
                                   else fault(2,ir);
                            endcase
                        end
                        7'h33: begin
                            write_rd<=1;
                            if(funct7==1) begin
                                if(!funct3[2]) begin
                                    m_a<={(funct3==1 || funct3==2)?a[31]:1'b0,a};
                                    m_b<={(funct3==1)?b[31]:1'b0,b};
                                    m_high<=funct3!=0;state<=MULTIPLY;
                                end else if(b==0) begin
                                    result<=funct3[1]?a:32'hffffffff;state<=WRITEBACK;
                                end else if(!funct3[0] && a==32'h80000000 && b==32'hffffffff) begin
                                    result<=funct3[1]?32'd0:32'h80000000;state<=WRITEBACK;
                                end else begin
                                    d_dividend<=(!funct3[0] && a[31])?(32'd0-a):a;
                                    d_divisor<=(!funct3[0] && b[31])?(32'd0-b):b;
                                    d_quotient<=0;d_remainder<=0;d_left<=32;
                                    d_qnegative<=!funct3[0] && (a[31]^b[31]);
                                    d_rnegative<=!funct3[0] && a[31];
                                    d_want_remainder<=funct3[1];state<=DIVIDE;
                                end
                            end else if(funct7==0) begin
                                state<=WRITEBACK;
                                case(funct3)
                                    0: result<=a+b;
                                    1: result<=a<<b[4:0];
                                    2: result<=($signed(a)<$signed(b))?32'd1:32'd0;
                                    3: result<=(a<b)?32'd1:32'd0;
                                    4: result<=a^b;
                                    5: result<=a>>b[4:0];
                                    6: result<=a|b;
                                    7: result<=a&b;
                                endcase
                            end else if(funct7==7'h20 && (funct3==0 || funct3==5)) begin
                                if(funct3==0) result<=a-b;else result<=$signed(a)>>>b[4:0];
                                state<=WRITEBACK;
                            end else fault(2,ir);
                        end
                        7'h03: begin
                            if(funct3==3 || funct3==6 || funct3==7) fault(2,ir);
                            else if(((funct3==1 || funct3==5)&&load_addr[0]) ||
                                    (funct3==2 && load_addr[1:0]!=0)) fault(4,load_addr);
                            else begin effective_addr<=load_addr;memory_kind<=funct3;is_store<=0;
                                write_rd<=1;state<=MEMORY;end
                        end
                        7'h23: begin
                            if(funct3>2) fault(2,ir);
                            else if((funct3==1 && store_addr[0]) ||
                                    (funct3==2 && store_addr[1:0]!=0)) fault(6,store_addr);
                            else begin effective_addr<=store_addr;store_data<=b;
                                memory_kind<=funct3;is_store<=1;state<=MEMORY;end
                        end
                        7'h0b: begin
                            if(!ENABLE_XCAL) fault(2,ir);
                            else if(x_ready) begin write_rd<=1;state<=XWAIT;end
                        end
                        7'h2b: begin
                            if(!ENABLE_XACC)fault(2,ir);
                            else if(acc_ready)begin write_rd<=1;state<=AWAIT;end
                        end
                        7'h5b: begin
                            if(!ENABLE_FMA)fault(2,ir);
                            else if(fp_ready)begin write_rd<=1;state<=FWAIT;end
                        end
                        7'h0f: begin
                            if(funct3==0) state<=WRITEBACK; else fault(2,ir);
                        end
                        7'h73: begin
                            if(ir==32'h00000073) fault(11,0);
                            else if(ir==32'h00100073) fault(3,ir_pc);
                            else fault(2,ir);
                        end
                        default: fault(2,ir);
                    endcase
                end
                MULTIPLY: begin
                    result<=m_high?m_product[63:32]:m_product[31:0];state<=WRITEBACK;
                end
                DIVIDE: begin
                    d_remainder<=d_next_remainder;d_quotient<=d_next_quotient;
                    d_dividend<={d_dividend[30:0],1'b0};d_left<=d_left-6'd1;
                    if(d_left==1) begin
                        if(d_want_remainder)
                            result<=d_rnegative?(32'd0-d_next_remainder):d_next_remainder;
                        else result<=d_qnegative?(32'd0-d_next_quotient):d_next_quotient;
                        state<=WRITEBACK;
                    end
                end
                XWAIT: if(x_valid) begin
                    if(x_illegal) fault(2,ir);
                    else begin result<=x_result;state<=WRITEBACK;end
                end
                AWAIT: if(acc_valid)begin
                    if(acc_illegal)fault(2,ir);
                    else begin result<=acc_result;state<=WRITEBACK;end
                end
                FWAIT: if(fp_valid)begin
                    if(fp_illegal)fault(2,ir);
                    else begin result<=fp_result;state<=WRITEBACK;end
                end
                MEMORY: if(mem_ready) begin
                    if(mem_fault) fault(is_store?32'd7:32'd5,effective_addr);
                    else begin
                        if(!is_store) begin
                            case(memory_kind)
                                0: result<={{24{load_word[7]}},load_word[7:0]};
                                1: result<={{16{load_word[15]}},load_word[15:0]};
                                2: result<=load_word;
                                4: result<={24'd0,load_word[7:0]};
                                5: result<={16'd0,load_word[15:0]};
                                default: result<=0;
                            endcase
                        end
                        state<=WRITEBACK;
                    end
                end
                WRITEBACK: begin
                    if(write_rd && rd!=0) regs[rd]<=result;
                    retire_valid<=1;retire_pc<=ir_pc;retire_insn<=ir;
                    retire_rd<=write_rd?rd:5'd0;retire_data<=(write_rd && rd!=0)?result:32'd0;
                    instret_count<=instret_count+64'd1;pc<=next_pc;state<=FETCH;
                end
                TRAPPED: if(trap_resume && trap_cause==11) begin
                    regs[10]<=trap_return_value;pc<=ir_pc+4;state<=FETCH;
                end
                default: fault(2,ir);
            endcase
        end
    end
endmodule
