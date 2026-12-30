#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Cold scalar versus bounded-wave snapshot transport, SAME conditional fast .ko."""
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
sub('modules=dict(baseline=a.baseline,shadow=a.shadow,fast=a.fast)','modules={mode:a.module for mode in a.mode}')
sub("order=[*binaries,'ntfs3'];rotation=", "order=[*binaries];rotation=")
sub("for v in ('baseline','shadow','fast'):p.add_argument('--'+v,type=Path,required=True)",
    "p.add_argument('--module',type=Path,required=True)\n    p.add_argument('--mode',choices=['scalar','wave','wave_shadow'],nargs='+',default=['scalar','wave'])")
sub("p.add_argument('--trials',type=int,default=4)","p.add_argument('--trials',type=int,default=4)")
old='''        source=source[:beg]+f' else module("/rust_ntfs.ko",access("/fast",F_OK)==0?"{opts} standard_normal_contract_fast=1":access("/shadow",F_OK)==0?"{opts} standard_normal_contract_shadow=1":"{opts}");\\n'+source[end:]'''
new='''        opts+=' standard_normal_contract_fast=1'
        source=source[:beg]+f' else module("/rust_ntfs.ko",access("/wave_shadow",F_OK)==0?"{opts} standard_cold_wave=1 standard_cold_shadow=1":access("/wave",F_OK)==0?"{opts} standard_cold_wave=1":"{opts}");\\n'+source[end:]'''
sub(old,new)
sub("                    if mode in ('fast','shadow'):entries.append((mode,0o100400,b'1',0,0))",
    "                    entries.append(('fast',0o100400,b'1',0,0))\n                    if mode!='scalar':entries.append((mode,0o100400,b'1',0,0))")
sub('const char *tags[]={"STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY "};',
    'const char *tags[]={"STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE "};')
sub('for(unsigned i=0;i<2;i++)','for(unsigned i=0;i<3;i++)')
sub('const char *tags[]={"STANDARD_SUMMARY ","STANDARD_CENSUS_PLAN ","STANDARD_VALIDATION ","STANDARD_CONTROL ","STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY "};',
    'const char *tags[]={"STANDARD_SUMMARY ","STANDARD_CENSUS_PLAN ","STANDARD_VALIDATION ","STANDARD_CONTROL ","STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE "};')
sub('for(unsigned i=0;i<6;i++)','for(unsigned i=0;i<7;i++)')
sub("scans=1 if mode=='fast' else calls","scans=1")
sub('''                        if mode in ('shadow','fast'):
                            tag='STANDARD_SESSION_SUMMARY'if mode=='shadow'else 'STANDARD_FAST_SUMMARY'
                            sv=fields(log,tag);assert sv==zero(mode,calls),sv;row['session']=sv
                        else:assert 'STANDARD_FAST_SUMMARY' not in log and 'STANDARD_SESSION_SUMMARY' not in log''',
    '''                        sv=fields(log,'STANDARD_FAST_SUMMARY');assert sv==zero('fast',calls),sv;row['session']=sv
                        cold=fields(log,'COLD_MFT_CAPTURE')
                        check_cold(cold,seed,f['ids'],mode,records,nb,io['mount_ns'])
                        row['cold_capture']=cold''')
sub('''                        if mode in ('fast','shadow'):
                            tag='STANDARD_SESSION_SUMMARY'if mode=='shadow'else 'STANDARD_FAST_SUMMARY'
                            rv=fields(reopen_log,'REOPEN_SESSION '+tag);assert rv==zero(mode),rv;row['reopen_session']=rv
                        else:assert 'REOPEN_SESSION ' not in reopen_log''',
    '''                        rv=fields(reopen_log,'REOPEN_SESSION STANDARD_FAST_SUMMARY');assert rv==zero('fast'),rv;row['reopen_session']=rv
                        cold=fields(reopen_log,'REOPEN_SESSION COLD_MFT_CAPTURE')
                        check_cold(cold,seed,f['ids'],mode,records,nb,None)
                        row['reopen_cold_capture']=cold''')
sub("print('STANDARD_FAST_ROW '+json.dumps(row),flush=True)","print('COLD_CAPTURE_ROW '+json.dumps(row),flush=True)")
sub("print('STANDARD_FAST_MATRIX_PASS rows='+str(len(main(a))),flush=True)","print('COLD_CAPTURE_MATRIX_PASS rows='+str(len(main(a))),flush=True)")
def check_cold(m,seed,ids,mode,records,nb,mount_ns):
    # Independent host native MFT mapping pairs. Group physical runs by
    # index/adjacency, not using the staged Rust wave planner.
    mft_at=nt.get(seed,48,'Q')*B; mr=nt.rec_decode(seed[mft_at:mft_at+1024],512)
    at,_,_,runs=nt.data(mr)
    assert nt.get(mr,at+48,'Q')//1024==records
    protected={nt.mapstart(runs,(n//4)*B,B,B)for n in (3,*ids[:2])}
    segments=[];span=[];seen=set();orig=[]
    for n in range(0,records,4):
        disk=nt.mapstart(runs,n*1024,B,B);length=min(records-n,4)*1024
        assert disk not in seen;seen.add(disk)
        if disk in protected:
            if span:segments.append(span);span=[]
            continue
        orig.append((disk,length))
        if span and (len(span)==32 or span[-1][0]+B!=disk):
            segments.append(span);span=[]
        span.append((disk,length))
    if span:segments.append(span)
    assert protected<=seen and len(orig)==nb
    assert m['raw_bytes']==records*1024 and m['native_groups']==nb and m['phases']==7
    assert m['mode']=={'scalar':0,'wave':1,'wave_shadow':2}[mode]
    timekeys=('capture','shadow','bitmap','decode','schedule','save')
    assert all(m[k]>0 for k in timekeys)
    if mount_ns is not None:assert sum(m[k]for k in timekeys)<=mount_ns
    if mode=='scalar':assert m['waves']==m['wave_pages']==m['wave_bytes']==m['partial']==0
    else:
        assert m['waves']==len(segments) and m['wave_pages']==nb and m['wave_bytes']==sum(n for _,n in orig)
        assert m['partial']==int(orig[-1][1]!=B)
    if mode=='wave_shadow':assert m['shadow_compares']==1 and m['shadow_bytes']==records*1024
    else:assert m['shadow_compares']==m['shadow_bytes']==0
# Keep the entire old raw/native, actual flush and ordinary reopen oracle.
exec(compile(t,str(p),'exec'),globals())
