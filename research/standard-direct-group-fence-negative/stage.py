#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate scratch expected comparison mismatch AFTER successful group flush.
Never modify actual disk, BIO, immutable group map or touched state."""
import argparse,hashlib,json,shutil
from pathlib import Path
H=Path(__file__).resolve().parent;p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
sha=lambda q:hashlib.sha256(q.read_bytes()).hexdigest();manifest=H.parent/'standard-direct-group-kernel'/'staged-sources.json';assert sha(manifest)=='78d7bcb86fd0daf6e4ad5de110d1be1e8c4110cb80a7faf0f7b4a4082464be86';base=json.loads(manifest.read_text())['staged'];assert not a.out.exists()
for n,d in base.items():
 q=a.base/n;assert q.is_file()and not q.is_symlink()and sha(q)==d,n
for n in base:
 q=a.out/n;q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(a.base/n,q)
q=a.out/'group.h';s=q.read_text();old='if(compare){if(g->fence_map[page]!=p)return -EUCLEAN;}'
new='''if(compare){
            u64 expected=g->fence_map[page];
            /* Diagnostic private local expected value only; this runs
             * during post-fence reproof of the designated second group. */
            if(g->serial==2&&page==1500){expected+=B;pr_err("DIRECT_GROUP_FENCE_SCRATCH page=%lu serial=%llu\\n",page,g->serial);}
            if(expected!=p)return -EUCLEAN;
        }'''
assert s.count(old)==1;q.write_text(s.replace(old,new))
assert all(sha(a.out/n)==d for n,d in base.items()if n!='group.h')
print(json.dumps(dict(base=base,staged={str(q.relative_to(a.out)):sha(q)for q in sorted(a.out.rglob('*'))if q.is_file()}),indent=2))
