#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate diagnostic build only: inject pre-submit resource miss after first complete BIO."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent
def stage(out):
    sp=importlib.util.spec_from_file_location('std_chunks',H/'stage.py')
    base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
    original=base.stage(out)['candidate']
    expected=json.loads((H/'staged-sources.json').read_text())['candidate']
    assert original==expected,'chunk source drift'
    def sub(n,a,b):
        p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
    sub('direct_folio.h','module_param(standard_direct_owner_chunks,bool,0400);',
        'module_param(standard_direct_owner_chunks,bool,0400);\nstatic bool standard_direct_chunk_test_miss;\nmodule_param(standard_direct_chunk_test_miss,bool,0400);')
    sub('chunk_kernel.h','        *actual+=span->bio->bi_vcnt;i=end;',
        '''        *actual+=span->bio->bi_vcnt;i=end;
        /* Diagnostic only. One fully built BIO remains unsubmitted; verify
         * ordinary pre-submit teardown/retry with no fake block completion. */
        if(standard_direct_chunk_test_miss&&*prepared==1)return -ENOMEM;''')
    sub('standard_kernel.h','    if(standard_direct_owner_chunks&&(!standard_direct_folio||!standard_large_folio_pages))return -EINVAL;',
        '    if(standard_direct_chunk_test_miss&&!standard_direct_owner_chunks)return -EINVAL;\n    if(standard_direct_owner_chunks&&(!standard_direct_folio||!standard_large_folio_pages))return -EINVAL;')
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in original or candidate[n]!=original[n]}
    assert changed=={'direct_folio.h','chunk_kernel.h','standard_kernel.h'},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args()
    print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
