#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Independent same large workload diagnostic using the already measured warm .ko."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
p=H/'compare.py';raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='2901a622f2e4d03c98d6821158a518cb9e27a762e133e4f22844e6dff80b9fe5'
t=raw.decode()
anchor="exec(compile(t,str(p),'exec'),globals())"
assert t.count(anchor)==1
extra=r'''sub('modules=dict(baseline=a.baseline,fast=a.fast)','modules=dict(fast=a.fast)')
sub("order=[*binaries,'ntfs3'];rotation=", "order=[*binaries];rotation=")
sub("for v in ('baseline','fast'):p.add_argument","for v in ('fast',):p.add_argument")
sub('const char *tags[]={"STANDARD_SUMMARY ","STANDARD_CENSUS_PLAN ","STANDARD_VALIDATION ","STANDARD_CONTROL ","STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE "};',
    'const char *tags[]={"STANDARD_SUMMARY ","STANDARD_CENSUS_PLAN ","STANDARD_VALIDATION ","STANDARD_CONTROL ","STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE ","WARM_SINK_PHASE ","WARM_FRONT_PHASE "};')
sub('for(unsigned i=0;i<7;i++)','for(unsigned i=0;i<9;i++)')
sub("row['cold_capture']=cm", """row['cold_capture']=cm
                            wm=fields(log,'WARM_SINK_PHASE');fm=fields(log,'WARM_FRONT_PHASE')
                            assert wm['quiet']==0 and wm['trace_calls']==calls
                            assert wm['calls']==wm['pub_calls']==wm['fence_calls']==wm['fence_ok']==calls and wm['pages']==4096
                            assert calls<=wm['bios']<=4096
                            phases=('guard','map','refs','bio','lock','copy','submit','wait','cache','cleanup')
                            assert all(wm[k]>0 for k in phases)
                            assert sum(wm[k]for k in phases)<=wm['total'] and wm['total']+wm['fence']<=wm['pub']<=io['warm_ns']
                            assert fm['pw_calls']==128 and fm['fs_calls']==groups
                            assert fm['pw_lock']+fm['pw_admit']+fm['pw_generic']+fm['pw_sync']==fm['pw_total']
                            assert fm['fs_lock']+fm['fs_write']+fm['fs_latch']==fm['fs_total']
                            assert fm['pw_total']+fm['fs_total']<=io['warm_ns']
                            row.update(warm_sink=wm,warm_front=fm)""")
sub("print('LARGE_DATA_ROW '+json.dumps(row),flush=True)","print('LARGE_PROFILE_ROW '+json.dumps(row),flush=True)")
sub("print('LARGE_DATA_MATRIX_PASS rows='+str(len(main(a))),flush=True)","print('LARGE_PROFILE_MATRIX_PASS rows='+str(len(main(a))),flush=True)")
'''
exec(compile(t.replace(anchor,extra+'\n'+anchor),str(p),'exec'),globals())
