// SPDX-License-Identifier: MIT
// Instruction transport for the unmodified public exact-dot datapath.
// Implements the common floating-point operations, not context or integer MAC.
module xc_acc_unit (
    input wire clk, reset, flush,
    input wire req_valid, output wire req_ready,
    input wire [31:0] req_insn, req_a, req_b, req_c,
    output reg resp_valid, input wire resp_ready,
    output reg [31:0] resp_result, output reg resp_illegal
);
    wire [2:0] op = req_insn[14:12], rm = req_insn[27:25];
    reg [63:0] operand;
    reg [2:0] last_mode;
    wire encoding_ok = req_insn[6:0] == 7'h2b && req_insn[31:28] == 0 &&
        ((op == 3 || op == 4) ? (rm <= 4 && req_insn[24:15] == 0) : rm == 0) &&
        (op != 0 || req_insn[24:15] == 0) && (op != 5 || req_insn[24:20] == 0) &&
        (op <= 4 || (op == 5 && req_a == 136));
    assign req_ready = !resp_valid;
    wire accept = req_valid && req_ready && encoding_ok && !reset && !flush;
    wire [2:0] mode = (accept && (op == 3 || op == 4)) ? rm : last_mode;
    wire [63:0] value;
    wire nx, uf, of, nv;
    polkadot #(.EXP(11), .MAN(52), .GUARD(32), .FN(0)) arithmetic (
        .clk(clk), .rst_n(!(reset || flush || (accept && op == 0))), .clear(1'b0),
        .valid(accept && op == 2), .rmode(mode), .sat(1'b0), .a(operand), .b({req_b, req_a}),
        .y(value), .inexact(nx), .underflow(uf), .overflow(of), .invalid(nv)
    );
    always @(posedge clk) begin
        if (reset || flush) begin
            resp_valid <= 0;
            resp_result <= 0;
            resp_illegal <= 0;
            operand <= 0;
            last_mode <= 0;
        end else begin
            if (resp_valid && resp_ready)
                resp_valid <= 0;
            if (req_valid && req_ready) begin
                resp_valid <= 1;
                resp_result <= 0;
                resp_illegal <= !encoding_ok;
                if (encoding_ok) case (op)
                    0: begin operand <= 0; last_mode <= 0; end
                    1: operand <= {req_b, req_a};
                    3: begin resp_result <= value[31:0]; last_mode <= rm; end
                    4: begin resp_result <= value[63:32]; last_mode <= rm; end
                    5: resp_result <= {27'd0, nv, 1'b0, of, uf, nx};
                    default: ;
                endcase
            end
        end
    end
endmodule
