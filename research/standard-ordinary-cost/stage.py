#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Instrument existing ordinary-only successful durability phases; no transport change."""
import argparse, hashlib, importlib.util, json
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('cold', HERE.parent/'standard-cold-census'/'stage.py')
base = importlib.util.module_from_spec(spec); spec.loader.exec_module(base)

def stage(out):
    origin = base.stage(out)
    def sub(name, old, new):
        p = out/name; s = p.read_text()
        assert s.count(old) == 1, (name, old[:90], s.count(old))
        p.write_text(s.replace(old, new))
    k='direct_writer_kernel.h'; s='standard_kernel.h'
    sub(k,'    bool dirty,prepared;','''    bool dirty,prepared;
    /* Disjoint elapsed scopes, measured only on the already admitted
     * ordinary path. No new I/O, locks, buffer refs, or acknowledgments. */
    u64 cost_prepare[3],cost_apply[3],cost_pre[3],cost_transport[3],cost_flush[3],cost_post[3];
    u64 cost_epochs,cost_total,cost_scope,cost_map,cost_guard,cost_stamp,cost_data,cost_times;
''')
    sub(k,'    d->phase=phase;d->prepared=true;d->prepare_ns+=ktime_get_ns()-start;return 0;',
        '''    d->phase=phase;d->prepared=true;{
        u64 elapsed=ktime_get_ns()-start;
        d->prepare_ns+=elapsed;d->cost_prepare[phase]+=elapsed;
    }return 0;''')
    sub(k,'u64 start=ktime_get_ns();bool wave_used=false;', 'u64 start=ktime_get_ns(),tim=start;bool wave_used=false;')
    sub(k,'    if(ordinary_pair_writeback&&phase==DIRECT_TIMES){\n        bool fallback=true;',
        '''    d->cost_pre[phase]+=ktime_get_ns()-tim;tim=ktime_get_ns();
    if(ordinary_pair_writeback&&phase==DIRECT_TIMES){
        bool fallback=true;''')
    sub(k,'''    {
        u64 fs=ktime_get_ns();
        rc=fence(sb);''','''    d->cost_transport[phase]+=ktime_get_ns()-tim;
    {
        u64 fs=ktime_get_ns();
        rc=fence(sb);
        d->cost_flush[phase]+=ktime_get_ns()-fs;''')
    sub(k,'    // Only advance the private expected current cohort after every','    tim=ktime_get_ns();\n    // Only advance the private expected current cohort after every')
    sub(k,'''    rc=0;
out:
    d->prepared=false;d->metadata_ns+=ktime_get_ns()-start;return rc;''','''    d->cost_post[phase]+=ktime_get_ns()-tim;
    rc=0;
out:
    d->prepared=false;{
        u64 elapsed=ktime_get_ns()-start;
        d->metadata_ns+=elapsed;d->cost_apply[phase]+=elapsed;
    }return rc;''')
    sub(s,'struct direct_state *d=mnt->direct_state;size_t i;u64 rank,ticks;int rc;',
        'struct direct_state *d=mnt->direct_state;size_t i;u64 rank,ticks,start=ktime_get_ns(),tim;int rc;')
    sub(s,'    rc=direct_ordinary_admission(sb,sw);if(rc)return rc;\n    for(i=0;i<batch->count;i++){',
        '''    tim=ktime_get_ns();rc=direct_ordinary_admission(sb,sw);if(rc)return rc;
    d->cost_scope+=ktime_get_ns()-tim;tim=ktime_get_ns();
    for(i=0;i<batch->count;i++){''')
    sub(s,'    if(!d->dirty){\n        rc=direct_prepare(sb,DIRECT_DIRTY,0);','''    d->cost_map+=ktime_get_ns()-tim;tim=ktime_get_ns();
    if(!d->dirty){
        rc=direct_prepare(sb,DIRECT_DIRTY,0);''')
    sub(s,'    rc=direct_prepare(sb,DIRECT_TIMES,ticks);if(rc)return rc;\n    mnt->standard_admitted=batch;',
        '''    d->cost_guard+=ktime_get_ns()-tim;tim=ktime_get_ns();
    rc=direct_prepare(sb,DIRECT_TIMES,ticks);if(rc)return rc;
    d->cost_stamp+=ktime_get_ns()-tim;tim=ktime_get_ns();
    mnt->standard_admitted=batch;''')
    sub(s,'''    if(rc)return rc;
    /* All DATA completions precede native SI/FN''', '''    if(rc)return rc;
    d->cost_data+=ktime_get_ns()-tim;tim=ktime_get_ns();
    /* All DATA completions precede native SI/FN''')
    sub(s,'    d->published_rank=rank;d->published_ticks=ticks;return 0;',
        '''    d->cost_times+=ktime_get_ns()-tim;
    d->published_rank=rank;d->published_ticks=ticks;
    d->cost_epochs++;d->cost_total+=ktime_get_ns()-start;return 0;''')
    sub(s,'        pr_info("DIRECT_ORDINARY_SUMMARY ','''        unsigned int i;
        pr_info("ORDINARY_COST epochs=%llu total_ns=%llu scope_ns=%llu map_ns=%llu guard_ns=%llu stamp_ns=%llu data_ns=%llu times_ns=%llu\\n",
            d->cost_epochs,d->cost_total,d->cost_scope,d->cost_map,d->cost_guard,d->cost_stamp,d->cost_data,d->cost_times);
        for(i=0;i<3;i++)pr_info("ORDINARY_COST_PHASE_%u prepare_ns=%llu apply_ns=%llu pre_ns=%llu transport_ns=%llu flush_ns=%llu post_ns=%llu\\n",
            i,d->cost_prepare[i],d->cost_apply[i],d->cost_pre[i],d->cost_transport[i],d->cost_flush[i],d->cost_post[i]);
        pr_info("DIRECT_ORDINARY_SUMMARY ''')
    return {'baseline':origin,'staged':{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.rglob('*')) if p.is_file()}}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))
