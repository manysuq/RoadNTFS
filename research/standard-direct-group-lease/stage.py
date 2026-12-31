#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Project exact tested host model into separate group-lease model, not kernel sources."""
import argparse,hashlib,json,shutil
from pathlib import Path
H=Path(__file__).resolve().parent;p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args();assert not a.out.exists();a.out.mkdir(parents=True)
P=H.parent/'standard-direct-io-contract';sha=lambda b:hashlib.sha256(b).hexdigest();files={n:(P/n).read_bytes() for n in ('model.rs','tests.rs')};assert sha(files['model.rs'])=='f78cc969a1e246d2ca31165c1369360e60db2986f28431a90def46b7e5d6c261' and sha(files['tests.rs'])=='5d2592696d33c834cba7d7adeb8fabfafc87e54af75d4bff2bff6b37af5b30f2'
s=files['model.rs'].decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:120],s.count(a));s=s.replace(a,b)
# Preserve public baseline behavior exactly; separate private checked entry for the
# distinct group gate. No cached Full Evidence is manufactured by the new caller.
sub(''' pub fn begin(&mut self,e:Evidence<'_>,start:u64,bytes:u64)->R<Lease>{
  self.ready()?;
  if !self.current(e){return Err(self.poison(Error::Stale))}
  if bytes==0''',''' pub fn begin(&mut self,e:Evidence<'_>,start:u64,bytes:u64)->R<Lease>{
  self.ready()?;
  if !self.current(e){return Err(self.poison(Error::Stale))}
  self.begin_after_check(start,bytes)
 }
 fn begin_after_check(&mut self,start:u64,bytes:u64)->R<Lease>{
  if bytes==0''')
sub(''' pub fn finish_request(&mut self,lease:Lease,actual:R<u64>,post:Evidence<'_>)->R<WriteAccepted>{
  let rr=self.active.as_ref().ok_or(Error::Stale)?;if rr.lease!=lease{return Err(self.poison(Error::Stale))}if rr.inflight!=0{return Err(Error::Busy)}
  let rr=self.active.take().unwrap();
  if !self.current(post){return Err(self.poison(Error::Stale))}''',''' pub fn finish_request(&mut self,lease:Lease,actual:R<u64>,post:Evidence<'_>)->R<WriteAccepted>{
  let valid=self.current(post);
  self.finish_request_after_check(lease,actual,valid)
 }
 fn finish_request_after_check(&mut self,lease:Lease,actual:R<u64>,valid:bool)->R<WriteAccepted>{
  let rr=self.active.as_ref().ok_or(Error::Stale)?;if rr.lease!=lease{return Err(self.poison(Error::Stale))}if rr.inflight!=0{return Err(Error::Busy)}
  let rr=self.active.take().unwrap();
  if !valid{return Err(self.poison(Error::Stale))}''')
(a.out/'model.rs').write_text(s+'\npub mod group;\n');(a.out/'tests.rs').write_bytes(files['tests.rs']);shutil.copyfile(H/'group.rs',a.out/'group.rs');shutil.copyfile(H/'group_tests.rs',a.out/'group_tests.rs')
print(json.dumps(dict(base={n:sha(b)for n,b in files.items()},staged={p.name:sha(p.read_bytes())for p in sorted(a.out.iterdir())}),indent=2))
