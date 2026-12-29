#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate, opt-in #88 timestamp writeback experiment; existing guard and data path."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('ordinary88',HERE.parent/'standard-ordinary-scoped'/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
def stage(out):
    origin=base.stage(out);p=out/'direct_writer_kernel.h';s=p.read_text()
    def sub(a,b):
        nonlocal s
        assert s.count(a)==1,(a[:100],s.count(a));s=s.replace(a,b)
    sub('    bool dirty,prepared;', '''    bool dirty,prepared;
    errseq_t pair_wb_err;
    u64 pair_epochs,pair_completed,pair_errors,pair_submits,pair_waits,pair_pending_at_second;
    u64 pair_pin_ns,pair_dirty_ns,pair_submit_ns,pair_join_ns,pair_flush_ns;''')
    sub('    sha256(d->live,d->len,digest);','    d->pair_wb_err=filemap_sample_wb_err(sb->s_bdev->bd_mapping);\n    sha256(d->live,d->len,digest);')
    # Define helper after direct_delta_bounds/write_delta and before direct_apply.
    sub('static int direct_apply(struct super_block *sb,enum direct_phase phase)', (HERE/'pair_writeback.h').read_text()+'\nstatic int direct_apply(struct super_block *sb,enum direct_phase phase)')
    sub('    for(i=0;i<2;i++){rc=direct_write_delta(sb,d,i);if(rc)goto out;}\n    rc=fence(sb);if(rc)goto out;d->metadata_flushes++;', '''    if(ordinary_pair_writeback&&phase==DIRECT_TIMES){
        rc=direct_pair_writeback(sb,d);if(rc)goto out;
    }else for(i=0;i<2;i++){rc=direct_write_delta(sb,d,i);if(rc)goto out;}
    {
        u64 fs=ktime_get_ns();
        rc=fence(sb);
        if(ordinary_pair_writeback&&phase==DIRECT_TIMES)d->pair_flush_ns+=ktime_get_ns()-fs;
        if(rc)goto out;
        d->metadata_flushes++;
    }''')
    # Determine actual generated publication line, preserve projection checks.
    sub('    for(i=0;i<2;i++)memcpy(d->live+d->pair[i].offset,d->pair[i].after,B);', '''    if(ordinary_pair_writeback&&phase==DIRECT_TIMES){
        rc=filemap_check_wb_err(sb->s_bdev->bd_mapping,d->pair_wb_err);if(rc)goto out;
    }
    for(i=0;i<2;i++)memcpy(d->live+d->pair[i].offset,d->pair[i].after,B);''')
    sub('    pr_info("DIRECT_WRITER_SUMMARY ', '''    pr_info("DIRECT_PAIR_SUMMARY enabled=%u epochs=%llu completed=%llu errors=%llu submits=%llu waits=%llu pending_at_second=%llu pin_ns=%llu dirty_ns=%llu submit_ns=%llu join_ns=%llu flush_ns=%llu\\n",
        ordinary_pair_writeback,d->pair_epochs,d->pair_completed,d->pair_errors,d->pair_submits,d->pair_waits,
        d->pair_pending_at_second,d->pair_pin_ns,d->pair_dirty_ns,d->pair_submit_ns,d->pair_join_ns,d->pair_flush_ns);
    pr_info("DIRECT_WRITER_SUMMARY ''')
    p.write_text(s)
    return {'baseline':origin,'staged':{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.rglob('*'))if p.is_file()}}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))
