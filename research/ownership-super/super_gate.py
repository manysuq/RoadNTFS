#!/usr/bin/env python3
"""Positive S-only bounded asynchronous checkpoint experiment. New incompatible
format. All operations on generated regular-file guest target; no host devices."""
from pathlib import Path
import tempfile,sys,struct,os,shutil,subprocess as sp
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-session'))
import session_gate as sg
rg=sg.rg;nt=rg.nt;B=rg.B;R=rg.replace1
M=(b'RNSPMF01',b'RNSPHD01',b'RNSPCK01')
def wire(cookie,kind,s,g,payload=0,before=None,after=None,*,base_epoch=0,base_serial=0,base_tag=0,whole=0,prev=0,base_mask=None):
    raw=bytearray(sg.wire(cookie,kind!=0,s,g,payload,before,after));raw[:8]=M[kind]
    if kind==0:
        struct.pack_into('<QQIII',raw,1088,base_epoch,base_serial,base_tag,whole,prev)
        raw[1120:1632]=bytes(512) if base_mask is None else base_mask
    struct.pack_into('<I',raw,B-4,rg.typed.crc(raw[:-4]));return bytes(raw)
def generate(t,split,v,res):
    f=sg.generate(t,split,v,res);c=f['ranges'][2]
    with f['image'].open('r+b') as out:
        out.seek(c);out.write(bytes(rg.typed.CTL))
        for kind,idx in [(1,0),(0,4),(2,8)]:
            out.seek(c+idx*B);out.write(wire(f['cookie'],kind,0,0)*2)
        out.flush();os.fsync(out.fileno())
    return f
def super_wire(s):
    s=s.replace('bool head','unsigned int head').replace('bool h,','unsigned int h,')
    s=R(s,'u64 serial,gen; u32 sum; u8 prior[RMASK],next[RMASK];',
        'u64 serial,gen,base_epoch,base_serial; u32 sum,base_tag,whole,prev_tag,checked_tag; u8 prior[RMASK],next[RMASK],base_mask[RMASK];')
    s=R(s,'(h?i:4+i)','(h==2?8+i:h?i:4+i)')
    assert s.count('head?"RNSSHD01":"RNSSMF01"')==2
    s=s.replace('head?"RNSSHD01":"RNSSMF01"','head==2?"RNSPCK01":head?"RNSPHD01":"RNSPMF01"')
    s=R(s,'    if(!head)memcpy(p+64,r->prior,RMASK);','''    if(!head){
        memcpy(p+64,r->prior,RMASK);put_unaligned_le64(r->base_epoch,p+1088);
        put_unaligned_le64(r->base_serial,p+1096);put_unaligned_le32(r->base_tag,p+1104);
        put_unaligned_le32(r->whole,p+1108);put_unaligned_le32(r->prev_tag,p+1112);
        memcpy(p+1120,r->base_mask,RMASK);
    }''')
    s=R(s,'    if(head){\n        if(lo->serial','    if(head==2)return hi->serial==lo->serial+1&&hi->gen>lo->gen;\n    if(head){\n        if(lo->serial')
    s=R(s,'lo->serial<=hi->serial&&','lo->serial<=hi->serial&&hi->prev_tag==(lo->gen?lo->checked_tag:0)&&')
    s=R(s,'    if(head){\n        if((!r->serial', '''    r->checked_tag=get_unaligned_le32(p+B-4);
    if(head){
        if(head==2&&((!r->serial)!=(!r->gen)||r->serial>r->gen))return -EUCLEAN;
        if((!r->serial''')
    s=R(s,'        memcpy(r->prior,p+64,RMASK);','''        memcpy(r->prior,p+64,RMASK);r->base_epoch=get_unaligned_le64(p+1088);
        r->base_serial=get_unaligned_le64(p+1096);r->base_tag=get_unaligned_le32(p+1104);
        r->whole=get_unaligned_le32(p+1108);r->prev_tag=get_unaligned_le32(p+1112);memcpy(r->base_mask,p+1120,RMASK);
        if((r->gen&&r->base_epoch>=r->gen)||r->base_serial>r->base_epoch||
           ((!r->base_epoch)!=(!r->base_serial))||r->gen-r->base_epoch>32||
           (!r->base_epoch&&(r->base_tag||memchr_inv(r->base_mask,0,RMASK)))||
           (!r->gen&&(r->base_epoch||r->base_serial||r->whole||r->prev_tag)))return -EUCLEAN;''')
    return s
