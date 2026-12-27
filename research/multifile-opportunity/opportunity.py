#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
import sys,os,subprocess as sp
from pathlib import Path
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'multifile-cohort'))
import ordinary as base
from instrument import rep,setup as rootsetup
def setup(src):
 rootsetup(src);p=src/'vfs.c';s=p.read_text()
 s=rep(s,'struct mutex co_lock;', 'spinlock_t co_hint_lock;struct { u64 owner;u32 seq;unsigned long seen; } co_hints[16];u64 co_bypass;struct mutex co_lock;')
 s=rep(s,'mutex_init(&mount->co_lock);','spin_lock_init(&mount->co_hint_lock);mutex_init(&mount->co_lock);')
 s=rep(s,'static ssize_t rntfs_buffered_write_iter(', '#include "hint.h"\nstatic ssize_t rntfs_buffered_write_iter(')
 s=rep(s,'atomic64_inc(&mnt->buffered_calls);','co_hint_mark(inode);atomic64_inc(&mnt->buffered_calls);')
 s=rep(s,'        inode_unlock(inode);\n        return rc;\n    }\n\tmutex_lock(&mnt->write_lock);','        if(!rc)co_hint_release(inode);\n        inode_unlock(inode);\n        return rc;\n    }\n\tmutex_lock(&mnt->write_lock);')
 s=rep(s,'if(cohort_ms)pr_info("MULTI_COHORT','if(cohort_adaptive)pr_info("OPPORTUNITY bypass=%llu\\n",mnt->co_bypass);\n        if(cohort_ms)pr_info("MULTI_COHORT')
 p.write_text(s);(src/'hint.h').write_bytes((D/'hint.h').read_bytes());p=src/'cohort.h';s=p.read_text()
 s=rep(s,'    len=b->count*RNTFS_SCRATCH;q=kvzalloc(struct_size(q,bytes,len),GFP_NOFS);if(!q)return false;','    len=b->count*RNTFS_SCRATCH;')
 s=rep(s,'    lead=!m->co_first;','    lead=!m->co_first;\n    if(lead&&cohort_adaptive&&!co_hint_peer(inode)){m->co_bypass++;goto decline;}\n    q=kvzalloc(struct_size(q,bytes,len),GFP_NOFS);if(!q)goto decline;')
 p.write_text(s)
def guest(d,schedule):
 code=(D.parent/'ownership-range/range_bench_init.c').read_text().split('int main(void)')[0]+(D.parent/'multifile-cohort/guest.c').read_text().replace('GEN_FLAGS',base.base.FLAGS)
 code=rep(code,'co?"cohort_ms=3":"cohort_ms=0"', 'access("/adaptive",F_OK)==0?"cohort_ms=3 cohort_adaptive=1":co?"cohort_ms=3":"cohort_ms=0"')
 if schedule in ('serial','free'):
  code=rep(code,'int br=pthread_barrier_wait(&together);ck(!br||br==PTHREAD_BARRIER_SERIAL_THREAD,"enter");', '')
  code=rep(code,'br=pthread_barrier_wait(&together);ck(!br||br==PTHREAD_BARRIER_SERIAL_THREAD,"overlapping fsync");','')
  if schedule=='serial':
   i=code.index('pthread_t th[2];');j=code.index('uint64_t warm=ns();',i)
   code=code[:i]+'for(unsigned i=0;i<2;i++){l[i].id=i;l[i].check=check;writer(&l[i]);} '+code[j:]
  else:
   code=rep(code,'for(unsigned e=0;e<C_ITERS;e++){','int br=pthread_barrier_wait(&together);ck(!br||br==PTHREAD_BARRIER_SERIAL_THREAD,"single initial release");\n for(unsigned e=0;e<C_ITERS;e++){if(l->id&&e%3==2){const struct timespec skew={0,1800000};nanosleep(&skew,NULL);}')
 c=d/'init.c';exe=d/'app';c.write_text(code);sp.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror','-Wno-misleading-indentation',c,'-o',exe],check=True);return exe.read_bytes()
def run(schedule,bench):
 base.app=lambda d:guest(d,schedule);base.inst.setup=setup
 s=(D.parent/'multifile-cohort/ordinary.py').read_text()
 s=s[s.index('def run(bench):'):s.index("if __name__=='__main__':")]
 s=rep(s,"modes=['separate','cohort','ntfs3']","modes=['cohort','adaptive','ntfs3']")
 s=rep(s,"if which in ('prepare','cohort')","if which in ('prepare','cohort','adaptive')")
 s=rep(s,"else ['cohort']","else ['adaptive']")
 s=rep(s,"if m=='cohort':assert len(groups)==1 and pairs>0 and 2*pairs+int(groups[0][1])<=48,groups","""if m in ('cohort','adaptive'):
                        assert len(groups)==1 and 2*pairs+int(groups[0][1])<=48
                        if schedule=='aligned':assert pairs>0
                        if schedule=='serial':assert pairs==0
                    if m=='adaptive':
                        bm=re.search(r'OPPORTUNITY bypass=(\\d+)',log);assert bm
                        a['bypass']=int(bm[1]);assert a['bypass']<=48
                        if schedule=='serial':assert a['bypass']==48 and int(groups[0][1])==0""")
 s=rep(s,"['separate','ntfs3'] if bench", "['cohort','ntfs3'] if bench")
 s=rep(s,"z['mode']=='cohort' and z['trial']", "z['mode']=='adaptive' and z['trial']")
 scope={**vars(base),'schedule':schedule};exec(s,scope);scope['run'](bench)
if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser();p.add_argument('schedule',choices=['serial','free','aligned']);p.add_argument('--bench',action='store_true');a=p.parse_args();run(a.schedule,a.bench)
