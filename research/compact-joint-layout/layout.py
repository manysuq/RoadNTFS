#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate native allocation layout generation from user data epoch."""
from pathlib import Path
import sys,struct,os
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'compact-joint-policy'))
import policy
j=policy.j;R=j.R;B=j.B;rg=j.rg
MAGIC=(b'RNJLMF01',b'RNJLHD01',b'RNJLCK01')
def wire(cookie,kind,*a,layout=0,base_layout=0,**kw):
    d=bytearray(j.wire(cookie,kind,*a,**kw));d[:8]=MAGIC[kind]
    struct.pack_into('<Q',d,1648,layout)
    if not kind:struct.pack_into('<Q',d,1656,base_layout)
    else:assert not base_layout
    struct.pack_into('<I',d,B-4,rg.typed.crc(d[:-4]));return bytes(d)
def generate(t,split,v,res):
    f=j.generate(t,split,v,res)
    with f['image'].open('r+b') as out:
        for kind,n in [(1,0),(0,4),(2,8)]:out.seek(f['ranges'][2]+n*B);out.write(wire(f['cookie'],kind,0,0)*2)
        out.flush();os.fsync(out.fileno())
    return f
def surgery(dst):
    p=dst/'vfs.c';s=R(p.read_text(),'    struct mutex jf_admission;', '    u64 jf_layout,jf_checkpoint_layout; /* native FILE version, not DATA epoch */\n    struct mutex jf_admission;');p.write_text(s)
    p=dst/'session_wire.h';s=p.read_text()
    for a,b in zip(j.MAGIC,MAGIC):
        assert s.count(a.decode())==2;s=s.replace(a.decode(),b.decode())
    s=R(s,'u64 serial,gen,base_epoch,base_serial;','u64 serial,gen,base_epoch,base_serial,layout,base_layout;')
    s=R(s,'    if(!head){','    put_unaligned_le64(r->layout,p+1648);\n    if(!head){\n        put_unaligned_le64(r->base_layout,p+1656);')
    s=R(s,'    if(r->gen>LIMIT_EPOCH','    r->layout=get_unaligned_le64(p+1648);if(r->layout>r->gen||(!r->layout&&memchr_inv(p+64+RMASK,0,RMASK)))return -EUCLEAN;\n    if(r->gen>LIMIT_EPOCH')
    s=R(s,'        if((r->gen&&r->base_epoch>=r->gen)', '''        r->base_layout=get_unaligned_le64(p+1656);
        if(r->base_layout>r->base_epoch||r->base_layout>r->layout||(!r->base_layout&&memchr_inv(r->base_mask,0,RMASK))||
           (r->gen&&!r->pages&&!r->layout)||(r->layout-r->base_layout>r->gen-r->base_epoch)||
           (r->pages&&r->base_layout!=r->layout))return -EUCLEAN;
        if((r->gen&&r->base_epoch>=r->gen)''')
    s=R(s,'    if(head==2)return', '''    if(hi->layout<lo->layout||hi->layout-lo->layout>hi->gen-lo->gen)return false;
    if(!head&&hi->layout!=lo->layout+(!hi->pages))return false;
    if(head==2)return''')
    # Strictly normal experiment: H after a clean close and C must independently
    # attest the same actual layout; there is no new interrupted-session policy.
    p.write_text(s)
    p=dst/'super_kernel.h';s=p.read_text()
    s=R(s,'           mnt->sc_epoch,swap_group_at','           mnt->jf_checkpoint_layout,swap_group_at')
    s=R(s,'c->gen=m->typed_epoch;c->sum=m->ss_tag;', 'c->gen=m->typed_epoch;c->sum=m->ss_tag;c->layout=m->jf_layout;')
    s=R(s,'m->sc_epoch=c->gen;m->sc_tag=c->sum;', 'm->sc_epoch=c->gen;m->sc_tag=c->sum;m->jf_checkpoint_layout=c->layout;')
    s=R(s,'    if(c->gen>d->gen', '''    if(c->layout!=(c->gen==d->gen?d->layout:d->base_layout))return -EUCLEAN;
    m->jf_checkpoint_layout=c->layout;
    if(c->gen>d->gen''')
    p.write_text(s)
    p=dst/'session_state.h';s=p.read_text()
    s=s.replace('h->gen=mnt->typed_epoch;h->sum=mnt->ss_tag;',
                'h->gen=mnt->typed_epoch;h->sum=mnt->ss_tag;h->layout=mnt->jf_layout;')
    assert s.count('h->layout=mnt->jf_layout;')==2
    s=R(s,'    d->serial=mnt->ss_serial;', '''    d->base_layout=mnt->jf_checkpoint_layout;d->layout=mnt->jf_layout+(!d->pages);
    if((!d->pages)!=!!memcmp(w->prior,w->next,RMASK)||d->layout>next)return -EUCLEAN;
    d->serial=mnt->ss_serial;''')
    s=R(s,'if(!rc)mnt->ss_tag=typed_crc(w->a,B-4);','if(!rc){mnt->ss_tag=typed_crc(w->a,B-4);mnt->jf_layout=d->layout;}')
    s=R(s,'    open=h->serial&1;changed=d->gen>h->gen;', '''    open=h->serial&1;changed=d->gen>h->gen;
    if(open||c->gen!=d->gen){rc=-EOPNOTSUPP;goto done;}
    if(h->layout!=d->layout||c->layout!=d->layout){rc=-EUCLEAN;goto done;}
    mnt->jf_layout=d->layout;''')
    s=R(s,'rc=expected(mnt,w,d->gen?d->gen-1:0);','rc=jf_expected_at(mnt,w,d->layout-(d->gen&&!d->pages),d->layout);')
    p.write_text(s)
    p=dst/'guest_swap_kernel.h';s=p.read_text()
    s=R(s,'static int expected(struct rntfs_sb *mnt,struct typed_work *w,u64 epoch)','static int jf_expected_at(struct rntfs_sb *mnt,struct typed_work *w,u64 old_layout,u64 new_layout)')
    s=R(s,'           epoch,swap_group_at','           old_layout,swap_group_at');s=R(s,'           epoch+1,swap_group_at','           new_layout,swap_group_at')
    idx=s.index('/* Decode a selected descriptor')
    s=s[:idx]+'''static int expected(struct rntfs_sb *m,struct typed_work *w,u64 data_epoch)
{
    if(data_epoch!=m->typed_epoch||m->jf_layout>data_epoch)return -EUCLEAN;
    return jf_expected_at(m,w,m->jf_layout,m->jf_layout+!!memcmp(w->prior,w->next,RMASK));
}
'''+s[idx:]
    s=R(s,'memcpy(m->sp_crc,w->sp_next,sizeof(w->sp_next));rc=ss_home(sb,w);if(rc)goto out;', '''memcpy(m->sp_crc,w->sp_next,sizeof(w->sp_next));
 /* Only DATA changed. Never synthesize a fresh FILE USA or dirty the MFT
  * for this F. Both exact complete native FILE groups are verified again
  * after DATA was completed; the normal durable C still covers this ACK. */
 if(memcmp(w->expected_old,w->expected_new,SWAP_GROUPS*B)||m->jf_layout!=m->jf_checkpoint_layout){rc=-EUCLEAN;goto out;}
 rc=home_check(sb,w,w->expected_new,w->expected_new,false);if(rc)goto out;
 rc=super_gain(sb,w);if(rc)goto out;
 pr_info("JOINT_NATIVE_LAYOUT epoch=%llu layout=%llu fixed_mft_pages=0\\n",m->typed_epoch,m->jf_layout);''')
    p.write_text(s)
def setup(dst,f):
    policy.setup(dst,f);surgery(dst)
