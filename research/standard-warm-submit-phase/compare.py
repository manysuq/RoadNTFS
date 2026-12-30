#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Matched conditional fast warm sink/trace diagnostics; optional contextual stock."""
import hashlib,importlib.util
from pathlib import Path
H=Path(__file__).resolve().parent
p=H.parent/'standard-session-fast'/'compare_fast.py'
content=p.read_bytes()
assert hashlib.sha256(content).hexdigest()=='9e3b0c914c49dc3aa787770691772dcd3ffafa6e95fe0652345269887debeaf3'
t=content.decode()
sp=importlib.util.spec_from_file_location('std_cold_check',H.parent/'standard-cold-capture'/'compare.py')
cold=importlib.util.module_from_spec(sp);sp.loader.exec_module(cold)
def sub(a,b):
    global t
    assert t.count(a)==1,(a[:120],t.count(a));t=t.replace(a,b)
sub('modules=dict(baseline=a.baseline,shadow=a.shadow,fast=a.fast)','modules={mode:a.module for mode in a.mode}')
sub("order=[*binaries,'ntfs3'];rotation=", "order=[*binaries]+(['ntfs3']if a.stock else []);rotation=")
sub("for v in ('baseline','shadow','fast'):p.add_argument('--'+v,type=Path,required=True)",
    "p.add_argument('--module',type=Path,required=True)\n    p.add_argument('--mode',choices=['trace','quiet'],nargs='+',default=['trace','quiet'])\n    p.add_argument('--stock',action='store_true')")
old='''        source=source[:beg]+f' else module("/rust_ntfs.ko",access("/fast",F_OK)==0?"{opts} standard_normal_contract_fast=1":access("/shadow",F_OK)==0?"{opts} standard_normal_contract_shadow=1":"{opts}");\\n'+source[end:]'''
new='''        opts+=' standard_normal_contract_fast=1 standard_cold_wave=1'
        source=source[:beg]+f' else module("/rust_ntfs.ko",access("/quiet",F_OK)==0?"{opts} standard_quiet_wb=1":"{opts}");\\n'+source[end:]'''
sub(old,new)
sub("                    if mode in ('fast','shadow'):entries.append((mode,0o100400,b'1',0,0))",
    "                    if mode!='ntfs3':\n                        entries.append(('fast',0o100400,b'1',0,0))\n                        if mode=='quiet':entries.append(('quiet',0o100400,b'1',0,0))")
sub('const char *tags[]={"STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY "};',
    'const char *tags[]={"STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE "};')
sub('for(unsigned i=0;i<2;i++)','for(unsigned i=0;i<3;i++)')
sub('const char *tags[]={"STANDARD_SUMMARY ","STANDARD_CENSUS_PLAN ","STANDARD_VALIDATION ","STANDARD_CONTROL ","STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY "};',
    'const char *tags[]={"STANDARD_SUMMARY ","STANDARD_CENSUS_PLAN ","STANDARD_VALIDATION ","STANDARD_CONTROL ","STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE ","WARM_SINK_PHASE ","WARM_FRONT_PHASE "};')
sub('for(unsigned i=0;i<6;i++)','for(unsigned i=0;i<9;i++)')
sub("scans=1 if mode=='fast' else calls","scans=1")
sub('''                        if mode in ('shadow','fast'):
                            tag='STANDARD_SESSION_SUMMARY'if mode=='shadow'else 'STANDARD_FAST_SUMMARY'
                            sv=fields(log,tag);assert sv==zero(mode,calls),sv;row['session']=sv
                        else:assert 'STANDARD_FAST_SUMMARY' not in log and 'STANDARD_SESSION_SUMMARY' not in log''',
    '''                        sv=fields(log,'STANDARD_FAST_SUMMARY');assert sv==zero('fast',calls),sv;row['session']=sv
                        cm=fields(log,'COLD_MFT_CAPTURE')
                        cold.check_cold(cm,seed,f['ids'],'wave',records,nb,io['mount_ns'])
                        wm=fields(log,'WARM_SINK_PHASE');fm=fields(log,'WARM_FRONT_PHASE')
                        assert wm['quiet']==int(mode=='quiet') and wm['trace_calls']==(0 if mode=='quiet'else calls)
                        assert wm['calls']==wm['pub_calls']==wm['fence_calls']==wm['fence_ok']==calls and wm['pages']==256
                        assert calls<=wm['bios']<=256
                        phases=('guard','map','refs','bio','lock','copy','submit','wait','cache','cleanup')
                        assert all(wm[k]>0 for k in phases)
                        assert sum(wm[k]for k in phases)<=wm['total'] and wm['total']+wm['fence']<=wm['pub']<=io['warm_ns']
                        assert 0<wm['pub_first']<=wm['pub'] and wm['trace']>0
                        assert fm['pw_calls']==64 and fm['fs_calls']==groups
                        assert fm['pw_lock']+fm['pw_admit']+fm['pw_generic']+fm['pw_sync']==fm['pw_total']
                        assert fm['fs_lock']+fm['fs_write']+fm['fs_latch']==fm['fs_total']
                        assert fm['pw_total']+fm['fs_total']<=io['warm_ns']
                        row.update(cold_capture=cm,warm_sink=wm,warm_front=fm)''')
sub('''                        if mode in ('fast','shadow'):
                            tag='STANDARD_SESSION_SUMMARY'if mode=='shadow'else 'STANDARD_FAST_SUMMARY'
                            rv=fields(reopen_log,'REOPEN_SESSION '+tag);assert rv==zero(mode),rv;row['reopen_session']=rv
                        else:assert 'REOPEN_SESSION ' not in reopen_log''',
    '''                        rv=fields(reopen_log,'REOPEN_SESSION STANDARD_FAST_SUMMARY');assert rv==zero('fast'),rv;row['reopen_session']=rv
                        cm=fields(reopen_log,'REOPEN_SESSION COLD_MFT_CAPTURE')
                        cold.check_cold(cm,seed,f['ids'],'wave',records,nb,None)
                        row['reopen_cold_capture']=cm''')
sub("print('STANDARD_FAST_ROW '+json.dumps(row),flush=True)","print('WARM_SUBMIT_ROW '+json.dumps(row),flush=True)")
sub("print('STANDARD_FAST_MATRIX_PASS rows='+str(len(main(a))),flush=True)","print('WARM_SUBMIT_MATRIX_PASS rows='+str(len(main(a))),flush=True)")
exec(compile(t,str(p),'exec'),globals())
