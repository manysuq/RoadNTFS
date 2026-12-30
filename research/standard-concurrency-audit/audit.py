#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Regenerate existing checked Standard source; analyze actual historical timings."""
import argparse,hashlib,json,math,re,statistics as st,subprocess,sys,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent;ROOT=H.parent.parent
def req(v,m):
    if not v:raise ValueError(m)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
PINS={'vfs.c':'2bea6051dbf8f7d660bbe3a408f4b6026c4bba2dcb9cb7f86027bfcde5292984','standard_kernel.h':'6240fc741177c8750edac23b0fd1e85d196619bc99c68e2394d62303089b73f9','direct_writer_kernel.h':'6e7f4737d0f29966b570e449a9da94be193d8b28ab9803976fe95a8305f675b9','guest_swap_kernel.h':'628f34d3bea3f6b95dff42356a904ad3cda3b5bb537540782ba9d97c6a66cd43','ordinary_kernel.h':'c880b7001d9b90bdcd93f07a34070100c8a41b4484cf99cf0109d4be2a3e5776'}
def fn(src,name):
    x=re.search(r'^static [^\n;]*\b'+re.escape(name)+r'\([^;]*?\)\s*\{',src,re.M)
    req(x is not None,'missing function '+name)
    i=x.end()-1;depth=0
    for j in range(i,len(src)):
        if src[j]=='{':depth+=1
        if src[j]=='}':
            depth-=1
            if depth==0:return src[x.start():j+1],src[:x.start()].count('\n')+1
    raise ValueError('unbalanced source '+name)
def check_fn(files,file,name,anchor,ordered=None):
    text,line=fn(files[file],name)
    for a in anchor:req(a in text,name+' missing '+a)
    if ordered:
        pos=-1
        for a in ordered:
            pos=text.find(a,pos+1);req(pos>=0,name+' order '+a)
    return dict(file=file,line=line,anchors=anchor,ordered=ordered or [])
