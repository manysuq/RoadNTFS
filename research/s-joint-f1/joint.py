#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""One native S/F1 decision chain on the #54 dynamic logical EOF path."""
from pathlib import Path
import sys,struct,hashlib,os
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'s-logical-eof'))
import unified
fw=unified.fw;rg=fw.rg;nt=fw.nt;B=4096
TAGS=(b'RTJXMD01',b'RTJXHD01',b'RTJXCK01')
def wire(cookie,kind,*a,fixed=None,**kw):
    z=bytearray(unified.wire(cookie,kind,*a,**kw));z[:8]=TAGS[kind]
    if fixed is not None:
        assert kind==0
        first,old,new=fixed;assert len(old)==len(new)==B
        struct.pack_into('<I',z,1116,1)
        struct.pack_into('<III',z,1632,first,rg.typed.crc(old),rg.typed.crc(old+new))
    struct.pack_into('<I',z,B-4,rg.typed.crc(z[:-4]))
    return bytes(z)
def prep(t,split,v,res,shape,*,control_pages=22,bystanders=0):
    f=unified.prep(t,split,v,res,shape,control_pages=control_pages,bystanders=bystanders);img=f['image'];ctl=f['ranges'][2]
    n=len(fw.e.profile(f))
    with img.open('r+b')as fp:
        fp.seek(ctl+16*B);p=bytearray(fp.read(n));p[:8]=b'RTJXGEN1'
        struct.pack_into('<I',p,len(p)-4,rg.typed.crc(p[:-4]))
        for kind,j in [(1,0),(0,4),(2,8)]:fp.seek(ctl+j*B);fp.write(wire(f['cookie'],kind,0,0)*2)
        fp.seek(ctl+16*B);fp.write(p);fp.flush();os.fsync(fp.fileno())
    f['regpin']=hashlib.sha256(p).digest()
    return f
