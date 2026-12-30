#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual ordinary EIO in the selected direct sink, before/after qualification."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent;P=H.parent/'standard-session-fast'
p=P/'fault_fast.py';raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='4ce05e8183a5f76ab5d4cff3bbbf0aa7ce36edd99596123135a9d364a56e7fe2'
t=raw.decode()
c=(P/'fault_guest.c').read_bytes()
assert hashlib.sha256(c).hexdigest()=='27277974ac2b5de45bf0ac94b9c16f7ac62e1d39ed11eaa66063739513cb47f4'
src=c.decode()
def sub(a,b):
    global t
    assert t.count(a)==1,(a[:180],t.count(a));t=t.replace(a,b)
assert src.count('standard_normal_contract_fast=1')==1
src=src.replace('standard_normal_contract_fast=1','standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1')
assert src.count('"STANDARD_SUMMARY ",')==1
src=src.replace('"STANDARD_SUMMARY ",','"STANDARD_DIRECT_SUMMARY ","STANDARD_SUMMARY ",')
anchor="        subprocess.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',str(H/'fault_guest.c'),'-o',str(exe)],check=True)"
sub(anchor,"        guest=exe.with_suffix('.c');guest.write_text(src)\n"+anchor.replace("str(H/'fault_guest.c')","str(guest)"))
sub("                    row=dict(density=density,mode=mode,qualified=qualified,",
    """                    direct=fields(log,'STANDARD_DIRECT_SUMMARY')
                    assert direct['attempts']==direct['selected']==direct['drained']==1+int(qualified),direct
                    assert direct['pages']==8+4*int(qualified) and direct['bios']>=2 and direct['post_fail']==0,direct
                    assert direct['fail']==int(mode=='write') and all(direct[k]==0 for k in ('openers','cache','lock','topology')),direct
                    row=dict(direct=direct,density=density,mode=mode,qualified=qualified,""")
sub("            row=dict(density=density,mode='read',qualified=True,",
    """            direct=fields(log,'STANDARD_DIRECT_SUMMARY')
            assert direct['attempts']==direct['selected']==direct['drained']==1 and direct['pages']==4 and direct['bios']>=1,direct
            assert all(direct[k]==0 for k in ('fail','post_fail','openers','cache','lock','topology')),direct
            row=dict(direct=direct,density=density,mode='read',qualified=True,""")
sub("print('GROUP_FAULT_PASS',flush=True)","print('DIRECT_FAULT_PASS',flush=True)")
assert t.count("print('GROUP_FAULT_ROW '+json.dumps(row),flush=True)")==2
t=t.replace("print('GROUP_FAULT_ROW '+json.dumps(row),flush=True)","print('DIRECT_FAULT_ROW '+json.dumps(row),flush=True)")
exec(compile(t,str(p),'exec'),globals())
