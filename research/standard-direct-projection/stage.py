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
    sub(c,'    bool dirty,prepared;', '''    bool dirty,prepared;
    bool projection_active,projection_bound;
    u64 projection_ns,projection_calls,projection_bytes,projection_observed,projection_pieces,projection_substituted;
    u64 projection_shadow_ns,projection_shadow_calls;''')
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
        pr_info("DIRECT_PROJECTION_SUMMARY calls=%llu ns=%llu bytes=%llu observed=%llu pieces=%llu substituted=%llu shadow_calls=%llu shadow_ns=%llu shadow=%u\\n",
            d->projection_calls,d->projection_ns,d->projection_bytes,d->projection_observed,d->projection_pieces,
            d->projection_substituted,d->projection_shadow_calls,d->projection_shadow_ns,direct_projection_shadow);
    }''')
    for f in ('direct_projection.rs','direct_projection_kernel.h'):shutil.copyfile(HERE/f,out/f)
    p=out/'guest_swap_rust.rs';p.write_text(p.read_text()+'\ninclude!("direct_projection.rs");\n')
    return {'baseline':origin,'staged':{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.rglob('*'))if p.is_file()}}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))

