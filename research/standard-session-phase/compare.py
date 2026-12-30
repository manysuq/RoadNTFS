#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Derive two-arm diagnostic workload from the exact complete benchmark harness."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
p=H.parent/'standard-session-fast'/'compare_fast.py'
content=p.read_bytes()
assert hashlib.sha256(content).hexdigest()=='9e3b0c914c49dc3aa787770691772dcd3ffafa6e95fe0652345269887debeaf3'
t=content.decode()
def sub(a,b):
    global t
    assert t.count(a)==1,(a[:120],t.count(a));t=t.replace(a,b)
sub('modules=dict(baseline=a.baseline,shadow=a.shadow,fast=a.fast)','modules=dict(baseline=a.baseline,fast=a.fast)')
sub("order=[*binaries,'ntfs3'];rotation=", "order=[*binaries];rotation=")
sub("for v in ('baseline','shadow','fast'):p.add_argument","for v in ('baseline','fast'):p.add_argument")
sub('p.add_argument(\'--trials\',type=int,default=4)','p.add_argument(\'--trials\',type=int,default=2)')
sub('const char *tags[]={"STANDARD_SUMMARY ","STANDARD_CENSUS_PLAN ","STANDARD_VALIDATION ","STANDARD_CONTROL ","STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY "};','const char *tags[]={"STANDARD_SUMMARY ","STANDARD_CENSUS_PLAN ","STANDARD_VALIDATION ","STANDARD_CONTROL ","STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY ","STD_DETAIL_MOUNT ","STD_DETAIL_WRITE ","STD_DETAIL_MAP ","STD_DETAIL_AUX "};')
sub('for(unsigned i=0;i<6;i++)','for(unsigned i=0;i<10;i++)')
sub("                    row['cpu'],row['block_ms']=collect(log)",'''                    pm=fields(log,'STD_DETAIL_MOUNT');pw=fields(log,'STD_DETAIL_WRITE')
                    mm=fields(log,'STD_DETAIL_MAP');aux=fields(log,'STD_DETAIL_AUX')
                    assert pm['probe_count']==4096 and 0<=pm['probe_min']*4096<=pm['probe_sum']<=pm['probe_wall'] and pm['probe_sum']>0
                    assert sum(pm[k]for k in ('pre','open','info','upcase','bind','journal','standard','setup','root'))<=pm['fill']<=io['mount_ns']
                    assert sum(pm[k]for k in ('std_alloc','home','derive','clean','log','control','census','session'))<=pm['standard']
                    assert all(pm[k]>0 for k in ('open','info','upcase','bind','standard','setup','root','home','derive','clean','log','control','census'))
                    assert pw['batches']==calls and 0<pw['first']<=pw['total']<=io['warm_ns']
                    assert sum(pw[k]for k in ('home','control','census','plan','gate','submit','fence'))<=pw['total']
                    assert all(pw[k]>0 for k in ('home','control','census','plan','submit','fence'))
                    assert aux['batch_ffi_calls']==counters['pages']==256 and 0<aux['batch_ffi_ns']<=pw['plan']
                    assert aux['typed_calls']==aux['typed_ffi_calls']>=64+calls and 0<aux['typed_ffi_ns']<=aux['typed_ns']
                    if mode=='fast':
                        assert pm['session']>0 and pw['gate']>0
                        assert mm['native_calls']==mm['ffi_calls']==4096
                        assert 0<mm['native_ns'] and 0<mm['ffi_ns'] and mm['native_ns']+mm['ffi_ns']<=mm['loop']
                        assert mm['loop']+mm['alloc']+mm['validate']+mm['cert']<=mm['total']<=pw['first']
                        assert aux['admit_calls']==64 and aux['bound_calls']>=4*calls and aux['identity_calls']>=aux['admit_calls']+aux['bound_calls']+calls+1
                        assert all(aux[k]>0 for k in ('identity_ns','bound_ns','admit_ns'))
                    else:
                        assert pm['session']==pw['gate']==0 and all(x==0 for x in mm.values())
                        assert all(aux[k]==0 for k in ('identity_ns','identity_calls','bound_ns','bound_calls','admit_ns','admit_calls'))
                    row.update(phase_mount=pm,phase_write=pw,phase_first_map=mm,phase_aux=aux)
                    row['cpu'],row['block_ms']=collect(log)''')
sub("print('STANDARD_FAST_ROW '+json.dumps(row),flush=True)","print('STD_PROFILE_ROW '+json.dumps(row),flush=True)")
sub("print('STANDARD_FAST_MATRIX_PASS rows='+str(len(main(a))),flush=True)","print('STD_PROFILE_MATRIX_PASS rows='+str(len(main(a))),flush=True)")
# __file__ remains this directory; all original synthetic guards and independent oracle retained.
exec(compile(t,str(p),'exec'),globals())
