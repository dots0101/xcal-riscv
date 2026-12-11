// SPDX-License-Identifier: MIT
`timescale 1ns/1ps
module tb_xcal;
    reg clk = 0;
    always #5 clk = ~clk;
    reg reset = 1, flush = 0, req_valid = 0, resp_ready = 0;
    reg [31:0] req_insn = 0, req_a = 0, req_b = 0, req_c = 0;
    wire req_ready, resp_valid, resp_illegal;
    wire [31:0] resp_result;
    xcal_unit dut(.*);
    integer cycles = 0;
    always @(posedge clk) cycles = cycles + 1;
    integer cases = 0, protocol_checks = 0, cancellations = 0;
    integer fd, status, expect_illegal, expect_latency, latency, started;
    reg [31:0] insn, a, b, c, expected;
    reg [1023:0] path;

    task automatic run_one(
        input [31:0] i, aa, bb, cc, out,
        input integer illegal, elapsed, hold_cycles
    );
        integer start_cycle, seen_latency, watchdog, k;
        reg [31:0] held_result;
        reg held_illegal;
        begin
            @(negedge clk);
            if (!req_ready) $fatal(1, "not ready before request");
            req_insn = i; req_a = aa; req_b = bb; req_c = cc;
            req_valid = 1; resp_ready = 0;
            @(posedge clk); #1;
            start_cycle = cycles;
            if (req_ready) $fatal(1, "request was not buffered");
            // Perturb the bus immediately after the request. An outstanding
            // operation must never re-read the caller's changing source bus.
            @(negedge clk);
            req_valid = 0; req_insn = ~i; req_a = ~aa;
            req_b = ~bb; req_c = ~cc;
            watchdog = 0;
            while (!resp_valid) begin
                @(posedge clk); #1;
                watchdog = watchdog + 1;
                if (watchdog > 40) $fatal(1, "response timeout");
                if (req_ready) $fatal(1, "accepted overlap while busy");
            end
            seen_latency = cycles - start_cycle;
            if (seen_latency != elapsed)
                $fatal(1, "latency case=%0d insn=%h got=%0d expected=%0d",
                       cases, i, seen_latency, elapsed);
            if (resp_result !== out || resp_illegal !== (illegal != 0))
                $fatal(1, "mismatch case=%0d i=%h a=%h b=%h c=%h got=%h ill=%b expected=%h ill=%0d",
                       cases, i, aa, bb, cc, resp_result, resp_illegal, out, illegal);
            held_result = resp_result; held_illegal = resp_illegal;
            for (k = 0; k < hold_cycles; k = k + 1) begin
                @(posedge clk); #1;
                if (!resp_valid || req_ready || resp_result !== held_result ||
                    resp_illegal !== held_illegal)
                    $fatal(1, "backpressure payload instability");
                protocol_checks = protocol_checks + 1;
            end
            @(negedge clk); resp_ready = 1;
            @(posedge clk); #1;
            if (resp_valid || !req_ready)
                $fatal(1, "response did not retire exactly once");
            @(negedge clk); resp_ready = 0;
            cases = cases + 1;
        end
    endtask

    task automatic stream_two;
        begin
            // Keep valid asserted with the next request throughout a busy
            // operation. This models a normal upstream ready/valid queue.
            @(negedge clk);
            if (!req_ready) $fatal(1, "stream start not ready");
            req_valid = 1; resp_ready = 1;
            req_insn = 32'h62b5068b;
            req_a = 32'h00010000; req_b = 32'h00020000;
            req_c = 32'h00030000;
            @(posedge clk); #1; // first accepted
            @(negedge clk);
            req_insn = 32'h62b5168b;
            req_a = 32'h00050000; req_b = 32'h00020000;
            req_c = 32'h00008000;
            @(posedge clk); #1;
            if (req_ready || resp_valid) $fatal(1, "stream multiply phase");
            @(posedge clk); #1;
            if (!resp_valid || req_ready || resp_illegal ||
                resp_result !== 32'h00050000)
                $fatal(1, "stream first result corrupted");
            @(posedge clk); #1; // first response transfers
            if (!req_ready || resp_valid) $fatal(1, "stream first retire");
            @(posedge clk); #1; // second accepted; no false overlap
            if (req_ready || resp_valid) $fatal(1, "stream second accept");
            @(negedge clk); req_valid = 0;
            req_a = 0; req_b = 0; req_c = 0; req_insn = 0;
            @(posedge clk); #1;
            @(posedge clk); #1;
            if (!resp_valid || req_ready || resp_illegal ||
                resp_result !== 32'h00018000)
                $fatal(1, "stream second result corrupted");
            @(posedge clk); #1;
            if (!req_ready || resp_valid) $fatal(1, "stream second retire");
            @(negedge clk); resp_ready = 0;
            cases = cases + 2;
            protocol_checks = protocol_checks + 7;
        end
    endtask

    task automatic cancel_one(
        input [31:0] i,
        input integer after_cycles, use_reset
    );
        integer k;
        begin
            @(negedge clk);
            req_valid = 1; req_insn = i;
            req_a = 32'hffffffff; req_b = 32'h80000000;
            req_c = 32'h12345678; resp_ready = 0;
            @(posedge clk); #1;
            @(negedge clk); req_valid = 0;
            for (k = 0; k < after_cycles; k = k + 1) begin
                @(posedge clk); #1;
                @(negedge clk);
            end
            if (use_reset != 0) reset = 1;
            else flush = 1;
            @(posedge clk); #1;
            if (resp_valid || req_ready)
                $fatal(1, "reset/flush handshake suppression failed");
            @(negedge clk); reset = 0; flush = 0;
            for (k = 0; k < 34; k = k + 1) begin
                @(posedge clk); #1;
                if (resp_valid || !req_ready)
                    $fatal(1, "cancelled operation produced stale output");
            end
            cancellations = cancellations + 1;
        end
    endtask

    initial begin
        if (!$value$plusargs("vectors=%s", path))
            $fatal(1, "missing +vectors path");
        repeat (3) @(posedge clk);
        @(negedge clk); reset = 0;
        fd = $fopen(path, "r");
        if (!fd) $fatal(1, "cannot open vectors");
        while (!$feof(fd)) begin
            status = $fscanf(fd, "%h %h %h %h %h %d %d\n",
                insn, a, b, c, expected, expect_illegal, expect_latency);
            if (status == 7)
                run_one(insn, a, b, c, expected, expect_illegal,
                        expect_latency, (cases % 7 == 0) ? 3 : 0);
            else if (!$feof(fd)) $fatal(1, "malformed test vector");
        end
        $fclose(fd);

        // Cancel every meaningful arithmetic stage, every sqrt iteration,
        // and backpressured completed results; exercise reset and flush.
        for (latency = 0; latency <= 3; latency = latency + 1) begin
            cancel_one(32'h62b5068b, latency, 0); // MAC, F=16
            cancel_one(32'h62b5068b, latency, 1);
        end
        for (latency = 0; latency <= 32; latency = latency + 1) begin
            cancel_one(32'h0605368b, latency, 0); // SQRT, F=30
            cancel_one(32'h0605368b, latency, 1);
        end
        cancel_one(32'h0000700b, 0, 0); // illegal response cancellation
        cancel_one(32'h0000700b, 1, 1);

        // Recovery after cancellation, plus exact tie-even and sqrt examples.
        run_one(32'h62b5068b, 32'h00010000, 32'h00010000,
                32'h00010000, 32'h00020000, 0, 2, 3);
        run_one(32'h0205368b, 32'h00900000, 0, 0,
                32'h000c0000, 0, 24, 3);
        stream_two();
        $display("PASS cases=%0d backpressure_checks=%0d cancellations=%0d cycles=%0d",
                 cases, protocol_checks, cancellations, cycles);
        $finish;
    end
    initial begin
        #100000000;
        $fatal(1, "global watchdog");
    end
endmodule
