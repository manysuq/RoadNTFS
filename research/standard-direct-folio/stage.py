#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate extra opt-in direct borrowed DATA sink, staged from exact cold-fast."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-cold-capture'
def stage(out):
    sp=importlib.util.spec_from_file_location('std_cold_direct',P/'stage.py')
    base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
    original=base.stage(out)['candidate']
    expected=json.loads((P/'staged-sources.json').read_text())['candidate']
    assert original==expected,'prior cold-fast source drift'
    def sub(n,a,b):
        p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
    for f in ('direct_ranges.h','direct_folio.h'):(out/f).write_bytes((H/f).read_bytes())
    sub('vfs.c','struct rntfs_sb {','''struct rntfs_sb {
    u64 direct_attempts,direct_selected,direct_pages,direct_bios,direct_drained;
    u64 direct_fallback[4],direct_fail,direct_post_fail;''')
    sub('pool_map.h','static int wf_data(struct super_block *sb,const u8 *view,const struct rntfs_buffered_batch *batch)',
        '#include "direct_folio.h"\nstatic int wf_data(struct super_block *sb,const u8 *view,const struct rntfs_buffered_batch *batch)')
    sub('pool_map.h',' for(i=1;i<n;i++)if(w->order[i-1].physical==w->order[i].physical)goto out;\n for(i=0;i<n;i++){',
        ''' for(i=1;i<n;i++)if(w->order[i-1].physical==w->order[i].physical)goto out;
 if(standard_direct_folio){
  bool handled;int direct_rc=rdf_data(sb,batch,&handled);
  if(handled||direct_rc)return direct_rc;
 }
 for(i=0;i<n;i++){''')
    sub('standard_kernel.h','    if((standard_cold_shadow&&!standard_cold_wave)',
        '''    if(standard_direct_folio&&(!mnt->standard_normal_fast_requested||!standard_normal_contract_fast||!IS_ENABLED(CONFIG_BUFFER_HEAD)))return -EINVAL;
    if((standard_cold_shadow&&!standard_cold_wave)''')
    sub('standard_kernel.h','    pr_info("STANDARD_SUMMARY rc=%d',
        '''    if(standard_direct_folio)
        pr_info("STANDARD_DIRECT_SUMMARY attempts=%llu selected=%llu pages=%llu bios=%llu drained=%llu topology=%llu openers=%llu lock=%llu cache=%llu fail=%llu post_fail=%llu\\n",
            mnt->direct_attempts,mnt->direct_selected,mnt->direct_pages,mnt->direct_bios,mnt->direct_drained,
            mnt->direct_fallback[0],mnt->direct_fallback[1],mnt->direct_fallback[2],mnt->direct_fallback[3],
            mnt->direct_fail,mnt->direct_post_fail);
    pr_info("STANDARD_SUMMARY rc=%d''')
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in original or candidate[n]!=original[n]}
    assert changed=={'vfs.c','pool_map.h','standard_kernel.h','direct_ranges.h','direct_folio.h'},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args()
    print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
