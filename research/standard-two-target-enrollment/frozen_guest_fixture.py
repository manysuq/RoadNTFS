#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Generate a fresh regular synthetic guest image and independently pinned seed."""
import argparse,hashlib,json,os,subprocess
from pathlib import Path
import run as native

def main():
    p=argparse.ArgumentParser()
    for arg in ('out','tools','lib','include'):p.add_argument('--'+arg,type=Path,required=True)
    a=p.parse_args();d=a.out.absolute();d.mkdir(mode=0o700,parents=False,exist_ok=False)
    t=a.tools.resolve();lib=a.lib.resolve();inc=a.include.resolve()
    env=os.environ.copy();env['LD_LIBRARY_PATH']=str(lib)
    assert '2026.11.30' in native.f.tcmd(t,env,'mkntfs','--version').decode()
    maker=d/'make_dirs'
    subprocess.run(['cc','-O2','-Wall','-Wextra','-Werror','-I'+str(inc),'-L'+str(lib),'-o',str(maker),
        str(native.H.parent/'standard-concurrency-audit'/'make_dirs.c'),'-lntfs-3g'],check=True)
    image,v,ts,reserve,control,en=native.generate(d,'parents-first',t,maker,env)
    wire,lcns,_,_,_,_=native.old.make_wire(v,ts,reserve,control)
    image.rename(d/'fixture.ntfs');(d/'seed').write_bytes(wire)
    manifest=dict(image_sha=hashlib.sha256(v.raw).hexdigest(),
        seed_sha=hashlib.sha256(wire).hexdigest(),enrollment_sha=hashlib.sha256(en).hexdigest(),
        report=dict(groups=len(lcns),allocated=len(v.owned),target=[v.file_group(x['ino'])for x in ts],
                    parent=[v.file_group(x['parent'])for x in ts],leaf=[x['leaf']for x in ts]))
    (d/'expected.json').write_text(json.dumps(manifest,sort_keys=True,indent=2)+'\n')
    print(json.dumps(manifest,sort_keys=True))
if __name__=='__main__':main()