def build(dst):
    unified.build(dst)
    def replace(name,a,b):
        p=dst/name;s=p.read_text();assert s.count(a)==1,(name,a,s.count(a));p.write_text(s.replace(a,b))
    replace('swap_fixture.h','RTUXGEN1','RTJXGEN1')
    p=dst/'session_wire.h';s=p.read_text()
    for a,b in zip(unified.TAGS,TAGS):
        assert s.count(a.decode())==2;s=s.replace(a.decode(),b.decode())
    p.write_text(s)
    replace('session_wire.h','u32 sum,base_tag,whole,prev_tag,checked_tag;','u32 sum,base_tag,whole,prev_tag,checked_tag,kind,first,old_crc,wal_crc;')
    replace('session_wire.h','        memcpy(p+1120,r->base_mask,RMASK);','''        memcpy(p+1120,r->base_mask,RMASK);
        put_unaligned_le32(r->kind,p+1116);put_unaligned_le32(r->first,p+1632);
        put_unaligned_le32(r->old_crc,p+1636);put_unaligned_le32(r->wal_crc,p+1640);''')
    replace('session_wire.h','        if((r->gen&&r->base_epoch>=r->gen)', '''        r->kind=get_unaligned_le32(p+1116);r->first=get_unaligned_le32(p+1632);
        r->old_crc=get_unaligned_le32(p+1636);r->wal_crc=get_unaligned_le32(p+1640);
        if((r->gen&&r->base_epoch>=r->gen)''')
    replace('session_wire.h','''        }else if(!(r->serial&1)||!memcmp(r->prior,r->next,RMASK))return -EUCLEAN;
    }
    if(!ps_valid(enp,r->next)||(!head&&(!ps_valid(enp,r->prior)||!ps_valid(enp,r->base_mask)||
        (r->gen&&!ps_relation(enp,r->prior,r->next)))))return -EUCLEAN;''','''        }else if(!(r->serial&1))return -EUCLEAN;
        if(r->kind>1||(!r->kind&&(r->first||r->old_crc||r->wal_crc)))return -EUCLEAN;
        if(r->kind){
            u64 a=get_unaligned_le64(r->prior+496),b=get_unaligned_le64(r->next+496);
            /* F1 keeps its exact native coordinate schedule. Content
             * stamps may advance independently, or retain newer stamps. */
            if(!r->gen||r->first>=enp->tp||memcmp(r->prior,r->next,496)||
               !b||b<a||(b==a&&memcmp(r->prior+504,r->next+504,8)))return -EUCLEAN;
        }
    }
    if(!ps_valid(enp,r->next)||(!head&&(!ps_valid(enp,r->prior)||!ps_valid(enp,r->base_mask)||
        (r->gen&&!r->kind&&!ps_relation(enp,r->prior,r->next)))))return -EUCLEAN;''')
    replace('guest_swap_kernel.h','    u8 sc_home[2*B];__le32 sp_next[EN_MAX_TARGET_PAGES];','    u8 sc_home[2*B];__le32 sp_next[EN_MAX_TARGET_PAGES];\n    u8 fixed_payload[2*B]; /* one OLD and one NEW selected physical page */')
    replace('guest_swap_kernel.h','#include "session_wire.h"\n#include "super_kernel.h"','''#include "session_wire.h"
/* The 22-page native registered control file already reserves pages
 * 12..15, between H/D/C replicas and the pinned registration at 16.
 * Distinct generation parity selects the OLD/NEW bank; no external LBA. */
static u64 joint_bank(const struct en_state *ep,u64 gen)
{
    return ep->ctl+(12+2*(gen&1))*B;
}
static int joint_wal_write(struct super_block *sb,struct typed_work *w,u64 gen)
{
    struct rntfs_sb *mnt=sb->s_fs_info;u64 at=joint_bank(mnt->profile,gen);int rc;
    rc=rntfs_write_disk_raw(sb,at,w->fixed_payload,B);if(rc)return rc;
    rc=rntfs_write_disk_raw(sb,at+B,w->fixed_payload+B,B);if(rc)return rc;
    return fence(sb);
}
static int joint_check_clean(struct super_block *sb,struct typed_work *w,const struct ss_rec *d)
{
    struct rntfs_sb *mnt=sb->s_fs_info;u64 at=joint_bank(mnt->profile,d->gen),p;int rc;
    if(d->kind!=1||d->first>=PS_N)return -EUCLEAN;
    rc=rntfs_read_disk(sb,at,w->fixed_payload,B);if(rc)return rc;
    rc=rntfs_read_disk(sb,at+B,w->fixed_payload+B,B);if(rc)return rc;
    if(typed_crc(w->fixed_payload,B)!=d->old_crc||
       typed_crc(w->fixed_payload+B,B)!=d->sum||
       typed_crc(w->fixed_payload,2*B)!=d->wal_crc)return -EUCLEAN;
    p=rphys(mnt,d->next,d->first);if(p==U64_MAX)return -EUCLEAN;
    rc=rntfs_read_disk(sb,p,w->a,B);if(rc)return rc;
    return memcmp(w->a,w->fixed_payload+B,B)?-EUCLEAN:0;
}
#include "super_kernel.h"''')
    replace('session_state.h','    rc=super_cursor_view(mnt,d,c,tag);if(rc)goto done;','''    /* This F1 pilot qualifies ordinary closed sessions only. Never
     * replay or guess any unclosed selected F record. */
    if(d->kind&&(open||c->gen!=d->gen)){rc=-EUCLEAN;goto done;}
    rc=super_cursor_view(mnt,d,c,tag);if(rc)goto done;''')
    replace('session_state.h','        rc=check_payload(sb,w,d->gen-1);if(rc)goto done;','        rc=d->kind?joint_check_clean(sb,w,d):check_payload(sb,w,d->gen-1);if(rc)goto done;')
    # Distinguish representational capacity in a future native FILE
    # from bad geometry, stale current record or unrelated I/O failure.
    replace('guest_swap_rust.rs','const PS_MASK:usize=512;','const JOINT_CAPACITY:i32=-28;\nconst PS_MASK:usize=512;')
    replace('guest_swap_rust.rs','pool_map::Error::Capacity=>EOPNOTSUPP,_=>EUCLEAN})?;\n    let nlen=', 'pool_map::Error::Capacity=>JOINT_CAPACITY,_=>EUCLEAN})?;\n    let nlen=')
    replace('guest_swap_rust.rs','''    if newused>allocated|| (newused>used&&rec[used..newused].iter().any(|b|*b!=0)){
        return Err(EOPNOTSUPP);
    }''','''    if newused>allocated{return Err(JOINT_CAPACITY);}
    if newused>used&&rec[used..newused].iter().any(|b|*b!=0){return Err(EOPNOTSUPP);}''')
    replace('guest_swap_kernel.h','''    if(rc)return rc;
    rc=rntfs_range_expected(mnt->parser,&mnt->fragment,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,
           epoch+1,''','''    /* Capacity of an already selected FILE is not permission to
     * try another write route. Only the next builder can report ENOSPC. */
    if(rc)return rc==-ENOSPC?-EUCLEAN:rc;
    rc=rntfs_range_expected(mnt->parser,&mnt->fragment,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,
           epoch+1,''')
    replace('guest_swap_kernel.h','''    return rntfs_typed_guard(mnt->parser,SWAP_DIRTY_GROUP,SWAP_MIRROR_GROUP,swap_guard_clean,w->dirty_guard);
}''','''    rc=rntfs_typed_guard(mnt->parser,SWAP_DIRTY_GROUP,SWAP_MIRROR_GROUP,swap_guard_clean,w->dirty_guard);
    return rc==-ENOSPC?-EUCLEAN:rc;
}''')
    replace('guest_swap_kernel.h','static unsigned int typed_delay_ms=30000;','''/* 0 retains S; 1 permits F1 on proved future capacity only;
 * 2 prefers F1 for one-page windows, retaining S for all others. */
static unsigned int joint_policy;
module_param(joint_policy,uint,0400);
static unsigned int typed_delay_ms=30000;''')
    replace('guest_swap_kernel.h','if(PAGE_SIZE!=B||typed_delay_ms>60000||mnt->redo||mnt->journal||mnt->redo_async)','if(PAGE_SIZE!=B||typed_delay_ms>60000||joint_policy>2||mnt->redo||mnt->journal||mnt->redo_async)')
    replace('guest_swap_kernel.h','u64 epoch=mnt->typed_epoch,phys=0,span=0;int rc=-EUCLEAN;u32 payload_sum=0;','''u64 epoch=mnt->typed_epoch,phys=0,span=0,fixed_phys=0;
    int rc=-EUCLEAN;u32 payload_sum=0;size_t first=0;bool fixed=false;
    const char *why="S";''')
    replace('guest_swap_kernel.h','''    {size_t start=folio_pos(batch->folios[0])/B;if(!batch->count||batch->count>PS_K||start>=PS_N||batch->count>PS_N-start){rc=-EOPNOTSUPP;goto out;}
     for(i=0;i<batch->count;i++)if(folio_pos(batch->folios[i])/B!=start+i){rc=-EUCLEAN;goto out;}
     rc=rntfs_window_propose(PS_N,PS_K,!!(mnt->profile->logical[0]%B),w->prior,start,batch->count,w->next);if(rc)goto out;}''','''    first=folio_pos(batch->folios[0])/B;
    if(!batch->count||batch->count>PS_K||first>=PS_N||batch->count>PS_N-first){rc=-EOPNOTSUPP;goto out;}
    for(i=0;i<batch->count;i++)if(folio_pos(batch->folios[i])/B!=first+i){rc=-EUCLEAN;goto out;}
    if(!ps_valid(mnt->profile,w->prior))goto out;
    fixed=joint_policy==2&&batch->count==1;
    if(fixed)why="small";
    else {
        rc=rntfs_window_propose(PS_N,PS_K,!!(mnt->profile->logical[0]%B),w->prior,first,batch->count,w->next);
        if(rc==-EOPNOTSUPP&&joint_policy&&batch->count==1){fixed=true;why="relative-capacity";}
        else if(rc)goto out;
    }
    if(fixed){rc=typed_drain_locked(mnt,"joint-f1");if(rc)goto out;memcpy(w->next,w->prior,RMASK);}''')
    replace('guest_swap_kernel.h','    rc=expected(mnt,w,epoch);if(rc)goto out;','''    rc=expected(mnt,w,epoch);
    if(rc==-ENOSPC&&!fixed&&joint_policy&&batch->count==1){
        /* Exact old proof succeeded; only the future builder's native
         * capacity failed. No payload or decision was written. */
        fixed=true;why="native-capacity";
        rc=typed_drain_locked(mnt,"joint-f1");if(rc)goto out;
        memcpy(w->next,w->prior,496); /* retain the proposed content time */
        rc=expected(mnt,w,epoch);
    }
    if(rc)goto out;''')
    replace('guest_swap_kernel.h','    rc=ss_open(sb,w);if(rc)goto out;\n    s=(struct typed_choice)', '''    if(fixed){
        u64 live,remaining;struct folio *f=batch->folios[0];
        fixed_phys=rphys(mnt,w->prior,first);
        if(batch->count!=1||fixed_phys==U64_MAX||fixed_phys!=rphys(mnt,w->next,first)){rc=-EUCLEAN;goto out;}
        rc=rntfs_lab_cached_alloc_piece(mnt->parser,data->parser,first*B,mnt->profile->logical[0],&live,&remaining);
        if(rc!=1||live!=fixed_phys||remaining<B){rc=-EUCLEAN;goto out;}
        rc=rntfs_read_disk(sb,fixed_phys,w->fixed_payload,B);if(rc)goto out;
        if(cpu_to_le32(typed_crc(w->fixed_payload,B))!=mnt->sp_crc[first]){rc=-EUCLEAN;goto out;}
        if(batch->borrowed){
            if(batch->tail_valid)memcpy(w->fixed_payload+B,batch->tail_data,B);
            else{const void *src=kmap_local_folio(f,0);memcpy(w->fixed_payload+B,src,B);kunmap_local(src);}
        }else memcpy(w->fixed_payload+B,batch->data,B);
        if(cpu_to_le32(typed_crc(w->fixed_payload+B,B))!=w->sp_next[first]){rc=-EUCLEAN;goto out;}
        decision->kind=1;decision->first=first;
        decision->old_crc=typed_crc(w->fixed_payload,B);decision->wal_crc=typed_crc(w->fixed_payload,2*B);
    }
    rc=ss_open(sb,w);if(rc)goto out;
    s=(struct typed_choice)''')
    replace('guest_swap_kernel.h','''    rc=wf_data(sb,w->next,batch);if(rc)goto out;
    pr_info("RANGE_DATA pages=%zu bytes=%zu\\n",batch->count,batch->count*(size_t)B);
    if(batch->borrowed)pr_info("S_BORROW_RANGE start=%llu pages=%zu\\n",(unsigned long long)(folio_pos(batch->folios[0])/B),batch->count);
    rc=fence(sb);if(rc)goto out;
    rc=ss_decide(sb,w,decision,epoch+1,batch->borrowed?payload_sum:typed_crc(batch->data,batch->count*B));if(rc)goto out;''','''    if(fixed){
        /* Fully selected physical OLD+NEW -> fence -> one D -> fence ->
         * coherent native DATA HOME -> fence. Native FILE HOME/C below. */
        rc=joint_wal_write(sb,w,epoch+1);if(rc)goto out;
        rc=ss_decide(sb,w,decision,epoch+1,typed_crc(w->fixed_payload+B,B));if(rc)goto out;
        rc=rntfs_write_disk_raw(sb,fixed_phys,w->fixed_payload+B,B);if(rc)goto out;
        rc=fence(sb);if(rc)goto out;
    }else{
        rc=wf_data(sb,w->next,batch);if(rc)goto out;
        pr_info("RANGE_DATA pages=%zu bytes=%zu\\n",batch->count,batch->count*(size_t)B);
        if(batch->borrowed)pr_info("S_BORROW_RANGE start=%llu pages=%zu\\n",(unsigned long long)(folio_pos(batch->folios[0])/B),batch->count);
        rc=fence(sb);if(rc)goto out;
        rc=ss_decide(sb,w,decision,epoch+1,batch->borrowed?payload_sum:typed_crc(batch->data,batch->count*B));if(rc)goto out;
    }''')
    replace('guest_swap_kernel.h','    data->typed_epoch=++mnt->typed_epoch;\n    a->w=w;', '''    data->typed_epoch=++mnt->typed_epoch;
    if(fixed){
        /* Unlike S, F1 is acknowledged only after native HOME and C. */
        if(mnt->typed_pending){rc=-EUCLEAN;goto out;}
        memcpy(mnt->sp_crc,w->sp_next,PS_N*sizeof(*w->sp_next));
        rc=ss_home(sb,w);if(rc)goto out;
        pr_info("JOINT_ROUTE epoch=%llu F first=%zu pages=1 reason=%s\\n",mnt->typed_epoch,first,why);
        goto out;
    }
    pr_info("JOINT_ROUTE epoch=%llu S first=%zu pages=%zu reason=S\\n",mnt->typed_epoch,first,batch->count);
    a->w=w;''')
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    z=p.parse_args().out.absolute()
    assert not z.exists() and not z.is_symlink();build(z)
