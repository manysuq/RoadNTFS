#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual live current native FILE shadow, exact V5 g1 qualification and oracle."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent;P=H.parent/'standard-direct-g1';p=P/'test.py';g=P/'guest.c'
raw=p.read_bytes();guest=g.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='1fa8e256589cfd9c948cfbe47d56430d13968c7f5e8d119b2c92f91d58ae45c0'
assert hashlib.sha256(guest).hexdigest()=='a2b3df400515be823dcdcb7be19986530e7ce7bddda93fd3e592f4a03abaa98a'
s=guest.decode();old='"DIRECT_G1_SUMMARY ","DIRECT_G1_BIO "';assert s.count(old)==1;s=s.replace(old,old+',"DIRECT_G1_LIVE "')
t=raw.decode()
def sub(a,b):
 global t
 assert t.count(a)==1,(a[:120],t.count(a));t=t.replace(a,b)
sub("z=Path(tmp);native=sm.stock_init(z);exe=z/'pid1'", "z=Path(tmp);native=sm.stock_init(z);exe=z/'pid1';src=z/'live_guest.c';src.write_text(guest_src)")
sub("str(H/'guest.c')","str(src)")
sub("records=sm.native_records(seed,f['ids']);runs=records[0][0];","""records=sm.native_records(seed,f['ids']);runs=records[0][0]
  mft_at=nt.get(seed,48,'Q')*B;mr=nt.rec_decode(seed[mft_at:mft_at+1024],512);mft_runs=nt.data(mr)[3]
  native_groups=len({nt.mapstart(mft_runs,(ino//4)*B,B,B)for ino in f['ids'][:2]});assert native_groups in (1,2)
  """)
# This scratch case is distinct from the previous parent-BIO-expected
# mismatch: current private FILE copy identity fails before device lease.
sub("b['rejected']==b['protocol']==int(mode=='poison')","b['rejected']==b['protocol']==0")
sub("row.update(summary=s,bio=b,io=io)","""row.update(summary=s,bio=b,io=io)
    live=F(log,'DIRECT_G1_LIVE')
    want=dict(good=(8,8,132),**{'open-only':(0,0,0),'write-fault':(6,6,6),'flush-fault':(7,7,7),'partial':(2,2,4),'openers':(1,1,1),'poison':(5,4,4)})[mode]
    assert (live['attempts'],live['success'],live['pages'])==want and live['fail']==live['poison']==int(mode=='poison'),live
    assert live['reads']==live['attempts']*native_groups and live['bytes']==live['reads']*B,live
    assert live['ns']>=live['capture_ns']+live['decode_ns']+live['compare_ns'],live
    if mode=='poison':assert s['full']==5 and s['cache_pre']==s['cache_post']==1 and b['submitted']==b['callbacks']==b['post']==1,(s,b)
    row.update(live=live,independent_native_groups=native_groups)""")
sub("row['fresh_direct_no_write_admission']=True","""assert all(v==0 for v in F(relog,'DIRECT_G1_LIVE').values())
    row['fresh_direct_no_write_admission']=True""")
sub("'DIRECT_G1_ROW '","'DIRECT_G1_LIVE_ROW '")
sub("'DIRECT_G1_PASS'","'DIRECT_G1_LIVE_PASS'")
exec(compile(t,str(p),'exec'),{'__file__':str(p),'__name__':__name__,'guest_src':s})
