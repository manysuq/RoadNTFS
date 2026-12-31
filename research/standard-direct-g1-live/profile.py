#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Live native shadow repeated-request diagnostic, exact g1 untouched."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent;P=H.parent/'standard-direct-g1';p=P/'bench.py';g=P/'bench_guest.c'
raw=p.read_bytes();guest=g.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='fe144888616c9fd2aa70d869268ecb9a6bf3123ad8df3970a9eb27e0b70dd19d'
assert hashlib.sha256(guest).hexdigest()=='91d808cd9a21dbaefa8089386d00e7332a4a97a3c61d82bcecce16e61a97c87a'
s=guest.decode();old='"DIRECT_G1_SUMMARY ","DIRECT_G1_BIO "';assert s.count(old)==1;s=s.replace(old,old+',"DIRECT_G1_LIVE "')
t=raw.decode()
def sub(a,b):
 global t
 assert t.count(a)==1,(a[:120],t.count(a));t=t.replace(a,b)
sub("'22893957b9783711bce51dc78c0d0d33abc6cb81f3bd23fa8fba2f05ae84f29b'","'f12d2b4da40f8fbb200d06e00e375e6e8203c5758be32c49cf6c3280c410098b'")
sub("(H/'bench_guest.c').read_text()",'guest_src')
sub("order=['road-direct-g1','ntfs3-direct'];rot=(trial+(density=='dense')+rand)%2;order=order[rot:]+order[:rot]","order=['road-direct-g1']")
sub("records=sm.native_records(seed,f['ids']);runs=records[0][0];","""records=sm.native_records(seed,f['ids']);runs=records[0][0]
  mft_at=nt.get(seed,48,'Q')*B;mr=nt.rec_decode(seed[mft_at:mft_at+1024],512);mft_runs=nt.data(mr)[3]
  native_groups=len({nt.mapstart(mft_runs,(ino//4)*B,B,B)for ino in f['ids'][:2]});assert native_groups in (1,2)
  """)
sub("row.update(summary=s,bio=b,exact_whole_image=True)", """row.update(summary=s,bio=b,exact_whole_image=True)
      live=F(log,'DIRECT_G1_LIVE')
      assert live['attempts']==live['success']==4*calls and live['fail']==live['poison']==0 and live['pages']==4*calls*width//B,live
      assert live['reads']==live['attempts']*native_groups and live['bytes']==live['reads']*B,live
      assert live['ns']>=live['capture_ns']+live['decode_ns']+live['compare_ns'],live
      row['live']=live;row['independent_native_groups']=native_groups""")
sub("'DIRECT_G1_BENCH_ROW '","'DIRECT_G1_LIVE_PROFILE_ROW '")
sub("'DIRECT_G1_BENCH_PASS'","'DIRECT_G1_LIVE_PROFILE_PASS'")
exec(compile(t,str(p),'exec'),{'__file__':str(p),'__name__':__name__,'guest_src':s})
