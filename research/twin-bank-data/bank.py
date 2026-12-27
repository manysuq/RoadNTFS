#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from pathlib import Path
import sys
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'multifile-cohort'))
from instrument import rep,setup as rootsetup
def setup(src):
 rootsetup(src);p=src/'arena_redo.rs';s=p.read_text()
 s=rep(s,'RNTFCS02','RNTFDB03');s=rep(s,'RNTFCD02','RNTFDH03');s=rep(s,'const VERSION: u32 = 2;','const VERSION: u32 = 3;')
 s=rep(s,'ARENA_MEMBERS: usize = 128', 'ARENA_MEMBERS: usize = 64');s=rep(s,'ARENA_PAGES: usize = 4096','ARENA_PAGES: usize = 2048');s=rep(s,'HEADER_PAGES: usize = 18','HEADER_PAGES: usize = 9')
 s=rep(s,'pub(crate) const CACHE: usize = ARENA_PAGES * BLOCK;', '''const BANK_BYTES:usize=ARENA_PAGES*BLOCK;
pub(crate) const CACHE: usize = 2*BANK_BYTES;
fn bank(c:&[u8],i:usize)->Res<&[u8]>{if c.len()!=CACHE||i>1{return Err(EUCLEAN);}c.get(i*BANK_BYTES..(i+1)*BANK_BYTES).ok_or(EUCLEAN)}
fn bank_mut(c:&mut [u8],i:usize)->Res<&mut [u8]>{if c.len()!=CACHE||i>1{return Err(EUCLEAN);}c.get_mut(i*BANK_BYTES..(i+1)*BANK_BYTES).ok_or(EUCLEAN)}
const NDISK:usize=2+2*(HEADER_PAGES+ARENA_PAGES);''')
 s=rep(s,'((2 + HEADER_PAGES + ARENA_PAGES) * BLOCK) as u64','(NDISK * BLOCK) as u64')
 s=rep(s,'if i >= 2 + HEADER_PAGES + ARENA_PAGES','if i >= NDISK')
 s=rep(s,'fn data(&self, i: usize) -> Res<u64> {', '''fn hdr(&self,bank:usize,i:usize)->Res<u64>{if bank>1 || i>=HEADER_PAGES{return Err(EUCLEAN);}self.block(2+bank*(HEADER_PAGES+ARENA_PAGES)+i)}
    fn payload(&self, bank: usize, i: usize) -> Res<u64> {''')
 s=rep(s,'self.block(2 + HEADER_PAGES + i)','if bank>1{return Err(EUCLEAN);}self.block(2+bank*(HEADER_PAGES+ARENA_PAGES)+HEADER_PAGES+i)')
 s=rep(s,'                || self.generation % 2 != 1\n','')
 s=rep(s,'} else if (self.generation != 1 && self.generation % 2 != 0)\n            || self.data != 0','} else if self.data != 0')
 s=rep(s,'    records: [Record; ARENA_MEMBERS],','    pipelined:bool,\n    records: [[Record; ARENA_MEMBERS];2],')
 s=rep(s,'    index: [Index; ARENA_PAGES],','    index: [[Index; ARENA_PAGES];2],')
 s=rep(s,'            records: [EMPTY; ARENA_MEMBERS],','            pipelined:false, records: [[EMPTY; ARENA_MEMBERS];2],')
 s=rep(s,'            index: [EMPTY_INDEX; ARENA_PAGES],','            index: [[EMPTY_INDEX; ARENA_PAGES];2],')
 s=rep(s,'    pub(crate) fn pending(&self)', '''    pub(crate) fn pipeline_policy(&mut self, enable:bool)->Res<()> {
        self.sel.valid()?;if self.sel.active()||self.count!=0||self.draft_count!=0{return Err(EUCLEAN);}self.pipelined=enable;Ok(())
    }
    fn next_bank(&self)->Res<usize>{Ok(1-self.sel.slot()?)}
    pub(crate) fn pending(&self)''')
 s=rep(s,'self.records.get(..self.count)','self.records[self.sel.slot()?].get(..self.count)')
 s=rep(s,'Ok(!self.sel.active())','Ok(!self.sel.active() || self.pipelined)')
 s=rep(s,'fn build_index(&mut self, m: usize, d: usize)', 'fn build_index(&mut self, bank:usize, m: usize, d: usize)')
 s=rep(s,'let rs = self.records.get(..m)','let rs = self.records[bank].get(..m)');s=rep(s,'let idx = self.index.get_mut(..d)','let idx = self.index[bank].get_mut(..d)')
 s=rep(s,'io.read(self.desc.block(2 + i)?, b)?;', 'io.read(self.desc.hdr(s.slot()?,i)?,b)?;')
 s=rep(s,'io.read(self.desc.data(at)?, scratch)?;','io.read(self.desc.payload(s.slot()?,at)?,scratch)?;')
 s=rep(s,'*self.records.get_mut(i).ok_or(EUCLEAN)? = r;', '*self.records[s.slot()?].get_mut(i).ok_or(EUCLEAN)?=r;')
 s=rep(s,'self.build_index(s.members, s.data)','self.build_index(s.slot()?, s.members, s.data)')
 s=rep(s,'        self.desc = d;','        self.desc = d;self.pipelined=false;')
 s=rep(s,'for i in 0..2 + HEADER_PAGES + ARENA_PAGES {','for i in 0..NDISK {')
 s=rep(s,'                if plus(old.generation, 1)? != new.generation {', '''                // Adjacent CLEAN/CLEAN occurs only in initialized genesis; all
                // subsequent native drain markers follow a selected decision.
                if plus(old.generation, 1)? != new.generation || (!old.active()&&!new.active()&&
                    !(old.generation==1&&new.generation==2)) {''')
 s=rep(s,'            (Some(a), None) | (None, Some(a)) => a,\n            (None, None) => return Err(EUCLEAN),','            _ => return Err(EUCLEAN), // unqualified partial enrollment is not accepted')
 s=rep(s,'        if self.count != 0\n            || self.draft_count >= self.want_count','        if self.draft_count >= self.want_count')
 s=rep(s,'        let mut r = EMPTY;\n        r.owner = owner;','        let bidx=self.next_bank()?;let out=bank_mut(cache,bidx)?;\n        let mut r = EMPTY;\n        r.owner = owner;')
 s=rep(s,'.and_then(|i| self.records.get(i))','.and_then(|i|self.records[bidx].get(i))')
 s=rep(s,'            cache\n                .get_mut(r.start','            out\n                .get_mut(r.start')
 s=rep(s,'*self.records.get_mut(self.draft_count)', '*self.records[bidx].get_mut(self.draft_count)')
 s=rep(s,'        if self.count != 0\n            || self.draft_count != self.want_count','        if self.draft_count != self.want_count')
 s=rep(s,'self.build_index(m, d)?;','let bidx=self.next_bank()?;self.build_index(bidx,m,d)?;')
 s=rep(s,'self.records.get(..m).ok_or(EUCLEAN)?.iter().enumerate()', 'self.records[bidx].get(..m).ok_or(EUCLEAN)?.iter().enumerate()')
 s=rep(s,'let data = cache.get(..d * BLOCK).ok_or(EUCLEAN)?;', 'let staged=bank(cache,bidx)?;let data=staged.get(..d*BLOCK).ok_or(EUCLEAN)?;')
 s=rep(s,'for x in self.index.get(..d).ok_or(EUCLEAN)? {\n            let b = cache','for x in self.index[bidx].get(..d).ok_or(EUCLEAN)? {\n            let b = staged')
 s=rep(s,'io.write_run(self.desc.block(2)?, h)?;', '''io.write_run(self.desc.hdr(bidx,0)?, h)?;''')
 s=rep(s,'io.write_run(self.desc.data(i * MAX)?, b)?;','io.write_run(self.desc.payload(bidx,i*MAX)?,b)?;')
 s=rep(s,'        io.flush()?;\n        io.write(marker, scratch)?;\n        io.flush()?;\n        self.sel = s;', '''        // Both prior native HOME and the new, disjoint unselected log bank must
        // be stable BEFORE changing durable authority; failure stops the caller.
        // Old records/index/cache stay intact until the new marker has returned.
        let prior_active=self.sel.active();
        if prior_active{
            if !self.pipelined{return Err(EUCLEAN);}
            self.cache_valid(cache)?;let prev=bank(cache,self.sel.slot()?)?;
            for r in self.pending()?{io.write_blocks(r.plan()?,r.cache(prev)?)?;}
        }
        io.flush()?;io.write(marker,scratch)?;io.flush()?;
        if prior_active{self.retires=self.retires.saturating_add(1);}
        self.sel = s;''')
 s=rep(s,'for x in self.index.get(..self.sel.data).ok_or(EUCLEAN)? {', 'let active=self.sel.slot()?;let c=bank(c,active)?;\n        for x in self.index[active].get(..self.sel.data).ok_or(EUCLEAN)? {')
 s=rep(s,'let idx = self.index.get(..self.sel.data).ok_or(EUCLEAN)?;', 'let active=self.sel.slot()?;let cache=bank(cache,active)?;let idx=self.index[active].get(..self.sel.data).ok_or(EUCLEAN)?;')
 s=rep(s,'        for r in self.pending()? {\n            io.write_blocks(r.plan()?, r.cache(cache)?)?;', '        let selected=bank(cache,self.sel.slot()?)?;\n        for r in self.pending()? {\n            io.write_blocks(r.plan()?,r.cache(selected)?)?;')
 s=rep(s,'        for (i, b) in c\n            .get_mut(..self.sel.data * BLOCK)', '        let active=self.sel.slot()?;\n        for (i, b) in bank_mut(c,active)?\n            .get_mut(..self.sel.data * BLOCK)')
 s=rep(s,'io.read(self.desc.data(i)?, b)?;', 'io.read(self.desc.payload(active,i)?,b)?;')
 # Original v1 unit test module describes the previous format and geometry.
 # Do not silently run it as a v3 qualification; independent ordinary tests below.
 s=s[:s.index('#[cfg(test)]\nmod tests {')]+(D/'normal_tests.rs').read_text();p.write_text(s)
 p=src/'parser.rs';s=p.read_text();q=s.index('#[cfg(not(test))]\n#[no_mangle]\npub extern "C" fn rntfs_redo_cache_size');s=s[:q]+'''#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_lab_pipeline(s:*mut c_void,on:u8)->i32{
    if s.is_null() || !s.cast::<redo::State>().is_aligned() || on>1{return EINVAL;}
    match unsafe{s.cast::<redo::State>().as_mut()}.ok_or(EINVAL).and_then(|j|j.pipeline_policy(on==1)){Ok(())=>0,Err(e)=>e}
}
'''+s[q:];p.write_text(s)
 p=src/'vfs.c';s=p.read_text();s=rep(s,'#define RNTFS_ARENA_WB_MEMBERS 128','#define RNTFS_ARENA_WB_MEMBERS 64')
 s=rep(s,'static_assert(RNTFS_ARENA_WB_PAGES == 4096);','static_assert(RNTFS_ARENA_WB_PAGES == 2048);')
 s=rep(s,'static_assert(RNTFS_ARENA_WB_BYTES == 16*1024*1024);','static_assert(RNTFS_ARENA_WB_BYTES == 8*1024*1024);')
 s=rep(s,'extern size_t rntfs_redo_cache_size(void);','extern size_t rntfs_redo_cache_size(void);\nextern int rntfs_lab_pipeline(void *,u8);\nstatic bool wal_pipeline;module_param(wal_pipeline,bool,0400);')
 s=rep(s,'if(work_size != RNTFS_ARENA_WB_BYTES','if(work_size != 2*RNTFS_ARENA_WB_BYTES')
 s=rep(s,'if (cache_size != (mnt->redo_arena?RNTFS_ARENA_WB_BYTES:', 'if (cache_size != (mnt->redo_arena?2*RNTFS_ARENA_WB_BYTES:')
 s=rep(s,'        if (!rc && (mnt->redo_marker_fua || mnt->redo_log_bio_enabled || mnt->redo_arena))','        if(!rc && mnt->redo_arena)rc=rntfs_lab_pipeline(mnt->redo,wal_pipeline?1:0);\n        if (!rc && (mnt->redo_marker_fua || mnt->redo_log_bio_enabled || mnt->redo_arena))')
 p.write_text(s)
if __name__=='__main__':
 import argparse,os,tempfile,subprocess as sp
 a=argparse.ArgumentParser();a.add_argument('--units',action='store_true');arg=a.parse_args()
 if not arg.units:a.error('use --units for the three ordinary-state checks, or paired.py/single.py for QEMU')
 with tempfile.TemporaryDirectory(prefix='rntfs-data-bank-units-')as tmp:
  d=Path(tmp);setup(d/'src')
  sp.run(['rustc','-A','warnings','--edition=2021','-C','opt-level=1','-C','link-arg=-fuse-ld=bfd','--test',d/'src/parser.rs','-o',d/'normal'],check=True)
  sp.run([d/'normal','twin_normal','--test-threads=1'],env={**os.environ,'RUST_MIN_STACK':'8388608'},check=True)
