// SPDX-License-Identifier: MIT
// CUSTOM-1: binary64 exact sum of products. Four-bank 128-bit updates.
// Banked centralized accumulation is prior art: Koenig et al., ARITH 2017,
// section III.G.2. This candidate measures a 128-bit datapath with the same
// RV32 interface, full numerical contract, context and V5 readout logic.
// V10 registers context-word read addresses, removing a request-to-RAM-to-add
// timing path. Context-word reads take one extra cycle; numerical operations
// and metadata reads retain their timing. V9 shares one adder between addition and subtraction and accepts the
// parallel product without an extra staging cycle. V5 reuses the normalized magnitude when only the rounding mode changes.
// A <=22-bit product alignment fits the complete 106-bit product in 4 words;
// skip the known-zero fifth word (carry/borrow propagation remains unchanged).
// The default parallel multiplier also removes serial partial-product state;
// SERIAL_MUL=1 remains a measured DSP/resource alternative.
// Flush cancels the outstanding response AND clears the entire context.
module xc_acc_v10_unit #(parameter SERIAL_MUL=0, CACHE_NORMALIZATION=1, TRIM_PRODUCT=1)(
    input wire clk, reset, flush,
    input wire req_valid, output wire req_ready,
    input wire [31:0] req_insn, req_a, req_b,
    output wire resp_valid, input wire resp_ready,
    output reg [31:0] resp_result, output reg resp_illegal
);
    localparam WORDS=134;
    localparam [2:0] IDLE=0, PRODUCT=1, ADD=2, SCAN=3, ROUND=4, RESPONSE=5, CONTEXT_READ=6;
    reg [2:0] state;
    // The ABI returns two 32-bit halves. Retain the already rounded binary64
    // result until arithmetic/context state or rounding mode changes.
    // Cached state is microarchitectural and is never part of context images.
    // Exact exponent bounds: a product occupies at most 5 words starting
    // at floor(align_shift/32). Up to 2^32-1 products add at most one more
    // word of magnitude. Below the smallest start word all bits are zero.
    // Thus rounding scans only [scan_low,scan_high], including every possible
    // carry bit. Context writes conservatively restore the full scan range.
    // Arithmetic and the architectural 139-word context are unchanged.
    reg [7:0] scan_low,scan_high;
    reg cache_valid;
    reg [2:0] cache_mode;
    reg [63:0] cache_value;
    reg [7:0] index;
    localparam BANKS=4, DEPTH=(WORDS+BANKS-1)/BANKS;
    wire [31:0] bank_value[0:BANKS-1];
    wire [31:0] last_word;
    reg [WORDS-1:0] occupied,implicit_ones;
    // Unmaterialized words can be zero or sign-extension ones. Once a carry
    // reaches the proven magnitude bound, every higher word is the result's
    // sign extension; update its bitmap instead of walking the remaining RAM.
    wire [WORDS-1:0] upper_mask=(~{WORDS{1'b0}}) << (index+8'd4);
    wire [WORDS-1:0] write_mask={{(WORDS-4){1'b0}},4'b1111} << index;
    wire [7:0] write_end=index+8'd3;
    wire accumulator_negative=occupied[WORDS-1]?last_word[31]:implicit_ones[WORDS-1];
    reg [31:0] count, special, flags, operand_lo, operand_hi;
    reg [52:0] ma, mb;
    reg [1:0] product_phase;
    reg [105:0] product_acc;
    wire [105:0] product;
    generate if(SERIAL_MUL)begin:serial_multiplier
        wire [26:0] pa=product_phase[1]?{1'b0,ma[52:27]}:ma[26:0];
        wire [26:0] pb=product_phase[0]?{1'b0,mb[52:27]}:mb[26:0];
        wire [53:0] partial_product=pa*pb;
        wire [105:0] term=product_phase==0?{52'd0,partial_product}:
            product_phase==3?{partial_product[51:0],54'd0}:{25'd0,partial_product,27'd0};
        assign product=(product_phase==0?106'd0:product_acc)+term;
    end else begin:parallel_multiplier
        assign product={|operand_hi[30:20],operand_hi[19:0],operand_lo}*{|req_b[30:20],req_b[19:0],req_a};
    end endgenerate
    reg [11:0] align_shift;
    wire [7:0] product_low={1'b0,align_shift[11:5]};
    wire [7:0] product_high=product_low+8'd5;
    reg [159:0] digits;
    reg [2:0] remaining;
    reg subtract, carry;
    wire [7:0] read_index=index;
    wire [31:0] word_value=bank_value[read_index[1:0]];
    wire [127:0] add_words={bank_value[2'(read_index[1:0]+3)],
                           bank_value[2'(read_index[1:0]+2)],
                           bank_value[2'(read_index[1:0]+1)],word_value};
    // A-B-borrow = A+(~B)+(1-borrow). The high bit becomes a
    // borrow by inversion in subtraction mode; the low 128 bits are shared.
    wire [127:0] addend=digits[127:0]^{128{subtract}};
    wire [128:0] unsigned_sum={1'b0,add_words}+{1'b0,addend}+{128'd0,carry^subtract};
    wire [128:0] digit_sum={unsigned_sum[128]^subtract,unsigned_sum[127:0]};

    wire [2:0] operation=req_insn[14:12];
    wire [6:0] rounding=req_insn[31:25];
    wire [4:0] rs1=req_insn[19:15], rs2=req_insn[24:20];
    wire unused_rd = &{1'b0,req_insn[11:7]}; // Writeback belongs to the CPU.
    wire legal=req_insn[6:0]==7'h2b && operation!=7 &&
        ((operation==3 || operation==4) ? (rounding<=4 && rs1==0 && rs2==0) : rounding==0) &&
        (operation!=0 || (rs1==0 && rs2==0)) && (operation!=5 || rs2==0) &&
        ((operation!=5 && operation!=6) || req_a<WORDS+5);
    // Consecutive words occupy distinct banks. Each bank has one read and
    // one write port; rotate their values into increasing word order above.
    // The final two padded words are never architectural state.
    generate for(genvar b=0;b<BANKS;b=b+1)begin:bank
        reg [31:0] memory[0:DEPTH-1];
        wire [7:0] at={read_index[7:2],2'b00}+8'(b)+
                      ((2'(b)<read_index[1:0])?8'd4:8'd0);
        wire [1:0] lane=2'(b)-index[1:0];
        assign bank_value[b]=at>=WORDS ? 32'd0 :
            occupied[at] ? memory[at[7:2]] : {32{implicit_ones[at]}};
        if(b==(WORDS-1)%BANKS)assign last_word=memory[(WORDS-1)/BANKS];
        always @(posedge clk)if(!reset && !flush)begin
            if(state==ADD && at<WORDS)
                memory[at[7:2]]<=digit_sum[32*lane+:32];
            else if(state==IDLE && req_valid && legal && operation==6 &&
                    req_a<WORDS && req_a[1:0]==2'(b))
                memory[req_a[7:2]]<=req_b;
        end
    end endgenerate
    wire [10:0] ea=operand_hi[30:20], eb=req_b[30:20];
    wire [51:0] fa={operand_hi[19:0],operand_lo}, fb={req_b[19:0],req_a};
    wire nan_a=(&ea) && (|fa), nan_b=(&eb) && (|fb);
    wire zero_a=(ea==0 && fa==0), zero_b=(eb==0 && fb==0);
    wire neg_product=operand_hi[31]^req_b[31];
    wire [11:0] ea_effective=ea==0?12'd1:{1'b0,ea};
    wire [11:0] eb_effective=eb==0?12'd1:{1'b0,eb};

    wire [11:0] incoming_shift=ea_effective+eb_effective-12'd2;
    wire [7:0] incoming_low={1'b0,incoming_shift[11:5]};
    wire [7:0] incoming_high=incoming_low+8'd5;

    reg negative, neg_carry;
    reg [2:0] round_mode;
    reg round_high;
    reg [95:0] window, top_window;
    reg low_sticky, top_sticky, nonzero;
    reg [7:0] top_index;
    wire [32:0] magnitude_digit={1'b0,(negative?~word_value:word_value)}+{32'd0,neg_carry};
    wire [95:0] next_window={magnitude_digit[31:0],window[95:32]};
    wire next_sticky=low_sticky || (|window[31:0]);
    reg [63:0] rounded;
    reg [31:0] round_flags;
    reg [63:0] significand;
    reg guard_bit, sticky_bit, inexact_bit, increment_bit, infinite_result;
    integer k, j, high_bit, exponent, cut;

    assign req_ready=state==IDLE && !reset && !flush;
    assign resp_valid=state==RESPONSE && !reset && !flush;

    // Normalize only the three words around the leading nonzero word. A
    // serial scan retains the OR of all lower discarded words. No 4288-bit
    // barrel shifter, leading-zero detector, negator or adder is synthesized.
    always @* begin
        rounded=64'd0;round_flags=0;significand=0;
        guard_bit=0;sticky_bit=0;inexact_bit=0;increment_bit=0;
        k=0;high_bit=0;exponent=0;cut=0;infinite_result=0;
        if(special[1] || (special[2] && special[3])) begin
            rounded=64'h7ff8000000000000;round_flags=16;
        end else if(special[0]) rounded=64'h7ff8000000000000;
        else if(special[2] || special[3]) rounded={special[3],11'h7ff,52'd0};
        else if(!nonzero) begin
            rounded[63]=(special[5] && !special[4] && !special[6]) ||
                ((special[6] || (special[4] && special[5])) && round_mode==2);
        end else begin
            for(j=0;j<32;j=j+1) if(top_window[64+j]) k=j;
            high_bit=top_index*32+k;
            exponent=high_bit-1125;
            cut=exponent<=0 ? 1074-(int'(top_index)-2)*32 : 64+k-52;
            if(cut>96) begin significand=0;sticky_bit=1;end
            else begin
                significand=64'(top_window>>cut);
                guard_bit=top_window[cut-1];
                sticky_bit=top_sticky || (|(top_window & ((96'd1<<(cut-1))-96'd1)));
            end
            inexact_bit=guard_bit||sticky_bit;
            increment_bit=(round_mode==0 && guard_bit && (sticky_bit||significand[0])) ||
                (round_mode==4 && guard_bit) || (round_mode==3 && !negative && inexact_bit) ||
                (round_mode==2 && negative && inexact_bit);
            significand=significand+{63'd0,increment_bit};
            if(exponent<=0) begin
                exponent=significand[52]?1:0;
                if(inexact_bit)round_flags=exponent==0?3:1;
            end else begin
                if(significand[53])begin significand=significand>>1;exponent=exponent+1;end
                if(inexact_bit)round_flags=1;
            end
            if(exponent>=2047) begin
                infinite_result=(round_mode==0 || round_mode==4 ||
                    (round_mode==3 && !negative) || (round_mode==2 && negative));
                rounded={negative, (infinite_result?63'h7ff0000000000000:63'h7fefffffffffffff)};
                round_flags=5;
            end else rounded={negative,exponent[10:0],significand[51:0]};
        end
    end

    always @(posedge clk) begin
        if(reset || flush) begin
            cache_valid<=0;cache_mode<=0;cache_value<=0;scan_low<=133;scan_high<=0;
            state<=IDLE;occupied<=0;implicit_ones<=0;count<=0;special<=0;flags<=0;
            operand_lo<=0;operand_hi<=0;ma<=0;mb<=0;align_shift<=0;
            product_phase<=0;product_acc<=0;
            digits<=0;index<=0;remaining<=0;subtract<=0;carry<=0;
            negative<=0;neg_carry<=0;round_mode<=0;round_high<=0;
            window<=0;top_window<=0;low_sticky<=0;top_sticky<=0;
            nonzero<=0;top_index<=0;resp_result<=0;resp_illegal<=0;
        end else case(state)
        IDLE:if(req_valid)begin
            resp_result<=0;resp_illegal<=!legal;
            state<=RESPONSE;
            if(legal)case(operation)
            0:begin scan_low<=133;scan_high<=0;cache_valid<=0;occupied<=0;implicit_ones<=0;count<=0;special<=0;flags<=0;operand_lo<=0;operand_hi<=0;end
            1:begin operand_lo<=req_a;operand_hi<=req_b;end
            2:begin
                cache_valid<=0;
                if(count==32'hffffffff)special<=special|32'd3;
                else begin
                    count<=count+1;
                    if(nan_a||nan_b)begin
                        special<=special | 32'd1 |
                            (((nan_a&&!fa[51])||(nan_b&&!fb[51]))?32'd2:32'd0);
                    end else if((&ea)||(&eb))begin
                        if(zero_a||zero_b)special<=special|32'd3;
                        else special<=special|(neg_product?32'd8:32'd4);
                    end else if(zero_a||zero_b)special<=special|(neg_product?32'd32:32'd16);
                    else begin
                        special<=special|32'd64;
                        ma<={ea!=0,fa};mb<={eb!=0,fb};
                        product_phase<=0;product_acc<=0;
                        align_shift<=ea_effective+eb_effective-12'd2;
                        subtract<=neg_product;carry<=0;
                        if(SERIAL_MUL)state<=PRODUCT;
                        else begin
                            digits<={54'd0,product}<<incoming_shift[4:0];
                            index<=incoming_low;
                            remaining<=(TRIM_PRODUCT && incoming_shift[4:0]<=22)?4:5;
                            if(incoming_low<scan_low)scan_low<=incoming_low;
                            if(incoming_high>scan_high)scan_high<=incoming_high;
                            state<=ADD;
                        end
                    end
                end
            end
            3,4:begin
                round_mode<=rounding[2:0];round_high<=operation==4;
                negative<=accumulator_negative;
                neg_carry<=accumulator_negative;
                if(cache_valid && cache_mode==rounding[2:0])begin
                    resp_result<=operation==4?cache_value[63:32]:cache_value[31:0];
                    // A context/flag write invalidates this cache.
                end else if(CACHE_NORMALIZATION && cache_valid) state<=ROUND;
                else begin
                    window<=0;top_window<=0;low_sticky<=0;top_sticky<=0;
                    nonzero<=0;top_index<=0;index<=scan_low;
                    state<=scan_low>scan_high?ROUND:SCAN;
                end
            end
            5:begin
                if(req_a<WORDS)begin index<=req_a[7:0];state<=CONTEXT_READ;end
                else case(req_a)
                    WORDS:resp_result<=count;
                    WORDS+1:resp_result<=special;
                    WORDS+2:resp_result<=flags;
                    WORDS+3:resp_result<=operand_lo;
                    WORDS+4:resp_result<=operand_hi;
                    default:resp_result<=0;
                endcase
            end
            6:begin
                scan_low<=0;scan_high<=133;cache_valid<=0;
                if(req_a<WORDS)occupied[req_a]<=1;
                else case(req_a)
                    WORDS:count<=req_b;
                    WORDS+1:special<=req_b;
                    WORDS+2:flags<=req_b;
                    WORDS+3:operand_lo<=req_b;
                    WORDS+4:operand_hi<=req_b;
                    default:begin end
                endcase
            end
            default:begin end
            endcase
        end
        CONTEXT_READ:begin resp_result<=word_value;state<=RESPONSE;end
        PRODUCT:begin
            if(product_low<scan_low)scan_low<=product_low;
            if(product_high>scan_high)scan_high<=product_high;
            if(SERIAL_MUL && product_phase!=3)begin
                product_acc<=product;product_phase<=product_phase+1;
            end else begin
                digits<={54'd0,product}<<align_shift[4:0];
                index<={1'b0,align_shift[11:5]};
                remaining<=(TRIM_PRODUCT && align_shift[4:0]<=22)?4:5;state<=ADD;
            end
        end
        ADD:begin
            occupied<=occupied|write_mask;
            digits<=digits>>128;carry<=digit_sum[128];
            if(remaining<=4 && digit_sum[128] && write_end>=scan_high && write_end<WORDS-1)begin
                occupied<=(occupied|write_mask)&~upper_mask;
                implicit_ones<=(implicit_ones&~upper_mask)|(digit_sum[127]?upper_mask:{WORDS{1'b0}});
                state<=RESPONSE;
            end else if(write_end<WORDS-1 && (remaining>4 || digit_sum[128]))begin
                index<=index+4;remaining<=remaining>4?remaining-4:0;
            end else state<=RESPONSE;
        end
        SCAN:begin
            window<=next_window;low_sticky<=next_sticky;neg_carry<=magnitude_digit[32];
            if(magnitude_digit[31:0]!=0)begin
                top_window<=next_window;top_sticky<=next_sticky;top_index<=index;nonzero<=1;
            end
            if(index==scan_high)state<=ROUND;else index<=index+1;
        end
        ROUND:begin
            cache_valid<=1;cache_value<=rounded;cache_mode<=round_mode;
            resp_result<=round_high?rounded[63:32]:rounded[31:0];flags<=round_flags;state<=RESPONSE;
        end
        RESPONSE:if(resp_ready)state<=IDLE;
        default:state<=IDLE;
        endcase
    end
endmodule
