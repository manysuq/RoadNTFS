#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate live HOME exact no-copy candidate; double opt-in, scalar default.
No earlier primary proof is removed, only the temporary copy before equality."""
import argparse,hashlib,json,shutil
from pathlib import Path
H=Path(__file__).resolve().parent
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
sha=lambda q:hashlib.sha256(q.read_bytes()).hexdigest()
manifest=H.parent/'standard-direct-group-kernel'/'staged-sources.json'
assert sha(manifest)=='78d7bcb86fd0daf6e4ad5de110d1be1e8c4110cb80a7faf0f7b4a4082464be86'
base=json.loads(manifest.read_text())['staged'];assert not a.out.exists()
for n,d in base.items():
 q=a.base/n;assert q.is_file()and not q.is_symlink()and sha(q)==d,n
for n in base:
 q=a.out/n;q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(a.base/n,q)
def sub(n,old,new):
 q=a.out/n;s=q.read_text();assert s.count(old)==1,(n,old[:150],s.count(old));q.write_text(s.replace(old,new))
sub('vfs.c','module_param(standard_direct_group_bounded,bool,0400);','''module_param(standard_direct_group_bounded,bool,0400);
static bool standard_direct_home_exact,standard_direct_home_shadow;
module_param(standard_direct_home_exact,bool,0400);
module_param(standard_direct_home_shadow,bool,0400);''')
sub('vfs.c','    u64 direct_flush_attempts,direct_fences,direct_acks,direct_implicit;','''    u64 direct_flush_attempts,direct_fences,direct_acks,direct_implicit;
    u64 home_calls,home_success,home_ns,home_exact_blocks,home_exact_bytes,home_exact_hits,home_shadow_calls,home_poison;''')
sub('vfs.c','    bool direct_requested,direct_bounded_requested;','    bool direct_requested,direct_bounded_requested,direct_home_exact_requested,direct_home_shadow_requested;')
sub('vfs.c','       opt->direct_bounded_requested!=standard_direct_group_bounded||','''       opt->direct_bounded_requested!=standard_direct_group_bounded||
       opt->direct_home_exact_requested!=standard_direct_home_exact||
       opt->direct_home_shadow_requested!=standard_direct_home_shadow||
       (standard_direct_home_shadow&&!standard_direct_home_exact)||''')
sub('vfs.c','    if(!strcmp(p->key,"standard_direct_group_bounded")){opt->direct_bounded_requested=true;return 0;}','''    if(!strcmp(p->key,"standard_direct_group_bounded")){opt->direct_bounded_requested=true;return 0;}
    if(!strcmp(p->key,"standard_direct_group_home_exact")){opt->direct_home_exact_requested=true;return 0;}
    if(!strcmp(p->key,"standard_direct_group_home_shadow")){opt->direct_home_shadow_requested=true;return 0;}''')
sub('vfs.c','            pr_info("DIRECT_GROUP bounded=','''            pr_info("DIRECT_GROUP_HOME exact=%u shadow=%u calls=%llu success=%llu blocks=%llu bytes=%llu hits=%llu shadow_calls=%llu poison=%llu ns=%llu\\n",
                standard_direct_home_exact,standard_direct_home_shadow,mount->home_calls,mount->home_success,mount->home_exact_blocks,
                mount->home_exact_bytes,mount->home_exact_hits,mount->home_shadow_calls,mount->home_poison,mount->home_ns);
            pr_info("DIRECT_GROUP bounded=''')
sub('direct_g1.h','static int wdio_full(struct inode *inode)','''#include "home_exact.h"
static int wdio_full(struct inode *inode)''')
sub('direct_g1.h','    rc=standard_home(sb,sw);if(rc){','    rc=wdio_home(sb,sw);if(rc){')
sub('group.h','    rc=standard_home(sb,mnt->standard_work);if(rc)return rc;','    rc=wdio_home(sb,mnt->standard_work);if(rc)return rc;')
shutil.copyfile(H/'home_exact.h',a.out/'home_exact.h')
changed={n for n,d in base.items()if sha(a.out/n)!=d}
assert changed=={'vfs.c','direct_g1.h','group.h'},changed
print(json.dumps(dict(base=base,staged={str(q.relative_to(a.out)):sha(q)for q in sorted(a.out.rglob('*'))if q.is_file()}),indent=2))
