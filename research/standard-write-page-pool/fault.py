#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual write/flush/read EIO with the optional allocation pool."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
outer=H.parent/'standard-direct-folio'/'fault.py'
raw=outer.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='8c6352f6a9208e48a629d3547abd24dc4fc3e183a90aadd8bb87d0b4a264f49c'
edit=r'''
assert src.count('standard_direct_folio=1')==1
src=src.replace('standard_direct_folio=1','standard_direct_folio=1 standard_write_pool_pages=32')
assert src.count('"STANDARD_DIRECT_SUMMARY ",')==1
src=src.replace('"STANDARD_DIRECT_SUMMARY ",','"STANDARD_WRITE_POOL ","STANDARD_DIRECT_SUMMARY ",')
sub("                    row=dict(direct=direct,density=density,mode=mode,qualified=qualified,",
    """                    pp=fields(log,'STANDARD_WRITE_POOL')
                    n=2+int(qualified)
                    assert pp['window']==32 and pp['probe']==pp['owner']==pp['pending']==pp['released']==pp['fallback']==pp['add_errors']==0,pp
                    assert pp['requests']==pp['active']==pp['alloc_calls']==n and pp['allocated']==pp['inserted']==pp['grabs']==4*n,pp
                    row=dict(pool=pp,direct=direct,density=density,mode=mode,qualified=qualified,""")
sub("            row=dict(direct=direct,density=density,mode='read',qualified=True,",
    """            pp=fields(log,'STANDARD_WRITE_POOL')
            assert pp['window']==32 and pp['probe']==pp['owner']==pp['pending']==pp['released']==pp['fallback']==pp['add_errors']==0,pp
            assert pp['requests']==pp['active']==pp['alloc_calls']==1 and pp['allocated']==pp['inserted']==pp['grabs']==4,pp
            row=dict(pool=pp,direct=direct,density=density,mode='read',qualified=True,""")
sub("'DIRECT_FAULT_PASS'","'WRITE_POOL_FAULT_PASS'")
assert t.count("'DIRECT_FAULT_ROW '")==2
t=t.replace("'DIRECT_FAULT_ROW '","'WRITE_POOL_FAULT_ROW '")
'''
anchor="exec(compile(t,str(p),'exec'),globals())"
text=raw.decode()
assert text.count(anchor)==1
exec(compile(text.replace(anchor,edit+"\n"+anchor),str(outer),'exec'),{'__file__':str(outer),'__name__':__name__})
