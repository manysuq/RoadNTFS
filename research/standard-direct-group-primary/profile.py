#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate post-drain metrics stage; never mix into ordinary timed results."""
import argparse,re,sys
from bench import s,t,run
p=argparse.ArgumentParser(add_help=False);p.add_argument('--metrics-module-sha',required=True);a,rest=p.parse_known_args();sys.argv[1:]=rest
assert re.fullmatch('[0-9a-f]{64}',a.metrics_module_sha)
def gs(x,y):
 global s
 assert s.count(x)==1,(x,s.count(x));s=s.replace(x,y)
def ts(x,y):
 global t
 assert t.count(x)==1,(x,t.count(x));t=t.replace(x,y)
ts("assert sha(ko)=='52eb13a610a35a757862383da4b17895308e2a81c50209cb79aaa3702f909f2a'",f"assert sha(ko)=='{a.metrics_module_sha}'")
gs('"DIRECT_GROUP ","DIRECT_G1_LIVE "','"DIRECT_GROUP ","DIRECT_G1_LIVE ","DIRECT_PRIMARY_CONTROL ","DIRECT_PRIMARY_CENSUS "')
ts('row.update(summary=s,group=g,bio=b,live=l,exact_whole_image=True,loaded_validation=settings)', '''cm=F(log,'DIRECT_PRIMARY_CENSUS');cp=F(log,'DIRECT_PRIMARY_CONTROL');assert cm['shadow']==cp['shadow']==int(not primary) and cm['grouped']==cp['grouped']==cm['log_batch']==1
       assert cm['calls']==cm['hits']==s['full'] and cm['full']==0 and cm['log_pages']==512 and cm['pages']==cm['hot']+cm['fallback'],cm
       assert cp['calls']==s['full']+g['bounded_home'] and cp['pages']*B==cp['bytes']==cp['calls']*38*B and cp['pages']==cp['hot']+cp['fallback'],cp
       row.update(summary=s,group=g,bio=b,live=l,exact_whole_image=True,loaded_validation=settings,control_metrics=cp,census_metrics=cm)''')
ts("'DIRECT_GROUP_PRIMARY_BENCH_ROW '","'DIRECT_GROUP_PRIMARY_PROFILE_ROW '")
ts("'DIRECT_GROUP_PRIMARY_BENCH_PASS'","'DIRECT_GROUP_PRIMARY_PROFILE_PASS'")
run(t,s)
