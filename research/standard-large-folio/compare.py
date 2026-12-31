#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Same-stage order0 vs opt-in 4/16-page mutable folio, fixed DATA only."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
outer=H.parent/'standard-direct-folio'/'compare.py'
raw=outer.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='2acdd9524f68b9839de32ef6714512a58259f889e1766e009c5cf328f1469a32'
extra=r"""
sub("choices=['coherent','direct'],nargs='+',default=['coherent','direct']",
    "choices=['base','large4','large16'],nargs='+',default=['base','large4','large16']")
sub('access("/direct",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1"',
    'access("/large4",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=4":access("/large16",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16":access("/direct",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1"')
sub("                    if mode=='direct':entries.append(('direct',0o100400,b'1',0,0))",
    "                    if mode=='base':entries.append(('direct',0o100400,b'1',0,0))\n                    if mode in ('large4','large16'):entries.append((mode,0o100400,b'1',0,0))")
assert t.count("if mode in ('coherent','direct'):")==2
t=t.replace("if mode in ('coherent','direct'):","if mode in ('base','large4','large16'):")
assert t.count("if mode=='direct':")==2
t=t.replace("if mode=='direct':","if mode!='ntfs3':")
assert t.count('"STANDARD_DIRECT_SUMMARY "};')==2
t=t.replace('"STANDARD_DIRECT_SUMMARY "};','"STANDARD_DIRECT_SUMMARY ","STANDARD_LARGE_FOLIO "};')
sub('for(unsigned i=0;i<4;i++)','for(unsigned i=0;i<5;i++)')
sub('for(unsigned i=0;i<8;i++)','for(unsigned i=0;i<9;i++)')
sub("row['direct']=dv", '''row['direct']=dv
                                if mode!='base':
                                    q=fields(log,'STANDARD_LARGE_FOLIO');n=int(mode[5:])
                                    assert q['pages']==n and q['dirty']==0 and q['wb_blocks']==4096 and q['partial_owners']==0,q
                                    assert q['begins']==q['wb_owners'] and 4096//n<=q['begins']<=4096 and q['large_begins']>0 and 1<q['max']<=n,q
                                    assert not any(q[k]for k in ('read_large','read_pages','read_bios','bio_blocks','scalar_blocks')),q
                                    row['large']=q
                                else:assert 'STANDARD_LARGE_FOLIO' not in log''')
sub("row['reopen_direct']=dr", '''row['reopen_direct']=dr
                                if mode!='base':
                                    q=fields(reopen_log,'REOPEN_SESSION STANDARD_LARGE_FOLIO');assert q['pages']==int(mode[5:]) and not any(v for k,v in q.items()if k!='pages'),q
                                    row['reopen_large']=q
                                else:assert 'REOPEN_SESSION STANDARD_LARGE_FOLIO' not in reopen_log''')
sub("'DIRECT_DATA_ROW '","'LARGE_FOLIO_ROW '")
sub("'DIRECT_DATA_MATRIX_PASS rows='","'LARGE_FOLIO_PASS rows='")
"""
text=raw.decode()
anchor="\n'''\n# Execute original exact wrapper"
assert text.count(anchor)==1
exec(compile(text.replace(anchor,"\n"+extra.replace("'''",'"""')+anchor),str(outer),'exec'),{'__file__':str(outer),'__name__':__name__})
