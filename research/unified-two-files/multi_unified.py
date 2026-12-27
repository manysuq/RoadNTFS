#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Isolated kernel fixture: one on-disk selector for buffered range exchanges
and fixed-home range writes. A read-only module parameter chooses admission for
this mount: neither transition nor delayed writeback may cross policies.
"""
from pathlib import Path
import struct,sys,shutil
D=Path(__file__).resolve().parent;H=D.parent/'unified-range'
sys.path.insert(0,str(H.parent/'ownership-range'))
import range_compact as c
r=c.rg;t=r.typed;g=r.base;N=r.N;B=r.B
def genesis(f):
    b=bytearray(r.marker(f['cookie'],0,0,0,0,0,b'RNMF4K07'))
    struct.pack_into('<I',b,40,7);struct.pack_into('<I',b,B-4,t.crc(b[:-4]));return bytes(b)
def instrument(dst,f):
    base=dict(f);alias=r.nt.rec_decode(f['alias'],512)
    extra=r.nt.get(alias,44,'I');extra_seq=r.nt.get(alias,16,'H')
    assert extra not in f['ids'] and extra>=16 and extra_seq
    base['header']+=f'\n#define MULTI_EXTRA_ID {extra}ULL\n#define MULTI_EXTRA_SEQ {extra_seq}U\n'
    c.instrument(dst,base)
    for name in ['map_view.h','fixed_capture.rs']:shutil.copyfile(H/name,dst/name)
    p=dst/'parser.rs';p.write_text(r.replace1(p.read_text(),'mod swap_group_lab;','mod swap_group_lab;\n#[path="fixed_capture.rs"] mod fixed_capture_lab;'))
    p=dst/'vfs.c';p.write_text(r.replace1(p.read_text(),'return typed_buffered_write_iter(iocb,from);',
         'return (unified_fixed || (unified_live && (iocb->ki_flags & IOCB_DSYNC)))?fx_write(iocb,from):typed_buffered_write_iter(iocb,from);'))
    p=dst/'guest_swap_kernel.h';s=p.read_text()
    s=s.replace('RNRC4K01','RNMF4K07').replace('RNRCDS01','RNMFS007')
    s=r.replace1(s,'put_unaligned_le32(1,out+40);','put_unaligned_le32(7,out+40);')
    s=r.replace1(s,'put_unaligned_le32(1,d+40);','put_unaligned_le32(7,d+40);')
    s=r.replace1(s,'#define LIMIT_EPOCH','''static bool unified_fixed;
module_param(unified_fixed,bool,0400);
static bool unified_live;
module_param(unified_live,bool,0400);
#define FIX_GUARD 5U
#define FIX_ACTIVE 6U
#define FIX_CLEAN 7U
#define FIX_ABORT 8U
#define LIMIT_EPOCH''')
    s=r.replace1(s,(H.parent/'ownership-range/range_history.h').read_text(),(H/'mixed_history.h').read_text())
    s=r.replace1(s,'return s->state<=CLEAN_NEW&&','return s->state<=FIX_ABORT&&')
    s=s.replace('range_reachable(s)','mx_reachable(s)').replace('range_history(&seen[i],&seen[j])','mx_path(&seen[i],&seen[j])')
    s=r.replace1(s,'if(!memcmp(w->a,"RNRG4K01",8)', 'if(!memcmp(w->a,"RNUR4K06",8)||!memcmp(w->a,"RNRC4K01",8)||!memcmp(w->a,"RNMV4K05",8)||!memcmp(w->a,"RNGR4K04",8)||!memcmp(w->a,"RNRG4K01",8)')
    s=r.replace1(s,'struct typed_work {','#include "map_view.h"\nstruct typed_work {\n    struct mv_view mv;struct mv_run runs[2][32];')
    s=r.replace1(s,'static int prepare_view(', (D/'fixed_ops.h').read_text()+'\nstatic int prepare_view(')
    s=r.replace1(s,'    if(s->state==INIT){','    if(s->state>=FIX_GUARD)return fx_prepare(sb,w,s,guard_clean);\n    if(s->state==INIT){')
    s=r.replace1(s,'if(s->state==ACTIVE||s->state==CLEAN_NEW){','if(s->state==ACTIVE){')
    s=r.replace1(s,'    if(s.state==GUARD){','''    if(s.state==FIX_ACTIVE){
        rc=fx_finish(sb,w,&s,false);if(rc)goto out;
    } else if(s.state==FIX_GUARD){
        s.seq++;s.state=FIX_ABORT;rc=pair(sb,w,&s);if(rc)goto out;
        if(!clean){rc=guard_write(sb,w,false,false);if(rc)goto out;}
    } else if(s.state==GUARD){''')
    s=r.replace1(s,'static unsigned int typed_delay_ms=',(D/'fixed_write.h').read_text()+'\nstatic unsigned int typed_delay_ms=')
    s=r.replace1(s,'selected.state==GUARD||selected.state==ACTIVE||selected.attempt',
        'selected.state==GUARD||selected.state==ACTIVE||selected.state==FIX_GUARD||selected.state==FIX_ACTIVE||selected.attempt')
    p.write_text(s)
