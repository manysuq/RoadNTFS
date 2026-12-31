#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Matched explicit order5 fixed DATA vs same-source older owner sizes."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
outer=H.parent/'standard-direct-folio'/'compare.py'
raw=outer.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='2acdd9524f68b9839de32ef6714512a58259f889e1766e009c5cf328f1469a32'
extra=r"""
sub("sm,oracle,rg,nt,B=s.sm,s.oracle,s.rg,s.nt,s.B","sm,oracle,rg,nt,B=s.sm,s.oracle,s.rg,s.nt,s.B\nsys.path.insert(0,str(H.parent/'standard-large-folio-chunks'))\nfrom chunk_native_console import attach as attach_native_console\nattach_native_console(rg.base)")
sub("choices=['coherent','direct'],nargs='+',default=['coherent','direct']",
    "choices=['base','large4','large16','large32','wide4','wide16','wide32'],nargs='+',default=['base','large4','large16','large32','wide4','wide16','wide32']")
sub('access("/direct",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1"',
    'access("/wide4",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=4 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1":access("/wide32",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=32 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1":access("/wide16",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1":access("/large4",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=4 standard_large_grouped_read=1 standard_large_single_read=2":access("/large32",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=32 standard_large_grouped_read=1 standard_large_single_read=2":access("/large16",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2":access("/direct",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1"')
sub("                    if mode=='direct':entries.append(('direct',0o100400,b'1',0,0))",
    "                    if mode=='base':entries.append(('direct',0o100400,b'1',0,0))\n                    if mode in ('large4','large16','large32','wide4','wide16','wide32'):entries.append((mode,0o100400,b'1',0,0))")
assert t.count("if mode in ('coherent','direct'):")==2
t=t.replace("if mode in ('coherent','direct'):","if mode in ('base','large4','large16','large32','wide4','wide16','wide32'):")
assert t.count("if mode=='direct':")==2
t=t.replace("if mode=='direct':","if mode!='ntfs3':")
assert t.count('"STANDARD_DIRECT_SUMMARY "};')==2
t=t.replace('"STANDARD_DIRECT_SUMMARY "};','"STANDARD_DIRECT_SUMMARY ","STANDARD_LARGE_FOLIO ","STANDARD_LARGE_READ_WAVE ","STANDARD_LARGE_SINGLE_READ ","STANDARD_WIDE_WINDOW "};')
sub('for(unsigned i=0;i<8;i++)','for(unsigned i=0;i<12;i++)')
sub('for(unsigned i=0;i<4;i++)','for(unsigned i=0;i<8;i++)')
sub("row['direct']=dv", '''row['direct']=dv
                                if mode!='base':
                                    q=fields(log,'STANDARD_LARGE_FOLIO');n=int(mode[4:] if mode.startswith('wide')else mode[5:])
                                    assert q['pages']==n and q['dirty']==0 and q['wb_blocks']==4096 and q['partial_owners']==0,q
                                    assert q['begins']==q['wb_owners'] and 4096//n<=q['begins']<=4096 and q['large_begins']>0 and 1<q['max']<=n,q
                                    if n==32:assert q['max']==32,q
                                    assert not any(q[k]for k in ('read_large','read_pages','read_bios','bio_blocks','scalar_blocks')),q
                                    row['large']=q
                                    g=fields(log,'STANDARD_LARGE_READ_WAVE');assert not any(g.values()),g
                                    one=fields(log,'STANDARD_LARGE_SINGLE_READ');assert one['mode']==2 and not any(v for k,v in one.items()if k!='mode'),one
                                    if mode.startswith('wide'):
                                        c=fields(log,'STANDARD_WIDE_WINDOW')
                                        assert c==dict(capacity=4096,extent=4096,gate=4096,max=32*a.fsync_group),c
                                        assert calls==groups and io['warm_flush']==calls,c
                                        row['wide']=c
                                    else:assert 'STANDARD_WIDE_WINDOW' not in log
                                else:assert 'STANDARD_LARGE_FOLIO' not in log''')
sub("row['reopen_direct']=dr", '''row['reopen_direct']=dr
                                if mode!='base':
                                    q=fields(reopen_log,'REOPEN_SESSION STANDARD_LARGE_FOLIO');assert q['pages']==int(mode[4:] if mode.startswith('wide')else mode[5:]) and not any(v for k,v in q.items()if k!='pages'),q
                                    row['reopen_large']=q
                                    g=fields(reopen_log,'REOPEN_SESSION STANDARD_LARGE_READ_WAVE');assert not any(g.values()),g
                                    one=fields(reopen_log,'REOPEN_SESSION STANDARD_LARGE_SINGLE_READ');assert one['mode']==2 and not any(v for k,v in one.items()if k!='mode'),one
                                    if mode.startswith('wide'):
                                        c=fields(reopen_log,'REOPEN_SESSION STANDARD_WIDE_WINDOW');assert c==dict(capacity=4096,extent=4096,gate=4096,max=0),c
                                        row['reopen_wide']=c
                                    else:assert 'REOPEN_SESSION STANDARD_WIDE_WINDOW' not in reopen_log
                                else:assert 'REOPEN_SESSION STANDARD_LARGE_FOLIO' not in reopen_log''')
sub("all(0<n<=2048 and 0<m<=128 for _,n,m in batches)","all(0<n<=(4096 if mode.startswith('wide')else 2048) and 0<m<=128 for _,n,m in batches)")
sub("assert calls>=2 if a.fsync_group==128 else calls>=groups","assert calls==groups if mode.startswith('wide')else (calls>=2 if a.fsync_group==128 else calls>=groups)")
sub("'DIRECT_DATA_ROW '","'ORDER5_DATA_ROW '")
sub("'DIRECT_DATA_MATRIX_PASS rows='","'ORDER5_DATA_PASS rows='")
"""
text=raw.decode()
anchor="\n'''\n# Execute original exact wrapper"
assert text.count(anchor)==1
exec(compile(text.replace(anchor,"\n"+extra.replace("'''",'"""')+anchor),str(outer),'exec'),{'__file__':str(outer),'__name__':__name__})
