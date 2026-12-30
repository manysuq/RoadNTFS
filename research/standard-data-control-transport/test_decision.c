/* SPDX-License-Identifier: GPL-2.0-only */
/* Memory-only external-byte change model using the actual decision helper.
 * No disk, device, filesystem mount or raw modification. */
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <string.h>
#include <stdio.h>
#include "control_decision.h"
#define B 4096
#define PAGES 38
static unsigned char expected[PAGES*B],live[PAGES*B];
static int coherent(void){return !memcmp(expected,live,sizeof(live));}
static int scalar(void){
 for(size_t p=0;p<PAGES;p++)if(memcmp(expected+p*B,live+p*B,B))return -EUCLEAN;
 return 0;
}
int main(void){
 for(size_t i=0;i<sizeof(live);i++)expected[i]=(unsigned char)(i*13+i/4096);
 memcpy(live,expected,sizeof(live));
 assert(!rntfs_control_compare_result(coherent(),scalar(),true));
 for(size_t p=0;p<PAGES;p++){
  size_t offsets[2]={p*B,(p+1)*B-1};
  for(unsigned j=0;j<2;j++){
   size_t at=offsets[j];live[at]^=0x80;
   assert(rntfs_control_compare_result(coherent(),scalar(),true)==-EUCLEAN);
   assert(rntfs_control_compare_result(coherent(),0,false)==-EUCLEAN);
   live[at]^=0x80;
   assert(!rntfs_control_compare_result(coherent(),scalar(),true));
  }
 }
 assert(rntfs_control_compare_result(-EIO,0,false)==-EIO);
 assert(rntfs_control_compare_result(-EIO,-EIO,true)==-EIO);
 assert(rntfs_control_compare_result(-EIO,0,true)==-EUCLEAN);
 assert(rntfs_control_compare_result(1,-EIO,true)==-EUCLEAN);
 assert(rntfs_control_compare_result(0,0,true)==-EUCLEAN);
 assert(rntfs_control_compare_result(2,0,false)==-EIO);
 puts("CONTROL_DECISION_PASS 76 boundary byte changes + error/shadow disagreement");
}
