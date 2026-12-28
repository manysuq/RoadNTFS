#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Copy the canonical guest module source; no source generation or rewriting."""
from pathlib import Path
import hashlib,json,shutil
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent.parent
def stage(dst,verify_reference=False):
    manifest=json.loads((HERE/'sources.json').read_text())
    assert not dst.exists()and not dst.is_symlink()
    entries=manifest['files'];assert len({q['name']for q in entries})==len(entries)
    plan=[]
    for q in entries:
        name=q['name'];assert name==Path(name).name and (name=='Makefile'or Path(name).suffix in ('.rs','.h','.c'))
        if q['source']=='root':src=ROOT/name
        else:assert q['source']=='overlay';src=HERE/'kernel'/name
        assert src.is_file()and not src.is_symlink()
        data=src.read_bytes();sha=hashlib.sha256(data).hexdigest()
        if verify_reference:assert sha==q['rtl5_sha256'],name
        plan.append((name,data,sha))
    dst.mkdir(parents=True)
    for name,data,sha in plan:
        p=dst/name;p.write_bytes(data);assert hashlib.sha256(p.read_bytes()).hexdigest()==sha
    return {name:sha for name,data,sha in plan}
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);p.add_argument('--verify-reference',action='store_true')
    a=p.parse_args();print(json.dumps(stage(a.out.absolute(),a.verify_reference),indent=2))
