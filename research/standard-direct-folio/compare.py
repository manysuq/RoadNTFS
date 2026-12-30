#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Same stage, coherent vs direct opt-in, exact 16MiB workload + native stock context."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
outer=H.parent/'standard-large-data'/'compare.py'
raw=outer.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='2901a622f2e4d03c98d6821158a518cb9e27a762e133e4f22844e6dff80b9fe5'
edit=r'''
sub('modules=dict(baseline=a.baseline,fast=a.fast)','modules={mode:a.module for mode in a.mode}')
sub("for v in ('baseline','fast'):p.add_argument('--'+v,type=Path,required=True)",
    "p.add_argument('--module',type=Path,required=True)\n    p.add_argument('--mode',choices=['coherent','direct'],nargs='+',default=['coherent','direct'])")
sub('access("/fast",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1"',
    'access("/direct",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1":access("/fast",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1"')
sub("                    if mode in ('fast','shadow'):entries.append((mode,0o100400,b'1',0,0))",
    "                    if mode!='ntfs3':entries.append(('fast',0o100400,b'1',0,0))\n                    if mode=='direct':entries.append(('direct',0o100400,b'1',0,0))")
sub("scans=1 if mode=='fast' else calls","scans=1")
sub("                        if mode in ('shadow','fast'):\n                            tag='STANDARD_SESSION_SUMMARY'if mode=='shadow'else 'STANDARD_FAST_SUMMARY'\n                            sv=fields(log,tag);assert sv==zero(mode,calls),sv;row['session']=sv",
    "                        if mode in ('coherent','direct'):\n                            tag='STANDARD_FAST_SUMMARY'\n                            sv=fields(log,tag);assert sv==zero('fast',calls),sv;row['session']=sv")
sub("                        if mode in ('fast','shadow'):\n                            tag='STANDARD_SESSION_SUMMARY'if mode=='shadow'else 'STANDARD_FAST_SUMMARY'\n                            rv=fields(reopen_log,'REOPEN_SESSION '+tag);assert rv==zero(mode),rv;row['reopen_session']=rv",
    "                        if mode in ('coherent','direct'):\n                            tag='STANDARD_FAST_SUMMARY'\n                            rv=fields(reopen_log,'REOPEN_SESSION '+tag);assert rv==zero('fast'),rv;row['reopen_session']=rv")
sub('const char *tags[]={"STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE "};',
    'const char *tags[]={"STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE ","STANDARD_DIRECT_SUMMARY "};')
sub('for(unsigned i=0;i<3;i++)','for(unsigned i=0;i<4;i++)')
sub('const char *tags[]={"STANDARD_SUMMARY ","STANDARD_CENSUS_PLAN ","STANDARD_VALIDATION ","STANDARD_CONTROL ","STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE "};',
    'const char *tags[]={"STANDARD_SUMMARY ","STANDARD_CENSUS_PLAN ","STANDARD_VALIDATION ","STANDARD_CONTROL ","STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE ","STANDARD_DIRECT_SUMMARY "};')
sub('for(unsigned i=0;i<7;i++)','for(unsigned i=0;i<8;i++)')
sub("row['cold_capture']=cm\n                        else:",
    """row['cold_capture']=cm
                            if mode=='direct':
                                dv=fields(log,'STANDARD_DIRECT_SUMMARY')
                                assert dv['attempts']==calls and dv['selected']==dv['drained'] and 0<dv['selected']<=calls,dv
                                assert sum(dv[k]for k in ('selected','topology','openers','lock','cache'))==calls and dv['fail']==dv['post_fail']==0,dv
                                assert 0<dv['pages']<=4096 and 0<dv['bios']<=dv['pages'],dv
                                if dv['selected']==calls:assert dv['pages']==4096,dv
                                row['direct']=dv
                            else:assert 'STANDARD_DIRECT_SUMMARY' not in log
                        else:""")
sub("row['reopen_cold_capture']=cm\n                        else:",
    """row['reopen_cold_capture']=cm
                            if mode=='direct':
                                dr=fields(reopen_log,'REOPEN_SESSION STANDARD_DIRECT_SUMMARY');assert all(v==0 for v in dr.values()),dr
                                row['reopen_direct']=dr
                            else:assert 'REOPEN_SESSION STANDARD_DIRECT_SUMMARY' not in reopen_log
                        else:""")
sub("print('LARGE_DATA_ROW '+json.dumps(row),flush=True)","print('DIRECT_DATA_ROW '+json.dumps(row),flush=True)")
sub("print('LARGE_DATA_MATRIX_PASS rows='+str(len(main(a))),flush=True)","print('DIRECT_DATA_MATRIX_PASS rows='+str(len(main(a))),flush=True)")
'''
# Execute original exact wrapper, then mutate its internally generated
# harness BEFORE its exec. Keep its exact raw/native/fence/reopen oracles.
text=raw.decode()
anchor="exec(compile(t,str(p),'exec'),globals())"
assert text.count(anchor)==1
# Preserve the large-data wrapper's file-relative source locations.
exec(compile(text.replace(anchor,edit+"\n"+anchor),str(outer),'exec'),
    {'__file__':str(outer),'__name__':__name__})
