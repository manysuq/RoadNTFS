#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Regression of ordinary read-wave/direct writer EIO with 128 window."""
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
src=src.replace('standard_normal_contract_fast=1','standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_read_wave=1 standard_read_window_pages=128')
assert src.count('"STANDARD_SUMMARY ",')==1
src=src.replace('"STANDARD_SUMMARY ",','"STANDARD_READ_WINDOW ","STANDARD_READ_WAVE ","STANDARD_DIRECT_SUMMARY ","STANDARD_SUMMARY ",')
assert src.count('ck(qualified,"qualified read fault");')==1
src=src.replace('ck(qualified,"qualified read fault");','/* cold read before a writer is also qualified for reads only */')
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
sub("print('GROUP_FAULT_PASS',flush=True)","print('READ_WINDOW_REGRESSION_PASS',flush=True)")
assert t.count("print('GROUP_FAULT_ROW '+json.dumps(row),flush=True)")==2
t=t.replace("print('GROUP_FAULT_ROW '+json.dumps(row),flush=True)","print('READ_WINDOW_REGRESSION_ROW '+json.dumps(row),flush=True)")
sub("                    row=dict(direct=direct,density=density,mode=mode,qualified=qualified,",
    """                    wave=fields(log,'STANDARD_READ_WAVE');assert all(v==0 for v in wave.values()),wave
                    row=dict(wave=wave,direct=direct,density=density,mode=mode,qualified=qualified,""")
sub("            row=dict(direct=direct,density=density,mode='read',qualified=True,",
    """            wave=fields(log,'STANDARD_READ_WAVE')
            assert wave['submitted']==wave['drained'] and wave['submitted']>0 and wave['pages']>=2 and wave['fail']>=1,wave
            assert wave['fallback']==wave['alloc_scalar_pages']==0,wave
            row=dict(wave=wave,direct=direct,density=density,mode='read',qualified=True,""")
sub("""            print('READ_WINDOW_REGRESSION_ROW '+json.dumps(row),flush=True);im.unlink()

    print('READ_WINDOW_REGRESSION_PASS',flush=True)""",
    """            print('READ_WINDOW_REGRESSION_ROW '+json.dumps(row),flush=True);im.unlink()
            # Same actual target READ fault on a cold admitted mount without
            # any prior writer / writable certificate. Entire image must stay equal.
            w=d/'cold-data-read';w.mkdir();im=w/'disk.img';im.write_bytes(seed)
            rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries+[('read-fault',0o100400,b'1',0,0)]))
            log=runfault(k,im,rd,pages[1500]*B//512,w,False,'read')
            result=fields(log,'READ_FAULT_RESULT');assert result==dict(read_errno=5,fsync_errno=5,next_write_errno=5)
            ss=fields(log,'STANDARD_SUMMARY');assert ss['rc']==-5 and ss['batches']==ss['pages']==0,ss
            assert im.read_bytes()==seed
            native_rd=rg.typed.native_init(w,k,native,[v,r]);ro=rg.base.runvm(k,im,native_rd,readonly=True)
            assert 'WARNING:' not in ro and 'BUG:' not in ro and im.read_bytes()==seed
            sv=fields(log,'STANDARD_FAST_SUMMARY')
            assert sv['maps']==sv['map_pages']==sv['acknowledgements']==sv['pending']==sv['full_census']==sv['omitted_census']==0 and sv['observed_error']==1,sv
            direct=fields(log,'STANDARD_DIRECT_SUMMARY');assert all(v==0 for v in direct.values()),direct
            wave=fields(log,'STANDARD_READ_WAVE')
            assert wave['submitted']==wave['drained'] and wave['submitted']>0 and wave['pages']>=2 and wave['fail']>=1,wave
            assert wave['fallback']==wave['alloc_scalar_pages']==0,wave
            print('READ_WINDOW_REGRESSION_ROW '+json.dumps(dict(density=density,mode='cold-read',qualified=False,errors=result,summary=ss,session=sv,direct=direct,wave=wave,whole_image_unchanged=True,native_readonly=True,module_sha256=hashlib.sha256(ko).hexdigest(),seed_sha256=hashlib.sha256(seed).hexdigest())),flush=True)
            im.unlink()

    print('READ_WINDOW_REGRESSION_PASS',flush=True)""")
exec(compile(t,str(p),'exec'),globals())
