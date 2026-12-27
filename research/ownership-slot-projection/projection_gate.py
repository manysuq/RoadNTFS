#!/usr/bin/env python3
"""Positive synthetic matched compact S CPU/latency experiments. Both arms use
the same H/D/C format, data, flushes, enrollment and native ownership checks."""
from pathlib import Path
import tempfile,sys,os,shutil
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-coalesced-eviction'))
import coalesced_gate as ce
pg=ce.pg;rg=ce.rg;R=ce.R
PHASES=['entry_alloc_candidate','current_and_future_native','cursor_and_native_home','build_cached_view','verify_all_cached_spans','all_native_owners_bitmap','checksums','open_volume_guard','stage_user_and_copy','data_fence','durable_decision','inmem_publish','release']
def projected(dst):
    mp=dst/'pool_map.rs';shutil.copyfile(HERE/'span_map.rs',mp)
    p=dst/'guest_swap_rust.rs';s=p.read_text()
    i=s.index('fn range_record(');j=s.index('fn range_expected(',i);pre,s,post=s[:i],s[i:j],s[j:]
    s=R(s,'    let mut j=0;\n    for r in runs.all()?{','    let mut j=0;let mut proof=map.spans(owner,bases).map_err(|_|EUCLEAN)?.verifier();\n    for r in runs.all()?{')
    s=R(s,'        for n in 0..count{if r.disk/B as u64+n as u64!=map.phys(owner,j+n,bases).map_err(|_|EUCLEAN)?{return Err(EUCLEAN);}}','        proof.consume(j,r.disk/B as u64,count).map_err(|_|EUCLEAN)?;')
    s=R(s,'    if j!=pages{return Err(EUCLEAN);}', '    if j!=pages{return Err(EUCLEAN);}proof.finish().map_err(|_|EUCLEAN)?;')
    p.write_text(pre+s+post+'\n'+(HERE/'span_ffi.rs').read_text())
    p=dst/'pool_map.h';s=p.read_text();i=s.index('static bool ps_relation(');p.write_text(s[:i]+(HERE/'projected.h').read_text())
    p=dst/'guest_swap_kernel.h';s=p.read_text();s=R(s,'struct typed_work {','extern int rntfs_compact_current_spans(const u8 *,const u64 *,u64 *,size_t);\nstruct typed_work {\n    u64 projection[32][3];')
    i=s.index('        unsigned int proof_runs=0;');j=s.index('    rc=audit(sb,w,epoch+1,w->expected_new);',i)
    s=s[:i]+'''        size_t cursor=0,k;int rn=rntfs_compact_current_spans(w->next,swap_ranges,&w->projection[0][0],32);
        if(rn<=0||rn>32){rc=rn<0?rn:-EUCLEAN;goto out;}
        for(k=0;k<rn;k++){
            u64 *r=w->projection[k];
            if(r[0]!=cursor||!r[2]||r[2]>SWAP_BYTES/B-cursor){rc=-EUCLEAN;goto out;}
            rc=rntfs_map_direct_span(mnt->parser,future,cursor*B,B,&phys,&span);
            if(rc!=1||phys!=r[1]||span!=r[2]*B){rc=-EUCLEAN;goto out;}
            cursor+=r[2];
        }
        if(cursor!=SWAP_BYTES/B){rc=-EUCLEAN;goto out;}
    }
'''+s[j:];p.write_text(s)
def phase(dst):
    p=dst/'guest_swap_kernel.h';src=p.read_text()
    i=src.index('static int tr_publish_locked(');j=src.index('static int tr_recenter(',i);pre,s,post=src[:i],src[i:j],src[j:]
    # A final report is emitted *after the guest measured active calls*.
    # Record elapsed subphase even for rejected candidate attempts. Monotonic
    # guest time includes IO waits, scheduling, and host noise, not CPU cycles.
    header='''
static u64 sp_phase[13],sp_calls,sp_nofit;
static void splap(u64 *t,unsigned int p){u64 n=ktime_get_ns();sp_phase[p]+=n-*t;*t=n;}
static void sp_report(void){
 pr_warn("SP_PHASE calls=%llu caps=%llu n='''+','.join(['%llu']*len(PHASES))+'''\x5cn",sp_calls,sp_nofit,'''+','.join(f'sp_phase[{i}]'for i in range(len(PHASES)))+''');
}
'''
    s=R(s,'    lockdep_assert_held(&mnt->write_lock);','    u64 st=ktime_get_ns();unsigned int phase=0;sp_calls++;\n    lockdep_assert_held(&mnt->write_lock);')
    anchors=['    rc=expected(mnt,w,epoch);','    rc=super_checkpoint_group(mnt,w);','    rc=rntfs_cache_file_checked_record(','    {\n        ','    rc=audit(sb,w,epoch+1,w->expected_new);','    memcpy(w->sp_next,mnt->sp_crc,','    rc=ss_open(sb,w);','    s=(struct typed_choice)','    rc=fence(sb);','    rc=ss_decide(','    memcpy(data->parser,future,','    rc=0;\nout:']
    for n,a in enumerate(anchors,1):
        assert s.count(a)==1,(n,a,s.count(a));s=s.replace(a,'    splap(&st,phase);phase='+str(n)+';\n'+a)
    s=R(s,'out:kvfree(decision);kvfree(future);kvfree(w);kfree(a);return rc;','out:kvfree(decision);kvfree(future);kvfree(w);kfree(a);splap(&st,phase);if(*capacity)sp_nofit++;return rc;')
    p.write_text(pre+header+s+post)
    p=dst/'vfs.c';s=p.read_text();needle='static void rntfs_put_super(struct super_block *sb)\n{'
    # Print at loglevel 2 (booted guest console threshold 3) on unmount.
    a=header.index(' pr_warn('); s=R(s,needle,needle+'\n\tsp_report();');p.write_text(s)
    p=dst/'guest_swap_kernel.h';s=p.read_text();p.write_text(R(s,' pr_warn("SP_PHASE',' pr_crit("SP_PHASE'))
def instrument(dst,f,fast,measure):
    ce.instrument(dst,f)
    if fast:projected(dst)
    if measure:phase(dst)
if __name__=='__main__':
    k=Path(os.environ['RK_SWAP_MODULES']);v,res=rg.payload()
    with tempfile.TemporaryDirectory(prefix='rntfs-span-building-') as name:
        t=Path(name);f=pg.generate(t,True,v,res[:64*4096]);instrument(t/'src',f,True,True);rg.base.build(t/'src',k)
    print('SLOT_PROJECTION_KBUILD_PASS')
