#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Prepared vs ordinary coalesced buffered S vs stock, the same full 27-call trace."""
from pathlib import Path
import tempfile,subprocess as sp,os,sys,importlib.util
import prepared as p,oracle
root=Path(os.environ['COMBINED_REF']).resolve()
expected='15ac7ba7826e7e9d649b02e79fcc179250af9ebc'
assert sp.check_output(['git','-C',root,'rev-parse','HEAD'],text=True).strip()==expected
assert not sp.check_output(['git','-C',root,'status','--porcelain','--','research/ownership-coalesced-eviction'],text=True)
sys.path.insert(0,str(root/'research/ownership-coalesced-eviction'))
import coalesced_gate as ce
q=p.D.parent/'compact-joint-layout/paired.py';spec=importlib.util.spec_from_file_location('paired_common',q);common=importlib.util.module_from_spec(spec);spec.loader.exec_module(common)
def plan(records,bases):
    e,r=oracle.simulate(records,bases,oracle.policy_oracle.ops,2)
    assert len(e)==27 and all(k[0]=='S' for k in e) and sum(len(k[-1]) for k in e)==24
    return e,r
if __name__=='__main__':
    common.run(({'combined':(ce.instrument,ce.pg.wire,ce.pg.MAGIC,False),'prepared':(p.setup,p.l.wire,p.l.MAGIC,True)},plan))
