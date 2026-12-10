// SPDX-License-Identifier: MIT
// AXI bus functional model with independent AW/W arrival and backpressure.
#include "Vaxi.h"
#include "verilated.h"
#include <cstdint>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
double sc_time_stamp(){return 0.;}
struct Bench{
 VerilatedContext context;Vaxi dut{&context};uint32_t rng=0xa41;uint64_t cycles=0;
 bool b_stall=false,r_stall=false;unsigned old_b=0,old_r=0;uint32_t old_data=0;
 unsigned random(){rng^=rng<<13;rng^=rng>>17;rng^=rng<<5;return rng;}
 void tick(){
  dut.clk=0;dut.eval();
  if(!dut.reset){
   if(b_stall&&(!dut.s_bvalid||dut.s_bresp!=old_b))throw std::runtime_error("B changed under stall");
   if(r_stall&&(!dut.s_rvalid||dut.s_rresp!=old_r||dut.s_rdata!=old_data))throw std::runtime_error("R changed under stall");
  }
  b_stall=!dut.reset&&dut.s_bvalid&&!dut.s_bready;r_stall=!dut.reset&&dut.s_rvalid&&!dut.s_rready;
  old_b=dut.s_bresp;old_r=dut.s_rresp;old_data=dut.s_rdata;
  dut.clk=1;dut.eval();dut.clk=0;dut.eval();++cycles;
 }
 void reset(){dut.s_awvalid=0;dut.s_wvalid=0;dut.s_arvalid=0;dut.s_bready=0;dut.s_rready=0;dut.reset=1;tick();tick();dut.reset=0;tick();}
 void write(uint32_t addr,uint32_t data,unsigned strb,unsigned expected){
  bool aw=false,w=false,read_sent=false,read_done=false;unsigned da=random()%7,dw=random()%7,stall=random()%9;
  dut.s_awaddr=addr;dut.s_wdata=data;dut.s_wstrb=strb;dut.s_araddr=0x60000004;
  for(unsigned n=0;n<10000;++n){
   dut.s_awvalid=!aw&&n>=da;dut.s_wvalid=!w&&n>=dw;dut.s_bready=n>=stall;
   // Every write also probes status through the independent read channels.
   dut.s_arvalid=!read_sent&&n>=2;dut.s_rready=n>=5;dut.eval();
   bool take_aw=dut.s_awvalid&&dut.s_awready,take_w=dut.s_wvalid&&dut.s_wready;
   bool take_ar=dut.s_arvalid&&dut.s_arready,take_r=dut.s_rvalid&&dut.s_rready;
   bool take_b=dut.s_bvalid&&dut.s_bready;unsigned resp=dut.s_bresp;
   if(take_b&&(!aw||!w))throw std::runtime_error("B before AW and W");
   if(take_r&&dut.s_rresp!=0)throw std::runtime_error("concurrent status read failed");
   tick();aw|=take_aw;w|=take_w;read_sent|=take_ar;read_done|=take_r;
   if(take_b){
    if(resp!=expected)throw std::runtime_error("wrong B response");
    dut.s_awvalid=0;dut.s_wvalid=0;dut.s_arvalid=0;dut.s_bready=0;dut.s_rready=1;
    for(unsigned drain=0;!read_done&&drain<10;++drain){dut.eval();bool take=dut.s_rvalid;tick();read_done|=take;}
    if(!read_done)throw std::runtime_error("missing concurrent R");dut.s_rready=0;return;
   }
  }throw std::runtime_error("write timeout");
 }
 uint32_t read(uint32_t addr,unsigned expected){
  bool ar=false;unsigned delay=random()%8;dut.s_araddr=addr;
  for(unsigned n=0;n<1000;++n){dut.s_arvalid=!ar;dut.s_rready=n>=delay;dut.eval();
   bool request=dut.s_arvalid&&dut.s_arready,response=dut.s_rvalid&&dut.s_rready;
   uint32_t data=dut.s_rdata;unsigned resp=dut.s_rresp;tick();ar|=request;
   if(response){if(!ar||resp!=expected)throw std::runtime_error("wrong R response");dut.s_arvalid=0;dut.s_rready=0;return data;}
  }throw std::runtime_error("read timeout");
 }
};
int main(int argc,char**argv){
 try{if(argc!=2)throw std::runtime_error("command file required");Bench b;b.reset();
  std::ifstream f(argv[1]);if(!f)throw std::runtime_error("command file open failed");
  char op;uint32_t addr,data,strb,response;unsigned count=0;
  while(f>>op>>std::hex>>addr>>data>>strb>>response){
   if(op=='W')b.write(addr,data,strb,response);
   else if(op=='R'){if(b.read(addr,response)!=data)throw std::runtime_error("read data mismatch at command "+std::to_string(count));}
   else if(op=='Z')b.reset();
   else if(op=='A'){b.dut.s_awaddr=addr;b.dut.s_awvalid=1;b.tick();b.dut.s_awvalid=0;for(unsigned i=0;i<5;++i)b.tick();b.reset();}
   else throw std::runtime_error("unknown command");++count;
  }
  if(!f.eof()||count==0)throw std::runtime_error("invalid or empty command stream");
  std::cout<<"AXI_PASS commands="<<count<<" cycles="<<b.cycles<<"\n";b.dut.final();
 }catch(const std::exception&e){std::cerr<<e.what()<<"\n";return 1;}
}
