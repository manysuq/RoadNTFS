#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual repeated DATA/flush failure/coherence on measurement-only module."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-parallel-read';p=P/'full.py';raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='8b1a626f7ff46e8fda7fcef3e67581ad7a218b78a16ea80efc0cf5da5dd5ae42'
g=(P/'full_guest.c').read_bytes();assert hashlib.sha256(g).hexdigest()=='78ad3bbcd695a26b74cac0989a1550abc2d6d92087342ed1d6e910eed64ad854'
assert (H/'full_guest.c').read_bytes()==g.replace(b'standard_parallel_single_read=1"',b'standard_parallel_single_read=1 standard_large_write_phase=1"').replace(b'"STANDARD_PARALLEL_READ ",',b'"STANDARD_LARGE_WRITE_PHASE ","STANDARD_PARALLEL_READ ",')
t=raw.decode()
# Extend the existing exact guest construction (base stage fixture) and
# original oracle, never modify guest/source to make the check pass.
a='b\'standard_fixed_data_wide=1 standard_parallel_single_read=1"\'';b='b\'standard_fixed_data_wide=1 standard_parallel_single_read=1 standard_large_write_phase=1"\''
assert t.count(a)==1;t=t.replace(a,b)
a='b\'"STANDARD_PARALLEL_READ ","STANDARD_WIDE_WINDOW ",\'';b='b\'"STANDARD_LARGE_WRITE_PHASE ","STANDARD_PARALLEL_READ ","STANDARD_WIDE_WINDOW ",\''
assert t.count(a)==1;t=t.replace(a,b)
extra=r'''
for a,b in [
 ("        q=orig.fields(log,'STANDARD_LARGE_FOLIO');", """        lp=orig.fields(log,'STANDARD_LARGE_WRITE_PHASE')
        want=4096+16*int(qualified)
        assert lp['admit']==lp['generic']==128+int(qualified) and lp['accepted']==lp['end_accepted']==want*B and lp['admit_fail']==int(not success),lp
        assert lp['begin_fail']==lp['end_fail']==lp['bfill']==lp['short']==0,lp
        assert lp['begin']==lp['end']==lp['dirty']==lp['grab']==lp['wait'] and lp['marker']==lp['full'] and lp['cached']+lp['marker']==lp['begin'] and lp['dirty_pages']==want,lp
        q=orig.fields(log,'STANDARD_LARGE_FOLIO');"""),
 ("          assert orig.fields(vl,'STANDARD_WIDE_WINDOW')", """          pv=orig.fields(vl,'STANDARD_LARGE_WRITE_PHASE');assert not any(pv.values()),pv
          assert orig.fields(vl,'STANDARD_WIDE_WINDOW')"""),
 ("errors=result,parallel=pr,wide=wide,summary=ss,","errors=result,parallel=pr,write_phase=lp,wide=wide,summary=ss,"),
 ('PARALLEL_DATA_ROW','LARGE_PHASE_DATA_ROW'),('PARALLEL_DATA_PASS','LARGE_PHASE_DATA_PASS')]:
    assert t.count(a)==1,(a,t.count(a));t=t.replace(a,b)
'''
anchor="exec(compile(t,str(p),'exec'),globals())";assert t.count(anchor)==1
exec(compile(t.replace(anchor,extra+'\n'+anchor),str(p),'exec'),globals())
