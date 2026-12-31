#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Repeat exact full-window early/late/flush EIO and coherence with order5."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-wide-data-window'
p=P/'full.py';raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()=='2c50588f0fdd06b1992eb8c97bece289ffa4d7145afd62fd49bbb1bb6a1c0ee2'
g=(P/'full_guest.c').read_bytes();assert hashlib.sha256(g).hexdigest()=='5d3a29daef9dc5ef9b7e3f593e6ceeb01e847b7c6908b14428dee8512117ca66'
assert (H/'full_guest.c').read_bytes()==g.replace(b'standard_large_folio_pages=16',b'standard_large_folio_pages=32')
t=raw.decode()
for a,b in [("q['max']==16","q['max']==32"),('WIDE_DATA_FULL_ROW','ORDER5_FULL_ROW'),('WIDE_DATA_FULL_PASS','ORDER5_FULL_PASS')]:
    assert t.count(a)==1,(a,t.count(a));t=t.replace(a,b)
exec(compile(t,str(p),'exec'),globals())
