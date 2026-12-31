#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual repeated demanded read EIO after joined parallel admission."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-parallel-read';p=P/'read_fault.py';raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='1c2933d0df06c3b813079034e941ed16c8673a6037e0d5b4c0d83ab30af83940'
g=(P/'fault_guest.c').read_bytes();assert hashlib.sha256(g).hexdigest()=='a1b30c350b561adc1a082ea1db3dc8b9a20d048999a7aadbb02f254cc4357276'
assert (H/'fault_guest.c').read_bytes()==g.replace(b'standard_parallel_single_read=1"',b'standard_parallel_single_read=1 standard_mount_parallel=1 standard_upcase_wave=1 standard_initial_control_wave=1"').replace(b'"STANDARD_PARALLEL_READ ",',b'"MOUNT_INITIAL_CONTROL ","MOUNT_UPCASE_WAVE ","STANDARD_MOUNT_PARALLEL ","STANDARD_PARALLEL_READ ",')
t=raw.decode()
a='b\'standard_large_single_read=2 standard_parallel_single_read=1"\'';b='b\'standard_large_single_read=2 standard_parallel_single_read=1 standard_mount_parallel=1 standard_upcase_wave=1 standard_initial_control_wave=1"\''
assert t.count(a)==1;t=t.replace(a,b)
a='b\'"STANDARD_PARALLEL_READ ","STANDARD_LARGE_SINGLE_READ ",\'';b='b\'"MOUNT_INITIAL_CONTROL ","MOUNT_UPCASE_WAVE ","STANDARD_MOUNT_PARALLEL ","STANDARD_PARALLEL_READ ","STANDARD_LARGE_SINGLE_READ ",\''
assert t.count(a)==1;t=t.replace(a,b)
extra=r'''
for a,b in [
 ("        direct=orig.fields(log,'STANDARD_DIRECT_SUMMARY')", """        ic=orig.fields(log,'MOUNT_INITIAL_CONTROL');assert ic==dict(rc=0,selected=1,fallback=0,planned=38,requested=38,waited=38,copied=38,validated=38,bad=0,shadow_bytes=0),ic
        up=orig.fields(log,'MOUNT_UPCASE_WAVE');assert up==dict(rc=0,selected=1,fallback=0,planned=32,refs=32,requested=32,waited=32,copied=32,shadow_bytes=0),up
        mp=orig.fields(log,'STANDARD_MOUNT_PARALLEL')
        assert mp['queued']==mp['joined']==mp['census_valid']==1 and mp['fallback']==mp['rc']==mp['log_rc']==mp['primary_rc']==mp['observed_error']==0 and mp['log_pages']==512 and mp['log_batches']==16,mp
        direct=orig.fields(log,'STANDARD_DIRECT_SUMMARY')"""),
 ("single=one,parallel=pr,direct=direct,","single=one,parallel=pr,initial_control=ic,upcase=up,mount_parallel=mp,direct=direct,"),
 ('PARALLEL_READ_EIO_ROW','INITIAL_CONTROL_READ_EIO_ROW'),('PARALLEL_READ_EIO_PASS','INITIAL_CONTROL_READ_EIO_PASS')]:
    assert t.count(a)==1,(a,t.count(a));t=t.replace(a,b)
'''
anchor="exec(compile(t,str(p),'exec'),globals())";assert t.count(anchor)==1
exec(compile(t.replace(anchor,extra+'\n'+anchor),str(p),'exec'),globals())
