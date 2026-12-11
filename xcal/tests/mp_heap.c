/* SPDX-License-Identifier: MIT -- allocation integrity on the actual RV32 heap. */
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include "target_io.h"
static unsigned char *slots[128];
static size_t lengths[128];
static uint32_t state=0x7a3b29e1;
static uint32_t random_u32(void){state^=state<<13;state^=state>>17;state^=state<<5;return state;}
static unsigned char pattern(unsigned slot,size_t offset){return (unsigned char)(slot*73u+offset*19u);}
static int check(unsigned slot){for(size_t j=0;j<lengths[slot];j++)if(slots[slot][j]!=pattern(slot,j))return 1;return 0;}
int main(void){
 for(unsigned step=0;step<10000;step++){
  unsigned i=random_u32()%128;if(check(i))return 1;
  unsigned action=random_u32()%3;size_t n=1+random_u32()%4096;
  if(action==0){free(slots[i]);slots[i]=0;lengths[i]=0;}
  else{
   size_t old=lengths[i];unsigned char *p=realloc(slots[i],n);
   if(!p||((uintptr_t)p&15))return 2;
   slots[i]=p;if(n<lengths[i])lengths[i]=n;if(check(i))return 3;
   for(size_t j=old<n?old:n;j<n;j++)p[j]=pattern(i,j);lengths[i]=n;
  }
 }
 for(unsigned i=0;i<128;i++){if(check(i))return 4;free(slots[i]);}
 /* Every free block must coalesce back into one nearly full-size allocation. */
 unsigned char *whole=malloc(2u*1024u*1024u-32u);if(!whole)return 5;
 whole[0]=17;whole[2u*1024u*1024u-33u]=29;free(whole);
 const char message[]="{\"heap_stress_passed\":true,\"operations\":10000,\"coalesced\":true}\n";
 target_write(message,sizeof(message)-1);
 return 0;
}
