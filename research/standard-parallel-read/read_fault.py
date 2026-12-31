#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual ordinary demanded read EIO with normal uninstrumented parallel lease."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-large-single-read';p=P/'fault.py';g=P/'fault_guest.c';raw=p.read_bytes();guest=g.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='2aeda45f4661871ce9fce56f02c0bcb86297d035683d2dd25920a87c3ff251ea'
assert hashlib.sha256(guest).hexdigest()=='f07a8f0cf83d261392aaf1bd42f77a03af8178f50a5e08435a0c1c2281c4ef2b'
assert (H/'fault_guest.c').read_bytes()==guest.replace(b'standard_large_single_read=2"',b'standard_large_single_read=2 standard_parallel_single_read=1"').replace(b'"STANDARD_LARGE_SINGLE_READ ",',b'"STANDARD_PARALLEL_READ ","STANDARD_LARGE_SINGLE_READ ",')
t=raw.decode()
for a,b in [
 ('sm,rg,nt,B=orig.sm,orig.rg,orig.nt,orig.B','sm,rg,nt,B=orig.sm,orig.rg,orig.nt,orig.B\nimport sys\nsys.path.insert(0,str(H.parent/\'standard-large-folio-chunks\'))\nfrom chunk_native_console import attach as attach_native_console\nattach_native_console(rg.base)'),
 ("        direct=orig.fields(log,'STANDARD_DIRECT_SUMMARY')", "        pr=orig.fields(log,'STANDARD_PARALLEL_READ');assert pr['leases']==pr['released']==one['requested'] and pr['submits']==pr['completed']==2 and pr['inflight']==pr['active']==0 and pr['peak']==1,pr\n        direct=orig.fields(log,'STANDARD_DIRECT_SUMMARY')"),
 ('grouped=g,single=one,direct=direct,','grouped=g,single=one,parallel=pr,direct=direct,'),('LARGE_SINGLE_FAULT_ROW','PARALLEL_READ_EIO_ROW'),('LARGE_SINGLE_FAULT_PASS','PARALLEL_READ_EIO_PASS')]:
    assert t.count(a)==1,(a,t.count(a));t=t.replace(a,b)
exec(compile(t,str(p),'exec'),globals())