def audit_stage(stage):
    files={}
    for file,pin in PINS.items():
        path=stage/file;req(sha(path)==pin,'staged source SHA '+file);files[file]=path.read_text()
    result={}
    result['reachable_route']=check_fn(files,'vfs.c','rntfs_write_iter',['return typed_buffered_write_iter(iocb,from);'],['return typed_buffered_write_iter(iocb,from);','if (mnt->redo_buffered)'])
    result['only_one_writable_target']=check_fn(files,'guest_swap_kernel.h','typed_buffered_write_iter',['inode->i_ino!=SWAP_TARGET','ssize_t rc=-EOPNOTSUPP','if(!mnt->typed_pin)','if(mnt->typed_pin!=inode)','generic_perform_write(iocb,from)'],
        ['inode->i_ino!=SWAP_TARGET','return rc;','inode_lock(inode);mutex_lock(&mnt->write_lock);','rc=typed_map','if(!mnt->typed_pin)','if(mnt->typed_pin!=inode)','WRITE_ONCE(data->write_verified,true)','generic_perform_write'])
    result['exact_target_and_sequence']=check_fn(files,'guest_swap_kernel.h','typed_map',['inode->i_ino!=SWAP_TARGET||inode->i_generation!=SWAP_TARGET_SEQ','inode->i_nlink!=1','i_size_read(inode)!=mnt->profile->logical[0]','data->typed_epoch!=epoch||mnt->typed_epoch!=epoch','lockdep_assert_held(&mnt->write_lock)'])
    result['same_inode_fsync_serial']=check_fn(files,'vfs.c','rntfs_fsync',['if (mnt->redo_buffered)','inode_lock(inode);','file_write_and_wait_range(file,start,end)','if (!rc && (mnt->write_failed || mnt->redo_closing)) rc=-EIO;','inode_unlock(inode);'],
        ['inode_lock(inode);','file_write_and_wait_range(file,start,end)','mutex_lock(&mnt->write_lock);','if (!rc && (mnt->write_failed || mnt->redo_closing)) rc=-EIO;','mutex_unlock(&mnt->write_lock);','inode_unlock(inode);'])
    result['one_mount_batch_and_wb_mutex']=check_fn(files,'vfs.c','rntfs_buffered_writepages',['struct rntfs_buffered_batch *b=mnt->buffered_work','mutex_lock(&mnt->buffered_wb_lock)','writeback_iter(mapping,wbc,folio,&error)','rntfs_buffered_commit(mapping,b)','mutex_unlock(&mnt->buffered_wb_lock)'],
        ['mutex_lock(&mnt->buffered_wb_lock)','writeback_iter(mapping,wbc,folio,&error)','rntfs_buffered_commit(mapping,b)','mutex_unlock(&mnt->buffered_wb_lock)'])
    result['commit_same_inode_under_mount_lock']=check_fn(files,'guest_swap_kernel.h','typed_buffered_commit',['mnt->typed_pin!=inode','m->file_state!=d->parser||m->owner!=inode->i_ino||m->sequence!=inode->i_generation','f->mapping!=mapping','if(rc)rntfs_buffered_error_locked(mnt,mapping,rc)'],
        ['lockdep_assert_held(&mnt->buffered_wb_lock);','mutex_lock(&mnt->write_lock);','mnt->typed_pin!=inode','rc=standard_publish_locked(inode,b);','if(rc)rntfs_buffered_error_locked','mutex_unlock(&mnt->write_lock);rntfs_buffered_release_batch(b);'])
    result['mount_single_origin']=check_fn(files,'standard_kernel.h','standard_mount',['rntfs_native_origin_derive(mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ','rc=standard_empty_log(sb,w)','rc=direct_mount_capture(sb,w)','rc=origin_audit(sb,w)','synthetic_only=1 ordinary_no_external_writer=1'])
    result['mount_shared_workspaces']=check_fn(files,'standard_kernel.h','standard_setup',['mnt->buffered_work=kvzalloc','mnt->extent_io=kvzalloc','mnt->time_folio=kvcalloc(PS_N,sizeof(*mnt->time_folio)','mnt->typed_ready=true;mnt->redo_buffered=true'])
    result['one_standard_publish_guard_prepared_pair']=check_fn(files,'standard_kernel.h','standard_publish_locked',['lockdep_assert_held(&mnt->write_lock);','mnt->standard_admitted','d->published_rank','direct_projection_data_preserves(d,p)','direct_native_meta_abort(d);return rc;'],
        ['rc=direct_ordinary_admission(sb,sw);','if(!d->dirty)','rc=direct_prepare(sb,DIRECT_DIRTY,0);','rc=direct_apply(sb,DIRECT_DIRTY);','rc=direct_prepare(sb,DIRECT_TIMES,ticks);','mnt->standard_admitted=batch;','rc=wf_data(sb,mnt->range_side,batch);','mnt->standard_admitted=NULL;','rc=direct_apply(sb,DIRECT_TIMES);','d->cost_epochs++;d->cost_total+=ktime_get_ns()-start;'])
    result['one_prepared_candidate']=check_fn(files,'direct_writer_kernel.h','direct_prepare',['lockdep_assert_held(&mnt->write_lock)','!d||d->prepared','direct_native_meta_prepare(d,phase,ticks)'])
    result['exact_metadata_completion_flush_and_readback']=check_fn(files,'direct_writer_kernel.h','direct_apply',['lockdep_assert_held(&mnt->write_lock)','!d->prepared','d->pair[0].physical==d->pair[1].physical','filemap_check_wb_err(sb->s_bdev->bd_mapping,d->pair_wb_err)','if(rc)direct_native_meta_abort(d);'],
        ['rc=direct_scalar_equal(sb,p->physical,old,B,d->scratch,&st);','rc=direct_wave_try(sb,d,&fallback);','rc=fence(sb);','if(rc)goto out;','rc=direct_scalar_equal(sb,p->physical,p->after,B,d->scratch,&st);','rc=filemap_check_wb_err','rc=direct_native_meta_publish(d,phase);'])
    result['actual_flush_return']=check_fn(files,'guest_swap_kernel.h','fence',['return blkdev_issue_flush(sb->s_bdev);'])
    result['mount_global_error_latch']=check_fn(files,'vfs.c','rntfs_buffered_error_locked',['lockdep_assert_held(&mnt->write_lock)','rntfs_latch_write_failed_locked(mnt);','mapping_set_error(mapping,rc);','errseq_set(&mapping->host->i_sb->s_wb_err,rc);'])
    result['close_checked_guard']=check_fn(files,'standard_kernel.h','standard_shutdown',['sync_filesystem(sb)','mutex_lock(&mnt->write_lock)','WRITE_ONCE(mnt->redo_closing,true)','if(mnt->write_failed)rc=-EIO;','direct_prepare(sb,DIRECT_CLEAN,0)','direct_apply(sb,DIRECT_CLEAN)','rntfs_latch_write_failed_locked(mnt)'])
    req('struct rntfs_dirtystamp {u64 rank,ticks;}' in files['vfs.c'] and 'static_assert(RNTFS_ARENA_WB_PAGES == 4096)' in files['vfs.c'],'workspace shape')
    return dict(staged_hashes=PINS,source_checks=result,distinct_writable_target_capacity=1,admitted_disjoint_inode_pair_capacity=0,
        per_16MiB_dirty_stamp_bytes=4096*16,borrowed_WB_array_lower_bytes=3*4096*8,notice='source exact structural blocker; no new module or concurrency run')
