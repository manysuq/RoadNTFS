#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual repeated DATA/flush failure/coherence after successful parallel admission."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-parallel-read';p=P/'full.py';raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='8b1a626f7ff46e8fda7fcef3e67581ad7a218b78a16ea80efc0cf5da5dd5ae42'
g=(P/'full_guest.c').read_bytes();assert hashlib.sha256(g).hexdigest()=='78ad3bbcd695a26b74cac0989a1550abc2d6d92087342ed1d6e910eed64ad854'
assert (H/'full_guest.c').read_bytes()==g.replace(b'standard_parallel_single_read=1"',b'standard_parallel_single_read=1 standard_mount_parallel=1 standard_upcase_wave=1 standard_initial_control_wave=1"').replace(b'"STANDARD_PARALLEL_READ ",',b'"MOUNT_INITIAL_CONTROL ","MOUNT_UPCASE_WAVE ","STANDARD_MOUNT_PARALLEL ","STANDARD_PARALLEL_READ ",')
t=raw.decode()
a='b\'standard_fixed_data_wide=1 standard_parallel_single_read=1"\'';b='b\'standard_fixed_data_wide=1 standard_parallel_single_read=1 standard_mount_parallel=1 standard_upcase_wave=1 standard_initial_control_wave=1"\''
assert t.count(a)==1;t=t.replace(a,b)
a='b\'"STANDARD_PARALLEL_READ ","STANDARD_WIDE_WINDOW ",\'';b='b\'"MOUNT_INITIAL_CONTROL ","MOUNT_UPCASE_WAVE ","STANDARD_MOUNT_PARALLEL ","STANDARD_PARALLEL_READ ","STANDARD_WIDE_WINDOW ",\''
assert t.count(a)==1;t=t.replace(a,b)
extra=r'''
for a,b in [
 ("        q=orig.fields(log,'STANDARD_LARGE_FOLIO');", """        ic=orig.fields(log,'MOUNT_INITIAL_CONTROL');assert ic==dict(rc=0,selected=1,fallback=0,planned=38,requested=38,waited=38,copied=38,validated=38,bad=0,shadow_bytes=0),ic
        up=orig.fields(log,'MOUNT_UPCASE_WAVE');assert up==dict(rc=0,selected=1,fallback=0,planned=32,refs=32,requested=32,waited=32,copied=32,shadow_bytes=0),up
        mp=orig.fields(log,'STANDARD_MOUNT_PARALLEL')
        assert mp['queued']==mp['joined']==mp['census_valid']==1 and mp['fallback']==mp['rc']==mp['log_rc']==mp['primary_rc']==mp['observed_error']==0 and mp['log_pages']==512 and mp['log_batches']==16,mp
        q=orig.fields(log,'STANDARD_LARGE_FOLIO');"""),
 ("          assert orig.fields(vl,'STANDARD_WIDE_WINDOW')", """          icv=orig.fields(vl,'MOUNT_INITIAL_CONTROL');assert icv==dict(rc=0,selected=1,fallback=0,planned=38,requested=38,waited=38,copied=38,validated=38,bad=0,shadow_bytes=0),icv
          upv=orig.fields(vl,'MOUNT_UPCASE_WAVE');assert upv==dict(rc=0,selected=1,fallback=0,planned=32,refs=32,requested=32,waited=32,copied=32,shadow_bytes=0),upv
          mpv=orig.fields(vl,'STANDARD_MOUNT_PARALLEL')
          assert mpv['queued']==mpv['joined']==mpv['census_valid']==1 and mpv['fallback']==mpv['rc']==mpv['log_rc']==mpv['primary_rc']==mpv['observed_error']==0 and mpv['log_pages']==512 and mpv['log_batches']==16,mpv
          assert orig.fields(vl,'STANDARD_WIDE_WINDOW')"""),
 ("errors=result,parallel=pr,wide=wide,summary=ss,","errors=result,parallel=pr,initial_control=ic,upcase=up,mount_parallel=mp,wide=wide,summary=ss,"),
 ('PARALLEL_DATA_ROW','INITIAL_CONTROL_DATA_ROW'),('PARALLEL_DATA_PASS','INITIAL_CONTROL_DATA_PASS')]:
    assert t.count(a)==1,(a,t.count(a));t=t.replace(a,b)
'''
anchor="exec(compile(t,str(p),'exec'),globals())";assert t.count(anchor)==1
exec(compile(t.replace(anchor,extra+'\n'+anchor),str(p),'exec'),globals())