def instrument(dst,f):
    sg.instrument(dst,f);shutil.copyfile(HERE/'super_kernel.h',dst/'super_kernel.h')
    p=dst/'session_wire.h';p.write_text(super_wire(p.read_text()))
    p=dst/'vfs.c';s=R(p.read_text(),'    u64 ss_serial,ss_base;u32 ss_tag;','    u64 ss_serial,ss_base,sc_serial,sc_epoch;u32 ss_tag,sc_tag;\n    u8 sc_mask[512];__le32 *sp_crc;')
    assert s.count('kfree(mount);')==2
    s=s.replace('kfree(mount);','if (mount) kvfree(mount->sp_crc);\n\tkfree(mount);')
    p.write_text(s)
    p=dst/'guest_swap_kernel.h';s=p.read_text()
    s=R(s,'struct typed_work {','struct typed_work {\n    u8 sc_home[2*B];__le32 sp_next[SWAP_BYTES/B];')
    s=R(s,'#include "session_state.h"','#include "super_kernel.h"\n#include "session_state.h"')
    s=R(s,'if(mnt->typed_pending||mnt->typed_pin!=inode', 'if(!mnt->sp_crc||mnt->typed_pin!=inode')
    s=R(s,'    rc=home_check(sb,w,w->expected_old,w->expected_old,false);if(rc)goto out;', '''    rc=super_checkpoint_group(mnt,w);if(rc)goto out;
    rc=home_check(sb,w,w->sc_home,w->sc_home,false);if(rc)goto out;''')
    s=R(s,'    rc=ss_open(sb,w);if(rc)goto out;', '''    memcpy(w->sp_next,mnt->sp_crc,sizeof(w->sp_next));
    for(i=0;i<batch->count;i++)w->sp_next[folio_pos(batch->folios[i])/B]=cpu_to_le32(typed_crc(batch->data+i*B,B));
    rc=ss_open(sb,w);if(rc)goto out;''')
    s=R(s,'    mnt->typed_pending=a;w=NULL;a=NULL;', '''    /* The worker holds write_lock for all native I/O. It either already
     * finished or has not started: no inaccessible half-finished HOME. */
    if(mnt->typed_pending){struct typed_active *old=mnt->typed_pending;
        pr_info("SUPER_SUPERSEDED epoch=%llu by=%llu\\n",old->generation,a->generation);
        kvfree(old->w);kfree(old);
    }
    memcpy(mnt->sp_crc,w->sp_next,sizeof(w->sp_next));
    mnt->typed_pending=a;w=NULL;a=NULL;''')
    s=R(s,'    rc=typed_drain_locked(mnt,"reuse");if(rc)goto out;', '''    if(mnt->sc_epoch>mnt->typed_epoch){rc=-EUCLEAN;goto out;}
    if(mnt->typed_pending){
        struct typed_active *a=mnt->typed_pending;
        if(a->generation!=mnt->typed_epoch||a->s.state!=ACTIVE||a->s.old_epoch+1!=a->generation||mnt->sc_epoch>=a->generation){rc=-EUCLEAN;goto out;}
    }else if(mnt->sc_epoch!=mnt->typed_epoch){rc=-EUCLEAN;goto out;}
    if(mnt->typed_epoch-mnt->sc_epoch>=SUPER_DEPTH){rc=typed_drain_locked(mnt,"depth");if(rc)goto out;}''')
    p.write_text(s)
    p=dst/'session_state.h';s=p.read_text()
    s=R(s,'    return home_check(sb,w,w->expected_new,w->expected_new,false);', '''    rc=home_check(sb,w,w->expected_new,w->expected_new,false);if(rc)return rc;
    return super_gain(sb,w);''')
    s=R(s,'    if(mnt->ss_serial>=2*LIMIT_EPOCH)return -EOVERFLOW;', '''    if(mnt->sc_epoch!=mnt->typed_epoch||mnt->sc_tag!=mnt->ss_tag||memcmp(mnt->sc_mask,mnt->range_side,RMASK))return -EUCLEAN;
    if(mnt->ss_serial>=2*LIMIT_EPOCH)return -EOVERFLOW;''')
    s=R(s,'    memcpy(d->prior,w->prior,RMASK);', '''    d->base_epoch=mnt->sc_epoch;d->base_serial=mnt->sc_serial;d->base_tag=mnt->sc_tag;
    memcpy(d->base_mask,mnt->sc_mask,RMASK);d->prev_tag=mnt->ss_tag;
    d->whole=typed_crc((u8 *)w->sp_next,sizeof(w->sp_next));
    memcpy(d->prior,w->prior,RMASK);''')
    s=R(s,'kvmalloc_array(2,sizeof(*r),GFP_NOFS),*h,*d;','kvmalloc_array(3,sizeof(*r),GFP_NOFS),*h,*d,*c;')
    s=R(s,'h=r;d=r+1;','h=r;d=r+1;c=r+2;')
    s=R(s,'    ss_wire(w->a,false,d);tag=', '    rc=ss_select(sb,w,2,c);if(rc)goto done;\n    ss_wire(w->a,false,d);tag=')
    s=R(s,'    memcpy(w->prior,d->prior,RMASK);','''    rc=super_cursor_view(mnt,d,c,tag);if(rc)goto done;
    if((!open||!changed)&&c->gen!=d->gen){rc=-EUCLEAN;goto done;}
    rc=super_checkpoint_group(mnt,w);if(rc)goto done;
    memcpy(w->prior,d->prior,RMASK);''')
    s=R(s,'else if(open&&changed)rc=home_check(sb,w,w->expected_old,w->expected_new,true);',
        'else if(c->gen<d->gen)rc=home_check(sb,w,w->sc_home,w->expected_new,true);')
    s=R(s,'    rc=ss_replicate(sb,w,true,h);','''    rc=super_restore_vector(sb,w,d);if(rc)goto done;
    rc=ss_replicate(sb,w,2,c);if(rc)goto done;
    rc=ss_replicate(sb,w,true,h);''')
    s=R(s,'    if(open&&changed){','    if(c->gen<d->gen){')
    p.write_text(s)
def bench(n):
    import range_bench;return range_bench.bench(n,generator=generate,builder=instrument)
if __name__=='__main__':
    a=sys.argv[1:]
    if a==['bench']:bench(3)
    elif a==['build']:
        k=Path(os.environ['RK_SWAP_MODULES']).resolve();v,res=rg.payload()
        with tempfile.TemporaryDirectory() as name:
            t=Path(name);f=generate(t,True,v,res);instrument(t/'src',f);rg.base.build(t/'src',k)
        print('SUPER_KERNEL_BUILD_PASS')
    else:raise SystemExit('usage: super_gate.py build|bench')
