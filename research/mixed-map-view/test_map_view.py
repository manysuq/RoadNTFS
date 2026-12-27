#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Shared compiled mapping adapter exercised on ordinary reciprocal NTFS runlists."""
import ctypes as c
from itertools import groupby
from pathlib import Path
import subprocess as sp,tempfile,unittest
HERE=Path(__file__).resolve().parent
P=4096
U=c.c_uint64
class Run(c.Structure):_fields_=[('vcn',U),('lcn',U),('n',U)]
class View(c.Structure):_fields_=[('epoch',U),('bases',U*2),('bits',c.c_uint8*(P//8))]
def bind(tmp):
    so=Path(tmp)/'view.so'
    sp.run(['cc','-std=c11','-shared','-fPIC','-O2','-Wall','-Wextra','-Werror',HERE/'probe_shim.c','-o',so],check=True)
    lib=c.CDLL(str(so));lib.observe.argtypes=[c.POINTER(View),U,U,U,c.POINTER(Run),c.c_uint,c.POINTER(Run),c.c_uint]
    lib.span.argtypes=[c.POINTER(View),U,c.c_uint,c.c_uint,c.POINTER(U),c.POINTER(U)]
    return lib
def runs(side,bases,file):
    first=0;out=[]
    for s,grp in groupby(side):
        n=sum(1 for _ in grp);out.append((first,bases[file^s]+first,n));first+=n
    return out
def array(items):return (Run*len(items))(*(Run(*row) for row in items))
def materialize(lib,ep,bases,target,scratch):
    out=View();t=array(target);s=array(scratch)
    assert lib.observe(c.byref(out),ep,*bases,t,len(t),s,len(s))==1
    return out
def expand(r):
    return [lcn+j for vcn,lcn,n in r for j in range(n)]
def span(lib,v,ep,start,t,s):
    return lib.span(c.byref(v),ep,start,len(t),(U*len(t))(*(x*4096 for x in t)),(U*len(s))(*(x*4096 for x in s)))==1
class PositiveViews(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.lib=bind(cls.tmp.name)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def test_partial_ownership_survives_three_fixed_records(self):
        bases=(1000,12000);side=[0]*P
        side[17]=1;side[2999]=side[3000]=1;side[17]=0  # second ownership selection
        target=runs(side,bases,0);scratch=runs(side,bases,1);t,s=expand(target),expand(scratch)
        view=materialize(self.lib,2,bases,target,scratch)
        # Three successive F decisions have overwritten BOTH old S banks.
        # The selected F certificate must carry its own verified layout.
        slots=[None,None]
        for seq in range(7,11):slots[seq%2]=(seq,view.epoch,bytes(view.bits))
        seq,epoch,mask=max(slots);self.assertEqual((seq,epoch),(10,2))
        self.assertEqual(len(mask),512);self.assertEqual(sum(b.bit_count() for b in mask),2)
        for i in [0,16,17,2997,2998,2999,3000,3001,P-4]:
            self.assertTrue(span(self.lib,view,epoch,i,t[i:i+4],s[i:i+4]))
        self.assertNotEqual(t[2999],bases[epoch%2]+2999)
    def test_distinct_epochs_can_have_same_mask(self):
        bases=(11000,3140);side=[1]*P;t=runs(side,bases,0);s=runs(side,bases,1)
        v1=materialize(self.lib,1,bases,t,s);v3=materialize(self.lib,3,bases,t,s)
        self.assertEqual(bytes(v1.bits),bytes(v3.bits));self.assertNotEqual(v1.epoch,v3.epoch)
        for ep,v in [(1,v1),(3,v3)]:
            self.assertTrue(span(self.lib,v,ep,P-1,expand(t)[-1:],expand(s)[-1:]))
if __name__=='__main__':unittest.main()
