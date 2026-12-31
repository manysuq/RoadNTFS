#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Repeat actual large-owner write/flush/read EIO with exact owner chunks."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
p=H.parent/'standard-large-folio'/'fault.py'
raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='cb19e3cf1beb61bdc09fc85db5ace1228bdd9ec3026c686690155444fb29896e'
t=raw.decode()
a='standard_direct_folio=1 standard_large_folio_pages=16'
assert t.count(a)==1
t=t.replace(a,a+' standard_large_grouped_read=1 standard_large_single_read=2 standard_direct_owner_chunks=1')
a='"STANDARD_LARGE_FOLIO ","STANDARD_DIRECT_SUMMARY ",'
assert t.count(a)==1
t=t.replace(a,'"STANDARD_DIRECT_CHUNKS ","STANDARD_LARGE_READ_WAVE ",'+a)
# Preserve exact independent original fault oracle; add new counters in every row.
a="q=fields(log,'STANDARD_LARGE_FOLIO');dv=fields(log,'STANDARD_DIRECT_SUMMARY')"
assert t.count(a)==2
t=t.replace(a,a+";g=fields(log,'STANDARD_LARGE_READ_WAVE');assert g['waves']==g['drained'] and g['max']<=128,g;ch=fields(log,'STANDARD_DIRECT_CHUNKS');assert ch['attempts']==dv['attempts'] and ch['fallback']==0 and ch['selected']==dv['selected'] and ch['pages']==dv['pages'] and 0<ch['actual']<=ch['adds']<ch['pages'],ch")
assert t.count("row=dict(large=q,direct=dv,")==2
t=t.replace("row=dict(large=q,direct=dv,","row=dict(chunks=ch,grouped=g,large=q,direct=dv,")
t=t.replace("'LARGE_FOLIO_FAULT_ROW '","'LARGE_CHUNK_FAULT_ROW '").replace("'LARGE_FOLIO_FAULT_PASS'","'LARGE_CHUNK_FAULT_PASS'")
exec(compile(t,str(p),'exec'),{'__file__':str(p),'__name__':__name__})
