// SPDX-License-Identifier: MIT
`timescale 1ns/1ps
module tb_core;
    parameter ENABLE_XCAL=1;
    parameter ENABLE_XACC=0;
    parameter XCAL_UMAC_ONLY=0;
    localparam MEM_BYTES=16777216, MEM_WORDS=MEM_BYTES/4;
    reg clk=0,reset=1;
    always #5 clk=~clk;
    wire mem_valid,mem_write;
    wire [31:0] mem_addr,mem_wdata;
    wire [3:0] mem_wstrb;
    wire mem_fault=(mem_addr>=MEM_BYTES);
    reg [31:0] memory[0:MEM_WORDS-1];
    wire [31:0] mem_rdata=mem_fault?32'd0:memory[mem_addr[23:2]];
    integer memory_wait=0;
    integer reset_state=-1,reset_done=0,reset_hold=0;
    wire [63:0] cycle_count,instret_count;
    wire mem_ready=mem_valid && ((memory_wait==0) || ((cycle_count%(memory_wait+1))==0));
    wire trap_valid;
    wire [31:0] trap_cause,trap_value,debug_a0,debug_a1,debug_a2,debug_a7;
    reg trap_resume=0;
    reg [31:0] trap_return_value=0;
    wire retire_valid;
    wire [31:0] retire_pc,retire_insn,retire_data;
    wire [4:0] retire_rd;
    rv32_xcal_core #(.ENABLE_XCAL(ENABLE_XCAL),.ENABLE_XACC(ENABLE_XACC),.XCAL_UMAC_ONLY(XCAL_UMAC_ONLY)) core(.*);
    reg [1023:0] image_path,output_path,trace_path;
    reg [63:0] max_cycles=50000000;
    integer image_arg,out_arg,trace_arg,wait_arg,max_arg,reset_arg;
    integer binary_fd,trace_fd=0,i,j,ecalls=0;
    reg [31:0] word;
    reg [7:0] byte_value;
    reg was_stalled=0;
    reg [31:0] prior_addr,prior_data;
    reg [3:0] prior_strobes;
    reg prior_write;
    initial begin
        image_arg=$value$plusargs("image=%s",image_path);
        out_arg=$value$plusargs("output=%s",output_path);
        trace_arg=$value$plusargs("trace=%s",trace_path);
        wait_arg=$value$plusargs("memory_wait=%d",memory_wait);
        reset_arg=$value$plusargs("reset_state=%d",reset_state);
        max_arg=$value$plusargs("max_cycles=%d",max_cycles);
        if(!image_arg || !out_arg) $fatal(1,"need +image and +output");
        for(i=0;i<MEM_WORDS;i=i+1) memory[i]=0;
        $readmemh(image_path,memory);
        binary_fd=$fopen(output_path,"wb");
        if(!binary_fd) $fatal(1,"output open failure");
        if(trace_arg) begin
            trace_fd=$fopen(trace_path,"w");
            if(!trace_fd) $fatal(1,"trace open failure");
        end
        repeat(3) @(posedge clk);
        @(negedge clk);reset=0;
    end
    always @(posedge clk) begin
        if(!reset) begin
            if(was_stalled && (!mem_valid || mem_addr!==prior_addr ||
                mem_wdata!==prior_data || mem_wstrb!==prior_strobes || mem_write!==prior_write))
                $fatal(1,"memory request changed under backpressure");
            was_stalled<=mem_valid && !mem_ready;
            prior_addr<=mem_addr;prior_data<=mem_wdata;
            prior_strobes<=mem_wstrb;prior_write<=mem_write;
            if(mem_valid && mem_ready && mem_write && !mem_fault) begin
                if(mem_wstrb[0]) memory[mem_addr[23:2]][7:0]<=mem_wdata[7:0];
                if(mem_wstrb[1]) memory[mem_addr[23:2]][15:8]<=mem_wdata[15:8];
                if(mem_wstrb[2]) memory[mem_addr[23:2]][23:16]<=mem_wdata[23:16];
                if(mem_wstrb[3]) memory[mem_addr[23:2]][31:24]<=mem_wdata[31:24];
            end
            if(cycle_count>=max_cycles) $fatal(1,"core exceeded maximum cycles %0d",max_cycles);
        end
    end
    always @(negedge clk) begin
        if(reset_hold>0) begin
            reset_hold=reset_hold-1;
            if(reset_hold==0) reset=0;
        end else if(!reset && reset_state>=0 && !reset_done && core.state==reset_state) begin
            $display("CORE_RESET state=%0d",reset_state);
            reset=1;reset_done=1;reset_hold=2;was_stalled=0;
        end
        if(!reset) begin
            trap_resume=0;
            if(trace_fd && retire_valid)
                $fdisplay(trace_fd,"%08x %08x %02x %08x",retire_pc,retire_insn,retire_rd,retire_data);
            if(trap_valid) begin
                if(trap_cause==11) begin
                    ecalls=ecalls+1;
                    if(debug_a7==64) begin
                        if(debug_a0!=1 && debug_a0!=2) trap_return_value=32'hfffffff7;
                        else if(debug_a1>=MEM_BYTES || debug_a2>MEM_BYTES-debug_a1)
                            trap_return_value=32'hfffffff2;
                        else begin
                            for(j=0;j<debug_a2;j=j+1) begin
                                word=memory[(debug_a1+j)>>2];
                                byte_value=word >> (((debug_a1+j)&3)*8);
                                $fwrite(binary_fd,"%c",byte_value);
                            end
                            trap_return_value=debug_a2;
                        end
                        trap_resume=1;
                    end else if(debug_a7==93) begin
                        $fclose(binary_fd);
                        if(trace_fd) $fclose(trace_fd);
                        $display("CORE_RESULT exit=%0d cycles=%0d instret=%0d ecalls=%0d",debug_a0,cycle_count,instret_count,ecalls);
                        $finish;
                    end else $fatal(1,"unsupported execution-environment syscall %0d",debug_a7);
                end else begin
                    $fclose(binary_fd);
                    if(trace_fd) $fclose(trace_fd);
                    $display("CORE_TRAP cause=%0d value=%08x pc=%08x cycles=%0d instret=%0d",trap_cause,trap_value,core.ir_pc,cycle_count,instret_count);
                    $finish;
                end
            end
        end
    end
endmodule
