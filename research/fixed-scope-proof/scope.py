#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from pathlib import Path
import sys
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'fixed-checkpoint-pipeline'))
import pipeline as p
R=p.r.replace1
base=p.setup
def setup(src,f):
    base(src,f)
    q=src/'fixed_capture.rs';q.write_text(q.read_text()+'\n'+(D/'paired-plan.rs').read_text())
    q=src/'guest_swap_kernel.h';s=q.read_text()
    begin=s.index('static int p2_load(');mid=s.index('    rc=p2_profile(sb,w);',begin);end=s.index('    p2_body_header(w->a,w,r,s);',mid)
    # Header/body are parsed under bounds+checksum before using their offsets.
    parse=s[begin:mid].replace('p2_load(','p2_parse_body(').replace('u32 i,j;','u32 i;')+'return 0;\n}\n'
    validate='static int p2_validate_body(struct super_block *sb,struct typed_work *w,const struct p2_mark *s,struct fx_range *r){u32 i,j;int rc;\n';fragment=s[mid:end]
    stop=s.index('static int p2_home(',end)
    s=s[:begin]+parse+validate+s[end:stop]+'''\nstatic int p2_load(struct super_block *sb,struct typed_work *w,const struct p2_mark *s,struct fx_range *r)
{
 int rc=p2_parse_body(sb,w,s,r);if(rc)return rc;
'''+fragment+'    return p2_validate_body(sb,w,s,r);\n}\n'+(D/'plan.h').read_text()+s[stop:]
    start=s.index('    rc=p2_profile(sb,w);if(rc)goto out;rc=fx_plan(sb,w,0,&rr);');end=s.index('    for(i=0;i<rr.n;i++){',start)
    slow=s[start:end];assert slow.count('p2_load(')==1
    fast='''    if(!p2_shared_proof){\n'''+slow+'''    }else{
        /* All validation is under the same mount write lock, before any I/O
         * writes. The next call re-observes everything, never inheriting a
         * proof from the previous WAL, inode generation or application call. */
        rc=p2_profile(sb,w);if(rc)goto out;
        rc=guard_check(sb,w,prev!=NULL,prev==NULL,&clean);if(rc)goto out;
        if(prev){rc=p2_parse_body(sb,old,&selected,&prior);if(rc)goto out;}
        rc=p2_pair_plan(sb,w,&rr,prev?old:NULL,prev?&prior:NULL);if(rc)goto out;
        if(prev){rc=p2_validate_body(sb,old,&selected,&prior);if(rc)goto out;
          if(prior.off!=prev->r.off||prior.n!=prev->r.n||memcmp(old->desc,prev->w->desc,fx_used(&prior))){rc=-EUCLEAN;goto out;}}
    }
'''
    s=s[:start]+fast+s[end:];s=R(s,'static ssize_t p2_write(struct kiocb','static bool p2_shared_proof=true;module_param(p2_shared_proof,bool,0400);\nstatic ssize_t p2_write(struct kiocb');q.write_text(s)
