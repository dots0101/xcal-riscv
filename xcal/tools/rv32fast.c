/* SPDX-License-Identifier: MIT
 * Fast, checked RV32IM/Xcal interpreter for large multiprecision programs.
 * This executes instructions; it does not replace calculus calls with host
 * math. No cycle or physical-speed claims are inferred from its wall time.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <inttypes.h>
#include <limits.h>
#ifdef _WIN32
#include "elf32_portable.h"
#include <fcntl.h>
#include <io.h>
#else
#include <elf.h>
#endif
#include "xcal.h"
#ifdef XCAL_ACC_EMULATE
#include "xc_acc.h"
static xc_acc exact_accumulator;
#endif
#define MEM_SIZE (16u*1024u*1024u)
static uint8_t memory[MEM_SIZE];
static uint32_t regs[32],pc;
static uint64_t retired,executed,serviced_ecalls,custom_count,hist[128],custom_hist[8],max_steps=UINT64_C(10000000000);
static uint32_t insn;
static void fault(const char *reason){fprintf(stderr,"RV32 trap: %s pc=%08x insn=%08x retired=%"PRIu64"\n",reason,pc,insn,retired);exit(2);}
static int32_t sx(uint32_t v,unsigned n){return (int32_t)(v<<(32-n))>>(32-n);}
static uint32_t getmem(uint32_t a,unsigned n){
    if((a&(n-1))||a>MEM_SIZE-n)fault("load address/alignment");
    uint32_t v=0;for(unsigned i=0;i<n;++i)v|=(uint32_t)memory[a+i]<<(8*i);return v;
}
static void putmem(uint32_t a,unsigned n,uint32_t v){
    if((a&(n-1))||a>MEM_SIZE-n)fault("store address/alignment");
    for(unsigned i=0;i<n;++i)memory[a+i]=(uint8_t)(v>>(8*i));
}
static void loadelf(const char *path){
    FILE *f=fopen(path,"rb");if(!f){perror(path);exit(2);}
    Elf32_Ehdr e;if(fread(&e,1,sizeof e,f)!=sizeof e||memcmp(e.e_ident,ELFMAG,SELFMAG)||
      e.e_ident[EI_CLASS]!=ELFCLASS32||e.e_ident[EI_DATA]!=ELFDATA2LSB||e.e_machine!=EM_RISCV||
      e.e_phentsize!=sizeof(Elf32_Phdr)){fprintf(stderr,"invalid RV32 ELF\n");exit(2);}
    for(unsigned i=0;i<e.e_phnum;++i){Elf32_Phdr p;
        if(fseek(f,e.e_phoff+(long)i*sizeof p,SEEK_SET)||fread(&p,1,sizeof p,f)!=sizeof p)fault("ELF program header");
        if(p.p_type!=PT_LOAD)continue;
        if(p.p_filesz>p.p_memsz||p.p_vaddr>MEM_SIZE||p.p_memsz>MEM_SIZE-p.p_vaddr)fault("ELF memory range");
        if(fseek(f,p.p_offset,SEEK_SET)||fread(memory+p.p_vaddr,1,p.p_filesz,f)!=p.p_filesz)fault("ELF segment");
        memset(memory+p.p_vaddr+p.p_filesz,0,p.p_memsz-p.p_filesz);
    }fclose(f);pc=e.e_entry;regs[2]=0x800000;
}
static int execute(void){
    while(executed<max_steps){
        if(pc&3)fault("instruction address alignment");
        insn=getmem(pc,4);
        unsigned op=insn&127,rd=(insn>>7)&31,f3=(insn>>12)&7,rs1=(insn>>15)&31,rs2=(insn>>20)&31,f7=insn>>25;
        uint32_t a=regs[rs1],b=regs[rs2],v=0,next=pc+4;int write=1,exiting=0;
        int32_t sa=(int32_t)a,sb=(int32_t)b,imm=sx(insn>>20,12);
        switch(op){
        case 0x37:v=insn&0xfffff000;break;
        case 0x17:v=pc+(insn&0xfffff000);break;
        case 0x6f:{uint32_t z=((insn>>31)<<20)|(((insn>>12)&255)<<12)|(((insn>>20)&1)<<11)|(((insn>>21)&1023)<<1);
            v=next;next=pc+(uint32_t)sx(z,21);if(next&3)fault("jump alignment");break;}
        case 0x67:if(f3)fault("illegal jalr");v=next;next=(a+(uint32_t)imm)&~1u;if(next&3)fault("jalr alignment");break;
        case 0x63:{uint32_t z=((insn>>31)<<12)|(((insn>>7)&1)<<11)|(((insn>>25)&63)<<5)|(((insn>>8)&15)<<1);int take;
            switch(f3){case 0:take=a==b;break;case 1:take=a!=b;break;case 4:take=sa<sb;break;case 5:take=sa>=sb;break;case 6:take=a<b;break;case 7:take=a>=b;break;default:fault("illegal branch");}
            if(take){next=pc+(uint32_t)sx(z,13);if(next&3)fault("branch alignment");}write=0;break;}
        case 0x03:{uint32_t addr=a+(uint32_t)imm;
            switch(f3){case 0:v=(uint32_t)sx(getmem(addr,1),8);break;case 1:v=(uint32_t)sx(getmem(addr,2),16);break;
            case 2:v=getmem(addr,4);break;case 4:v=getmem(addr,1);break;case 5:v=getmem(addr,2);break;default:fault("illegal load");}break;}
        case 0x23:{uint32_t addr=a+(uint32_t)sx(((insn>>25)<<5)|((insn>>7)&31),12);
            if(f3>2)fault("illegal store");
            putmem(addr,1u<<f3,b);write=0;break;}
        case 0x13:
            switch(f3){case 0:v=a+(uint32_t)imm;break;case 2:v=sa<imm;break;case 3:v=a<(uint32_t)imm;break;
            case 4:v=a^(uint32_t)imm;break;case 6:v=a|(uint32_t)imm;break;case 7:v=a&(uint32_t)imm;break;
            case 1:if(f7)fault("illegal slli");v=a<<rs2;break;
            case 5:if(f7==0)v=a>>rs2;else if(f7==32)v=(uint32_t)(sa>>rs2);else fault("illegal srli/srai");break;}break;
        case 0x33:
            if(f7==1){uint64_t prod=(uint64_t)a*b;
                switch(f3){case 0:v=(uint32_t)prod;break;
                case 1:v=(uint32_t)(((int64_t)sa*sb)>>32);break;
                case 2:v=(uint32_t)(((int64_t)sa*(int64_t)(uint64_t)b)>>32);break;
                case 3:v=(uint32_t)(prod>>32);break;
                case 4:v=b==0?UINT32_MAX:(sa==INT32_MIN&&sb==-1?a:(uint32_t)(sa/sb));break;
                case 5:v=b?a/b:UINT32_MAX;break;
                case 6:v=b==0?a:(sa==INT32_MIN&&sb==-1?0:(uint32_t)(sa%sb));break;
                case 7:v=b?a%b:a;break;}
            }else if(f7==0){switch(f3){case 0:v=a+b;break;case 1:v=a<<(b&31);break;case 2:v=sa<sb;break;
                case 3:v=a<b;break;case 4:v=a^b;break;case 5:v=a>>(b&31);break;case 6:v=a|b;break;case 7:v=a&b;break;}}
            else if(f7==32&&(f3==0||f3==5))v=f3==0?a-b:(uint32_t)(sa>>(b&31));
            else fault("illegal OP");
            break;
        case 0x0b:
            if(xcal_ref_execute(insn,a,b,regs[(insn>>27)&31],&v))fault("illegal Xcal");
            ++custom_count;++custom_hist[f3];break;
#ifdef XCAL_ACC_EMULATE
        case 0x2b:
            if(xc_acc_execute(&exact_accumulator,insn,a,b,&v))fault("illegal XACC");
            break;
#endif
        case 0x0f:if(f3)fault("unsupported fence");write=0;break;
        case 0x73:
            if(insn==0x73){write=0;
                if(regs[17]==93)exiting=1;
                else if(regs[17]==64){uint32_t addr=regs[11],n=regs[12];
                    if(addr>MEM_SIZE||n>MEM_SIZE-addr)fault("write syscall bounds");
                    FILE *stream=regs[10]==1?stdout:regs[10]==2?stderr:NULL;
                    if(!stream)regs[10]=(uint32_t)-9;else regs[10]=(uint32_t)fwrite(memory+addr,1,n,stream);
                }else fault("unsupported ecall");
            }else if(insn==0x00100073)fault("ebreak");
            else {unsigned csr=insn>>20;
                /* CSRRS/CSRRC suppress the write only for the x0 encoding,
                 * not merely a nonzero source register containing zero. */
                if(!((f3==2||f3==3||f3==6||f3==7)&&rs1==0))fault("unsupported CSR write");
                if(csr==0xc02)v=(uint32_t)retired;
                else if(csr==0xc82)v=(uint32_t)(retired>>32);
                else if(csr==0xc00||csr==0xc01)v=(uint32_t)executed;
                else if(csr==0xc80||csr==0xc81)v=(uint32_t)(executed>>32);
                else fault("unsupported CSR read");}
            break;
        default:fault("illegal opcode");
        }
        if(write&&rd)regs[rd]=v;
        regs[0]=0;++executed;
        /* ECALL raises a synchronous exception even when the EEI services it.
         * RISC-V instret excludes instructions that cause synchronous traps. */
        if(insn==0x73)++serviced_ecalls;else ++retired;
        ++hist[op];pc=next;
        if(exiting)return (int)(regs[10]&255);
    }fault("instruction limit");return 2;
}
int main(int argc,char **argv){
#ifdef _WIN32
    _setmode(_fileno(stdout),_O_BINARY);
#endif
    if(argc<2){fprintf(stderr,"usage: rv32fast program.elf [--json file] [--max-steps N]\n");return 2;}
    const char *report=NULL;
    for(int i=2;i<argc;++i){if(!strcmp(argv[i],"--json")&&i+1<argc)report=argv[++i];
        else if(!strcmp(argv[i],"--max-steps")&&i+1<argc)max_steps=strtoull(argv[++i],NULL,0);
        else {fprintf(stderr,"unknown argument %s\n",argv[i]);return 2;}}
    loadelf(argv[1]);int result=execute();
    if(report){FILE *f=fopen(report,"w");if(!f){perror(report);return 2;}
        fprintf(f,"{\"exit_code\":%d,\"retired_instructions\":%"PRIu64",\"executed_instructions_including_ecall\":%"PRIu64",\"serviced_ecalls\":%"PRIu64",\"custom_count\":%"PRIu64",\"custom_histogram\":[",result,retired,executed,serviced_ecalls,custom_count);
        for(unsigned i=0;i<8;++i)fprintf(f,"%s%"PRIu64,i?",":"",custom_hist[i]);
        fprintf(f,"],\"metric\":\"architectural instret excludes serviced ECALL; opcode histogram includes ECALL; no physical timing model\",\"opcode_histogram\":{");
        int first=1;for(unsigned i=0;i<128;++i)if(hist[i]){fprintf(f,"%s\"0x%02x\":%"PRIu64,first?"":",",i,hist[i]);first=0;}
        fputs("}}\n",f);fclose(f);
    }return result;
}
