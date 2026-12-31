#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Matched ordinary mount/open and exact no-write read, old32 vs wide128 log only."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-read-profile'
p=P/'read_compare.py';raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()=='ca87afdcdd695fb7ed42a799504a44f1cae7bbc0afa0c3ef680b1f7332bae3bf'
t=raw.decode();c=(P/'read_guest.c').read_bytes();assert hashlib.sha256(c).hexdigest()=='0d169ce5fd97548ce3c59f9c2000042f88730dbdacc50b72d79a7e0607d8b2d5';src=c.decode()
def csub(a,b):
    global src
    assert src.count(a)==1,(a[:120],src.count(a));src=src.replace(a,b)
def sub(a,b):
    global t
    assert t.count(a)==1,(a[:120],t.count(a));t=t.replace(a,b)
old='standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1 standard_normal_contract_fast=1 standard_cold_wave=1'
opts=old+' standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2'
csub(f'else module("/rust_ntfs.ko","{old}");',f'else module("/rust_ntfs.ko",access("/wide128",F_OK)==0?"{opts} standard_log_window_pages=128":"{opts}");')
csub('struct io boot=used();uint64_t begin=ns();','struct io boot=used();uint64_t begin=ns(),ob=cpu_ns();')
csub('uint64_t open_done=ns();struct io open_io=used();','uint64_t open_done=ns(),oe=cpu_ns();struct io open_io=used();')
csub('READ_OPEN ns=%llu read_sectors=','READ_OPEN ns=%llu cpu_ns=%llu read_sectors=')
csub('(unsigned long long)(open_done-begin),open_io.rd-boot.rd','(unsigned long long)(open_done-begin),(unsigned long long)(oe-ob),open_io.rd-boot.rd')
csub('"STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE "};','"STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE ","STANDARD_LOG_WINDOW ","STANDARD_VALIDATION ","STANDARD_LARGE_FOLIO ","STANDARD_LARGE_READ_WAVE ","STANDARD_LARGE_SINGLE_READ "};')
sub("(H/'read_guest.c').read_text()","src")
sub("order=['road','ntfs3']\n        if (trial+(density=='dense')+(workload=='random'))%2:order.reverse()",
    "order=['road32','wide128','ntfs3'];rot=(trial+(density=='dense')+(workload=='random'))%len(order);order=order[rot:]+order[:rot]")
sub("            entries+=native_modules if mode=='ntfs3'else","            if mode=='wide128':entries.append(('wide128',0o100400,b'1',0,0))\n            entries+=native_modules if mode=='ntfs3'else")
assert t.count("mode=='road'")==3;t=t.replace("mode=='road'","mode in ('road32','wide128')")
sub("raw=im.read_bytes();opened=fields(log,'READ_OPEN');phases=[];", "raw=im.read_bytes();opened=fields(log,'READ_OPEN');assert raw==seed and opened['write_sectors']==opened['flushes']==0;phases=[];")
sub("if mode in ('road32','wide128'):assert ph['write_sectors']==0 and ph['flushes']==0,ph","assert ph['write_sectors']==0 and ph['flushes']==0,ph")
sub("row.update(standard=su,session=sv,cold_capture=fields(log,'COLD_MFT_CAPTURE'))",'''row.update(standard=su,session=sv,cold_capture=fields(log,'COLD_MFT_CAPTURE'))
                win=fields(log,'STANDARD_LOG_WINDOW');vd=fields(log,'STANDARD_VALIDATION');cap=128 if mode=='wide128'else 32
                assert win==dict(cap=cap,waves=512//cap,drained=512//cap,attempt_pages=512,checked=512,batches=512//cap,refs=512,released=512,max_refs=cap,shadow=0,result=0),win
                assert vd['log_pages']==512 and vd['log_batches']==512//cap and vd['log_ns']>0,vd
                q=fields(log,'STANDARD_LARGE_FOLIO');g=fields(log,'STANDARD_LARGE_READ_WAVE');one=fields(log,'STANDARD_LARGE_SINGLE_READ')
                assert q['pages']==16 and q['begins']==q['wb_blocks']==q['dirty']==0,q
                assert g['fail']==g['fallback']==0 and g['waves']==g['drained'],g
                assert one['mode']==2 and one['fail']==one['fallback']==0,one
                if workload=='seq':assert su['fill_reads']==g['pages']==4096 and g['waves']==32 and g['bios']==34 and one['direct']==0,g
                else:assert su['fill_reads']==one['direct']==one['bypass']==256 and g['waves']==0,one
                row.update(window=win,validation=vd,large=q,grouped=g,single=one)''')
sub("'READ_COMPARE_ROW '","'LOG_WINDOW_READ_ROW '");sub("'READ_COMPARE_PASS'","'LOG_WINDOW_READ_PASS'")
exec(compile(t,str(p),'exec'),globals())
