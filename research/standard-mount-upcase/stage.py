#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Independent opt-in native UpCase read plan, not diagnostic mount build."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent;P=H.parent/'standard-mount-parallel'
def stage(out):
 sp=importlib.util.spec_from_file_location('std_mount_parallel',P/'stage.py');base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
 got=base.stage(out);expected=json.loads((P/'staged-sources.json').read_text());assert got==expected
 def sub(n,a,b):
  p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
 for n in ('mount_upcase.h','mount_upcase.rs','upcase_plan.rs'):(out/n).write_bytes((H/n).read_bytes())
 sub('parser.rs','mod security;','mod security;\n#[path="mount_upcase.rs"] mod mount_upcase;')
 sub('standard_kernel.h','module_param(standard_mount_parallel,bool,0400);','module_param(standard_mount_parallel,bool,0400);\nstatic bool standard_upcase_wave,standard_upcase_shadow;\nmodule_param(standard_upcase_wave,bool,0400);\nmodule_param(standard_upcase_shadow,bool,0400);')
 sub('vfs.c','static int rntfs_fill_super(struct super_block *sb, struct fs_context *fc)','''#include "mount_upcase.h"
static int rntfs_fill_super(struct super_block *sb, struct fs_context *fc)''')
 sub('vfs.c','size_t off, state_size = rntfs_state_size();','size_t state_size = rntfs_state_size();')
 sub('vfs.c','    opt->filled_super = true;','''    opt->filled_super = true;
    if((standard_upcase_shadow&&!standard_upcase_wave)||(standard_upcase_wave&&
       (!opt->standard_normal_fast_requested||!standard_normal_contract_fast||!standard_data_only||sb_rdonly(sb))))return -EINVAL;''')
 sub('vfs.c','''\tfor (off = 0; off < UPCASE_BYTES; off += RNTFS_SCRATCH) {
\t\trc = rntfs_file_read(sb, state, 10, case_info.sequence, off, table + off,
\t\t\t\t     RNTFS_SCRATCH, scratch, RNTFS_SCRATCH);
\t\tif (rc != RNTFS_SCRATCH) {
\t\t\trc = rc < 0 ? rc : -EIO;
\t\t\tgoto fail;
\t\t}
\t}''','''    rc=mount_upcase_read(sb,state,state_size,case_info.sequence,table,scratch);
    if(rc)goto fail;''')
 candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
 changed={n for n in candidate if n not in got['candidate']or candidate[n]!=got['candidate'][n]};assert changed=={'parser.rs','standard_kernel.h','vfs.c','mount_upcase.h','mount_upcase.rs','upcase_plan.rs'},changed
 return dict(base=got['candidate'],candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args();print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
