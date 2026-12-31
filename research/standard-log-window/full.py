#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Repeat exact full DATA synthetic checked failure/coherence with wide log mount."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-wide-data-window'
p=P/'full.py';raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()=='2c50588f0fdd06b1992eb8c97bece289ffa4d7145afd62fd49bbb1bb6a1c0ee2'
g=(P/'full_guest.c').read_bytes();assert hashlib.sha256(g).hexdigest()=='5d3a29daef9dc5ef9b7e3f593e6ceeb01e847b7c6908b14428dee8512117ca66'
assert (H/'full_guest.c').read_bytes()==g.replace(b'standard_fixed_data_wide=1"',b'standard_fixed_data_wide=1 standard_log_window_pages=128"').replace(b'"STANDARD_WIDE_WINDOW ",',b'"STANDARD_LOG_WINDOW ","STANDARD_WIDE_WINDOW ",')
t=raw.decode()
for a,b in [
 ("        ss=orig.fields(log,'STANDARD_SUMMARY');", "        lw=orig.fields(log,'STANDARD_LOG_WINDOW');assert lw==dict(cap=128,waves=4,drained=4,attempt_pages=512,checked=512,batches=4,refs=512,released=512,max_refs=128,shadow=0,result=0),lw\n        ss=orig.fields(log,'STANDARD_SUMMARY');"),
 ("          assert orig.fields(vl,'STANDARD_WIDE_WINDOW')", "          assert orig.fields(vl,'STANDARD_LOG_WINDOW')==lw\n          assert orig.fields(vl,'STANDARD_WIDE_WINDOW')"),
 ('errors=result,wide=wide,summary=ss,','errors=result,log_window=lw,wide=wide,summary=ss,'),
 ('WIDE_DATA_FULL_ROW','LOG_WINDOW_DATA_ROW'),('WIDE_DATA_FULL_PASS','LOG_WINDOW_DATA_PASS')]:
    assert t.count(a)==1,(a,t.count(a));t=t.replace(a,b)
exec(compile(t,str(p),'exec'),globals())
