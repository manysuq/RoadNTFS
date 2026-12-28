#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate monotonic content and layout epochs in registered S/F4."""
from pathlib import Path
import sys,struct,hashlib,os
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'s-joint-f4'))
import multi
fw=multi.fw;rg=fw.rg;nt=fw.nt;B=4096
TAGS=(b'RTL5MD01',b'RTL5HD01',b'RTL5CK01')
def wire(cookie,kind,*a,layout=0,prior_layout=0,base_layout=0,**kw):
    z=bytearray(multi.wire(cookie,kind,*a,**kw));z[:8]=TAGS[kind]
    struct.pack_into('<Q',z,1648,layout)
    if kind==0:struct.pack_into('<QQ',z,1656,prior_layout,base_layout)
    else:assert not prior_layout and not base_layout
    struct.pack_into('<I',z,B-4,rg.typed.crc(z[:-4]))
    return bytes(z)
def convert(f):
    n=len(fw.e.profile(f));ctl=f['ranges'][2]
    with f['image'].open('r+b')as fp:
        fp.seek(ctl+16*B);p=bytearray(fp.read(n));assert p[:8]==b'RTJ4GEN1';p[:8]=b'RTL5GEN1'
        struct.pack_into('<I',p,len(p)-4,rg.typed.crc(p[:-4]))
        for kind,j in [(1,0),(0,4),(2,8)]:fp.seek(ctl+j*B);fp.write(wire(f['cookie'],kind,0,0)*2)
        fp.seek(ctl+16*B);fp.write(p);fp.flush();os.fsync(fp.fileno())
    f['regpin']=hashlib.sha256(p).digest()
    return f
def prep(t,split,v,res,shape,*,bystanders=0):
    return convert(multi.prep(t,split,v,res,shape,bystanders=bystanders))
