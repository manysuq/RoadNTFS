#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Same-stage direct vs bounded allocation and stock contextual comparison."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
outer=H.parent/'standard-direct-folio'/'compare.py'
raw=outer.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='2acdd9524f68b9839de32ef6714512a58259f889e1766e009c5cf328f1469a32'
extra=r"""
sub("choices=['coherent','direct'],nargs='+',default=['coherent','direct']",
    "choices=['direct','pool8','pool32','empty','collision'],nargs='+',default=['direct','pool8','pool32']")
sub('access("/direct",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1"',
    'access("/pool8",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_write_pool_pages=8":access("/pool32",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_write_pool_pages=32":access("/empty",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_write_pool_pages=32 standard_write_pool_probe=1":access("/collision",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_write_pool_pages=32 standard_write_pool_probe=2":access("/direct",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1"')
sub("                    if mode=='direct':entries.append(('direct',0o100400,b'1',0,0))",
    "                    if mode!='ntfs3':entries.append((mode,0o100400,b'1',0,0))")
assert t.count("if mode in ('coherent','direct'):")==2
t=t.replace("if mode in ('coherent','direct'):","if mode in ('direct','pool8','pool32','empty','collision'):")
assert t.count("if mode=='direct':")==2
t=t.replace("if mode=='direct':","if mode!='ntfs3':")
sub("order=[*binaries,'ntfs3'];","order=list(binaries) if any(m in ('empty','collision')for m in binaries) else [*binaries,'ntfs3'];")
assert t.count('"STANDARD_DIRECT_SUMMARY "};')==2
t=t.replace('"STANDARD_DIRECT_SUMMARY "};','"STANDARD_DIRECT_SUMMARY ","STANDARD_WRITE_POOL "};')
sub('for(unsigned i=0;i<4;i++)','for(unsigned i=0;i<5;i++)')
sub('for(unsigned i=0;i<8;i++)','for(unsigned i=0;i<9;i++)')
sub("row['direct']=dv", '''row['direct']=dv
                                if mode!='direct':
                                    pp=fields(log,'STANDARD_WRITE_POOL')
                                    assert pp['window']==(8 if mode=='pool8' else 32) and pp['probe']=={'empty':1,'collision':2}.get(mode,0),pp
                                    assert pp['requests']==pp['active']==128 and pp['grabs']==4096 and pp['policy_or_small']==0,pp
                                    assert pp['hits']+pp['misses']==4096 and pp['allocated']==pp['inserted']+pp['released'],pp
                                    assert pp['hits']+pp['inserted']+pp['fallback']==pp['grabs'] and pp['pending']==pp['owner']==pp['add_errors']==0,pp
                                    assert 0<=pp['max_live']<=pp['window'],pp
                                    if mode in ('pool8','pool32'):
                                        assert pp['inserted']>0 and pp['max_live']>1 and not pp['probe_empty'] and not pp['probe_collision'],pp
                                    elif mode=='empty':
                                        assert pp['allocated']==pp['inserted']==pp['alloc_calls']==0 and pp['probe_empty']==pp['misses']==pp['fallback']>0,pp
                                    else:
                                        assert pp['collisions']==pp['probe_collision']==pp['misses']==pp['fallback']>0 and pp['inserted']==0,pp
                                    row['pool']=pp
                                else:assert 'STANDARD_WRITE_POOL' not in log''')
sub("row['reopen_direct']=dr", '''row['reopen_direct']=dr
                                if mode!='direct':
                                    pp=fields(reopen_log,'REOPEN_SESSION STANDARD_WRITE_POOL')
                                    assert pp['window']==(8 if mode=='pool8' else 32) and pp['probe']=={'empty':1,'collision':2}.get(mode,0),pp
                                    assert not any(v for k,v in pp.items() if k not in ('window','probe')),pp
                                    row['reopen_pool']=pp
                                else:assert 'REOPEN_SESSION STANDARD_WRITE_POOL' not in reopen_log''')
sub("'DIRECT_DATA_ROW '","'WRITE_POOL_ROW '")
sub("'DIRECT_DATA_MATRIX_PASS rows='","'WRITE_POOL_PASS rows='")
"""
text=raw.decode()
anchor="\n'''\n# Execute original exact wrapper"
assert text.count(anchor)==1
exec(compile(text.replace(anchor,"\n"+extra.replace("'''",'"""')+anchor),str(outer),'exec'),{'__file__':str(outer),'__name__':__name__})
