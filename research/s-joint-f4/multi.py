#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""F4 physical postimages in shared ordinary S/F registered adapter."""
from pathlib import Path
import sys,struct,hashlib,os
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'s-joint-f1'))
import joint
fw=joint.fw;rg=fw.rg;nt=fw.nt;B=4096
MAX_FIXED=4;CTL_PAGES=38
TAGS=(b'RTJ4MD01',b'RTJ4HD01',b'RTJ4CK01')
def wire(cookie,kind,*a,fixed=None,**kw):
    z=bytearray(joint.wire(cookie,kind,*a,**kw));z[:8]=TAGS[kind]
    if fixed is not None:
        assert kind==0
        first,old,new=fixed
        assert len(old)==len(new) and len(old)%B==0 and 1<=len(old)//B<=MAX_FIXED
        struct.pack_into('<I',z,1116,1)
        struct.pack_into('<IIII',z,1632,first,rg.typed.crc(old),rg.typed.crc(old+new),len(old)//B)
    struct.pack_into('<I',z,B-4,rg.typed.crc(z[:-4]));return bytes(z)
def prep(t,split,v,res,shape,*,bystanders=0):
    f=joint.prep(t,split,v,res,shape,control_pages=CTL_PAGES,bystanders=bystanders);img=f['image'];ctl=f['ranges'][2]
    n=len(fw.e.profile(f))
    with img.open('r+b')as fp:
        fp.seek(ctl+16*B);p=bytearray(fp.read(n));p[:8]=b'RTJ4GEN1';assert struct.unpack_from('<Q',p,192)[0]==CTL_PAGES*B
        struct.pack_into('<I',p,len(p)-4,rg.typed.crc(p[:-4]))
        for kind,j in [(1,0),(0,4),(2,8)]:fp.seek(ctl+j*B);fp.write(wire(f['cookie'],kind,0,0)*2)
        fp.seek(ctl+16*B);fp.write(p);fp.flush();os.fsync(fp.fileno())
    f['regpin']=hashlib.sha256(p).digest()
    return f
def build(dst):
    joint.build(dst)
    def replace(name,a,b,count=1):
        p=dst/name;s=p.read_text();assert s.count(a)==count,(name,a,s.count(a));p.write_text(s.replace(a,b))
    replace('swap_fixture.h','RTJXGEN1','RTJ4GEN1')
    replace('swap_fixture.h','#define EN_B 4096U','#define EN_B 4096U\n#define JOINT_FIXED_MAX 4U\n#define JOINT_CONTROL_PAGES 38U')
    replace('swap_fixture.h','22ULL*EN_B','(u64)JOINT_CONTROL_PAGES*EN_B',2)
    replace('vfs.c','info.size!=22ULL*EN_B','info.size!=(u64)JOINT_CONTROL_PAGES*EN_B')
    for a,b in zip(joint.TAGS,TAGS):replace('session_wire.h',a.decode(),b.decode(),2)
    replace('session_wire.h','kind,first,old_crc,wal_crc;','kind,first,old_crc,wal_crc,fixed_count;')
    replace('session_wire.h','put_unaligned_le32(r->wal_crc,p+1640);','put_unaligned_le32(r->wal_crc,p+1640);put_unaligned_le32(r->fixed_count,p+1644);')
    replace('session_wire.h','r->wal_crc=get_unaligned_le32(p+1640);','r->wal_crc=get_unaligned_le32(p+1640);r->fixed_count=get_unaligned_le32(p+1644);')
    replace('session_wire.h','r->first||r->old_crc||r->wal_crc','r->first||r->old_crc||r->wal_crc||r->fixed_count')
    replace('session_wire.h','/* F1 keeps its exact native coordinate schedule. Content','/* F4 keeps its exact native coordinate schedule. Content')
    replace('session_wire.h','!r->gen||r->first>=enp->tp||memcmp','!r->gen||r->first>=enp->tp||!r->fixed_count||r->fixed_count>JOINT_FIXED_MAX||\n               r->fixed_count>enp->tp-r->first||memcmp')
    replace('guest_swap_kernel.h','#define CTL_BYTES ((4+2*DES_PAGES)*B)','#define CTL_BYTES (JOINT_CONTROL_PAGES*B)')
    replace('guest_swap_kernel.h','u8 fixed_payload[2*B]; /* one OLD and one NEW selected physical page */','u8 fixed_payload[2*JOINT_FIXED_MAX*B]; /* packed OLD then NEW physical blocks */')
    p=dst/'guest_swap_kernel.h';s=p.read_text();i=s.index('/* The 22-page native registered control file');j=s.index('#include "super_kernel.h"',i)
    s=s[:i]+'''/* New registered format: 0..11 H/D/C, 12..15 left zero,
 * 16..21 enrollment, 22..37 fixed banks (8 pages each).
 * The used prefix is count OLD then count NEW pages in VCN order. */
static u64 joint_bank(const struct en_state *ep,u64 gen)
{
    return ep->ctl+(22+2*JOINT_FIXED_MAX*(gen&1))*B;
}
static int joint_wal_write(struct super_block *sb,struct typed_work *w,u64 gen,size_t count)
{
    struct rntfs_sb *mnt=sb->s_fs_info;u64 at=joint_bank(mnt->profile,gen);int rc;size_t i;
    if(!count||count>JOINT_FIXED_MAX)return -EUCLEAN;
    for(i=0;i<2*count;i++){
        rc=rntfs_write_disk_raw(sb,at+i*B,w->fixed_payload+i*B,B);if(rc)return rc;
    }
    return fence(sb);
}
static int joint_check_clean(struct super_block *sb,struct typed_work *w,const struct ss_rec *d)
{
    struct rntfs_sb *mnt=sb->s_fs_info;u64 at=joint_bank(mnt->profile,d->gen),p;int rc;
    size_t i,n=d->fixed_count;
    if(d->kind!=1||d->first>=PS_N||!n||n>JOINT_FIXED_MAX||n>PS_N-d->first)return -EUCLEAN;
    for(i=0;i<2*n;i++){
        rc=rntfs_read_disk(sb,at+i*B,w->fixed_payload+i*B,B);if(rc)return rc;
    }
    if(typed_crc(w->fixed_payload,n*B)!=d->old_crc||
       typed_crc(w->fixed_payload+n*B,n*B)!=d->sum||
       typed_crc(w->fixed_payload,2*n*B)!=d->wal_crc)return -EUCLEAN;
    for(i=0;i<n;i++){
        p=rphys(mnt,d->next,d->first+i);if(p==U64_MAX)return -EUCLEAN;
        rc=rntfs_read_disk(sb,p,w->a,B);if(rc)return rc;
        if(memcmp(w->a,w->fixed_payload+(n+i)*B,B))return -EUCLEAN;
    }
    return 0;
}
'''+s[j:];p.write_text(s)
    replace('session_state.h','This F1 pilot','This F4 pilot')
    replace('guest_swap_kernel.h','module_param(joint_policy,uint,0400);','''module_param(joint_policy,uint,0400);
static unsigned int joint_fixed_pages=JOINT_FIXED_MAX;
module_param(joint_fixed_pages,uint,0400);''')
    replace('guest_swap_kernel.h','joint_policy>2||','joint_policy>2||!joint_fixed_pages||joint_fixed_pages>JOINT_FIXED_MAX||')
    replace('guest_swap_kernel.h','span=0,fixed_phys=0;','span=0,fixed_phys[JOINT_FIXED_MAX]={};')
    replace('guest_swap_kernel.h','batch->count==1','batch->count<=joint_fixed_pages',3)
    replace('guest_swap_kernel.h','"joint-f1"','"joint-f4"',2)
    p=dst/'guest_swap_kernel.h';s=p.read_text();i=s.index('    if(fixed){\n        u64 live,remaining;');j=s.index('    rc=ss_open(sb,w);',i)
    s=s[:i]+'''    if(fixed){
        size_t n=batch->count;
        if(!n||n>joint_fixed_pages||n>JOINT_FIXED_MAX){rc=-EUCLEAN;goto out;}
        for(i=0;i<n;i++){
            u64 live,remaining;struct folio *f=batch->folios[i];u8 *old=w->fixed_payload+i*B,*new=w->fixed_payload+(n+i)*B;
            fixed_phys[i]=rphys(mnt,w->prior,first+i);
            if(fixed_phys[i]==U64_MAX||fixed_phys[i]!=rphys(mnt,w->next,first+i)){rc=-EUCLEAN;goto out;}
            rc=rntfs_lab_cached_alloc_piece(mnt->parser,data->parser,(first+i)*B,mnt->profile->logical[0],&live,&remaining);
            if(rc!=1||live!=fixed_phys[i]||remaining<B){rc=-EUCLEAN;goto out;}
            rc=rntfs_read_disk(sb,fixed_phys[i],old,B);if(rc)goto out;
            if(cpu_to_le32(typed_crc(old,B))!=mnt->sp_crc[first+i]){rc=-EUCLEAN;goto out;}
            if(batch->borrowed){
                if(batch->tail_valid&&i+1==n)memcpy(new,batch->tail_data,B);
                else{const void *src=kmap_local_folio(f,0);memcpy(new,src,B);kunmap_local(src);}
            }else memcpy(new,batch->data+i*B,B);
            if(cpu_to_le32(typed_crc(new,B))!=w->sp_next[first+i]){rc=-EUCLEAN;goto out;}
        }
        decision->kind=1;decision->first=first;decision->fixed_count=n;
        decision->old_crc=typed_crc(w->fixed_payload,n*B);decision->wal_crc=typed_crc(w->fixed_payload,2*n*B);
    }
'''+s[j:];p.write_text(s)
    replace('guest_swap_kernel.h','rc=joint_wal_write(sb,w,epoch+1);','rc=joint_wal_write(sb,w,epoch+1,batch->count);')
    replace('guest_swap_kernel.h','typed_crc(w->fixed_payload+B,B));if(rc)goto out;\n        rc=rntfs_write_disk_raw(sb,fixed_phys,w->fixed_payload+B,B);if(rc)goto out;','''typed_crc(w->fixed_payload+batch->count*B,batch->count*B));if(rc)goto out;
        for(i=0;i<batch->count;i++){
            rc=rntfs_write_disk_raw(sb,fixed_phys[i],w->fixed_payload+(batch->count+i)*B,B);if(rc)goto out;
        }''')
    replace('guest_swap_kernel.h','Unlike S, F1 is acknowledged','Unlike S, F4 is acknowledged')
    replace('guest_swap_kernel.h','F first=%zu pages=1 reason=%s\\n",mnt->typed_epoch,first,why','F first=%zu pages=%zu reason=%s\\n",mnt->typed_epoch,first,batch->count,why')
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    z=p.parse_args().out.absolute();assert not z.exists() and not z.is_symlink();build(z)
