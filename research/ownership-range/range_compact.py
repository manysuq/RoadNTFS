#!/usr/bin/env python3
"""One-page range decision. Same physical anchors and ownership proof; no
duplicate 32 KiB of derivable MFT+dirty-guard images on the storage path.
The older complete descriptor variant remains available for comparison."""
from pathlib import Path
import sys
import range_gate as rg
def generate(t,split,v,res):
    return rg.generate(t,split,v,res,b'RNRC4K01')
def instrument(dst,f):
    rg.instrument(dst,f);p=dst/'guest_swap_kernel.h';s=p.read_text()
    s=s.replace('RNRG4K01','RNRC4K01').replace('RNRGDS01','RNRCDS01')
    s=rg.replace1(s,'if(!memcmp(w->a,"RNSW4K02",8)','if(!memcmp(w->a,"RNRG4K01",8)||!memcmp(w->a,"RNSW4K02",8)')
    s=rg.replace1(s,'for(i=0;i<DES_PAGES;i++){rc=rntfs_read_disk(sb,at+i*B,w->desc+i*B,B);if(rc)return rc;}',
                   'rc=rntfs_read_disk(sb,at,w->desc,B);if(rc)return rc;')
    s=rg.replace1(s,'if(typed_crc(w->desc,DES_BYTES)!=s->digest)','if(typed_crc(w->desc,B)!=s->digest)')
    # Exact on-disk header has already been reconstructed and compared,
    # including known seed/owner identity, dimensions, old/new masks,
    # sequence, epoch, payload digest and strict zero padding.
    # No recovery home pointers or physical guard writes come from disk.
    s=rg.between(s,'    if(memcmp(OLD(w),w->expected_old,2*B)','    return 0;\n}', '''    memcpy(OLD(w),w->expected_old,2*B);memcpy(NEW(w),w->expected_new,2*B);
    memcpy(MAIN_CLEAN(w),swap_guard_clean,B);memcpy(MIRROR_CLEAN(w),swap_guard_clean+B,B);
    memcpy(MAIN_DIRTY(w),w->dirty_guard,B);memcpy(MIRROR_DIRTY(w),w->dirty_guard+B,B);
''')
    s=rg.replace1(s,'s.digest=typed_crc(w->desc,DES_BYTES);','s.digest=typed_crc(w->desc,B);')
    s=rg.replace1(s,'for(i=0;i<DES_PAGES;i++){rc=rntfs_write_disk_raw(sb,at+i*B,w->desc+i*B,B);if(rc)goto out;if(!i)swap_pause(13);}',
                   'rc=rntfs_write_disk_raw(sb,at,w->desc,B);if(rc)goto out;swap_pause(13);')
    p.write_text(s)
def cert(raw,f,e,v,res):return rg.active_certificate(raw,f,e,v,res,compact=True)
if __name__=='__main__':rg.main(instrument,generate,cert)
