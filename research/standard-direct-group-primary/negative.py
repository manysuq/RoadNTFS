#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Private expected-copy errors with the actual exact primary-only path."""
import argparse,sys
from pathlib import Path
from qualify import s,t,run
p=argparse.ArgumentParser(add_help=False);p.add_argument('--kind',required=True,choices=['control','census']);a,rest=p.parse_known_args();sys.argv[1:]=rest
assert '--mode' not in rest;sys.argv.extend(['--mode','poison'])
def gs(x,y):
 global s
 assert s.count(x)==1,(x,s.count(x));s=s.replace(x,y)
def ts(x,y):
 global t
 assert t.count(x)==1,(x,t.count(x));t=t.replace(x,y)
ts("product(a.arm,(False,True))","product(a.arm,(True,))")
gs('"DIRECT_G1_FAIL ","I/O error"','"DIRECT_G1_FAIL ","I/O error","DIRECT_PRIMARY_CONTROL ","DIRECT_PRIMARY_CENSUS ","DIRECT_PRIMARY_'+a.kind.upper()+'_SCRATCH "')
old='''  accept(f,1200,1,0x39);memset(data,0x6a,B);struct io a=used();
  reject(pwrite(f,data,B,1500*B),EUCLEAN,"scratch live FILE identity mismatch");check_nowrites(a,"scratch zero lower submit");terminal(f);'''
want='if mode==\'poison\':return (1,0,1,0,1,1,1,1,1,1,1,0,0,0,1,2,3,2,2,0,0,1,1,0,0,0,0,0,0,0)'
if a.kind=='control':
 gs(old,'''  accept(f,1200,1,0x39);memset(data,0x6a,B);struct io a=used();
  reject(pwrite(f,data,B,1500*B),EUCLEAN,"scratch primary control byte mismatch");check_nowrites(a,"scratch zero lower submit");terminal(f);''')
 ts(want,"if mode=='poison':return (1,0,1,0,1,1,1,1,1,1,1,0,0,0,1,1,2,2,2,0,0,1,1,0,0,0,0,0,0,0)")
else:
 gs(old,'''  accept(f,1200,1,0x39);accept(f,1500,1,0x6a);struct io a=used();
  reject(fsync(f),EUCLEAN,"scratch primary census byte mismatch/no-hit");check_nowrites(a,"scratch zero lower flush");terminal(f);''')
 ts(want,"if mode=='poison':return (2,0,1,0,2,2,2,2,2,2,2,0,0,0,1,3,4,4,4,0,0,2,2,0,0,0,0,0,0,0)")
 ts("if mode=='poison':changed={1200:0x39}","if mode=='poison':changed={1200:0x39,1500:0x6a}")
ts("(la,ls,lp,int(mode=='poison'),int(mode=='poison'))","(la,ls,lp,0,0)")
key='DIRECT_PRIMARY_'+a.kind.upper()+'_SCRATCH'
control='1' if a.kind=='control' else '0';census='0' if a.kind=='control' else '1'
ts("if mode=='partial':assert F(log,'DIRECT_GROUP_PARTIAL')",f"if mode=='poison':\n      assert F(log,'{key}')==dict(rc=0)\n      cp=F(log,'DIRECT_PRIMARY_CONTROL');cm=F(log,'DIRECT_PRIMARY_CENSUS')\n      assert cp['shadow']==cm['shadow']==0 and cp['grouped']==cm['grouped']==cm['log_batch']==1\n      assert cp['calls']==full+bounded_home+1 and cp['bytes']==(cp['calls']-{control})*38*B and cp['pages']==cp['calls']*38,cp\n      assert cm['calls']==full+{census} and cm['hits']==full and cm['full']=={census} and cm['log_pages']==512,cm\n      row.update(control_metrics=cp,census_metrics=cm,scratch_primary_kind='{a.kind}')\n     if mode=='partial':assert F(log,'DIRECT_GROUP_PARTIAL')")
ts("'DIRECT_GROUP_PRIMARY_ROW '","'DIRECT_GROUP_PRIMARY_NEGATIVE_ROW '")
ts("'DIRECT_GROUP_PRIMARY_PASS'","'DIRECT_GROUP_PRIMARY_NEGATIVE_PASS'")
run(t,s)