def build(dst):
    multi.build(dst)
    def replace(name,a,b,count=1):
        p=dst/name;s=p.read_text();assert s.count(a)==count,(name,a,s.count(a));p.write_text(s.replace(a,b))
    replace('swap_fixture.h','RTJ4GEN1','RTL5GEN1')
    for a,b in zip(multi.TAGS,TAGS):replace('session_wire.h',a.decode(),b.decode(),2)
    replace('vfs.c','u64 ss_serial,ss_base,sc_serial,sc_epoch;','u64 typed_layout,sc_layout;\n    u64 ss_serial,ss_base,sc_serial,sc_epoch;')
    replace('session_wire.h','u64 serial,gen,base_epoch,base_serial;','u64 serial,gen,base_epoch,base_serial,layout,prior_layout,base_layout;')
    replace('session_wire.h','put_unaligned_le32(r->sum,p+56);','put_unaligned_le64(r->layout,p+1648);\n    put_unaligned_le32(r->sum,p+56);')
    replace('session_wire.h','put_unaligned_le32(r->fixed_count,p+1644);','put_unaligned_le32(r->fixed_count,p+1644);\n        put_unaligned_le64(r->prior_layout,p+1656);put_unaligned_le64(r->base_layout,p+1664);')
    replace('session_wire.h','    if(head==2)return hi->serial==lo->serial+1&&hi->gen>lo->gen;', '''    if(hi->gen<lo->gen||hi->layout<lo->layout||hi->layout-lo->layout>hi->gen-lo->gen||
       (hi->layout==lo->layout&&memcmp(lo->next,hi->next,496)))return false;
    if(head==2)return hi->serial==lo->serial+1&&hi->gen>lo->gen;''')
    replace('session_wire.h','!memcmp(lo->next,hi->prior,RMASK);','hi->prior_layout==lo->layout&&!memcmp(lo->next,hi->prior,RMASK);')
    replace('session_wire.h','r->checked_tag=get_unaligned_le32(p+B-4);','''r->checked_tag=get_unaligned_le32(p+B-4);
    r->layout=get_unaligned_le64(p+1648);
    if(r->layout>r->gen||(!r->layout&&memchr_inv(r->next,0,496)))return -EUCLEAN;''')
    replace('session_wire.h','r->fixed_count=get_unaligned_le32(p+1644);','''r->fixed_count=get_unaligned_le32(p+1644);
        r->prior_layout=get_unaligned_le64(p+1656);r->base_layout=get_unaligned_le64(p+1664);''')
    replace('session_wire.h','        if(r->kind){','''        /* Layout counts only actual accepted S decisions. A zero layout
         * still means the exact immutable native coordinates. F advances
         * content and SI but cannot advance or substitute a layout. */
        if(!r->gen){
            if(r->prior_layout||r->base_layout||r->layout)return -EUCLEAN;
        }else if(r->prior_layout>=r->gen||r->base_layout>r->base_epoch||
            r->base_layout>r->prior_layout||r->layout!=r->prior_layout+!r->kind||
            r->prior_layout-r->base_layout>r->gen-1-r->base_epoch||
            (!r->prior_layout&&memchr_inv(r->prior,0,496))||
            (!r->base_layout&&memchr_inv(r->base_mask,0,496))||
            (r->base_layout==r->prior_layout&&memcmp(r->base_mask,r->prior,496))||
            (r->base_epoch==r->gen-1&&memcmp(r->base_mask,r->prior,RMASK)))return -EUCLEAN;
        if(r->kind){''')
    replace('guest_swap_rust.rs','seq:[u16;2],epoch:u64,p:&[u64],','seq:[u16;2],epoch:u64,layout:u64,p:&[u64],')
    replace('guest_swap_rust.rs','v.requires_ro()||epoch>1_000_000||base.len()','v.requires_ro()||epoch>1_000_000||layout>epoch||(layout==0&&mask[..496].iter().any(|b|*b!=0))||base.len()')
    replace('guest_swap_rust.rs','''        for i in 0..2{range_record(v,record_mut(v,blk[i],p,out)?,mask,i,basis,epoch,bound.logical[i])?;}''','''        range_record(v,record_mut(v,blk[0],p,out)?,mask,0,basis,epoch,bound.logical[0])?;
        if layout!=0 {
            range_record(v,record_mut(v,blk[1],p,out)?,mask,1,basis,layout,bound.logical[1])?;
        }else{
            // The immutable reserve FILE has never exchanged ownership.
            // fragment_seed decoded its USA in the output scratch; restore
            // the entire original *encoded* FILE after the validation.
            let origin=out.as_ptr() as usize;
            let reserve=record_mut(v,blk[1],p,out)?;
            let off=(reserve.as_ptr() as usize).checked_sub(origin).ok_or(EIO)?;
            reserve.copy_from_slice(bytes(base,off,RS)?);
        }''')
    replace('guest_swap_rust.rs','epoch:u64,plan:*const u64,n:usize,base:*const u8,mask:*const u8,out:*mut u8,decoded:*mut u8','epoch:u64,layout:u64,plan:*const u64,n:usize,base:*const u8,mask:*const u8,out:*mut u8,decoded:*mut u8')
    replace('guest_swap_rust.rs','range_expected(v,bound,[target,reserved],[ts,rs],epoch,p,b,m,w,d)','range_expected(v,bound,[target,reserved],[ts,rs],epoch,layout,p,b,m,w,d)')
    replace('guest_swap_kernel.h','extern int rntfs_range_expected(const void *,const void *,u64,u16,u64,u16,u64,const u64 *','extern int rntfs_range_expected(const void *,const void *,u64,u16,u64,u16,u64,u64,const u64 *')
    replace('guest_swap_kernel.h','u8 sc_home[2*B];','u64 old_layout,new_layout;\n    u8 sc_home[2*B];')
    replace('guest_swap_kernel.h','epoch,swap_group_at,SWAP_GROUPS,swap_initial_groups,w->prior','epoch,w->old_layout,swap_group_at,SWAP_GROUPS,swap_initial_groups,w->prior')
    replace('guest_swap_kernel.h','epoch+1,swap_group_at,SWAP_GROUPS,swap_initial_groups,w->next','epoch+1,w->new_layout,swap_group_at,SWAP_GROUPS,swap_initial_groups,w->next')
    replace('guest_swap_kernel.h','    rc=expected(mnt,w,epoch);\n    if(rc==-ENOSPC', '''    w->old_layout=mnt->typed_layout;
    w->new_layout=w->old_layout+!fixed;
    rc=expected(mnt,w,epoch);
    if(rc==-ENOSPC''')
    replace('guest_swap_kernel.h','memcpy(w->next,w->prior,496); /* retain the proposed content time */','memcpy(w->next,w->prior,496); /* retain the proposed content time */\n        w->new_layout=w->old_layout;')
    replace('guest_swap_kernel.h','data->typed_epoch=++mnt->typed_epoch;','data->typed_epoch=++mnt->typed_epoch;\n    mnt->typed_layout=w->new_layout;')
    replace('super_kernel.h','mnt->sc_epoch,swap_group_at','mnt->sc_epoch,mnt->sc_layout,swap_group_at')
    replace('super_kernel.h','c->gen=m->typed_epoch;c->sum=m->ss_tag;','c->gen=m->typed_epoch;c->layout=m->typed_layout;c->sum=m->ss_tag;')
    replace('super_kernel.h','m->sc_epoch=c->gen;m->sc_tag=c->sum;','m->sc_epoch=c->gen;m->sc_layout=c->layout;m->sc_tag=c->sum;')
    replace('super_kernel.h','m->sc_epoch=c->gen;m->sc_serial=c->serial;','m->sc_epoch=c->gen;m->sc_layout=c->layout;m->sc_serial=c->serial;')
    replace('super_kernel.h','if(c->sum!=dtag||memcmp','if(c->layout!=d->layout||c->sum!=dtag||memcmp')
    replace('super_kernel.h','}else if(c->gen!=d->base_epoch||c->serial!=d->base_serial||c->sum!=d->base_tag||','}else if(c->gen!=d->base_epoch||c->layout!=d->base_layout||c->serial!=d->base_serial||c->sum!=d->base_tag||')
    replace('session_state.h','''    int i,rc;
    for(i=0;i<SWAP_GROUPS;i++){
        rc=rntfs_write_disk_raw(sb,swap_group_at[i],w->expected_new+i*B,B);if(rc)return rc;
    }
    rc=fence(sb);if(rc)return rc;
    rc=home_check(sb,w,w->expected_new,w->expected_new,false);if(rc)return rc;
    return super_gain(sb,w);''','''    int i,rc;unsigned int writes=0,skips=0;
    for(i=0;i<SWAP_GROUPS;i++){
        const u8 *before=w->sc_home+i*B,*after=w->expected_new+i*B;
        if(!memcmp(before,after,B)){
            // Never omit a group merely from the route label. The exact
            // reconstructed checkpoint and future group agree, and the
            // current native block must agree too before it is skipped.
            rc=rntfs_read_disk(sb,swap_group_at[i],w->a,B);if(rc)return rc;
            if(memcmp(w->a,after,B))return -EUCLEAN;
            skips++;continue;
        }
        rc=rntfs_write_disk_raw(sb,swap_group_at[i],after,B);if(rc)return rc;
        writes++;
    }
    rc=fence(sb);if(rc)return rc;
    rc=home_check(sb,w,w->expected_new,w->expected_new,false);if(rc)return rc;
    pr_info("JOINT_NATIVE_HOME pages=%u skipped=%u\\\\n",writes,skips);
    return super_gain(sb,w);'''.replace('\\\\n','\\n'))
    replace('session_state.h','mnt->sc_epoch!=mnt->typed_epoch||mnt->sc_tag','mnt->sc_epoch!=mnt->typed_epoch||mnt->sc_layout!=mnt->typed_layout||mnt->sc_tag')
    replace('session_state.h','h->gen=mnt->typed_epoch;h->sum=mnt->ss_tag;','h->gen=mnt->typed_epoch;h->layout=mnt->typed_layout;h->sum=mnt->ss_tag;',2)
    replace('session_state.h','d->serial=mnt->ss_serial;d->gen=next;d->sum=payload;','''if(w->old_layout!=mnt->typed_layout||w->new_layout!=w->old_layout+!d->kind)return -EUCLEAN;
    d->serial=mnt->ss_serial;d->gen=next;d->sum=payload;
    d->prior_layout=w->old_layout;d->layout=w->new_layout;d->base_layout=mnt->sc_layout;''')
    replace('session_state.h','if(d->gen<h->gen||(!open&&changed)||d->serial>h->serial||','''if(d->gen<h->gen||d->layout<h->layout||d->layout-h->layout>d->gen-h->gen||
       (d->layout==h->layout&&memcmp(d->next,h->next,496))||
       (!open&&changed)||d->serial>h->serial||''')
    replace('session_state.h','(changed&&d->gen==h->gen+1&&memcmp(d->prior,h->next,RMASK))','(changed&&d->gen==h->gen+1&&(d->prior_layout!=h->layout||memcmp(d->prior,h->next,RMASK)))')
    replace('session_state.h','    rc=expected(mnt,w,d->gen?d->gen-1:0);','    w->old_layout=d->prior_layout;w->new_layout=d->layout;\n    rc=expected(mnt,w,d->gen?d->gen-1:0);')
    replace('session_state.h','mnt->typed_epoch=d->gen;mnt->ss_tag=tag;','mnt->typed_epoch=d->gen;mnt->typed_layout=d->layout;mnt->ss_tag=tag;')
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    z=p.parse_args().out.absolute();assert not z.exists() and not z.is_symlink();build(z)
