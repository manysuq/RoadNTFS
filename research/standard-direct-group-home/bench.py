#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""After HOME qualification: scalar HOME vs exact HOME vs stock same cadence.
Both Road arms retain bounded group and primary-only original control/census."""
import argparse,re,sys,importlib.util
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-direct-group-primary'/'bench.py'
sp=importlib.util.spec_from_file_location('primary_bench_base',P);base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
s,t,run=base.s,base.t,base.run
p=argparse.ArgumentParser(add_help=False);p.add_argument('--home-module-sha',required=True);p.add_argument('--diagnostic-shadow',action='store_true');a,rest=p.parse_known_args();sys.argv[1:]=rest
assert re.fullmatch('[0-9a-f]{64}',a.home_module_sha)
def gs(x,y):
 global s
 assert s.count(x)==1,(x,s.count(x));s=s.replace(x,y)
def ts(x,y):
 global t
 assert t.count(x)==1,(x,t.count(x));t=t.replace(x,y)
gs('primary=access("/exact-primary",F_OK)==0;', 'primary=access("/exact-primary",F_OK)==0,home_exact=access("/home-exact",F_OK)==0,home_shadow=access("/home-shadow",F_OK)==0;')
gs('module("/rust_ntfs.ko","standard_data_only=1 standard_direct_group=1 standard_direct_group_bounded=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 standard_grouped=1 standard_validation_shadow=0 standard_control_grouped=1 standard_control_shadow=0 standard_log_batch=1");','''char ho[512];int hn=snprintf(ho,sizeof(ho),"standard_data_only=1 standard_direct_group=1 standard_direct_group_bounded=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 standard_grouped=1 standard_validation_shadow=0 standard_control_grouped=1 standard_control_shadow=0 standard_log_batch=1 standard_direct_home_exact=%d standard_direct_home_shadow=%d",home_exact,home_shadow);
  ck(hn>0&&hn<(int)sizeof(ho),"HOME module flags");module("/rust_ntfs.ko",ho);''')
gs('expect_param("standard_control_shadow",!primary);','expect_param("standard_control_shadow",!primary);expect_param("standard_direct_home_exact",home_exact);expect_param("standard_direct_home_shadow",home_shadow);')
gs('  printf("DIRECT_GROUP_PRIMARY primary=', '  printf("DIRECT_GROUP_HOME_MODE exact=%d shadow=%d\\n",home_exact,home_shadow);\n  printf("DIRECT_GROUP_PRIMARY primary=')
gs(' const char*opt=stock?"iocharset=utf8":bounded?"standard_data_only,standard_direct_group_no_raw_metadata_writers,standard_direct_group_bounded":"standard_data_only,standard_direct_group_no_raw_metadata_writers";',''' char mountopts[256];int hn=snprintf(mountopts,sizeof(mountopts),"%s%s%s",bounded?"standard_data_only,standard_direct_group_no_raw_metadata_writers,standard_direct_group_bounded":"standard_data_only,standard_direct_group_no_raw_metadata_writers",home_exact?",standard_direct_group_home_exact":"",home_shadow?",standard_direct_group_home_shadow":"");ck(hn>0&&hn<(int)sizeof(mountopts),"HOME mount flags");
 const char*opt=stock?"iocharset=utf8":mountopts;''')
gs('"DIRECT_GROUP ","DIRECT_G1_LIVE "','"DIRECT_GROUP ","DIRECT_G1_LIVE ","DIRECT_GROUP_HOME "')
ts("assert sha(ko)=='52eb13a610a35a757862383da4b17895308e2a81c50209cb79aaa3702f909f2a'",f"assert sha(ko)=='{a.home_module_sha}'")
ts("order=['road-bounded','road-primary','ntfs3-direct']","order=['road-home-scalar','road-home-exact','ntfs3-direct']")
ts("if mode in ('road-bounded','road-primary'):entries.append(('bounded',0o100400,b'1',0,0))","if mode in ('road-home-scalar','road-home-exact'):entries.extend([('bounded',0o100400,b'1',0,0),('exact-primary',0o100400,b'1',0,0)])")
ts("if mode=='road-primary':entries.append(('exact-primary',0o100400,b'1',0,0))",f"if mode=='road-home-exact':\n       entries.append(('home-exact',0o100400,b'1',0,0))\n       if {a.diagnostic_shadow!r}:entries.append(('home-shadow',0o100400,b'1',0,0))")
ts("bounded=mode in ('road-bounded','road-primary')","bounded=mode in ('road-home-scalar','road-home-exact')")
ts("primary=mode=='road-primary';settings=", "primary=True;settings=")
ts("row.update(summary=s,group=g,bio=b,live=l,exact_whole_image=True,loaded_validation=settings)",f'''hm=F(log,'DIRECT_GROUP_HOME');home_exact=mode=='road-home-exact';home_shadow=home_exact and {a.diagnostic_shadow!r}
       hs=F(log,'DIRECT_GROUP_HOME_MODE');assert hs==dict(exact=int(home_exact),shadow=int(home_shadow)),hs
       passes=s['full']+g['bounded_home'];assert hm['exact']==int(home_exact) and hm['shadow']==int(home_shadow) and hm['calls']==hm['success']==passes and hm['poison']==0 and hm['shadow_calls']==(passes if home_shadow else 0),hm
       if home_exact:assert (hm['blocks'],hm['bytes'],hm['hits'])==(passes*(4+native_groups),passes*(512+(3+native_groups)*B),passes*(4+native_groups)),hm
       else:assert all(hm[x]==0 for x in ('blocks','bytes','hits')),hm
       row.update(summary=s,group=g,bio=b,live=l,exact_whole_image=True,loaded_validation=settings,home=hm,home_settings=hs)''')
ts("'DIRECT_GROUP_PRIMARY_BENCH_ROW '","'DIRECT_GROUP_HOME_BENCH_ROW '")
ts("'DIRECT_GROUP_PRIMARY_BENCH_PASS'","'DIRECT_GROUP_HOME_BENCH_PASS'")
run(t,s)
