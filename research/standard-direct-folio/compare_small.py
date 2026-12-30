#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Original 1MiB nonadjacent/revisit workload, same-stage direct vs coherent."""
import hashlib,importlib.util
from pathlib import Path
H=Path(__file__).resolve().parent
p=H.parent/'standard-session-fast'/'compare_fast.py';raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='9e3b0c914c49dc3aa787770691772dcd3ffafa6e95fe0652345269887debeaf3'
t=raw.decode()
sp=importlib.util.spec_from_file_location('std_cold_check',H.parent/'standard-cold-capture'/'compare.py')
cold=importlib.util.module_from_spec(sp);sp.loader.exec_module(cold)
def sub(a,b):
    global t
    assert t.count(a)==1,(a[:120],t.count(a));t=t.replace(a,b)
sub('modules=dict(baseline=a.baseline,shadow=a.shadow,fast=a.fast)','modules={mode:a.module for mode in a.mode}')
sub("for v in ('baseline','shadow','fast'):p.add_argument('--'+v,type=Path,required=True)",
    "p.add_argument('--module',type=Path,required=True)\n    p.add_argument('--mode',choices=['coherent','direct'],nargs='+',default=['coherent','direct'])")
sub("p.add_argument('--trials',type=int,default=4)","p.add_argument('--trials',type=int,default=3)")
sub('access("/fast",F_OK)==0?"{opts} standard_normal_contract_fast=1"',
    'access("/direct",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1":access("/fast",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1"')
sub("                    if mode in ('fast','shadow'):entries.append((mode,0o100400,b'1',0,0))",
    "                    if mode!='ntfs3':entries.append(('fast',0o100400,b'1',0,0))\n                    if mode=='direct':entries.append(('direct',0o100400,b'1',0,0))")
sub("scans=1 if mode=='fast' else calls","scans=1")
sub('const char *tags[]={"STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY "};',
    'const char *tags[]={"STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE ","STANDARD_DIRECT_SUMMARY "};')
sub('for(unsigned i=0;i<2;i++)','for(unsigned i=0;i<4;i++)')
sub('const char *tags[]={"STANDARD_SUMMARY ","STANDARD_CENSUS_PLAN ","STANDARD_VALIDATION ","STANDARD_CONTROL ","STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY "};',
    'const char *tags[]={"STANDARD_SUMMARY ","STANDARD_CENSUS_PLAN ","STANDARD_VALIDATION ","STANDARD_CONTROL ","STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE ","STANDARD_DIRECT_SUMMARY "};')
sub('for(unsigned i=0;i<6;i++)','for(unsigned i=0;i<8;i++)')
sub("""                        if mode in ('shadow','fast'):
                            tag='STANDARD_SESSION_SUMMARY'if mode=='shadow'else 'STANDARD_FAST_SUMMARY'
                            sv=fields(log,tag);assert sv==zero(mode,calls),sv;row['session']=sv
                        else:assert 'STANDARD_FAST_SUMMARY' not in log and 'STANDARD_SESSION_SUMMARY' not in log""",
    """                        sv=fields(log,'STANDARD_FAST_SUMMARY');assert sv==zero('fast',calls),sv;row['session']=sv
                        cm=fields(log,'COLD_MFT_CAPTURE');cold.check_cold(cm,seed,f['ids'],'wave',records,nb,io['mount_ns']);row['cold_capture']=cm
                        if mode=='direct':
                            dv=fields(log,'STANDARD_DIRECT_SUMMARY')
                            assert dv['attempts']==calls and dv['selected']==dv['drained'] and 0<dv['selected']<=calls,dv
                            assert sum(dv[k]for k in ('selected','topology','openers','lock','cache'))==calls and dv['fail']==dv['post_fail']==0,dv
                            assert 0<dv['pages']<=256 and 0<dv['bios']<=dv['pages'],dv
                            if dv['selected']==calls:assert dv['pages']==256,dv
                            row['direct']=dv
                        else:assert 'STANDARD_DIRECT_SUMMARY' not in log""")
sub("""                        if mode in ('fast','shadow'):
                            tag='STANDARD_SESSION_SUMMARY'if mode=='shadow'else 'STANDARD_FAST_SUMMARY'
                            rv=fields(reopen_log,'REOPEN_SESSION '+tag);assert rv==zero(mode),rv;row['reopen_session']=rv
                        else:assert 'REOPEN_SESSION ' not in reopen_log""",
    """                        rv=fields(reopen_log,'REOPEN_SESSION STANDARD_FAST_SUMMARY');assert rv==zero('fast'),rv;row['reopen_session']=rv
                        cm=fields(reopen_log,'REOPEN_SESSION COLD_MFT_CAPTURE');cold.check_cold(cm,seed,f['ids'],'wave',records,nb,None);row['reopen_cold_capture']=cm
                        if mode=='direct':
                            dr=fields(reopen_log,'REOPEN_SESSION STANDARD_DIRECT_SUMMARY');assert all(v==0 for v in dr.values()),dr
                            row['reopen_direct']=dr
                        else:assert 'REOPEN_SESSION STANDARD_DIRECT_SUMMARY' not in reopen_log""")
sub("print('STANDARD_FAST_ROW '+json.dumps(row),flush=True)","print('DIRECT_SMALL_ROW '+json.dumps(row),flush=True)")
sub("print('STANDARD_FAST_MATRIX_PASS rows='+str(len(main(a))),flush=True)","print('DIRECT_SMALL_MATRIX_PASS rows='+str(len(main(a))),flush=True)")
exec(compile(t,str(p),'exec'),globals())
