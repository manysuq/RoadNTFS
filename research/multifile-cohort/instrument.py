# SPDX-License-Identifier: GPL-2.0-only
from pathlib import Path
import shutil
D=Path(__file__).resolve().parent
def rep(s,a,b):
    assert s.count(a)==1,(a,s.count(a));return s.replace(a,b)
def setup(src):
    src.mkdir();root=D.parents[1]
    for x in root.iterdir():
        if x.is_file() and (x.suffix in ('.rs','.h','.c') or x.name=='Makefile'):shutil.copyfile(x,src/x.name)
    p=src/'vfs.c';s=p.read_text();s=rep(s,'struct rntfs_sb {','struct co_req;\nstruct rntfs_sb {\n    struct mutex co_lock;wait_queue_head_t co_wait;struct co_req *co_first,*co_second;bool co_running;u64 co_pairs,co_solo;')
    s=rep(s,'static int rntfs_buffered_writepages(', '#include "cohort.h"\nstatic int rntfs_buffered_writepages(')
    s=rep(s,'} else saved=rntfs_buffered_commit(mapping,b);','} else if(wbc->sync_mode!=WB_SYNC_ALL||!co_submit(mapping,b,&saved))saved=rntfs_buffered_commit(mapping,b);')
    s=rep(s,'mutex_init(&mount->write_lock);','mutex_init(&mount->co_lock);init_waitqueue_head(&mount->co_wait);mutex_init(&mount->write_lock);')
    s=rep(s,'        if (mnt->redo_overlap)\n            pr_info("RNTFS_REDO_OVERLAP', '        if(cohort_ms)pr_info("MULTI_COHORT pairs=%llu solo=%llu\\n",mnt->co_pairs,mnt->co_solo);\n        if (mnt->redo_overlap)\n            pr_info("RNTFS_REDO_OVERLAP')
    p.write_text(s);shutil.copyfile(D/'cohort.h',src/'cohort.h')
    p=src/'arena_redo.rs';s=p.read_text();s=rep(s,'b"RNTFAS01"','b"RNTFCS02"');s=rep(s,'b"RNTFAD01"','b"RNTFCD02"');s=rep(s,'const VERSION: u32 = 1;','const VERSION: u32 = 2;')
    s=rep(s,'if self.owner != p.owner\n                || self.owner_seq != p.owner_seq\n                || self.off < p.end()?', 'if self.owner < p.owner\n                || (self.owner == p.owner && (self.owner_seq != p.owner_seq || self.off < p.end()?))')
    p.write_text(s)
    p=src/'parser.rs';s=p.read_text();i=s.index('        // A streaming arena WB epoch');j=s.index('        // Certificate AND',i)
    s=s[:i]+'''        // A version-two group has increasing owners, then nonoverlapping
        // offsets per owner. Validate every current native owner independently.
        let pending=j.pending()?;
        let mut left=pending;let mut plan=[0u64;redo::MAX];
        while let Some(first)=left.first(){
            let target=FileMapping::new(v,ctx,first.owner,first.owner_seq,f,a)?;
            verify_write_mapping(v,ctx,first.owner,first.owner_seq,&target,d,a)?;
            let cnt=left.iter().take_while(|r|r.owner==first.owner).count();
            for record in left.get(..cnt).ok_or(EUCLEAN)?{
                if record.owner_seq!=first.owner_seq{return Err(EUCLEAN);}
                let actual=plan.get_mut(..record.count).ok_or(EUCLEAN)?;
                plan_overwrite(v,record.owner,&target,record.off,usize::try_from(record.len).map_err(|_|OVERFLOW)?,actual)?;
                if actual!=record.plan()?{return Err(EUCLEAN);}
            }
            left=left.get(cnt..).ok_or(EUCLEAN)?;
        }
'''+s[j:]
    i=s.index('pub unsafe extern "C" fn rntfs_arena_append_vector(');j=s.index('pub unsafe extern "C" fn rntfs_redo_append_epoch_vector(',i);hot=s[i:j]
    hot=rep(hot,'if m.file_state!=first.file_state || m.owner!=first.owner || m.owner_seq!=first.owner_seq ||','if m.file_state.is_null() || m.owner<16 || m.owner_seq==0 ||')
    hot=rep(hot,'let f=unsafe{cached_mapping(first.file_state)}?;','')
    hot=rep(hot,'            plan_overwrite(v,m.owner,&f,m.off,m.len,out)?;', '            let f=unsafe{cached_mapping(m.file_state)}?;\n            plan_overwrite(v,m.owner,&f,m.off,m.len,out)?;')
    # data.parser is independently pinned by both callers through completion;
    # reject alias with every mutable ABI span before obtaining any mut ref.
    hot=rep(hot,'        let v=unsafe{state.cast::<Volume>().as_ref()}', '''        let ms=rntfs_file_state_size();
        for m in caller{
            let mp=m.file_state as usize;let me=mp.checked_add(ms).ok_or(OVERFLOW)?;
            for &(q,n) in &spans{let qe=q.checked_add(n).ok_or(OVERFLOW)?;if mp<qe && q<me{return Err(EINVAL);}}
        }
        let v=unsafe{state.cast::<Volume>().as_ref()}''')
    s=s[:i]+hot+s[j:];p.write_text(s)
