#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate instrumented V5 run, same user entry point and raw/native oracle."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent;P=H.parent/'standard-direct-g1';p=P/'bench.py';g=P/'bench_guest.c'
raw=p.read_bytes();guest=g.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='fe144888616c9fd2aa70d869268ecb9a6bf3123ad8df3970a9eb27e0b70dd19d'
assert hashlib.sha256(guest).hexdigest()=='91d808cd9a21dbaefa8089386d00e7332a4a97a3c61d82bcecce16e61a97c87a'
s=guest.decode();old='"DIRECT_G1_SUMMARY ","DIRECT_G1_BIO "';assert s.count(old)==1;s=s.replace(old,old+',"DIRECT_G1_PHASE "')
t=raw.decode()
def sub(a,b):
 global t
 assert t.count(a)==1,(a[:120],t.count(a));t=t.replace(a,b)
sub("'22893957b9783711bce51dc78c0d0d33abc6cb81f3bd23fa8fba2f05ae84f29b'","'d0c6869d09d6849e86241c2be2c320e0095aee323733d530ec8b02f346faf45d'")
sub("(H/'bench_guest.c').read_text()",'guest_src')
sub("order=['road-direct-g1','ntfs3-direct'];rot=(trial+(density=='dense')+rand)%2;order=order[rot:]+order[:rot]","order=['road-direct-g1']")
sub("row.update(summary=s,bio=b,exact_whole_image=True)", """row.update(summary=s,bio=b,exact_whole_image=True)
      ph=F(log,'DIRECT_G1_PHASE')
      assert ph['census_calls']==ph['census_hits']==ph['control_calls']==ph['map_calls']==4*calls and ph['census_full']==0,ph
      assert ph['iomap_calls']==ph['hook_calls']==ph['flush_calls']==calls and ph['dev_pre_calls']==ph['dev_post_calls']==2*calls,ph
      assert ph['full_ns']>=ph['home_ns']+ph['census_ns']+ph['control_ns'],ph
      accounted=sum(ph[key]for key in ('full_ns','map_ns','iomap_ns','hook_ns','flush_ns','dev_pre_ns','dev_post_ns'))
      assert accounted<=io['work_ns']*1.01,ph
      row['phase']=ph;row['accounted_ns']=accounted;row['unattributed_wall_ns']=io['work_ns']-accounted""")
sub("'DIRECT_G1_BENCH_ROW '","'DIRECT_G1_PHASE_ROW '")
sub("'DIRECT_G1_BENCH_PASS'","'DIRECT_G1_PHASE_PASS'")
exec(compile(t,str(p),'exec'),{'__file__':str(p),'__name__':__name__,'guest_src':s})
