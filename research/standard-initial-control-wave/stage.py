#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Mount-only initial exact control-region capture, separate from UpCase flag."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent;P=H.parent/'standard-mount-upcase'
def stage(out):
 sp=importlib.util.spec_from_file_location('std_upcase',P/'stage.py');base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
 got=base.stage(out);expected=json.loads((P/'staged-sources.json').read_text());assert got==expected
 def sub(n,a,b):
  p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
 for n in ('initial_control_order.h','initial_control_capture.h'):(out/n).write_bytes((H/n).read_bytes())
 f='standard_kernel.h'
 sub(f,'module_param(standard_upcase_shadow,bool,0400);','module_param(standard_upcase_shadow,bool,0400);\nstatic bool standard_initial_control_wave,standard_initial_control_shadow;\nmodule_param(standard_initial_control_wave,bool,0400);\nmodule_param(standard_initial_control_shadow,bool,0400);')
 p=out/f;s=p.read_text();start=s.index('static int standard_controls(struct super_block *sb,struct standard_work *sw,bool initial)');end=s.index('    }else{\n        u64 t0=ktime_get_ns();',start);old=s[start:end];assert old.count('rntfs_read_disk(')==2 and old.count('ss_wire(')==1 and old.count('sha256(')==1
 replacement='''#include "initial_control_capture.h"
static int standard_controls(struct super_block *sb,struct standard_work *sw,bool initial)
{
    struct rntfs_sb *mnt=sb->s_fs_info;int rc;
    if(initial){
        return standard_initial_controls(sb,sw);
'''
 sub(f,old,replacement)
 sub(f,'''    if(standard_mount_parallel&&(!mnt->standard_normal_fast_requested''','''    if((standard_initial_control_shadow&&!standard_initial_control_wave)||(standard_initial_control_wave&&
       (!mnt->standard_normal_fast_requested||!standard_normal_contract_fast||!standard_data_only)))return -EINVAL;
    if(standard_mount_parallel&&(!mnt->standard_normal_fast_requested''')
 candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
 changed={n for n in candidate if n not in got['candidate']or candidate[n]!=got['candidate'][n]};assert changed=={'standard_kernel.h','initial_control_order.h','initial_control_capture.h'},changed
 return dict(base=got['candidate'],candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args();print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
