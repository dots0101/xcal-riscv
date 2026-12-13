// SPDX-License-Identifier: MIT
`timescale 1ns/1ps
module tb_acc;
    parameter SERIAL_MUL=1;
    reg clk=0;always #5 clk=~clk;
    reg reset=1,flush=0,req_valid=0,resp_ready=0;
    wire req_ready,resp_valid;
    reg [31:0] req_insn=0,req_a=0,req_b=0,req_c=0;
    wire [31:0] resp_result;wire resp_illegal;
    xc_acc_unit #(.SERIAL_MUL(SERIAL_MUL)) dut(.*);
    reg [2047:0] vector_path;
    integer fd,got,kind,stall,gap,expected_illegal,n=0,cycles=0,accepted;
    reg [31:0] insn,a,b,c,expected;
    reg [31:0] hold_result;reg hold_illegal;
    integer waits;
    always @(posedge clk)cycles<=cycles+1;
    initial begin
        if(!$value$plusargs("vectors=%s",vector_path))$fatal(1,"vectors required");
        fd=$fopen(vector_path,"r");if(fd==0)$fatal(1,"vectors not found");
        repeat(3)@(negedge clk);reset=0;
        while(!$feof(fd))begin
            got=$fscanf(fd,"%d %h %h %h %h %h %d %d %d\n",kind,insn,a,b,c,expected,expected_illegal,gap,stall);
            if(got!=9)$fatal(1,"bad vector at %0d",n);
            repeat(gap)@(negedge clk);
            if(kind==3)begin
                reset=1;@(negedge clk);reset=0;
            end else begin
                waits=0;
                while(!req_ready)begin @(negedge clk);waits=waits+1;if(waits>2000)$fatal(1,"request timeout");end
                req_insn=insn;req_a=a;req_b=b;req_c=c;req_valid=1;accepted=cycles;
                @(negedge clk);req_valid=0;
                if(kind==1 || kind==2)begin
                    repeat(stall)@(negedge clk);
                    if(kind==1)flush=1;else reset=1;
                    @(negedge clk);flush=0;reset=0;
                    repeat(3)begin @(negedge clk);if(resp_valid)$fatal(1,"response after cancellation");end
                end else begin
                    waits=0;
                    while(!resp_valid)begin @(negedge clk);waits=waits+1;if(waits>2000)$fatal(1,"response timeout");end
                    if(resp_result!==expected || resp_illegal!==expected_illegal[0])
                        $fatal(1,"vector %0d insn=%h a=%h b=%h actual=%h/%0d expected=%h/%0d",n,insn,a,b,resp_result,resp_illegal,expected,expected_illegal);
                    hold_result=resp_result;hold_illegal=resp_illegal;
                    repeat(stall)begin
                        @(negedge clk);
                        if(!resp_valid || req_ready || resp_result!==hold_result || resp_illegal!==hold_illegal)
                            $fatal(1,"response changed under backpressure");
                    end
                    $display("ACC op=%0d cycles=%0d",insn[14:12],cycles-accepted-stall);
                    resp_ready=1;@(negedge clk);resp_ready=0;
                end
            end
            n=n+1;
        end
        $display("ACC_PASS commands=%0d clocks=%0d",n,cycles);$finish;
    end
endmodule
