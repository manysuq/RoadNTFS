#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Same-source large4/16 vs exact owner-chunk transport, fixed DATA only."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
outer=H.parent/'standard-direct-folio'/'compare.py'
raw=outer.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='2acdd9524f68b9839de32ef6714512a58259f889e1766e009c5cf328f1469a32'
extra=r"""
sub("sm,oracle,rg,nt,B=s.sm,s.oracle,s.rg,s.nt,s.B", "sm,oracle,rg,nt,B=s.sm,s.oracle,s.rg,s.nt,s.B\nfrom chunk_native_console import attach as attach_native_console\nattach_native_console(rg.base)")
sub("choices=['coherent','direct'],nargs='+',default=['coherent','direct']",
    "choices=['base','large4','large16','chunk4','chunk16'],nargs='+',default=['base','large4','large16','chunk4','chunk16']")
sub('access("/direct",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1"',
    'access("/chunk4",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=4 standard_large_grouped_read=1 standard_large_single_read=2 standard_direct_owner_chunks=1":access("/chunk16",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_direct_owner_chunks=1":access("/large4",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=4 standard_large_grouped_read=1 standard_large_single_read=2":access("/large16",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2":access("/direct",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1"')
sub("                    if mode=='direct':entries.append(('direct',0o100400,b'1',0,0))",
    "                    if mode=='base':entries.append(('direct',0o100400,b'1',0,0))\n                    if mode in ('large4','large16','chunk4','chunk16'):entries.append((mode,0o100400,b'1',0,0))")
assert t.count("if mode in ('coherent','direct'):")==2
t=t.replace("if mode in ('coherent','direct'):","if mode in ('base','large4','large16','chunk4','chunk16'):")
assert t.count("if mode=='direct':")==2
t=t.replace("if mode=='direct':","if mode!='ntfs3':")
assert t.count('"STANDARD_DIRECT_SUMMARY "};')==2
t=t.replace('"STANDARD_DIRECT_SUMMARY "};','"STANDARD_DIRECT_SUMMARY ","STANDARD_LARGE_FOLIO ","STANDARD_LARGE_READ_WAVE ","STANDARD_LARGE_SINGLE_READ ","STANDARD_DIRECT_CHUNKS "};')
sub('for(unsigned i=0;i<8;i++)','for(unsigned i=0;i<12;i++)')
sub('for(unsigned i=0;i<4;i++)','for(unsigned i=0;i<8;i++)')
sub("row['direct']=dv", '''row['direct']=dv
                                if mode!='base':
                                    q=fields(log,'STANDARD_LARGE_FOLIO');n=int(mode[5:])
                                    assert q['pages']==n and q['dirty']==0 and q['wb_blocks']==4096 and q['partial_owners']==0,q
                                    assert q['begins']==q['wb_owners'] and 4096//n<=q['begins']<=4096 and q['large_begins']>0 and 1<q['max']<=n,q
                                    assert not any(q[k]for k in ('read_large','read_pages','read_bios','bio_blocks','scalar_blocks')),q
                                    row['large']=q
                                    g=fields(log,'STANDARD_LARGE_READ_WAVE');assert not any(g.values()),g
                                    one=fields(log,'STANDARD_LARGE_SINGLE_READ');assert one['mode']==2 and not any(v for k,v in one.items()if k!='mode'),one
                                    if mode.startswith('chunk'):
                                        c=fields(log,'STANDARD_DIRECT_CHUNKS')
                                        assert c['attempts']==calls and c['fallback']==0 and c['selected']==dv['selected'] and c['pages']==dv['pages'] and 0<c['actual']<=c['adds']<c['pages'],c
                                        row['chunks']=c
                                    else:assert 'STANDARD_DIRECT_CHUNKS' not in log
                                else:assert 'STANDARD_LARGE_FOLIO' not in log''')
sub("row['reopen_direct']=dr", '''row['reopen_direct']=dr
                                if mode!='base':
                                    q=fields(reopen_log,'REOPEN_SESSION STANDARD_LARGE_FOLIO');assert q['pages']==int(mode[5:]) and not any(v for k,v in q.items()if k!='pages'),q
                                    row['reopen_large']=q
                                    g=fields(reopen_log,'REOPEN_SESSION STANDARD_LARGE_READ_WAVE');assert not any(g.values()),g
                                    one=fields(reopen_log,'REOPEN_SESSION STANDARD_LARGE_SINGLE_READ');assert one['mode']==2 and not any(v for k,v in one.items()if k!='mode'),one
                                    if mode.startswith('chunk'):
                                        c=fields(reopen_log,'REOPEN_SESSION STANDARD_DIRECT_CHUNKS');assert not any(c.values()),c
                                        row['reopen_chunks']=c
                                    else:assert 'REOPEN_SESSION STANDARD_DIRECT_CHUNKS' not in reopen_log
                                else:assert 'REOPEN_SESSION STANDARD_LARGE_FOLIO' not in reopen_log''')
sub("'DIRECT_DATA_ROW '","'LARGE_CHUNK_ROW '")
sub("'DIRECT_DATA_MATRIX_PASS rows='","'LARGE_CHUNK_PASS rows='")
"""
text=raw.decode()
anchor="\n'''\n# Execute original exact wrapper"
assert text.count(anchor)==1
exec(compile(text.replace(anchor,"\n"+extra.replace("'''",'"""')+anchor),str(outer),'exec'),{'__file__':str(outer),'__name__':__name__})
