#!/usr/bin/env python3
"""A new **strict** S-only fixture. Auxiliary indexed D decisions coexist with
the complete original cold DATA audit. Source/volumes are disposable only."""
from pathlib import Path
import tempfile,sys,struct,os,shutil
import leaf_index as li
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-super'))
import super_gate as sg
R=sg.R;rg=sg.rg;B=sg.B
MAGIC=(b'RNLFMF01',b'RNLFHD01',b'RNLFCK01')
def wire(cookie,kind,serial,g,payload=0,before=None,after=None,*,index=None,**kwargs):
    p=bytearray(sg.wire(cookie,kind,serial,g,payload,before,after,**kwargs));p[:8]=MAGIC[kind]
    if kind==0:
        assert index is not None
        lx=index.encode();assert len(lx)<=2448;p[1640:1640+len(lx)]=lx
    struct.pack_into('<I',p,B-4,li.crc(p[:-4]));return bytes(p)
def generate(t,split,v,res):
    f=sg.generate(t,split,v,res);ctrl=f['ranges'][2];assert rg.typed.CTL>=20*B
    orig=v[0];ix=li.Index([li.crc(orig[i:i+B]) for i in range(0,len(orig),B)])
    with f['image'].open('r+b') as out:
        for j in range(4):out.seek(ctrl+(12+2*j)*B);out.write(ix.storage[j,0])
        for kind,n in [(1,0),(0,4),(2,8)]:
            out.seek(ctrl+n*B);out.write(wire(f['cookie'],kind,0,0,index=ix.current)*2)
        out.flush();os.fsync(out.fileno())
    return f
def instrument(dst,f):
    sg.instrument(dst,f);shutil.copyfile(HERE/'leaf_warm.h',dst/'leaf_warm.h')
    p=dst/'session_wire.h';s=p.read_text()
    for a,b in zip(sg.M,MAGIC):
        assert s.count(a.decode())==2;s=s.replace(a.decode(),b.decode())
    s=R(s,'u64 serial,gen,base_epoch,base_serial;','u8 lx_bank;u16 lx_count,lx_v[128];u32 lx_sum,lx_root[4],lx_c[128];u64 serial,gen,base_epoch,base_serial;')
    s=R(s,'memcpy(p+1120,r->base_mask,RMASK);','''memcpy(p+1120,r->base_mask,RMASK);
        {u8 *x=p+1640;unsigned int j;memcpy(x,"RNLEAF01",8);put_unaligned_le64(r->gen,x+8);
         put_unaligned_le32(r->lx_sum,x+16);x[20]=r->lx_bank;x[21]=4;put_unaligned_le16(r->lx_count,x+22);
         for(j=0;j<4;j++)put_unaligned_le32(r->lx_root[j],x+24+4*j);
         for(j=0;j<r->lx_count;j++){put_unaligned_le16(r->lx_v[j],x+40+6*j);put_unaligned_le32(r->lx_c[j],x+42+6*j);}}''')
    s=R(s,'memcpy(r->base_mask,p+1120,RMASK);','''memcpy(r->base_mask,p+1120,RMASK);
        {const u8 *x=p+1640;unsigned int j;
         r->lx_bank=x[20];r->lx_count=get_unaligned_le16(x+22);r->lx_sum=get_unaligned_le32(x+16);
         if(memcmp(x,"RNLEAF01",8)||get_unaligned_le64(x+8)!=r->gen||x[21]!=4||r->lx_bank>=16||r->lx_count>128||
            (!r->gen&&(r->lx_bank||r->lx_count))||(r->gen&&r->lx_sum!=r->whole))return -EUCLEAN;
         for(j=0;j<4;j++)r->lx_root[j]=get_unaligned_le32(x+24+4*j);
         for(j=0;j<r->lx_count;j++){r->lx_v[j]=get_unaligned_le16(x+40+6*j);r->lx_c[j]=get_unaligned_le32(x+42+6*j);
           if(r->lx_v[j]>=4096||(j&&r->lx_v[j]<=r->lx_v[j-1]))return -EUCLEAN;}}''')
    p.write_text(s)
    p=dst/'vfs.c';s=R(p.read_text(),'__le32 *sp_crc;','__le32 *sp_crc,*ls_base;u8 ls_bank;u32 ls_root[4];')
    assert s.count('if (mount) kvfree(mount->sp_crc);')==2
    s=s.replace('if (mount) kvfree(mount->sp_crc);','if (mount){kvfree(mount->ls_base);kvfree(mount->sp_crc);}')
    p.write_text(s)
    p=dst/'guest_swap_kernel.h';s=R(p.read_text(),'u8 sc_home[2*B];','u8 lx_folds,sc_home[2*B];')
    s=R(s,'#include "super_kernel.h"','#include "super_kernel.h"\n#include "leaf_warm.h"')
    s=R(s,'    rc=ss_open(sb,w);if(rc)goto out;','    rc=lx_plan(mnt,w,decision);if(rc)goto out;\n    rc=ss_open(sb,w);if(rc)goto out;')
    idx=s.index('    pr_info("RANGE_DATA pages=');pos=s.index('    rc=fence(sb);',idx)
    s=s[:pos]+'    rc=lx_stage(sb,w,decision);if(rc)goto out;\n'+s[pos:]
    s=R(s,'    memcpy(mnt->sp_crc,w->sp_next,sizeof(w->sp_next));','    lx_adopt(mnt,w,decision);\n    memcpy(mnt->sp_crc,w->sp_next,sizeof(w->sp_next));')
    p.write_text(s)
    p=dst/'session_state.h';s=R(p.read_text(),'    rc=super_restore_vector(sb,w,d);if(rc)goto done;','    rc=super_restore_vector(sb,w,d);if(rc)goto done;\n    rc=lx_restore(sb,w,d);if(rc)goto done;');p.write_text(s)
if __name__=='__main__':
    v,res=rg.payload();k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    with tempfile.TemporaryDirectory() as name:
        t=Path(name);f=generate(t,True,v,res);instrument(t/'src',f);rg.base.build(t/'src',k)
    print('LEAF_STRICT_WRITER_BUILD_PASS')
