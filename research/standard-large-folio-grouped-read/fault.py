#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual selected multi-owner read wave failure, no new DATA acknowledgement."""
import argparse,hashlib,importlib.util,os,json,tempfile,subprocess
from pathlib import Path
H=Path(__file__).resolve().parent
sp=importlib.util.spec_from_file_location('std_fault_original',H.parent/'standard-session-fast'/'fault_fast.py')
orig=importlib.util.module_from_spec(sp);sp.loader.exec_module(orig)
sm,rg,nt,B=orig.sm,orig.rg,orig.nt,orig.B
a=argparse.ArgumentParser(description=__doc__);a.add_argument('--module',type=Path,required=True)
a.add_argument('--density',choices=['sparse','dense'],nargs='+',default=['sparse','dense']);a=a.parse_args()
assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
with tempfile.TemporaryDirectory(prefix='rntfs-large-group-eio-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=z/'pid1'
 subprocess.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',str(H/'fault_guest.c'),'-o',str(exe)],check=True)
 for density in a.density:
    d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
    seed=f['image'].read_bytes();assert len(seed)==128<<20
    records=sm.native_records(seed,f['ids']);runs=records[0][0];pages={vcn+j:l+j for vcn,l,n in runs for j in range(n)}
    assert len(pages)==4096 and len(set(pages.values()))==4096
    breaks=[n for n in range(512,1100)if pages[n]!=pages[n-1]+1]
    assert breaks,'test fixture needs independent discontinuity during sequential ramp'
    boundary=breaks[0];sector=pages[boundary]*B//512;limit=boundary+256
    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),
             ('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),('read-limit',0o100400,str(limit).encode(),0,0),('expected',0o100400,v,0,0)]
    bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap')
    for qualified in (False,True):
        w=d/str(int(qualified));w.mkdir();im=w/'disk.img';im.write_bytes(seed)
        rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries+[('qualified',0o100400,b'1',0,0)] if qualified else entries))
        log=orig.runfault(k,im,rd,sector,w,qualified,'read')
        result=orig.fields(log,'GROUP_READ_FAULT_RESULT')
        assert result['read_errno']==result['fsync_errno']==result['next_write_errno']==5 and 0<result['successful_bytes']<=boundary*B,result
        ss=orig.fields(log,'STANDARD_SUMMARY');assert ss['rc']==-5 and ss['batches']==int(qualified) and ss['pages']==16*int(qualified),ss
        sv=orig.fields(log,'STANDARD_FAST_SUMMARY')
        assert sv['acknowledgements']==int(qualified) and sv['observed_error']==1 and sv['pending']==0,sv
        q=orig.fields(log,'STANDARD_LARGE_FOLIO');assert q['pages']==16 and q['dirty']==0 and q['wb_owners']==int(qualified) and q['wb_blocks']==16*int(qualified),q
        g=orig.fields(log,'STANDARD_LARGE_READ_WAVE')
        assert g['waves']==g['drained'] and g['failed_waves']==1 and g['fail']>=1 and 0<g['failed_owners']<g['failed_pages']<=128 and g['failed_bios']>=1,g
        direct=orig.fields(log,'STANDARD_DIRECT_SUMMARY')
        assert direct['attempts']==direct['selected']==direct['drained']==int(qualified) and direct['pages']==16*int(qualified),direct
        truth=bytearray(v);expected=bytearray(seed)
        if qualified:
            for n in range(1200,1216):
                at=pages[n]*B;expected[at:at+B]=bytes([0x39])*B;truth[n*B:(n+1)*B]=bytes([0x39])*B
        raw=im.read_bytes();assert raw==expected and sm.native_records(raw,f['ids'])==records
        for name,val in [('stream.bin',truth),('lab-reserved.bin',r),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
        native_rd=rg.typed.native_init(w,k,native,[bytes(truth),r]);ro=rg.base.runvm(k,im,native_rd,readonly=True)
        assert 'WARNING:' not in ro and 'BUG:' not in ro and im.read_bytes()==raw
        print('LARGE_GROUP_FAULT_ROW '+json.dumps(dict(density=density,qualified=qualified,boundary=boundary,sector=sector,errors=result,summary=ss,session=sv,large=q,grouped=g,direct=direct,only_intended_data=True,native_readonly=True,module_sha256=hashlib.sha256(ko).hexdigest(),seed_sha256=hashlib.sha256(seed).hexdigest())),flush=True);im.unlink()
print('LARGE_GROUP_FAULT_PASS',flush=True)
