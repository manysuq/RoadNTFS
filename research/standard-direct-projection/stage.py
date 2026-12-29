#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate exact canonical-witness projection candidate of #86."""
import argparse,hashlib,importlib.util,json,shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('local86',HERE.parent/'standard-direct-local'/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
def stage(out):
    origin=base.stage(out)
    def sub(name,old,new,n=1):
        p=out/name;s=p.read_text();assert s.count(old)==n,(name,old[:90],s.count(old),n);p.write_text(s.replace(old,new))
    c='direct_writer_kernel.h';s='standard_kernel.h'
    sub(c,'struct direct_state {', '''struct direct_projection_piece {
    u64 physical,offset,bytes;
    const u8 *witness; /* mount-owned immutable memory; never a page/BH reference */
};
struct direct_state {''')
    sub(c,'    bool dirty,prepared;', '''    bool dirty,prepared;
    bool projection_active,projection_bound;
    struct direct_projection_piece *projection_map;
    size_t projection_cap,projection_count,projection_cursor;
    u64 projection_preserved;
    u64 projection_ns,projection_calls,projection_bytes,projection_observed,projection_pieces,projection_substituted;
    u64 projection_shadow_ns,projection_shadow_calls;''')
    sub(c,'    kvfree(d->pair);kvfree(d->shadow_pair);kvfree(d->locator);',
        '    kvfree(d->pair);kvfree(d->shadow_pair);kvfree(d->locator);kvfree(d->projection_map);')
    sub(c,'    initial=kvzalloc(initial_ws,GFP_NOFS);',
        '''    d->projection_cap=CENSUS_MAX_RECORDS/4+d->plan_cap+64;
    d->projection_map=kvcalloc(d->projection_cap,sizeof(*d->projection_map),GFP_NOFS);
    if(!d->projection_map)goto out;
    initial=kvzalloc(initial_ws,GFP_NOFS);''')
    # Preserve the exact bound witness BEFORE any candidate DATA/metadata
    # can be submitted; recheck all prepared output coordinates at apply.
    sub(c,'static int direct_prepare(struct super_block *sb,enum direct_phase phase,u64 ticks)',
        '''static int direct_projection_preserves(const struct direct_state *d)
{
    size_t i,j;
    if(!d->projection_bound||!d->projection_count||d->projection_count>d->projection_cap||!d->projection_map)
        return -EUCLEAN;
    for(i=0;i<2;i++){
        const struct direct_meta_delta *p=d->pair+i;u64 pe,we;
        if(check_add_overflow(p->physical,(u64)B,&pe)||check_add_overflow(p->offset,(u64)B,&we))return -EUCLEAN;
        for(j=0;j<d->projection_count;j++){
            const struct direct_projection_piece *q=d->projection_map+j;u64 qe,oe;
            if(!q->bytes||check_add_overflow(q->physical,q->bytes,&qe)||check_add_overflow(q->offset,q->bytes,&oe)||
               (p->physical<qe&&q->physical<pe)||(p->offset<oe&&q->offset<we))return -EUCLEAN;
        }
    }
    return 0;
}
static int direct_prepare(struct super_block *sb,enum direct_phase phase,u64 ticks)''')
    sub(c,'    d->phase=phase;d->prepared=true;',
        '    rc=direct_projection_preserves(d);if(rc)return rc;\n    d->phase=phase;d->prepared=true;')
    sub(c,'    if(d->pair[0].physical==d->pair[1].physical||d->pair[0].offset==d->pair[1].offset)goto out;',
        '''    if(d->pair[0].physical==d->pair[1].physical||d->pair[0].offset==d->pair[1].offset)goto out;
    rc=direct_projection_preserves(d);if(rc)goto out;''')
    sub(c,'    for(i=0;i<2;i++)memcpy(d->live+d->pair[i].offset,d->pair[i].after,B);',
        '''    // This is the ONLY post-bind writer of the private expected
    // wire. Both exact deltas are disjoint from every original witness
    // piece in BOTH coordinate spaces, verified before any write.
    for(i=0;i<2;i++)memcpy(d->live+d->pair[i].offset,d->pair[i].after,B);
    d->projection_preserved++;''')
    sub(c,'static int direct_projection_preserves(const struct direct_state *d)',
        '''static int direct_projection_data_preserves(const struct direct_state *d,u64 physical)
{
    size_t i;u64 end;
    if(!d->projection_bound||!d->projection_count||d->projection_count>d->projection_cap||!d->projection_map||
       check_add_overflow(physical,(u64)B,&end))return -EUCLEAN;
    for(i=0;i<d->projection_count;i++){
        const struct direct_projection_piece *q=d->projection_map+i;u64 stop;
        if(!q->bytes||check_add_overflow(q->physical,q->bytes,&stop)||
           (physical<stop&&q->physical<end))return -EUCLEAN;
    }
    return 0;
}
static int direct_projection_preserves(const struct direct_state *d)''')
    sub(s,'        batch->plan[i]=p;',
        '        rc=direct_projection_data_preserves(d,p);if(rc)return rc;\n        batch->plan[i]=p;')
    # Definition after standard_home/standard_controls and direct_state.
    sub(s,'#include "direct_capture_kernel.h"', '#include "direct_capture_kernel.h"\n#include "direct_projection_kernel.h"')
    sub(s,'    if(mnt->census_valid!=1)return -EOPNOTSUPP;', '''    if(mnt->census_valid!=1)return -EOPNOTSUPP;
    rc=direct_projection_check(sb,sw,true);if(rc)return rc;''')
    sub(s,'    struct typed_work *w;struct direct_state *d=mnt->direct_state;size_t i;u64 rank,ticks;int rc;',
        '    struct direct_state *d=mnt->direct_state;size_t i;u64 rank,ticks;int rc;')
    sub(s,'''    w=&sw->work;
    rc=direct_live_compare(sb);if(rc)return rc;
    rc=standard_home(sb,sw);if(rc)return rc;
    rc=standard_controls(sb,sw,false);if(rc)return rc;
    rc=origin_audit(sb,w);if(rc)return rc;''','    rc=direct_admission(sb,sw);if(rc)return rc;')
    sub(s,'''        rc=direct_live_compare(sb);
        if(!rc)rc=standard_home(sb,mnt->standard_work);
        if(!rc)rc=standard_controls(sb,mnt->standard_work,false);
        if(!rc)rc=origin_audit(sb,&mnt->standard_work->work);''',
        '        rc=direct_admission(sb,mnt->standard_work);')
    sub(s,'    direct_summary(mnt,rc);','''    direct_summary(mnt,rc);
    if(mnt->direct_state){
        struct direct_state *d=mnt->direct_state;
        pr_info("DIRECT_PROJECTION_SUMMARY calls=%llu ns=%llu bytes=%llu observed=%llu pieces=%llu substituted=%llu shadow_calls=%llu shadow_ns=%llu shadow=%u preserved=%llu proof=1\\n",
            d->projection_calls,d->projection_ns,d->projection_bytes,d->projection_observed,d->projection_pieces,
            d->projection_substituted,d->projection_shadow_calls,d->projection_shadow_ns,direct_projection_shadow,d->projection_preserved);
    }''')
    for f in ('direct_projection.rs','direct_projection_kernel.h'):shutil.copyfile(HERE/f,out/f)
    p=out/'guest_swap_rust.rs';p.write_text(p.read_text()+'\ninclude!("direct_projection.rs");\n')
    return {'baseline':origin,'staged':{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.rglob('*'))if p.is_file()}}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))

