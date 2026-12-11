// SPDX-License-Identifier: MIT
// Xcal v1 execution unit. See ../SPEC.md for the architectural contract.
// The register file, destination tracking, and architectural trap are in the
// parent CPU. This block contains no memory or hidden architectural state.
module xcal_unit (
    input  wire        clk,
    input  wire        reset,
    input  wire        flush,
    input  wire        req_valid,
    output wire        req_ready,
    input  wire [31:0] req_insn,
    input  wire [31:0] req_a,
    input  wire [31:0] req_b,
    input  wire [31:0] req_c,
    output wire        resp_valid,
    input  wire        resp_ready,
    output reg  [31:0] resp_result,
    output reg         resp_illegal
);
    localparam [2:0] IDLE = 3'd0, MULTIPLY = 3'd1,
                     ROUND = 3'd2, SQRT = 3'd3, RESPONSE = 3'd4;
    reg [2:0] state;
    reg signed [32:0] mul_lhs;
    reg signed [31:0] mul_rhs;
    reg signed [64:0] product;
    reg signed [64:0] addend;
    reg [1:0] format;
    reg trap_half;
    reg [2:0] saved_operation;

    // One multiplier shared by MAC, DIFF, and TRAP. The 33rd lhs bit retains
    // the carry/borrow of the pre-add; dropping it would corrupt extremes.
    wire signed [64:0] mul_value = mul_lhs * mul_rhs;
    wire signed [64:0] accum_value = product + addend;
    wire signed [32:0] a_ext = {req_a[31], req_a};
    wire signed [32:0] b_ext = {req_b[31], req_b};
    wire signed [64:0] c_ext = {{33{req_c[31]}}, req_c};
    wire [2:0] operation = req_insn[14:12];
    wire [1:0] req_format = req_insn[26:25];
    wire decode_illegal = (req_insn[6:0] != 7'h0b) ||
        (operation > 3'd5) ||
        ((operation >= 3'd4) && (req_format != 2'd0)) ||
        ((operation == 3'd3) &&
         ((req_insn[24:20] != 5'd0) || (req_insn[31:27] != 5'd0)));

    assign req_ready = (state == IDLE) && !reset && !flush;
    assign resp_valid = (state == RESPONSE) && !reset && !flush;

    // Constant shifts + selection instead of a general variable barrel
    // shifter. Guard/sticky summarize every discarded bit, including the
    // extra division by two for a trapezoidal panel.
    reg signed [64:0] quotient, rounded_value;
    reg guard_bit, sticky_bit;
    reg [31:0] rounded_result;
    always @* begin
        // Arithmetic shift gives floor(X/2^s) and the low s bits are its
        // nonnegative remainder, even for negative two's-complement X.
        // Therefore the same guard/sticky/tie-parity rule works for both
        // signs, removing magnitude conversion and two negation networks.
        case (format)
            2'd0: begin
                quotient = accum_value >>> 8;
                guard_bit = accum_value[7];
                sticky_bit = |accum_value[6:0];
            end
            2'd1: begin
                quotient = accum_value >>> 16;
                guard_bit = accum_value[15];
                sticky_bit = |accum_value[14:0];
            end
            2'd2: begin
                quotient = accum_value >>> 24;
                guard_bit = accum_value[23];
                sticky_bit = |accum_value[22:0];
            end
            default: begin
                quotient = accum_value >>> 30;
                guard_bit = accum_value[29];
                sticky_bit = |accum_value[28:0];
            end
        endcase
        if (trap_half) begin
            sticky_bit = guard_bit | sticky_bit;
            guard_bit = quotient[0];
            quotient = quotient >>> 1;
        end
        rounded_value = quotient +
            ((guard_bit && (sticky_bit || quotient[0])) ? 65'sd1 : 65'sd0);
        if (rounded_value > 65'sd2147483647)
            rounded_result = 32'h7fffffff;
        else if (rounded_value < -65'sd2147483648)
            rounded_result = 32'h80000000;
        else
            rounded_result = rounded_value[31:0];
    end

    // Restoring square root: consume two radicand bits per cycle. At each
    // iteration prefix = root^2 + remainder, 0 <= remainder < 2*root+1.
    // The radicand A<<F has 32+F bits. Its left-aligned 64-bit form is A<<32
    // for all four formats, so initialization needs no barrel shifter.
    reg [63:0] sqrt_radicand;
    reg [31:0] sqrt_root;
    reg [33:0] sqrt_remainder;
    reg [5:0] sqrt_left;
    wire [33:0] sqrt_expanded =
        (sqrt_remainder << 2) | {32'd0, sqrt_radicand[63:62]};
    wire [33:0] sqrt_trial = ({2'd0, sqrt_root} << 2) | 34'd1;
    wire sqrt_take = sqrt_expanded >= sqrt_trial;
    wire [33:0] sqrt_next_remainder = sqrt_take ?
        sqrt_expanded - sqrt_trial : sqrt_expanded;
    wire [31:0] sqrt_next_root = (sqrt_root << 1) | {31'd0, sqrt_take};

    always @(posedge clk) begin
        if (reset || flush) begin
            state <= IDLE;
            resp_result <= 32'd0;
            resp_illegal <= 1'b0;
            mul_lhs <= 33'sd0;
            mul_rhs <= 32'sd0;
            product <= 65'sd0;
            addend <= 65'sd0;
            format <= 2'd0;
            trap_half <= 1'b0;
            saved_operation <= 3'd0;
            sqrt_radicand <= 64'd0;
            sqrt_root <= 32'd0;
            sqrt_remainder <= 34'd0;
            sqrt_left <= 6'd0;
        end else begin
            case (state)
                IDLE: if (req_valid) begin
                    resp_illegal <= decode_illegal;
                    if (decode_illegal) begin
                        resp_result <= 32'd0;
                        state <= RESPONSE;
                    end else if (operation == 3'd3) begin
                        sqrt_radicand <= {req_a, 32'd0};
                        sqrt_root <= 32'd0;
                        sqrt_remainder <= 34'd0;
                        case (req_format)
                            2'd0: sqrt_left <= 6'd20;
                            2'd1: sqrt_left <= 6'd24;
                            2'd2: sqrt_left <= 6'd28;
                            default: sqrt_left <= 6'd31;
                        endcase
                        state <= SQRT;
                    end else begin
                        format <= req_format;
                        saved_operation <= operation;
                        trap_half <= (operation == 3'd2);
                        if (operation >= 3'd4) begin
                            // Unsigned A*B+C via the same signed 33x32
                            // multiplier: add A*2^32 when B's sign bit is set.
                            mul_lhs <= $signed({1'b0,req_a});
                            mul_rhs <= $signed(req_b);
                            addend <= (req_b[31] ? {1'b0,req_a,32'd0} : 65'd0)
                                      + {33'd0,req_c};
                        end else if (operation == 3'd0) begin
                            mul_lhs <= a_ext;
                            mul_rhs <= $signed(req_b);
                            case (req_format)
                                2'd0: addend <= c_ext <<< 8;
                                2'd1: addend <= c_ext <<< 16;
                                2'd2: addend <= c_ext <<< 24;
                                default: addend <= c_ext <<< 30;
                            endcase
                        end else begin
                            mul_lhs <= (operation == 3'd1) ?
                                a_ext - b_ext : a_ext + b_ext;
                            mul_rhs <= $signed(req_c);
                            addend <= 65'sd0;
                        end
                        state <= MULTIPLY;
                    end
                end
                MULTIPLY: begin
                    product <= mul_value;
                    state <= ROUND;
                end
                ROUND: begin
                    if (saved_operation == 3'd4)
                        resp_result <= accum_value[31:0];
                    else if (saved_operation == 3'd5)
                        resp_result <= accum_value[63:32];
                    else
                        resp_result <= rounded_result;
                    state <= RESPONSE;
                end
                SQRT: begin
                    sqrt_remainder <= sqrt_next_remainder;
                    sqrt_root <= sqrt_next_root;
                    sqrt_radicand <= sqrt_radicand << 2;
                    sqrt_left <= sqrt_left - 6'd1;
                    if (sqrt_left == 6'd1) begin
                        resp_result <= sqrt_next_root;
                        state <= RESPONSE;
                    end
                end
                RESPONSE: if (resp_ready) state <= IDLE;
                default: state <= IDLE;
            endcase
        end
    end
endmodule
