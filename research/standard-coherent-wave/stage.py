#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate coherent clean-BH BIO wave for the exact ordinary timestamp pair."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('raw',HERE.parent/'standard-raw-stamp'/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
def stage(out):
    origin=base.stage(out);p=out/'direct_writer_kernel.h';s=p.read_text()
    def sub(a,b):
        nonlocal s
        assert s.count(a)==1,(a[:120],s.count(a));s=s.replace(a,b)
    # Pair flag is declared later with the helper. Wave parameter and
    # compatibility validation are mount-visible; no default path changes.
    sub('module_param(ordinary_raw_stamp,bool,0400);','''module_param(ordinary_raw_stamp,bool,0400);
static bool ordinary_meta_wave;
module_param(ordinary_meta_wave,bool,0400);''')
    sub('static bool ordinary_pair_writeback;\nmodule_param(ordinary_pair_writeback,bool,0400);','')
    sub('module_param(ordinary_meta_wave,bool,0400);','''module_param(ordinary_meta_wave,bool,0400);
static bool ordinary_pair_writeback;
module_param(ordinary_pair_writeback,bool,0400);''')
    sub('    if(ordinary_raw_stamp&&!ordinary_bound_prepare)return -EOPNOTSUPP;', '''    if((ordinary_raw_stamp&&!ordinary_bound_prepare)||(ordinary_meta_wave&&!ordinary_pair_writeback))return -EOPNOTSUPP;''')
    sub('    u64 pair_pin_ns,pair_dirty_ns,pair_submit_ns,pair_join_ns,pair_flush_ns;', '''    u64 pair_pin_ns,pair_dirty_ns,pair_submit_ns,pair_join_ns,pair_flush_ns;
    u64 wave_attempts,wave_completed,wave_errors,wave_fallbacks,wave_submits,wave_waits,wave_pending_at_second;
    u64 wave_pin_ns,wave_copy_ns,wave_submit_ns,wave_join_ns,wave_flush_ns;''')
    sub('static int direct_apply(struct super_block *sb,enum direct_phase phase)',(HERE/'wave.h').read_text()+'\nstatic int direct_apply(struct super_block *sb,enum direct_phase phase)')
    sub('struct direct_cmp_stats st={};unsigned i;int rc=-EUCLEAN;u64 start=ktime_get_ns();',
        'struct direct_cmp_stats st={};unsigned i;int rc=-EUCLEAN;u64 start=ktime_get_ns();bool wave_used=false;')
    sub('''    if(ordinary_pair_writeback&&phase==DIRECT_TIMES){
        rc=direct_pair_writeback(sb,d);if(rc)goto out;
    }else for(i=0;i<2;i++){rc=direct_write_delta(sb,d,i);if(rc)goto out;}''','''    if(ordinary_pair_writeback&&phase==DIRECT_TIMES){
        bool fallback=true;
        if(ordinary_meta_wave){rc=direct_wave_try(sb,d,&fallback);if(rc)goto out;wave_used=!fallback;}
        if(fallback){rc=direct_pair_writeback(sb,d);if(rc)goto out;}
    }else for(i=0;i<2;i++){rc=direct_write_delta(sb,d,i);if(rc)goto out;}''')
    sub('        if(ordinary_pair_writeback&&phase==DIRECT_TIMES)d->pair_flush_ns+=ktime_get_ns()-fs;',
        '        if(wave_used)d->wave_flush_ns+=ktime_get_ns()-fs;\n        else if(ordinary_pair_writeback&&phase==DIRECT_TIMES)d->pair_flush_ns+=ktime_get_ns()-fs;')
    sub('    pr_info("DIRECT_RAW_SUMMARY ','''    pr_info("DIRECT_WAVE_SUMMARY enabled=%u attempts=%llu completed=%llu errors=%llu fallbacks=%llu submits=%llu waits=%llu pending_at_second=%llu pin_ns=%llu copy_ns=%llu submit_ns=%llu join_ns=%llu flush_ns=%llu\\n",
        ordinary_meta_wave,d->wave_attempts,d->wave_completed,d->wave_errors,d->wave_fallbacks,d->wave_submits,d->wave_waits,
        d->wave_pending_at_second,d->wave_pin_ns,d->wave_copy_ns,d->wave_submit_ns,d->wave_join_ns,d->wave_flush_ns);
    pr_info("DIRECT_RAW_SUMMARY ''')
    p.write_text(s)
    return {'baseline':origin,'staged':{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.rglob('*'))if p.is_file()}}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))
