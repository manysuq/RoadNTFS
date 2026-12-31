#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Retain the complete independent raw/native and direct qualification oracle.
Both existing diagnostic duplicate flags OFF; vary only new HOME comparison.
Optional scratch poison uses a separately compiled module on a single input."""
import argparse,sys,importlib.util
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-direct-group-primary'/'qualify.py'
spec=importlib.util.spec_from_file_location('primary_qualify_base',P)
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
s,t,run=base.s,base.t,base.run
p=argparse.ArgumentParser(add_help=False)
p.add_argument('--home-mode',nargs='+',choices=['scalar','shadow','exact'],default=['scalar','shadow','exact'])
p.add_argument('--poison-slot',type=int,choices=range(6))
a,rest=p.parse_known_args();sys.argv[1:]=rest
if a.poison_slot is not None:
 assert a.home_mode==['exact'] and '--mode'not in sys.argv
 sys.argv.extend(['--mode','poison'])
def gs(x,y):
 global s
 assert s.count(x)==1,(x,s.count(x));s=s.replace(x,y)
def ts(x,y):
 global t
 assert t.count(x)==1,(x,t.count(x));t=t.replace(x,y)
gs(' int primary=flag("/exact-primary"),bounded=',' int home_exact=flag("/home-exact"),home_shadow=flag("/home-shadow");\n int primary=flag("/exact-primary"),bounded=')
gs('standard_log_batch=1",!disabled,bounded,!primary,!primary);','standard_log_batch=1 standard_direct_home_exact=%d standard_direct_home_shadow=%d",!disabled,bounded,!primary,!primary,home_exact,home_shadow);')
gs(' ck(n>0&&n<(int)sizeof(opts)&&!syscall(SYS_finit_module,fd,opts,0)&&!close(fd),"load distinct group candidate");',''' ck(n>0&&n<(int)sizeof(opts),"ordinary module opts");
 if(flag("/home-slot")){int extra=snprintf(opts+n,sizeof(opts)-(size_t)n," standard_direct_home_poison_slot=%llu",(unsigned long long)value_from("/home-slot"));ck(extra>0&&extra<(int)sizeof(opts)-n,"scratch module opts");}
 ck(!syscall(SYS_finit_module,fd,opts,0)&&!close(fd),"load distinct group candidate");''')
gs('expect_param("standard_control_shadow",!primary);','expect_param("standard_control_shadow",!primary);expect_param("standard_direct_home_exact",home_exact);expect_param("standard_direct_home_shadow",home_shadow);')
gs(' struct io boot=used();const char*modeopt=bounded?BOUND:OPT;',''' printf("DIRECT_GROUP_HOME_MODE exact=%d shadow=%d\\n",home_exact,home_shadow);
 struct io boot=used();const char*baseopt=bounded?BOUND:OPT;char modeopts[256];
 n=snprintf(modeopts,sizeof(modeopts),"%s%s%s",baseopt,home_exact?",standard_direct_group_home_exact":"",home_shadow?",standard_direct_group_home_shadow":"");ck(n>0&&n<(int)sizeof(modeopts),"HOME opt");
 const char*modeopt=modeopts;''')
gs('  reject(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,bounded?OPT:BOUND),EOPNOTSUPP,"mismatched bounded double opt-in");','''  reject(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,bounded?OPT:BOUND),EOPNOTSUPP,"mismatched bounded double opt-in");
  char wrong[256];n=snprintf(wrong,sizeof(wrong),"%s%s",baseopt,home_exact?"":",standard_direct_group_home_exact");ck(n>0&&n<(int)sizeof(wrong),"wrong HOME opt");
  reject(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,wrong),EOPNOTSUPP,"mismatched HOME exact double opt-in");
  n=snprintf(wrong,sizeof(wrong),"%s%s%s",baseopt,home_exact?",standard_direct_group_home_exact":"",home_shadow?"":",standard_direct_group_home_shadow");ck(n>0&&n<(int)sizeof(wrong),"wrong HOME shadow opt");
  reject(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,wrong),EOPNOTSUPP,"mismatched HOME diagnostic opt-in");''')
gs('"DIRECT_G1_FAIL ","I/O error"','"DIRECT_G1_FAIL ","DIRECT_GROUP_HOME ","DIRECT_HOME_SCRATCH ","I/O error"')
gs('scratch live FILE identity mismatch','scratch HOME expected-copy mismatch')
ts("for arm,primary in __import__('itertools').product(a.arm,(False,True)):",f"for arm,home_mode in __import__('itertools').product(a.arm,{a.home_mode!r}):\n   primary=True;home_exact=home_mode!='scalar';home_shadow=home_mode=='shadow';poison_slot={a.poison_slot!r}")
ts("flags=([('bounded',0o100400,b'1',0,0)]if arm=='bounded'else[])+([('exact-primary',0o100400,b'1',0,0)]if primary else[])","flags=([('bounded',0o100400,b'1',0,0)]if arm=='bounded'else[])+[('exact-primary',0o100400,b'1',0,0)]\n   if home_exact:flags.append(('home-exact',0o100400,b'1',0,0))\n   if home_shadow:flags.append(('home-shadow',0o100400,b'1',0,0))\n   if poison_slot is not None:\n    assert poison_slot<4+native_groups;flags.append(('home-slot',0o100400,poison_slot.to_bytes(8,'little'),0,0))")
ts("w=d/f'{arm}-{int(primary)}-{mode}'","w=d/f'{arm}-{home_mode}-{mode}'")
ts("row=dict(density=density,mode=mode,arm=arm,exact_primary=primary,loaded_validation=settings,","hs=F(log,'DIRECT_GROUP_HOME_MODE');assert hs==dict(exact=int(home_exact),shadow=int(home_shadow)),hs\n    row=dict(density=density,mode=mode,arm=arm,home_mode=home_mode,home_settings=hs,exact_primary=primary,loaded_validation=settings,")
ts("if arm=='full':full+=bounded_home;bounded_home=0","if mode=='poison':assert poison_slot is not None;bounded_home=1;la=ls=lp=2\n     if arm=='full':full+=bounded_home;bounded_home=0")
ts("==(la,ls,lp,int(mode=='poison'),int(mode=='poison'))","==(la,ls,lp,0,0)")
ts("row.update(summary=ss,group=g,bio=b,live=l,io=io,independent_native_groups=native_groups)",'''hm=F(log,'DIRECT_GROUP_HOME');assert hm['exact']==int(home_exact) and hm['shadow']==int(home_shadow),hm
     passes=ss['full']+g['bounded_home'];extra=int(mode=='poison');assert hm['calls']==passes+extra and hm['success']==passes and hm['shadow_calls']==(passes if home_shadow else 0),hm
     if home_exact:
      blocks=passes*(4+native_groups);bytes_=passes*(512+(3+native_groups)*B)
      if extra:
       blocks+=poison_slot+1;bytes_+=512+poison_slot*B
       assert F(log,'DIRECT_HOME_SCRATCH')==dict(slot=poison_slot,bytes=512 if poison_slot==0 else B,raw_rc=0,original=1)
      assert (hm['blocks'],hm['bytes'],hm['hits'],hm['poison'])==(blocks,bytes_,blocks-extra,extra),hm
     else:assert all(hm[x]==0 for x in ('blocks','bytes','hits','poison')),hm
     row.update(summary=ss,group=g,bio=b,live=l,io=io,independent_native_groups=native_groups,home=hm,poison_slot=poison_slot)''')
ts("g=F(relog,'DIRECT_GROUP');assert","assert F(relog,'DIRECT_GROUP_HOME_MODE')==hs\n     rh=F(relog,'DIRECT_GROUP_HOME');assert rh.pop('exact')==int(home_exact) and rh.pop('shadow')==int(home_shadow) and all(v==0 for v in rh.values()),rh\n     g=F(relog,'DIRECT_GROUP');assert")
ts("'DIRECT_GROUP_PRIMARY_ROW '","'DIRECT_GROUP_HOME_ROW '")
ts("'DIRECT_GROUP_PRIMARY_PASS'","'DIRECT_GROUP_HOME_PASS'")
run(t,s)
