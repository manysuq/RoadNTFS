#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Previously qualified post-actual-flush expected-copy negative paired
between exact primary and duplicated scalar diagnostics, same seed."""
import sys
from qualify import s,t,run
assert '--mode' not in sys.argv;sys.argv.extend(['--mode','poison'])
def gs(x,y):
 global s
 assert s.count(x)==1,(x,s.count(x));s=s.replace(x,y)
def ts(x,y):
 global t
 assert t.count(x)==1,(x,t.count(x));t=t.replace(x,y)
old='''  accept(f,1200,1,0x39);memset(data,0x6a,B);struct io a=used();
  reject(pwrite(f,data,B,1500*B),EUCLEAN,"scratch live FILE identity mismatch");check_nowrites(a,"scratch zero lower submit");terminal(f);'''
gs(old,'''  accept(f,1200,1,0x39);fence(f,0);
  accept(f,64,1,0x9d);accept(f,1500,1,0x6a);struct io a=used();
  reject(fsync(f),EUCLEAN,"scratch post-fence expected mismatch");struct io b=used();
  ck(b.wr==a.wr&&b.fl-a.fl==1,"actual second successful flush despite postproof refusal");
  terminal(f);''')
gs('"DIRECT_G1_FAIL ","I/O error"','"DIRECT_G1_FAIL ","I/O error","DIRECT_GROUP_FENCE_SCRATCH "')
ts("if mode=='poison':return (1,0,1,0,1,1,1,1,1,1,1,0,0,0,1,2,3,2,2,0,0,1,1,0,0,0,0,0,0,0)","if mode=='poison':return (3,1,2,1,2,3,2,2,2,2,2,2,1,0,6,4,10,10,10,3,4,3,3,0,0,0,2,2,0,0)")
ts("if mode=='poison':changed={1200:0x39}","if mode=='poison':changed={1200:0x39,64:0x9d,1500:0x6a}")
ts("(la,ls,lp,int(mode=='poison'),int(mode=='poison'))","(la,ls,lp,0,0)")
ts("if mode=='partial':assert F(log,'DIRECT_GROUP_PARTIAL')", "if mode=='poison':assert F(log,'DIRECT_GROUP_FENCE_SCRATCH')==dict(page=1500,serial=2)\n     if mode=='partial':assert F(log,'DIRECT_GROUP_PARTIAL')")
ts("'DIRECT_GROUP_PRIMARY_ROW '","'DIRECT_GROUP_PRIMARY_FENCE_NEGATIVE_ROW '")
ts("'DIRECT_GROUP_PRIMARY_PASS'","'DIRECT_GROUP_PRIMARY_FENCE_NEGATIVE_PASS'")
run(t,s)
