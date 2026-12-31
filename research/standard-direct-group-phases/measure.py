#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary matched diagnostic rows, independent exact raw/native oracle,
only new inclusive non-overlapping call-site clocks. No timing promotion."""
import argparse,re,sys
from pathlib import Path
H=Path(__file__).resolve().parent
sys.path.insert(0,str(H.parent/'standard-direct-group-primary'))
from bench import s,t,run
p=argparse.ArgumentParser(add_help=False);p.add_argument('--phase-module-sha',required=True);a,rest=p.parse_known_args();sys.argv[1:]=rest
assert re.fullmatch('[0-9a-f]{64}',a.phase_module_sha)
def gs(x,y):
 global s
 assert s.count(x)==1,(x,s.count(x));s=s.replace(x,y)
def ts(x,y):
 global t
 assert t.count(x)==1,(x,t.count(x));t=t.replace(x,y)
ts("assert sha(ko)=='52eb13a610a35a757862383da4b17895308e2a81c50209cb79aaa3702f909f2a'",f"assert sha(ko)=='{a.phase_module_sha}'")
gs('"DIRECT_GROUP ","DIRECT_G1_LIVE "','"DIRECT_GROUP ","DIRECT_G1_LIVE ","DIRECT_PRIMARY_CONTROL ","DIRECT_PRIMARY_CENSUS ","DIRECT_GROUP_REQ_PHASE ","DIRECT_GROUP_FENCE_PHASE "')
ts('row.update(summary=s,group=g,bio=b,live=l,exact_whole_image=True,loaded_validation=settings)', '''cm=F(log,'DIRECT_PRIMARY_CENSUS');cp=F(log,'DIRECT_PRIMARY_CONTROL');assert cm['shadow']==cp['shadow']==int(not primary) and cm['grouped']==cp['grouped']==cm['log_batch']==1
       assert cm['calls']==cm['hits']==s['full'] and cm['full']==0 and cm['log_pages']==512 and cm['pages']==cm['hot']+cm['fallback'],cm
       assert cp['calls']==s['full']+g['bounded_home'] and cp['pages']*B==cp['bytes']==cp['calls']*38*B and cp['pages']==cp['hot']+cp['fallback'],cp
       req=F(log,'DIRECT_GROUP_REQ_PHASE');fence=F(log,'DIRECT_GROUP_FENCE_PHASE')
       rf=('preproof','prelive','hold','iomap','hook','cache','drop','postproof','postlive')
       ff=('prefull','premap','hold','precache','flush','postcache','drop','postfull','postmap')
       assert set(req)=={x+y for x in rf for y in ('_ns','_calls')} and set(fence)=={x+y for x in ff for y in ('_ns','_calls')}
       assert all(req[x+'_calls']==calls and req[x+'_ns']>0 for x in rf),req
       assert all(fence[x+'_calls']==groups and fence[x+'_ns']>0 for x in ff),fence
       request_sum=sum(req[x+'_ns'] for x in rf);fence_sum=sum(fence[x+'_ns'] for x in ff)
       assert request_sum<=io['pwrite_ns'] and fence_sum<=io['fsync_ns'],(request_sum,fence_sum,io)
       proof=req['preproof_ns']+req['postproof_ns']+fence['prefull_ns']+fence['postfull_ns']
       assert cp['ns']+cm['ns']<=proof,(cp,cm,proof)
       maps=req['prelive_ns']+req['postlive_ns']+fence['premap_ns']+fence['postmap_ns']
       assert l['ns']<=maps,(l,maps)
       row.update(summary=s,group=g,bio=b,live=l,exact_whole_image=True,loaded_validation=settings,control_metrics=cp,census_metrics=cm,request_phase=req,fence_phase=fence,phase_residual=dict(pwrite_ns=io['pwrite_ns']-request_sum,fsync_ns=io['fsync_ns']-fence_sum,proof_other_ns=proof-cp['ns']-cm['ns'],map_other_ns=maps-l['ns']))''')
ts("'DIRECT_GROUP_PRIMARY_BENCH_ROW '","'DIRECT_GROUP_PHASE_ROW '")
ts("'DIRECT_GROUP_PRIMARY_BENCH_PASS'","'DIRECT_GROUP_PHASE_PASS'")
run(t,s)