def p95(x):return sorted(x)[math.ceil(.95*len(x))-1]
def med(x):return round(st.median(x),6)
def metric(xs,k):return [a['phase_budget'][k]/1e6 for a in xs]
MATRIX={1:'e7ae5d01ed3bd54b12440ce078062227ad2f974ae9087c0bb0f7c3c52aa112a4',4:'8c483dd8a686cd0b68511d31106edc6ab09b5d1484c84dd44144412ff95cfd6d'}
MOD='a8d2d76dc2ac480a8d08f25e1947ca06e3c56c2b1115cc014220426e7aac10c2'
MODES=['ordinary-scatter-compiled-wave','ordinary-scatter-compiled-wave-typed','ordinary-scatter-compiled-wave-typed-owned']
def profiles():
    rows=[];best=[];count=0
    for g,pin in MATRIX.items():
        path=ROOT/f'research/standard-native-cohort-lease/results/matrix-g{g}.json';req(sha(path)==pin,'historical exact matrix')
        data=json.loads(path.read_bytes());req(len(data)==32,'historical matrix shape')
        n=64//g
        for case in ('sparse','dense'):
            stock=[x for x in data if x['case']==case and x['mode']=='ntfs3'];req(len(stock)==4 and all(x['status']=='verified' and x['fsync_calls']==n and x['warm_flush']==n+1 for x in stock),'stock exact matched group')
            stock_by={x['trial']:x for x in stock}
            case_rows=[]
            for mode in MODES:
                xs=[x for x in data if x['case']==case and x['mode']==mode]
                req(len(xs)==4 and {x['trial'] for x in xs}==set(stock_by),'matched pairs')
                for x in xs:
                    s=stock_by[x['trial']];b=x['phase_budget']
                    req(x['module_sha256']==MOD and x['status']=='verified' and all(x[z] for z in ('exact_image','native_readonly','direct_reopen')),'verified existing Road arm')
                    req(x['seed_sha256']==s['seed_sha256'] and x['guest_sha256']==s['guest_sha256'] and x['source_bytes']==s['source_bytes']==1048576,'paired source/guest/seed')
                    req(x['fsync_calls']==s['fsync_calls']==n and len(x['fsync_ns'])==len(s['fsync_ns'])==n and x['warm_flush']==n+2 and x['counters']['checked_flushes']==n+2 and b['epochs']==n,'same serial groups/checked flush count')
                    req(0<b['total_ns']<=x['warm_ns'] and sum(b[k] for k in ('scope_ns','map_ns','guard_ns','stamp_ns','data_ns','times_ns'))<=b['total_ns'],'contained successful locked timer')
                    req(x['warm_read_sectors']==0 and x['ordinary']['summary']['hot']==x['ordinary']['summary']['pages'] and x['ordinary']['summary']['fallback']==0,'historical hot scope')
                    count+=1
                locked=metric(xs,'total_ns');warm=[x['warm_ns']/1e6 for x in xs];stock_times=[x['warm_ns']/1e6 for x in stock]
                r=dict(group=g,case=case,mode=mode,trials=4,warm_ms=med(warm),stock_warm_ms=med(stock_times),
                    locked_successful_publish_ms=med(locked),locked_share_percent=med([100*l/w for l,w in zip(locked,warm)]),
                    locked_only_over_stock_warm=round(med(locked)/med(stock_times),6),
                    locked_over_paired_stock_trials=sum(x['phase_budget']['total_ns']>stock_by[x['trial']]['warm_ns'] for x in xs),
                    locked_per_epoch_us=med([l*1000/n for l in locked]),phase_ms={k:med(metric(xs,k+'_ns')) for k in ('scope','map','guard','stamp','data','times')},
                    serial_fsync_p50_ms=med([st.median(x['fsync_ns'])/1e6 for x in xs]),serial_fsync_p95_ms=med([p95(x['fsync_ns'])/1e6 for x in xs]),
                    stock_serial_fsync_p50_ms=med([st.median(x['fsync_ns'])/1e6 for x in stock]),stock_serial_fsync_p95_ms=med([p95(x['fsync_ns'])/1e6 for x in stock]),
                    checked_flushes=n+2,stock_flushes=n+1)
                rows.append(r);case_rows.append(r)
            best.append(min(case_rows,key=lambda r:r['warm_ms']))
    req(count==48,'complete historical checked arms')
    return dict(scope='actual historical serial successful lock-held publish occupancy, not measured wait/contention or new concurrency benchmark',
                pinned_matrix_sha=MATRIX,verified_road_arms=count,matched_stock_arms=16,rows=rows,best_observed=best)
def main():
    q=argparse.ArgumentParser();q.add_argument('--stage',type=Path);a=q.parse_args()
    if a.stage:source=audit_stage(a.stage)
    else:
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/'stage';r=subprocess.run([sys.executable,'-B',str(ROOT/'research/standard-native-cohort-lease/stage.py'),'--out',str(out)],capture_output=True,check=True)
            source=audit_stage(out)
    print(json.dumps(dict(scope='auditable existing checked Standard admission and historical measured timings; no new runtime change',source=source,profile=profiles()),indent=2,sort_keys=True))
if __name__=='__main__':main()
