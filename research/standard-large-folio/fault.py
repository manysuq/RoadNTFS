#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual 16-page-owner write/flush/read EIO with independent DATA oracle."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-session-fast'
p=P/'fault_fast.py';raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='4ce05e8183a5f76ab5d4cff3bbbf0aa7ce36edd99596123135a9d364a56e7fe2'
t=raw.decode()
c=(P/'fault_guest.c').read_bytes()
assert hashlib.sha256(c).hexdigest()=='27277974ac2b5de45bf0ac94b9c16f7ac62e1d39ed11eaa66063739513cb47f4'
src=c.decode()
def csub(a,b):
    global src
    assert src.count(a)==1,(a[:120],src.count(a));src=src.replace(a,b)
def sub(a,b,count=1):
    global t
    assert t.count(a)==count,(a[:120],t.count(a));t=t.replace(a,b)
csub('standard_normal_contract_fast=1','standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16')
csub('"STANDARD_SUMMARY ",','"STANDARD_LARGE_FOLIO ","STANDARD_DIRECT_SUMMARY ","STANDARD_SUMMARY ",')
csub('unsigned char data[4*B];','static unsigned char data[16*B];')
csub('61*B)==','64*B)==')
anchor="        subprocess.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',str(H/'fault_guest.c'),'-o',str(exe)],check=True)"
sub(anchor,"        guest=exe.with_suffix('.c');guest.write_text(src)\n"+anchor.replace("str(H/'fault_guest.c')","str(guest)"))
sub('p<65 else 0x6a','p<80 else 0x6a')
sub('range(61,65))+list(range(320,324))','range(64,80))+list(range(320,336))')
sub('range(1200,1204)','range(1200,1216)',4)
sub('len(targets)==8+4*qualified','len(targets)==32+16*qualified')
sub("ss['pages']==4*qualified","ss['pages']==16*qualified")
sub("ss['pages']==4,ss","ss['pages']==16,ss")
sub("                    row=dict(density=density,mode=mode,qualified=qualified,",
    """                    q=fields(log,'STANDARD_LARGE_FOLIO');dv=fields(log,'STANDARD_DIRECT_SUMMARY')
                    n=2+int(qualified)
                    assert q['pages']==q['max']==16 and q['begins']==q['large_begins']==q['wb_owners']==n and q['wb_blocks']==16*n and q['partial_owners']==q['dirty']==0,q
                    assert dv['attempts']==dv['selected']==dv['drained']==1+int(qualified) and dv['pages']==16*n and dv['post_fail']==0,dv
                    assert dv['fail']==int(mode=='write') and not any(dv[x]for x in ('openers','cache','lock','topology')),dv
                    row=dict(large=q,direct=dv,density=density,mode=mode,qualified=qualified,""")
sub("            row=dict(density=density,mode='read',qualified=True,",
    """            q=fields(log,'STANDARD_LARGE_FOLIO');dv=fields(log,'STANDARD_DIRECT_SUMMARY')
            assert q['pages']==q['max']==16 and q['begins']==q['large_begins']==q['wb_owners']==1 and q['wb_blocks']==16 and q['partial_owners']==q['dirty']==0,q
            assert dv['attempts']==dv['selected']==dv['drained']==1 and dv['pages']==16 and not any(dv[x]for x in ('fail','post_fail','openers','cache','lock','topology')),dv
            row=dict(large=q,direct=dv,density=density,mode='read',qualified=True,""")
sub("'GROUP_FAULT_ROW '","'LARGE_FOLIO_FAULT_ROW '",2)
sub("'GROUP_FAULT_PASS'","'LARGE_FOLIO_FAULT_PASS'")
exec(compile(t,str(p),'exec'),globals())
