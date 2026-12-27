#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Cross actual initial native extent boundaries on an ordinary S/F mount."""
from pathlib import Path
import tempfile,sys,os,subprocess as sp,struct,hashlib
D=Path(__file__).resolve().parent
ref=Path(os.environ['FRAGMENT_REF']).resolve();sha='840ab6f388344a0ab3aa50d59fd658cf9545a122'
assert sp.check_output(['git','-C',ref,'rev-parse','HEAD'],text=True).strip()==sha
assert not sp.check_output(['git','-C',ref,'status','--porcelain','--','research','native_origins.rs'],text=True)
sys.path.insert(0,str(ref/'research/ownership-origins'))
import fragment_gate as fg
sys.path.insert(0,str(D.parent/'compact-joint-layout'))
import layout as l,normal
j=l.j;policy=l.policy;B=j.B;rg=j.rg;wire=l.wire
def generate(t,split,v,res):
    f=fg.generate(t,split,v,res);assert len(f['origins'][0])==3 and len(f['origins'][1])==2
    assert [x[0]for x in f['origins'][0]]==[0,512,2048]
    with f['image'].open('r+b')as out:
        for kind,n in [(1,0),(0,4),(2,8)]:out.seek(f['ranges'][2]+n*B);out.write(wire(f['cookie'],kind,0,0)*2)
        out.flush();os.fsync(out.fileno())
    print('JOINT_REAL_FRAGMENT_ORIGINS',f['origins'],flush=True);return f
def setup(src,f):
    fg.instrument(src,f);j.surgery(src,fg.TAGS);policy.surgery(src);l.surgery(src)
if __name__=='__main__':
    normal.EVENT=[('S',17,3000),('F',512*B-19,87),('F',3000*B+19,113),('S',17,2047),('F',2048*B-300,850),('F',2047*B+103,1),('S',3000,4000),('F',4096*B-1,1)]
    normal.normal('--shared' not in sys.argv,layout_fmt=sys.modules[__name__])
