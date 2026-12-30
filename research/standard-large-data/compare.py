#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Sequential 16MiB fixed DATA, same app fsync boundaries; stock contextual."""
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
sub('modules=dict(baseline=a.baseline,shadow=a.shadow,fast=a.fast)','modules=dict(baseline=a.baseline,fast=a.fast)')
sub("for v in ('baseline','shadow','fast'):p.add_argument","for v in ('baseline','fast'):p.add_argument")
sub("p.add_argument('--trials',type=int,default=4);p.add_argument('--fsync-group',type=int,choices=[1,4],default=1)",
    "p.add_argument('--trials',type=int,default=3);p.add_argument('--fsync-group',type=int,choices=[8,128],default=8)")
sub('"{opts} standard_normal_contract_fast=1"', '"{opts} standard_normal_contract_fast=1 standard_cold_wave=1"')
sub("jobs=[(B*(61+4*e if e<16 else 320+13*(e-16) if e<40 else 61+4*(e-40) if e<56 else 900+13*(e-56)),4*B)for e in range(64)]",
    "jobs=[(32*B*e,32*B)for e in range(128)]")
sub("                    for flag in ('small','revisit','entropy'):entries.append((flag,0o100400,b'1',0,0))",
    "                    entries.append(('entropy',0o100400,b'1',0,0))")
sub("                    if a.fsync_group==4:entries.append(('group4',0o100400,b'1',0,0))",
    "                    if a.fsync_group==8:entries.append(('per_mib',0o100400,b'1',0,0))")
sub("groups=64//a.fsync_group;assert [x[0]for x in measured]==list(range(64))and len(fs)==groups",
    "groups=128//a.fsync_group;assert [x[0]for x in measured]==list(range(128))and len(fs)==groups")
sub("source_bytes=64*4*B","source_bytes=128*32*B")
sub("counters['pages']==256","counters['pages']==4096")
sub('''                        calls=counters['batches'];assert groups<=calls<=64
                        if a.fsync_group==1:assert calls==64''',
    '''                        calls=counters['batches']
                        batches=[tuple(map(int,m))for m in re.findall(r'MATCH_BATCH batch=(\\d+) pages=(\\d+) members=(\\d+)',log)]
                        assert groups<=calls<=4096 and [i for i,_,_ in batches]==list(range(1,calls+1))
                        assert sum(n for _,n,_ in batches)==4096 and all(0<n<=2048 and 0<m<=128 for _,n,m in batches)
                        assert calls>=2 if a.fsync_group==128 else calls>=groups
                        assert io['warm_write_sectors']==32768
                        row['actual_batches']=[dict(serial=i,pages=n,members=m)for i,n,m in batches]''')
# The serial info level is disabled by the original guest, but original
# per-batch info lines remain in its klog ring. Read AFTER timed drain.
sub('          str=msgs;\'\'\')','''          str=msgs;
          while((str=strstr(str,"STANDARD_WB "))!=NULL){char *end=strchr(str,'\\\\n');ck(end!=NULL,"WB batch");printf("MATCH_BATCH %.*s\\\\n",(int)(end-str),(str+12));str=end+1;}
          str=msgs;'''+ "''')")
# Use a literal tag instead of pointer arithmetic in generated guest.
sub('printf("MATCH_BATCH %.*s\\\\n",(int)(end-str),(str+12))',
    'printf("MATCH_BATCH %.*s\\\\n",(int)(end-(str+12)),(str+12))')
sub('const char *tags[]={"STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY "};',
    'const char *tags[]={"STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE "};')
sub('for(unsigned i=0;i<2;i++)','for(unsigned i=0;i<3;i++)')
sub('const char *tags[]={"STANDARD_SUMMARY ","STANDARD_CENSUS_PLAN ","STANDARD_VALIDATION ","STANDARD_CONTROL ","STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY "};',
    'const char *tags[]={"STANDARD_SUMMARY ","STANDARD_CENSUS_PLAN ","STANDARD_VALIDATION ","STANDARD_CONTROL ","STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE "};')
sub('for(unsigned i=0;i<6;i++)','for(unsigned i=0;i<7;i++)')
sub("sv=fields(log,tag);assert sv==zero(mode,calls),sv;row['session']=sv",
    "sv=fields(log,tag);assert sv==zero(mode,calls),sv;row['session']=sv\n                            cm=fields(log,'COLD_MFT_CAPTURE');cold.check_cold(cm,seed,f['ids'],'wave',records,nb,io['mount_ns']);row['cold_capture']=cm")
sub("rv=fields(reopen_log,'REOPEN_SESSION '+tag);assert rv==zero(mode),rv;row['reopen_session']=rv",
    "rv=fields(reopen_log,'REOPEN_SESSION '+tag);assert rv==zero(mode),rv;row['reopen_session']=rv\n                            cm=fields(reopen_log,'REOPEN_SESSION COLD_MFT_CAPTURE');cold.check_cold(cm,seed,f['ids'],'wave',records,nb,None);row['reopen_cold_capture']=cm")
sub("print('STANDARD_FAST_ROW '+json.dumps(row),flush=True)","print('LARGE_DATA_ROW '+json.dumps(row),flush=True)")
sub("print('STANDARD_FAST_MATRIX_PASS rows='+str(len(main(a))),flush=True)","print('LARGE_DATA_MATRIX_PASS rows='+str(len(main(a))),flush=True)")
exec(compile(t,str(p),'exec'),globals())
