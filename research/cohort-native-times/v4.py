#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Isolated ordinary multi-inode DATA + native SI module, not a production mount."""
from pathlib import Path
import os,sys,subprocess as sp,tempfile
import si_fixture as positive
D=positive.D;bank=positive.bank
from instrument import rep as R
def setup(src):
 positive.generate(src)
 p=src/'times_write.rs';s=p.read_text();s=R(s,'fn co_time_stage(','pub(crate) fn co_time_stage(');p.write_text(s)
 p=src/'arena_redo.rs';s=p.read_text()
 for old,new in [('RNTFDB03','RNTFDB04'),('RNTFDH03','RNTFDH04'),('const VERSION: u32 = 3;','const VERSION: u32 = 4;'),('const MEMBER: usize = 40;','const MEMBER: usize = 56;'),('const NDISK:usize=2+2*(HEADER_PAGES+ARENA_PAGES);','const NDISK:usize=2+2*(HEADER_PAGES+ARENA_PAGES)+4;')]:s=R(s,old,new)
 s=R(s,'pub(crate) struct State {','''use super::namespace::times_write::{co_time_stage,GroupPlan,ContentClock};
include!("v4_bank.rs");
pub(crate) struct State {
    si:[ClockSlot;2],si_seen:[ContentClock;2],si_tmp:[u8;BLOCK],''')
 s=R(s,'pipelined:false, records:', 'si:[NO_TIME;2],si_seen:[NIL_CLOCK;2],si_tmp:[0;BLOCK],pipelined:false, records:')
 s=R(s,'        if s.active() {\n            self.load_header(io, s, scratch)?;\n        }','''        // This ordinary pilot has no released cold-activation verifier for
        // pending metadata. Never replay a DATA-only descriptor as SI.
        if s.active(){return Err(EOPNOTSUPP);}self.si_seen=[NIL_CLOCK;2];
''')
 s=R(s,'        s.valid()?;\n        let h = self.header.get_mut(..s.headers * BLOCK).ok_or(EUCLEAN)?;', '''        s.valid()?;\n        let clock=&self.si[bidx];
        if clock.plan.n==0||clock.plan.groups==0||clock.plan.groups>2{return Err(EUCLEAN);}
        for &home in &clock.plan.homes[..clock.plan.groups]{
          self.desc.target(home)?;
          if self.records[bidx][..m].iter().any(|r|r.plan().map_or(true,|z|z.contains(&home))){return Err(EUCLEAN);}
        }
        let h = self.header.get_mut(..s.headers * BLOCK).ok_or(EUCLEAN)?;''')
 s=R(s,'        let mut item = START + m * MEMBER;', '''        put32(h,88,clock.plan.groups as u32)?;
        for (i,&home) in clock.plan.homes[..clock.plan.groups].iter().enumerate(){
          let o=92+16*i;put64(h,o,home)?;put32(h,o+8,crc32c(&clock.prior[i]))?;
          put32(h,o+12,crc32c(&clock.post[i*BLOCK..(i+1)*BLOCK]))?;
        }
        let mut item = START + m * MEMBER;''')
 s=R(s,'            put32(h, p + 32, r.count as u32)?;','''            put32(h, p + 32, r.count as u32)?;
            let stamp=clock.plan.owners[..clock.plan.n].iter().find(|x|x.owner==r.owner&&x.seq==r.owner_seq).ok_or(EUCLEAN)?;
            put64(h,p+40,stamp.rank)?;put64(h,p+48,stamp.ticks)?;''')
 s=R(s,'        let prior_active=self.sel.active();','''        io.write_run(self.desc.block(NDISK-4+bidx*2)?,&clock.post[..clock.plan.groups*BLOCK])?;
        let prior_active=self.sel.active();''')
 s=R(s,'            for r in self.pending()?{io.write_blocks(r.plan()?,r.cache(prev)?)?;}','''            for r in self.pending()?{io.write_blocks(r.plan()?,r.cache(prev)?)?;}
            self.si[self.sel.slot()?].native_home(io,&mut self.si_tmp)?;''')
 s=R(s,'        if prior_active{self.retires=self.retires.saturating_add(1);}', '''        for s in &clock.plan.owners[..clock.plan.n]{
            let i=self.si_seen.iter().position(|p|p.owner==s.owner).or_else(||self.si_seen.iter().position(|p|p.owner==0)).ok_or(EUCLEAN)?;
            self.si_seen[i]=*s;
        }
        if prior_active{self.retires=self.retires.saturating_add(1);}''')
 s=R(s,'        io.flush()?;\n        io.write(marker, scratch)?;\n        io.flush()?;\n        self.sel = clean;', '''        self.si[self.sel.slot()?].native_home(io,&mut self.si_tmp)?;
        io.flush()?;io.write(marker,scratch)?;io.flush()?;self.sel=clean;''')
 p.write_text(s);(src/'v4_bank.rs').write_bytes((D/'v4_bank.rs').read_bytes())
 p=src/'parser.rs';s=p.read_text()
 s=R(s,'    reserved32:u32,\n}', '    reserved32:u32,\n    si_rank:u64,si_ticks:u64,\n}')
 s=R(s,'core::mem::size_of::<EpochVectorAbi>()==64','core::mem::size_of::<EpochVectorAbi>()==80')
 i=s.index('pub unsafe extern "C" fn rntfs_arena_append_vector(');j=s.index('pub unsafe extern "C" fn rntfs_redo_append_epoch_vector',i);m=s[i:j]
 m=R(m,'        j.begin_draft(n,pages)?;', '''        let dummy=namespace::times_write::ContentClock::default();let mut clocks=[dummy;2];let mut nc=0;
        for m in caller{
          let stamp=namespace::times_write::ContentClock{owner:m.owner,seq:m.owner_seq,rank:m.si_rank,ticks:m.si_ticks};
          if stamp.rank==0{return Err(EINVAL);}
          let i=if let Some(i)=clocks[..nc].iter().position(|p|p.owner==m.owner){i}else{if nc==2{return Err(EOPNOTSUPP);}nc+=1;nc-1};
          let p=clocks[i];if p.rank!=0&&(p.seq!=stamp.seq||(p.rank==stamp.rank&&p.ticks!=stamp.ticks)){return Err(EUCLEAN);}
          if p.rank<stamp.rank{clocks[i]=stamp;}
        }
        let mut io=KernelJournalIo{ctx,limit:v.geometry.volume_bytes};
        j.stage_si(v,&mut io,&clocks[..nc])?;
        j.begin_draft(n,pages)?;''')
 s=s[:i]+m+s[j:];p.write_text(s)
 p=src/'vfs.c';s=p.read_text()
 s=R(s,'struct rntfs_file_data {','struct si_stamp {u64 rank,ticks;};\nstruct rntfs_file_data {\n    struct si_stamp si_active,*si_pages;size_t si_n;')
 s=R(s,'struct co_req;\nstruct rntfs_sb {','struct co_req;\nstruct rntfs_sb {\n    u64 si_owners[2],si_last_rank;u16 si_seq[2];')
 s=R(s,'    u32 reserved32;\n};\n#if BITS_PER_LONG == 64','    u32 reserved32;u64 si_rank,si_ticks;\n};\n#if BITS_PER_LONG == 64')
 s=R(s,'sizeof(struct rntfs_epoch_member) == 64','sizeof(struct rntfs_epoch_member) == 80')
 s=R(s,'\t\tkvfree(data->compression_scratch);','\t\tkvfree(data->si_pages);\n\t\tkvfree(data->compression_scratch);')
 i=s.index('static ssize_t rntfs_buffered_write_iter(');j=s.index('static ssize_t rntfs_write_iter(',i);m=s[i:j]
 m=R(m,'    mutex_unlock(&mnt->write_lock);\n    kfree(bitmap);','''    if(!mnt->redo_arena||i_size_read(inode)>16*1024*1024){rc=-EOPNOTSUPP;goto unlock_mount;}
    {
      size_t id=0,ws=DIV_ROUND_UP((u64)i_size_read(inode),RNTFS_SCRATCH);
      while(id<2&&mnt->si_owners[id]&&mnt->si_owners[id]!=inode->i_ino)id++;
      if(id==2||(mnt->si_owners[id]&&mnt->si_seq[id]!=inode->i_generation)){rc=-EOPNOTSUPP;goto unlock_mount;}
      if(!data->si_pages){data->si_pages=kvcalloc(ws,sizeof(*data->si_pages),GFP_NOFS);
        if(!data->si_pages){rc=-ENOMEM;goto unlock_mount;}data->si_n=ws;}
      if(!ws||ws!=data->si_n||mnt->si_last_rank==U64_MAX){rc=-EOVERFLOW;goto unlock_mount;}
      rc=rntfs_time100ns(&data->si_active.ticks);if(rc)goto unlock_mount;
      data->si_active.rank=++mnt->si_last_rank;mnt->si_owners[id]=inode->i_ino;mnt->si_seq[id]=inode->i_generation;
    }
    mutex_unlock(&mnt->write_lock);
    kfree(bitmap);''')
 s=s[:i]+m+s[j:]
 s=R(s,'    if (copied)folio_mark_dirty(folio);','''    if(copied){
        struct inode *in=mapping->host;struct rntfs_file_data *f=in->i_private;size_t i=(u64)pos>>PAGE_SHIFT;
        if(!f||!f->si_pages||i>=f->si_n||!f->si_active.rank){rc=-EUCLEAN;goto out;}
        f->si_pages[i]=f->si_active;
        inode_set_mtime_to_ts(in,rntfs_ntfs_timestamp(f->si_active.ticks));
        inode_set_ctime_to_ts(in,rntfs_ntfs_timestamp(f->si_active.ticks));
        folio_mark_dirty(folio);
    }''')
 s=R(s,'folio_size(folio)!=RNTFS_SCRATCH || pos<0 || pos>=size || folio->mapping!=mapping))saved=-EUCLEAN;', 'folio_size(folio)!=RNTFS_SCRATCH || pos<0 || pos>=size || folio->mapping!=mapping || !data->si_pages || ((u64)pos>>PAGE_SHIFT)>=data->si_n || !data->si_pages[(u64)pos>>PAGE_SHIFT].rank))saved=-EUCLEAN;')
 s=s.replace('buffered DATA / single-active 16MiB arena','buffered DATA + native SI / two bounded 8MiB banks')
 s=R(s,'        folio_get(folio);b->folios[b->count++]=folio;','''        {
           const struct si_stamp *stamp=&data->si_pages[(u64)pos>>PAGE_SHIFT];
           if(stamp->rank>last->si_rank){last->si_rank=stamp->rank;last->si_ticks=stamp->ticks;}
        }
        folio_get(folio);b->folios[b->count++]=folio;''')
 # Inspectors see an ordinary write to the root data path only. The new
 # private format cannot be confused with v3 and declines pending cold mounts.
 s=R(s,'        if(work_size != 2*RNTFS_ARENA_WB_BYTES || !state_size || state_size>256*1024)', '        if(work_size != 2*RNTFS_ARENA_WB_BYTES || !state_size || state_size>320*1024)')
 p.write_text(s)
if __name__=='__main__':
 with tempfile.TemporaryDirectory(prefix='rntfs-normal-si-kmod-')as tmp:
  d=Path(tmp);setup(d/'src');positive.g.build(d/'src',Path(os.environ['RK_SWAP_MODULES']).resolve());print('NATIVE_TIME_GROUP_MODULE_BUILT')
