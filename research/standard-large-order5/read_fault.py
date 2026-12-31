#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exact prior selected multi-owner read EIO with explicit order5 shape."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-large-folio-grouped-read'
p=P/'fault.py';g=P/'fault_guest.c';raw=p.read_bytes();guest=g.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='a69ea0b88e91f1b11ed86cb5a9d3064994f1bd26ea10c8705389ba38151e6da7'
assert hashlib.sha256(guest).hexdigest()=='af55343fc64770a9d4146066d9bdc521ee182ab9c9de4e2617aaa53dd78b50e7'
a=b'standard_large_folio_pages=16 standard_large_grouped_read=1';b=b'standard_large_folio_pages=32 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1'
assert (H/'fault_guest.c').read_bytes()==guest.replace(a,b)
t=raw.decode()
for a,b in [
 ('sm,rg,nt,B=orig.sm,orig.rg,orig.nt,orig.B','sm,rg,nt,B=orig.sm,orig.rg,orig.nt,orig.B\nimport sys\nsys.path.insert(0,str(H.parent/\'standard-large-folio-chunks\'))\nfrom chunk_native_console import attach as attach_native_console\nattach_native_console(rg.base)'),
 # VFS starts readahead at order0 and ramps by two; the prior first
 # physical discontinuity at page819 may still have 16-page owners.
 # Choose a later independent native extent break, preserving all actual
 # prefix/error/raw checks and requiring proof of >16-page failed owner.
 ('range(512,1100)','range(2048,3500)'),
 ("q['pages']==16","q['pages']==32"),
 ("g['failed_bios']>=1,g","g['failed_bios']>=1 and g['failed_pages']>16*g['failed_owners'],g"),
 ('LARGE_GROUP_FAULT_ROW','ORDER5_READ_FAULT_ROW'),('LARGE_GROUP_FAULT_PASS','ORDER5_READ_FAULT_PASS')]:
    assert t.count(a)==1,(a,t.count(a));t=t.replace(a,b)
exec(compile(t,str(p),'exec'),globals())
