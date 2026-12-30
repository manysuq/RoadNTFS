#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Cold source admission, shadow mismatch and targeted read EIO with direct opt-in."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent;P=H.parent/'standard-cold-capture'
p=P/'admission.py';raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='32a8d4c7f0062bad6248e154f2f165a0e2b75f65ce6f76ca8e3b19f5a23feca4'
t=raw.decode()
c=(P/'admission_guest.c').read_bytes()
assert hashlib.sha256(c).hexdigest()=='8abbb909a386e47f437d5e860d14ca3b21b4ee0300031d2817f15878aa98c420'
src=c.decode();assert src.count('standard_normal_contract_fast=1')==1
src=src.replace('standard_normal_contract_fast=1','standard_normal_contract_fast=1 standard_direct_folio=1')
assert src.count('"COLD_MFT_CAPTURE ",')==1
src=src.replace('"COLD_MFT_CAPTURE ",','"STANDARD_DIRECT_SUMMARY ","COLD_MFT_CAPTURE ",')
def sub(a,b):
    global t
    assert t.count(a)==1,(a[:180],t.count(a));t=t.replace(a,b)
sub("(H/'admission_guest.c').read_text()","src")
sub("    assert detail['shadow_compares']==int(mode=='shadow')",
    """    assert detail['shadow_compares']==int(mode=='shadow')
    direct=fields(log,'STANDARD_DIRECT_SUMMARY');assert all(v==0 for v in direct.values()),direct""")
sub("    detail=None;assert result['rc']==-1",
    "    direct=None;assert 'STANDARD_DIRECT_SUMMARY' not in log\n    detail=None;assert result['rc']==-1")
sub("dict(density=density,mode=mode,sector=sector,result=result,detail=detail,whole_128MiB_unchanged=True,",
    "dict(direct=direct,density=density,mode=mode,sector=sector,result=result,detail=detail,whole_128MiB_unchanged=True,")
sub("'COLD_ADMISSION_ROW '","'DIRECT_COLD_ADMISSION_ROW '")
sub("'COLD_ADMISSION_PASS'","'DIRECT_COLD_ADMISSION_PASS'")
exec(compile(t,str(p),'exec'),globals())
