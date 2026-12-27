#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""One joint compact authority on fresh private ordinary simulated volumes, not a deployment."""
from pathlib import Path
import sys,struct,os
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'ownership-pool-write'))
import pool_write_gate as pg
R=pg.R;rg=pg.rg;B=pg.B;MAGIC=(b'RNJDMF01',b'RNJDHD01',b'RNJDCK01')
def wire(cookie,kind,*a,first=0,pages=0,**kw):
    p=bytearray(pg.wire(cookie,kind,*a,**kw));p[:8]=MAGIC[kind]
    if not kind:struct.pack_into('<II',p,1640,first,pages)
    struct.pack_into('<I',p,B-4,rg.typed.crc(p[:-4]));return bytes(p)
def generate(t,split,v,res):
    f=pg.generate(t,split,v,res)
    with f['image'].open('r+b') as out:
        for kind,n in [(1,0),(0,4),(2,8)]:out.seek(f['ranges'][2]+n*B);out.write(wire(f['cookie'],kind,0,0)*2)
        out.flush();os.fsync(out.fileno())
    return f
def setup(dst,f):
    pg.instrument(dst,f);surgery(dst)
def surgery(dst,original=None):
    p=dst/'session_wire.h';s=p.read_text()
    for a,b in zip(pg.MAGIC if original is None else original,MAGIC):
        assert s.count(a.decode())==2;s=s.replace(a.decode(),b.decode())
    s=R(s,'u32 sum,base_tag,whole,prev_tag,checked_tag;','u32 sum,base_tag,whole,prev_tag,checked_tag,first,pages;')
    s=R(s,'memcpy(p+1120,r->base_mask,RMASK);','memcpy(p+1120,r->base_mask,RMASK);put_unaligned_le32(r->first,p+1640);put_unaligned_le32(r->pages,p+1644);')
    s=R(s,'memcpy(r->prior,p+64,RMASK);','r->first=get_unaligned_le32(p+1640);r->pages=get_unaligned_le32(p+1644); memcpy(r->prior,p+64,RMASK);')
    s=R(s,'if(r->serial||r->sum||memchr_inv(r->next,0,RMASK)','if(r->first||r->pages||r->serial||r->sum||memchr_inv(r->next,0,RMASK)')
    s=R(s,'}else if(!(r->serial&1)||!memcmp(r->prior,r->next,RMASK))return -EUCLEAN;', '''}else if(!(r->serial&1))return -EUCLEAN;
        if(r->pages){if(r->pages>2||r->first>PS_N-r->pages||r->base_epoch+1!=r->gen||memcmp(r->prior,r->next,RMASK)||memcmp(r->base_mask,r->prior,RMASK))return -EUCLEAN;}
        else if(r->first)return -EUCLEAN;''')
    s=R(s,'(r->gen&&!ps_relation(r->prior,r->next))','(r->gen&&!r->pages&&!ps_relation(r->prior,r->next))');p.write_text(s)
    p=dst/'session_state.h';s=p.read_text()
    s=R(s,'if(!d->gen)rc=home_check','if(d->pages&&c->gen!=d->gen){rc=-EOPNOTSUPP;goto done;} /* ordinary checkpointed F only */\n    if(!d->gen)rc=home_check')
    s=R(s,'rc=check_payload(sb,w,d->gen-1);','rc=d->pages?jf_witness(sb,w,d):check_payload(sb,w,d->gen-1);');p.write_text(s)
    p=dst/'guest_swap_kernel.h';s=R(p.read_text(),'#include "session_state.h"',(D/'witness.h').read_text()+'\n#include "session_state.h"');p.write_text(s+'\n'+(D/'fixed.h').read_text())
    p=dst/'vfs.c';s=R(p.read_text(),'    return typed_buffered_write_iter(iocb,from);','    return (iocb->ki_flags & IOCB_DSYNC) ? jf_write(iocb,from) : typed_buffered_write_iter(iocb,from);');p.write_text(s)
