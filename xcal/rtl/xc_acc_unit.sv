// SPDX-License-Identifier: MIT
// CUSTOM-1 exact reductions and integer multiply/add/carry.
// One multiplier feeds the binary64 accumulator or the integer carry stream.
// Register context addresses; cache normalization across rounding modes.
// A <=22-bit product alignment fits the complete 106-bit product in 4 words;
// skip the known-zero fifth word (carry/borrow propagation remains unchanged).
// The default parallel multiplier also removes serial partial-product state;
// SERIAL_MUL=1 remains a measured DSP/resource alternative.
// Flush cancels the outstanding response AND clears the entire context.
module xc_acc_unit #(parameter SERIAL_MUL=0, CACHE_NORMALIZATION=1, TRIM_PRODUCT=1)(
    input wire clk, reset, flush,
    input wire req_valid, output wire req_ready,
    input wire [31:0] req_insn, req_a, req_b, req_c,
    output wire resp_valid, input wire resp_ready,
    output reg [31:0] resp_result, output reg resp_illegal
);
    localparam WORDS=134;
    localparam [2:0] IDLE=0, PRODUCT=1, ADD=2, SCAN=3, ROUND=4, RESPONSE=5, CONTEXT_READ=6, INTEGER_MAC=7;
    reg [2:0] state;
    // The ABI returns two 32-bit halves. Retain the already rounded binary64
    // result until arithmetic/context state or rounding mode changes.
    // Cached state is microarchitectural and is never part of context images.
    // Exact exponent bounds: a product occupies at most 5 words starting
    // at floor(align_shift/32). Up to 2^32-1 products add at most one more
    // word of magnitude. Below the smallest start word all bits are zero.
    // Thus rounding scans only [scan_low,scan_high], including every possible
    // carry bit. Context writes conservatively restore the full scan range.
    // The 140-word context also includes the independent integer carry.
    reg [7:0] scan_low,scan_high;
    reg cache_valid;
    reg [2:0] cache_mode;
    reg [63:0] cache_value;
    reg [7:0] index;
    reg [31:0] acc[0:WORDS-1];
    reg [WORDS-1:0] occupied,implicit_ones;
    // Unmaterialized words can be zero or sign-extension ones. Once a carry
    // reaches the proven magnitude bound, every higher word is the result's
    // sign extension; update its bitmap instead of walking the remaining RAM.
    wire [WORDS-1:0] upper_mask=(~{WORDS{1'b0}}) << (index+8'd1);
    wire accumulator_negative=occupied[WORDS-1]?acc[WORDS-1][31]:implicit_ones[WORDS-1];
    reg [31:0] count, special, flags, operand_lo, operand_hi;
    reg [31:0] integer_carry, integer_addend;
    reg integer_product;
    wire [2:0] operation=req_insn[14:12];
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
        wire [52:0] left_factor = operation==7 ? {21'd0,req_a} : {|operand_hi[30:20],operand_hi[19:0],operand_lo};
        wire [52:0] right_factor = operation==7 ? {21'd0,req_b} : {|req_b[30:20],req_b[19:0],req_a};
        assign product=left_factor*right_factor;
    end endgenerate
    reg [11:0] align_shift;
    wire [7:0] product_low={1'b0,align_shift[11:5]};
    wire [7:0] product_high=product_low+8'd5;
    reg [159:0] digits;
    wire [63:0] integer_sum = digits[63:0] + {32'd0,integer_addend} + {32'd0,integer_carry};
    reg [2:0] remaining;
    reg subtract, carry;
    wire [7:0] read_index=index;
    wire [31:0] word_value=occupied[read_index] ? acc[read_index] : {32{implicit_ones[read_index]}};
    wire [32:0] digit_sum=subtract ?
        {1'b0,word_value}-{1'b0,digits[31:0]}-{32'd0,carry} :
        {1'b0,word_value}+{1'b0,digits[31:0]}+{32'd0,carry};

    wire [6:0] rounding=req_insn[31:25];
    wire [4:0] rs1=req_insn[19:15], rs2=req_insn[24:20];
    wire unused_rd = &{1'b0,req_insn[11:7]}; // Writeback belongs to the CPU.
    wire legal=req_insn[6:0]==7'h2b &&
        (operation==7 ? req_insn[26]==0 :
         ((operation==3 || operation==4) ? (rounding<=4 && rs1==0 && rs2==0) : rounding==0)) &&
        (operation!=0 || (rs1==0 && rs2==0)) && (operation!=5 || rs2==0) &&
        ((operation!=5 && operation!=6) || req_a<WORDS+6);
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
    reg signed [13:0] top_exponent;
    reg [6:0] top_cut;
    wire [32:0] magnitude_digit={1'b0,(negative?~word_value:word_value)}+{32'd0,neg_carry};
    wire [95:0] next_window={magnitude_digit[31:0],window[95:32]};
    wire next_sticky=low_sticky || (|window[31:0]);
    reg [63:0] rounded;
    reg [31:0] round_flags;
    reg [53:0] significand;
    reg guard_bit, sticky_bit, inexact_bit, increment_bit, infinite_result;
    reg signed [13:0] exponent;
    // A balanced five-level encoder replaces a 32-way priority chain.
    function automatic [4:0] highest_bit(input [31:0] value);
        reg [15:0] half_word;
        reg [7:0] byte_value;
        reg [3:0] nibble;
        reg [1:0] pair;
        begin
            highest_bit[4]=|value[31:16];
            half_word=highest_bit[4]?value[31:16]:value[15:0];
            highest_bit[3]=|half_word[15:8];
            byte_value=highest_bit[3]?half_word[15:8]:half_word[7:0];
            highest_bit[2]=|byte_value[7:4];
            nibble=highest_bit[2]?byte_value[7:4]:byte_value[3:0];
            highest_bit[1]=|nibble[3:2];
            pair=highest_bit[1]?nibble[3:2]:nibble[1:0];
            highest_bit[0]=pair[1];
        end
    endfunction
    wire [4:0] magnitude_leading=highest_bit(magnitude_digit[31:0]);
    wire signed [13:0] magnitude_exponent=$signed({1'b0,index,magnitude_leading})-14'sd1125;
    wire magnitude_subnormal=index<35 || (index==35 && magnitude_leading<=5);
    // The subnormal cut is 1138 - 32*index. Below word 33 every
    // discarded bit is sticky; only words 33, 34, 35 need cuts 82, 50, 18.
    wire [6:0] magnitude_cut=index<33 ? 7'd127 :
        magnitude_subnormal ? {~index[1:0],5'd18} : 7'd12+{2'd0,magnitude_leading};

    assign req_ready=state==IDLE && !reset && !flush;
    assign resp_valid=state==RESPONSE && !reset && !flush;

    // Normalize only the three words around the leading nonzero word. A
    // serial scan retains the OR of all lower discarded words. No 4288-bit
    // barrel shifter, leading-zero detector, negator or adder is synthesized.
    always @* begin
        rounded=64'd0;round_flags=0;significand=0;
        guard_bit=0;sticky_bit=0;inexact_bit=0;increment_bit=0;
        exponent=0;infinite_result=0;
        if(special[1] || (special[2] && special[3])) begin
            rounded=64'h7ff8000000000000;round_flags=16;
        end else if(special[0]) rounded=64'h7ff8000000000000;
        else if(special[2] || special[3]) rounded={special[3],11'h7ff,52'd0};
        else if(!nonzero) begin
            rounded[63]=(special[5] && !special[4] && !special[6]) ||
                ((special[6] || (special[4] && special[5])) && round_mode==2);
        end else begin
            exponent=top_exponent;
            if(top_cut>96) begin significand=0;sticky_bit=1;end
            else begin
                significand=54'(top_window>>top_cut);
                guard_bit=top_window[top_cut-7'd1];
                // A shift of constant ones makes the low (cut-1)-bit mask
                // without a 96-bit subtractor on the rounding critical path.
                sticky_bit=top_sticky || (|(top_window & ({96{1'b1}}>>(7'd97-top_cut))));
            end
            inexact_bit=guard_bit||sticky_bit;
            increment_bit=(round_mode==0 && guard_bit && (sticky_bit||significand[0])) ||
                (round_mode==4 && guard_bit) || (round_mode==3 && !negative && inexact_bit) ||
                (round_mode==2 && negative && inexact_bit);
            // Compute +1 independently of the guard/sticky decision. A mux
            // then selects it; the sticky reduction does not feed a 54-bit
            // carry chain before exponent adjustment.
            if(increment_bit)significand=significand+54'd1;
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
            integer_carry<=0;integer_addend<=0;integer_product<=0;
            state<=IDLE;occupied<=0;implicit_ones<=0;count<=0;special<=0;flags<=0;
            operand_lo<=0;operand_hi<=0;ma<=0;mb<=0;align_shift<=0;
            product_phase<=0;product_acc<=0;
            digits<=0;index<=0;remaining<=0;subtract<=0;carry<=0;
            negative<=0;neg_carry<=0;round_mode<=0;round_high<=0;
            window<=0;top_window<=0;low_sticky<=0;top_sticky<=0;
            nonzero<=0;top_exponent<=0;top_cut<=0;resp_result<=0;resp_illegal<=0;
        end else case(state)
        IDLE:if(req_valid)begin
            resp_result<=0;resp_illegal<=!legal;
            state<=RESPONSE;
            if(legal)case(operation)
            0:begin integer_carry<=0;scan_low<=133;scan_high<=0;cache_valid<=0;occupied<=0;implicit_ones<=0;count<=0;special<=0;flags<=0;operand_lo<=0;operand_hi<=0;end
            1:begin operand_lo<=req_a;operand_hi<=req_b;end
            2:begin
                integer_product<=0;cache_valid<=0;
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
                        // Register the 106-bit product before alignment. The
                        // multiplier and barrel shifter occupy separate paths;
                        // integer MAC still uses its original two stages.
                        if(!SERIAL_MUL)product_acc<=product;
                        state<=PRODUCT;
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
                    nonzero<=0;index<=scan_low;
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
                    WORDS+5:resp_result<=integer_carry;
                    default:resp_result<=0;
                endcase
            end
            6:begin
                scan_low<=0;scan_high<=133;cache_valid<=0;
                if(req_a<WORDS)begin acc[req_a]<=req_b;occupied[req_a]<=1;end
                else case(req_a)
                    WORDS:count<=req_b;
                    WORDS+1:special<=req_b;
                    WORDS+2:flags<=req_b;
                    WORDS+3:operand_lo<=req_b;
                    WORDS+4:operand_hi<=req_b;
                    WORDS+5:integer_carry<=req_b;
                    default:begin end
                endcase
            end
            7:begin
                integer_addend<=req_c;integer_product<=1;
                // START supplies a zero incoming carry without clearing the
                // floating-point context or issuing a separate instruction.
                if(req_insn[25])integer_carry<=0;
                if(SERIAL_MUL)begin
                    ma<={21'd0,req_a};mb<={21'd0,req_b};
                    product_phase<=0;product_acc<=0;state<=PRODUCT;
                end else begin digits<={54'd0,product};state<=INTEGER_MAC;end
            end
            default:begin end
            endcase
        end
        INTEGER_MAC:begin
            resp_result<=integer_sum[31:0];integer_carry<=integer_sum[63:32];state<=RESPONSE;
        end
        CONTEXT_READ:begin resp_result<=word_value;state<=RESPONSE;end
        PRODUCT:begin
            if(!integer_product)begin
                if(product_low<scan_low)scan_low<=product_low;
                if(product_high>scan_high)scan_high<=product_high;
            end
            if(SERIAL_MUL && product_phase!=3)begin
                product_acc<=product;product_phase<=product_phase+1;
            end else if(integer_product)begin
                digits<={54'd0,product};state<=INTEGER_MAC;
            end else begin
                digits<={54'd0,(SERIAL_MUL?product:product_acc)}<<align_shift[4:0];
                index<={1'b0,align_shift[11:5]};
                remaining<=(TRIM_PRODUCT && align_shift[4:0]<=22)?4:5;state<=ADD;
            end
        end
        ADD:begin
            acc[index]<=digit_sum[31:0];occupied[index]<=1;
            digits<=digits>>32;carry<=digit_sum[32];
            if(remaining<=1 && digit_sum[32] && index==scan_high && index<WORDS-1)begin
                occupied<=(occupied | ({{(WORDS-1){1'b0}},1'b1} << index)) & ~upper_mask;
                implicit_ones<=(implicit_ones & ~upper_mask) | (digit_sum[31]?upper_mask:{WORDS{1'b0}});
                state<=RESPONSE;
            end else if(remaining>1 || (digit_sum[32] && index<WORDS-1))begin
                index<=index+1;if(remaining!=0)remaining<=remaining-1;
            end else state<=RESPONSE;
        end
        SCAN:begin
            window<=next_window;low_sticky<=next_sticky;neg_carry<=magnitude_digit[32];
            if(magnitude_digit[31:0]!=0)begin
                top_window<=next_window;top_sticky<=next_sticky;nonzero<=1;
                // Normalize the winning word during the existing scan cycle.
                // ROUND only shifts and rounds; no extra pipeline cycle.
                top_exponent<=magnitude_exponent;top_cut<=magnitude_cut;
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
