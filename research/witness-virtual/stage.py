#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Isolated disposable kernel module for the clean four-page experiment only."""
import argparse, sys
from pathlib import Path
here = Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'registered-sf'))
import stage as canonical

def sub(name, old, new, n=1):
    p=out/name; s=p.read_text()
    if s.count(old)!=n: raise ValueError(f"{name}: source drift: {old[:60]}")
    p.write_text(s.replace(old,new))

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out',type=Path,required=True)
    out=ap.parse_args().out.absolute()
    canonical.stage(out)
    g='guest_swap_kernel.h'; w='session_wire.h'; s='session_state.h'
    sub(w, 'u8 prior[RMASK]', 'u32 wstart,vote[4]; u8 prior[RMASK]')
    sub(w, 'h?i:4+i','h?i:(i<4?4+i:12+i-4)')
    sub(w, 'memcpy(p+8,swap_cookie,32);','''if(!head && r->gen) {
        memcpy(p,"WSCLEAN1",8);
        put_unaligned_le32(r->wstart,p+1680);
        for(unsigned j=0;j<4;j++)put_unaligned_le32(r->vote[j],p+1684+4*j);
    }
    memcpy(p+8,swap_cookie,32);''')
    sub(w, 'head?"RTL5HD01":"RTL5MD01",8)||', 'head?"RTL5HD01":get_unaligned_le64(p+48)?"WSCLEAN1":"RTL5MD01",8)||')
    sub(w, '((head?r->serial:r->gen)&1)', '(head?(r->serial&1):(r->gen%3))')
    sub(w, 'r->kind=get_unaligned_le32(p+1116);','''if(r->gen) {
            r->wstart=get_unaligned_le32(p+1680);
            if(enp->tp<4 || r->wstart>enp->tp-4)return -EUCLEAN;
            for(unsigned j=0;j<4;j++){
                r->vote[j]=get_unaligned_le32(p+1684+4*j);
                if(r->vote[j]>65536U)return -EUCLEAN;
            }
        }
        r->kind=get_unaligned_le32(p+1116);''')
    sub(w, 'kvcalloc(4,sizeof(*v)', 'kvcalloc(h?4:6,sizeof(*v)')
    sub(w, 'bool ok[4]={};', 'unsigned slots=h?4:6;bool ok[6]={};')
    sub(w, 'i<4;', 'i<slots;',2); sub(w,'j<4;j++)if(ok[j])','j<slots;j++)if(ok[j])')
    sub(w,'2*((header?r->serial:r->gen)&1)','2*(header?(r->serial&1):(r->gen%3))',2)
    sub(s,'open=h->serial&1;changed=d->gen>h->gen;','''open=h->serial&1;changed=d->gen>h->gen;
    /* This experiment deliberately implements NO OPEN recovery. */
    if(open){rc=-EOPNOTSUPP;goto done;}''')
    sub(g,'static int swap_mount(struct super_block *sb)','''static bool witness_clean,witness_split;
module_param(witness_clean,bool,0400);
module_param(witness_split,bool,0400);
static int swap_mount(struct super_block *sb)''')
    sub(g,'if(joint_s_layout>2||','''if(!witness_clean||joint_s_layout!=2||strcmp(sb->s_bdev->bd_disk->disk_name,"vda")||
       !disk_to_dev(sb->s_bdev->bd_disk)->parent||
       strcmp(dev_driver_string(disk_to_dev(sb->s_bdev->bd_disk)->parent),"virtio_blk"))
        return -EOPNOTSUPP;
    pr_info("WITNESS_VIRTUAL ordinary-only atomic_min=%u atomic_max=%u split=%u\\n",
       bdev_atomic_write_unit_min_bytes(sb->s_bdev),bdev_atomic_write_unit_max_bytes(sb->s_bdev),witness_split);
    if(joint_s_layout>2||''')
    sub(g,'if(fixed)wal_pages=', '''if(fixed||batch->count!=4||batch->tail_valid||
       (mnt->profile->logical[0]%B)||!batch->borrowed){rc=-EOPNOTSUPP;goto out;}
    if(fixed)wal_pages=''')
    sub(g,'rc=wf_data(sb,w->next,batch);if(rc)goto out;', '''/* ISSUE NO ATOMIC I/O and advertise no U. Isolated clean model only.
         * All four old destination pages are inspected before any DATA write.
         * Immutable source folios and the mount lock cover capture through D. */
        decision->wstart=first;
        for(i=0;i<4;i++){
            const u8 *src;struct folio *f=batch->folios[i];u64 dest=rphys(mnt,w->next,first+i);
            if(dest==U64_MAX||dest%B||folio_pos(f)/B!=first+i){rc=-EUCLEAN;goto out;}
            rc=rntfs_read_disk(sb,dest,w->a,B);if(rc)goto out;
            src=kmap_local_folio(f,0);decision->vote[i]=65536U;
            for(unsigned j=0;j<B;j++){
                u8 diff=src[j]^w->a[j];
                if(diff){unsigned bit=__ffs((unsigned long)diff);
                    decision->vote[i]=2*(8*j+bit)+((src[j]>>bit)&1);break;}
            }
            kunmap_local(src);
        }
        rc=wf_data(sb,w->next,batch);if(rc)goto out;''')
    sub(g,'rc=fence(sb);if(rc)goto out;\n        rc=ss_decide','if(witness_split){rc=fence(sb);if(rc)goto out;}\n        rc=ss_decide')
    # Submit one ordinary 4-KiB guest DATA BIO per modeled unit, not one
    # large contiguous request. No REQ_ATOMIC and no queue feature spoofing.
    sub('pool_map.h','while(end<n&&end-i<BIO_MAX_VECS&&w->phys[end]==w->phys[i]+(end-i)*B)end++;',
        '/* one ordinary four-KiB DATA submission per modeled unit */')
    sub(s,'if(d->kind&&(open||c->gen!=d->gen))','''if(d->gen) {
        /* Only verify the latest certified destination after a CLEAN close;
         * a model selector for interrupted candidates is deliberately absent. */
        for(unsigned j=0;j<4;j++){
            u64 addr=rphys(mnt,d->next,d->wstart+j);u32 vote=d->vote[j];
            if(addr==U64_MAX||addr%B){rc=-EUCLEAN;goto done;}
            rc=rntfs_read_disk(sb,addr,w->a,B);if(rc)goto done;
            if(vote!=65536U&&((w->a[vote/16]>>(vote/2%8))&1)!=(vote%2)){
                rc=-EUCLEAN;goto done;
            }
        }
    }
    if(d->kind&&(open||c->gen!=d->gen))''')
