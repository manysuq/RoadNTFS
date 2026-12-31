/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include "initial_control_order.h"
int main(void)
{
 uint64_t seen=0;unsigned first[]={4,5,6,7,0,1,2,3,8,9,10,11};
 for(unsigned i=0;i<RNTFS_INITIAL_CTL_N;i++){
  int x=rntfs_initial_control_slot(i);assert(x>=0&&x<(int)RNTFS_INITIAL_CTL_N);
  assert((unsigned)x==(i<12?first[i]:i));assert(!(seen&(UINT64_C(1)<<x)));seen|=UINT64_C(1)<<x;
 }
 assert(seen==(UINT64_C(1)<<38)-1);assert(rntfs_initial_control_slot(38)==-1&&rntfs_initial_control_slot(UINT32_MAX)==-1);
 assert(RNTFS_INITIAL_CTL_N-RNTFS_INITIAL_CTL_WAVE==6);
 puts("INITIAL_CONTROL_ORDER 38 exact distinct slots, original H/D/C order, 32+6 wave and invalid index PASS");return 0;
}
