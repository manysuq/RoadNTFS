#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Diagnostic-only READ gate interleaving, precise prior RO hook source."""
import argparse,hashlib,json,shutil
from pathlib import Path
H=Path(__file__).resolve().parent;p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();sha=lambda q:hashlib.sha256(q.read_bytes()).hexdigest()
manifest=H.parent/'standard-ro-iomap-bio-hook'/'staged-sources.json';assert sha(manifest)=='a653b67137312bcadb2c50c5a507ddd9cb4f0811dcb7a4623a332716df17e9cf';base=json.loads(manifest.read_text())['staged'];assert not a.out.exists()
for file,digest in base.items():
 q=a.base/file;assert q.is_file()and not q.is_symlink()and sha(q)==digest,file
for file in base:
 q=a.out/file;q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(a.base/file,q)
def sub(n,old,new):
 p=a.out/n;s=p.read_text();assert s.count(old)==1,(n,old[:120],s.count(old));p.write_text(s.replace(old,new))
sub('vfs.c','#include <linux/blk-crypto.h>','#include <linux/blk-crypto.h>\n#include <linux/delay.h>')
sub('hook.h','    disk=(u64)bio->bi_iter.bi_sector<<SECTOR_SHIFT;n=bytes/B;', '''    /* Test-only deterministic interleaving: this READ already has a
     * proved plan and iomap parent but has NOT been reserved or submitted.
     * Sleep in synchronous submit context, not in callback or spin lock.
     * Another reader will observe actual device EIO and latch revocation. */
    if(file_offset==1501ULL*B&&bytes==B){pr_info("RO_IOMAP_REVOKE_WAIT file_offset=%lld\\n",(long long)file_offset);msleep(700);}
    disk=(u64)bio->bi_iter.bi_sector<<SECTOR_SHIFT;n=bytes/B;''')
assert sha(a.out/'standard_kernel.h')==base['standard_kernel.h'] and sha(a.out/'pool_map.h')==base['pool_map.h']
print(json.dumps(dict(base=base,staged={str(q.relative_to(a.out)):sha(q)for q in sorted(a.out.rglob('*'))if q.is_file()}),indent=2))
