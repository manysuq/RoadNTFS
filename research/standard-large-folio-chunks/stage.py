#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate transport coalescing for exact consecutive 4KiB views in a WB owner."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-large-single-read'
def stage(out):
    sp=importlib.util.spec_from_file_location('std_large_single',P/'stage.py')
    base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
    original=base.stage(out)['candidate']
    expected=json.loads((P/'staged-sources.json').read_text())['candidate']
    assert original==expected,'prior single-read source drift'
    def sub(n,a,b):
        p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
    sub('vfs.c','    u64 direct_attempts,direct_selected,direct_pages,direct_bios,direct_drained;',
        '    u64 direct_attempts,direct_selected,direct_pages,direct_bios,direct_drained;\n    u64 rdf_chunk_attempts,rdf_chunk_fallback,rdf_chunk_selected,rdf_chunk_pages,rdf_chunk_adds,rdf_chunk_actual;')
    sub('pool_map.h',' struct ew_span span[EW_PAGES];',
        ' struct ew_span span[EW_PAGES];\n u16 rdf_chunks[EW_PAGES];')
    sub('direct_folio.h','module_param(standard_direct_folio,bool,0400);',
        'module_param(standard_direct_folio,bool,0400);\nstatic bool standard_direct_owner_chunks;\nmodule_param(standard_direct_owner_chunks,bool,0400);')
    sub('direct_folio.h','/* No fallback after the direct route is selected.',
        '#include "chunk_kernel.h"\n/* No fallback after the direct route is selected.')
    sub('direct_folio.h','    size_t n=batch->count,i,j,prepared=0;',
        '    size_t n=batch->count,i,j,prepared=0,chunk_adds=0,chunk_actual=0;\n    bool group=standard_direct_owner_chunks;')
    sub('direct_folio.h','''    for(i=0;i<n;){
        struct ew_span *span=&w->span[prepared];size_t end=i+1;''',
        '''    if(group){
        mnt->rdf_chunk_attempts++;
        rc=rdf_prepare_data(sb,batch,true,&prepared,&chunk_adds,&chunk_actual);
        if(rc==-ENOMEM||rc==-EOPNOTSUPP){
            /* No submitted BIO or bdev lock yet. Tear down only our own
             * partially prepared BIOs and use the exact original path. */
            rdf_drop_prepared(w,&prepared);
            mnt->rdf_chunk_fallback++;group=false;
        }else if(rc)goto out;
    }
    if(!group)for(i=0;i<n;){
        struct ew_span *span=&w->span[prepared];size_t end=i+1;''')
    sub('direct_folio.h','    mnt->direct_selected++;mnt->direct_pages+=n;mnt->direct_bios+=prepared;',
        '''    if(group){
        mnt->rdf_chunk_selected++;mnt->rdf_chunk_pages+=n;mnt->rdf_chunk_adds+=chunk_adds;mnt->rdf_chunk_actual+=chunk_actual;
    }
    mnt->direct_selected++;mnt->direct_pages+=n;mnt->direct_bios+=prepared;''')
    sub('standard_kernel.h','    if(standard_large_single_read>2',
        '    if(standard_direct_owner_chunks&&(!standard_direct_folio||!standard_large_folio_pages))return -EINVAL;\n    if(standard_large_single_read>2')
    sub('standard_kernel.h','    if(standard_direct_folio)\n        pr_info("STANDARD_DIRECT_SUMMARY',
        '''    if(standard_direct_owner_chunks)
        pr_info("STANDARD_DIRECT_CHUNKS attempts=%llu fallback=%llu selected=%llu pages=%llu adds=%llu actual=%llu\\n",
            mnt->rdf_chunk_attempts,mnt->rdf_chunk_fallback,mnt->rdf_chunk_selected,mnt->rdf_chunk_pages,mnt->rdf_chunk_adds,mnt->rdf_chunk_actual);
    if(standard_direct_folio)
        pr_info("STANDARD_DIRECT_SUMMARY''')
    for n in ('folio_chunks.h','chunk_kernel.h'):(out/n).write_bytes((H/n).read_bytes())
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in original or candidate[n]!=original[n]}
    assert changed=={'vfs.c','pool_map.h','direct_folio.h','standard_kernel.h','folio_chunks.h','chunk_kernel.h'},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args()
    print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
