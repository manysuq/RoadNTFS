#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Retain each live owner's selected rank without treating two bank lanes as a mount limit."""
from pathlib import Path
import tempfile,sys,os
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'cohort-native-times'))
import v4
from instrument import rep as R
def setup(src):
 v4.setup(src);q=src/'v4_bank.rs';s=q.read_text();i=s.index('    for s in &mut picked[..n]');j=s.index('    let active=',i);s=s[:i]+s[j:];q.write_text(s)
 q=src/'arena_redo.rs';s=q.read_text();s=R(s,'si:[ClockSlot;2],si_seen:[ContentClock;2],','si:[ClockSlot;2],');s=R(s,'si:[NO_TIME;2],si_seen:[NIL_CLOCK;2],','si:[NO_TIME;2],');s=R(s,'self.si_seen=[NIL_CLOCK;2];','');i=s.index('        for s in &clock.plan.owners[..clock.plan.n]');j=s.index('        if prior_active{self.retires',i);s=s[:i]+s[j:];assert 'si_seen'not in s;q.write_text(s)
 q=src/'vfs.c';s=q.read_text();s=R(s,'struct si_stamp si_active,*si_pages;','struct si_stamp si_active,si_done,*si_pages;');s=R(s,'u64 si_owners[2],si_last_rank;u16 si_seq[2];','u64 si_last_rank;')
 i=s.index('      size_t id=0,ws=');j=s.index('      if(!data->si_pages)',i);s=s[:i]+'      size_t ws=DIV_ROUND_UP((u64)i_size_read(inode),RNTFS_SCRATCH);\n'+s[j:]
 s=R(s,'mnt->si_owners[id]=inode->i_ino;mnt->si_seq[id]=inode->i_generation;','')
 key='static int rntfs_buffered_commit(struct address_space *mapping,struct rntfs_buffered_batch *b)';s=R(s,key,'#include "owner_frontier.h"\n'+key)
 s=R(s,'rntfs_arena_append_vector(sb,mnt->parser,mnt->redo,b->items,b->nr,sizeof(b->items[0]),\n                                      mnt->redo_scratch,mnt->redo_cache)','rntfs_submit_clocks(mnt,inode,NULL,b->items,b->nr)')
 q.write_text(s);q=src/'cohort.h';s=q.read_text();s=R(s,'rntfs_arena_append_vector(sb,mnt->parser,mnt->redo,g->vec,n,sizeof(g->vec[0]),mnt->redo_scratch,mnt->redo_cache)','rntfs_submit_clocks(mnt,req[0]->inode,b?req[1]->inode:NULL,g->vec,n)');q.write_text(s)
 (src/'owner_frontier.h').write_bytes((D/'owner_frontier.h').read_bytes())
if __name__=='__main__':
 with tempfile.TemporaryDirectory(prefix='rntfs-many-ordinary-')as n:
  p=Path(n)/'src';setup(p);v4.positive.g.build(p,Path(os.environ['RK_SWAP_MODULES']).resolve());print('MANY_OWNER_KO=PASS')
