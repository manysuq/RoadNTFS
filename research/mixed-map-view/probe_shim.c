/* SPDX-License-Identifier: GPL-2.0-only */
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint64_t u64;
#include "map_view.h"
int observe(struct mv_view *v,u64 ep,u64 a,u64 b,const struct mv_run *t,unsigned nt,
            const struct mv_run *s,unsigned ns){return mv_observe(v,ep,a,b,t,nt,s,ns);}
int span(const struct mv_view *v,u64 ep,unsigned first,unsigned n,const u64 *t,const u64 *s){
    return mv_match_span(v,ep,first,n,t,s);
}
