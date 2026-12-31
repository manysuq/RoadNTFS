#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual 4096-view DATA write/flush EIO, native raw-reader fallback, parallel gate."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-wide-data-window'
p=P/'full.py';raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()=='2c50588f0fdd06b1992eb8c97bece289ffa4d7145afd62fd49bbb1bb6a1c0ee2'
g=(P/'full_guest.c').read_bytes();assert hashlib.sha256(g).hexdigest()=='5d3a29daef9dc5ef9b7e3f593e6ceeb01e847b7c6908b14428dee8512117ca66'
assert (H/'full_guest.c').read_bytes()==g.replace(b'standard_fixed_data_wide=1"',b'standard_fixed_data_wide=1 standard_parallel_single_read=1"').replace(b'"STANDARD_WIDE_WINDOW ",',b'"STANDARD_PARALLEL_READ ","STANDARD_WIDE_WINDOW ",')
t=raw.decode()
for a,b in [
 ("        ss=orig.fields(log,'STANDARD_SUMMARY');", """        pr=orig.fields(log,'STANDARD_PARALLEL_READ')
        assert pr['leases']==pr['released'] and pr['submits']==pr['completed'] and pr['inflight']==pr['active']==0,pr
        assert pr['writer_checks']==sum(pr[k+'_entries']for k in ('admit','publish','fsync','close')) and pr['publish_entries']==1+int(qualified),pr
        ss=orig.fields(log,'STANDARD_SUMMARY');"""),
 ("          assert orig.fields(vl,'STANDARD_WIDE_WINDOW')", """          pv=orig.fields(vl,'STANDARD_PARALLEL_READ');assert pv['leases']==pv['released']==pv['submits']==pv['completed']==pv['inflight']==pv['active']==pv['peak']==pv['publish_entries']==0,pv
          assert orig.fields(vl,'STANDARD_WIDE_WINDOW')"""),
 ('errors=result,wide=wide,summary=ss,','errors=result,parallel=pr,wide=wide,summary=ss,'),
 ('WIDE_DATA_FULL_ROW','PARALLEL_DATA_ROW'),('WIDE_DATA_FULL_PASS','PARALLEL_DATA_PASS')]:
    assert t.count(a)==1,(a,t.count(a));t=t.replace(a,b)
exec(compile(t,str(p),'exec'),globals())
