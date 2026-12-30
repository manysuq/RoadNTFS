#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate fixed-DATA-only disjoint-member candidate, never Strict/E2."""
from pathlib import Path
import argparse,hashlib,importlib.util,json
H=Path(__file__).resolve().parent
OLD=H.parent/'standard-data-only'
spec=importlib.util.spec_from_file_location('std_data_only',OLD/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
def stage(out):
    original=base.stage(out)
    expected=json.loads((OLD/'tested-sources.json').read_text())['staged']
    assert expected==original['staged'],'historical Standard source drift'
    def replace(name,a,b):
        p=out/name;s=p.read_text();assert s.count(a)==1,(name,a)
        p.write_text(s.replace(a,b))
    # Only this fixed-allocated DATA-only collector permits a forward gap.
    # A cyclic/backward scan starts a fresh batch. No folio or wb item is
    # released before the existing checked sink and fence complete.
    replace('vfs.c',
      '(b->count && folio_pos(b->folios[b->count-1])+RNTFS_SCRATCH!=pos)',
      '(b->count && folio_pos(b->folios[b->count-1])+RNTFS_SCRATCH>pos)')
    # Defense in depth: even a malformed private plan cannot admit a
    # backward/overlapping member. The original owner, physical collision,
    # member, borrowed folio, completion and fence checks are unchanged.
    replace('standard_kernel.h','struct typed_work *w;size_t i;int rc;',
      'struct typed_work *w;size_t i;int rc;u64 previous=0;')
    replace('standard_kernel.h','u64 off=folio_pos(batch->folios[i]),p,live=0,left=0;\n        if(off%B||off>=mnt->profile->logical[0])return -EUCLEAN;',
      '''u64 off=folio_pos(batch->folios[i]),p,live=0,left=0,end;
        if(off%B||check_add_overflow(off,(u64)B,&end)||
           end>mnt->profile->logical[0]||(i&&off<previous))return -EUCLEAN;
        previous=end;''')
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if candidate[n]!=expected[n]}
    assert changed=={'vfs.c','standard_kernel.h'}
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    print(json.dumps(stage(p.parse_args().out.absolute()),sort_keys=True,indent=2))
