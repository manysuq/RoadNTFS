#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary regression of new shared hook at old request widths, flag off/on.
Inherit full exact independent raw/native/BIO/live/group/fence assertions.
Use a pinned input harness and assert actual independent opt-in and counters.
"""
import hashlib
from pathlib import Path
src=Path(__file__).resolve().parent.parent/'standard-direct-group-home'/'qualify.py'
raw=src.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='bfbc8d7847ce610cc210970ed28bb088cc711f2b400fbbf79d492861b0034565'
t=raw.decode()
assert t.endswith('run(t,s)\n')
prefix=t[:-len('run(t,s)\n')].replace('ArgumentParser(add_help=False)','ArgumentParser(add_help=False,allow_abbrev=False)')
old="a,rest=p.parse_known_args();sys.argv[1:]=rest"
assert prefix.count(old)==1
prefix=prefix.replace(old,"p.add_argument('--wide',action='store_true');p.add_argument('--module-sha',required=True)\n"+old)
inject=r'''
assert a.poison_slot is None and len(a.home_mode)==1
assert __import__('re').fullmatch('[0-9a-f]{64}',a.module_sha)
gs(' int home_exact=flag("/home-exact"),home_shadow=flag("/home-shadow");',
   ' int wide=flag("/wide"),home_exact=flag("/home-exact"),home_shadow=flag("/home-shadow");')
gs('standard_direct_home_shadow=%d",!disabled,bounded,!primary,!primary,home_exact,home_shadow);',
    'standard_direct_home_shadow=%d standard_direct_wide=%d",!disabled,bounded,!primary,!primary,home_exact,home_shadow,wide);')
gs('expect_param("standard_direct_home_shadow",home_shadow);','expect_param("standard_direct_home_shadow",home_shadow);expect_param("standard_direct_wide",wide);')
gs(' printf("DIRECT_GROUP_HOME_MODE exact=', ' printf("DIRECT_GROUP_WIDE_MODE enabled=%d\\n",wide);\n printf("DIRECT_GROUP_HOME_MODE exact=')
gs('n=snprintf(modeopts,sizeof(modeopts),"%s%s%s",baseopt,home_exact?",standard_direct_group_home_exact":"",home_shadow?",standard_direct_group_home_shadow":"");',
    'n=snprintf(modeopts,sizeof(modeopts),"%s%s%s%s",baseopt,home_exact?",standard_direct_group_home_exact":"",home_shadow?",standard_direct_group_home_shadow":"",wide?",standard_direct_group_wide":"");')
gs('  reject(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,bounded?OPT:BOUND),EOPNOTSUPP,"mismatched bounded double opt-in");',
   '  char wrong[256];n=snprintf(wrong,sizeof(wrong),"%s%s%s%s",bounded?OPT:BOUND,home_exact?",standard_direct_group_home_exact":"",home_shadow?",standard_direct_group_home_shadow":"",wide?",standard_direct_group_wide":"");ck(n>0&&n<(int)sizeof(wrong),"wrong bounded opt");\n  reject(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,wrong),EOPNOTSUPP,"mismatched bounded double opt-in");')
gs('  char wrong[256];n=snprintf(wrong,sizeof(wrong),"%s%s",baseopt,home_exact?"":",standard_direct_group_home_exact");',
   '  n=snprintf(wrong,sizeof(wrong),"%s%s%s%s",baseopt,home_exact?"":",standard_direct_group_home_exact",home_shadow?",standard_direct_group_home_shadow":"",wide?",standard_direct_group_wide":"");')
gs('n=snprintf(wrong,sizeof(wrong),"%s%s%s",baseopt,home_exact?",standard_direct_group_home_exact":"",home_shadow?"":",standard_direct_group_home_shadow");',
   'n=snprintf(wrong,sizeof(wrong),"%s%s%s%s",baseopt,home_exact?",standard_direct_group_home_exact":"",home_shadow?"":",standard_direct_group_home_shadow",wide?",standard_direct_group_wide":"");')
gs('  reject(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,wrong),EOPNOTSUPP,"mismatched HOME diagnostic opt-in");',
   '  reject(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,wrong),EOPNOTSUPP,"mismatched HOME diagnostic opt-in");\n  n=snprintf(wrong,sizeof(wrong),"%s%s%s%s",baseopt,home_exact?",standard_direct_group_home_exact":"",home_shadow?",standard_direct_group_home_shadow":"",wide?"":",standard_direct_group_wide");ck(n>0&&n<(int)sizeof(wrong),"wrong wide opt");\n  reject(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,wrong),EOPNOTSUPP,"mismatched wide double opt-in");')
gs('static unsigned char data[33*B]', 'static unsigned char data[257*B]')
gs('reject(pwrite(f,data,33*B,0),EINVAL,"oversized request");',
   'reject(pwrite(f,data,(wide?257u:33u)*B,0),EINVAL,"oversized request");')
gs('"DIRECT_GROUP_HOME ","DIRECT_HOME_SCRATCH "', '"DIRECT_GROUP_HOME ","DIRECT_GROUP_WIDE ","DIRECT_HOME_SCRATCH "')
ts("ko=a.module.read_bytes();vs,rs=rg.payload();",f"ko=a.module.read_bytes();assert sha(ko)=='{a.module_sha}';vs,rs=rg.payload();")
ts("   for mode in a.mode:",f"   if {a.wide!r}:flags.append(('wide',0o100400,b'1',0,0))\n   for mode in a.mode:")
ts("    row=dict(density=density,mode=mode,arm=arm,home_mode=home_mode",f"    ws=F(log,'DIRECT_GROUP_WIDE_MODE');assert ws==dict(enabled={int(a.wide)}),ws\n    row=dict(wide={a.wide!r},wide_settings=ws,density=density,mode=mode,arm=arm,home_mode=home_mode")
ts("     row.update(summary=ss,group=g,bio=b,live=l,io=io,independent_native_groups=native_groups,home=hm,poison_slot=poison_slot)",f"""     wd=F(log,'DIRECT_GROUP_WIDE');assert wd['wide']=={int(a.wide)} and wd['cap_pages']=={256 if a.wide else 32} and wd['cross_word']==wd['high_parent']==0,wd
     peak=0 if mode=='open-only' else 32 if mode=='good' else 2 if mode=='partial' else 1
     assert wd['max_request']==peak and (0<wd['max_parent']<=peak if b['submitted'] else wd['max_parent']==0),wd
     row.update(wide_stats=wd,summary=ss,group=g,bio=b,live=l,io=io,independent_native_groups=native_groups,home=hm,poison_slot=poison_slot)""")
ts("     assert F(relog,'DIRECT_GROUP_HOME_MODE')==hs",f"     assert F(relog,'DIRECT_GROUP_WIDE_MODE')==ws\n     rw=F(relog,'DIRECT_GROUP_WIDE');assert rw.pop('wide')=={int(a.wide)} and rw.pop('cap_pages')=={256 if a.wide else 32} and all(v==0 for v in rw.values()),rw\n     assert F(relog,'DIRECT_GROUP_HOME_MODE')==hs")
ts("'DIRECT_GROUP_HOME_ROW '","'DIRECT_GROUP_WIDE_ORDINARY_ROW '")
ts("'DIRECT_GROUP_HOME_PASS'","'DIRECT_GROUP_WIDE_ORDINARY_PASS'")
run(t,s)
'''
exec(compile(prefix+inject,str(src),'exec'),{'__file__':str(src),'__name__':'__main__'})
