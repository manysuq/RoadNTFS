#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exact same-page-set concurrent pread, uninstrumented V2 same-module serial vs parallel and ntfs3."""
import argparse,fcntl,hashlib,importlib.util,json,os,re,subprocess,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent
sp=importlib.util.spec_from_file_location('std_fault_original',H.parent/'standard-session-fast'/'fault_fast.py')
orig=importlib.util.module_from_spec(sp);sp.loader.exec_module(orig)
sm,rg,nt,B=orig.sm,orig.rg,orig.nt,orig.B
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True);p.add_argument('--density',choices=['sparse','dense'],nargs='+',default=['sparse','dense']);p.add_argument('--workers',type=int,choices=[1,2,4],nargs='+',default=[1,2,4]);p.add_argument('--trials',type=int,default=3);a=p.parse_args()
assert os.geteuid()!=0 and a.trials>0 and a.module.is_file()and not a.module.is_symlink()
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
sha=lambda b:hashlib.sha256(b).hexdigest()
native_modules=[(Path(rel).name[:-4],0o100400,subprocess.check_output(['zstd','-dc',k/'kernel'/rel]),0,0)for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst')]
assert len({(17+31*i)%4096 for i in range(256)})==256
with tempfile.TemporaryDirectory(prefix='rntfs-parallel-read-')as tmp:
 z=Path(tmp);source=z/'pid1.c';exe=z/'pid1'
 source.write_text((rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+'\n'+(H/'guest.c').read_text())
 subprocess.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror',str(source),'-o',str(exe)],check=True)
 for density in a.density:
    d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
    seed=f['image'].read_bytes();assert len(seed)==128<<20;before=sm.native_records(seed,f['ids'])
    bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap');logfile=nt.cli('ntfscat',str(f['image']),'/$LogFile')
    assert nt.cli('ntfscat',str(f['image']),'/stream.bin')==v
    for workers in a.workers:
      for trial in range(a.trials):
        order=['serial','parallel','ntfs3'];orientation=(trial+int(density=='dense')+[1,2,4].index(workers))%3
        order=order[orientation:]+order[:orientation]
        for mode in order:
            w=d/f'{workers}-{trial}-{mode}';w.mkdir();im=w/'disk.img'
            with im.open('wb')as fp:fp.write(seed);fp.flush();os.fsync(fp.fileno())
            entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),('expected',0o100400,v,0,0)]
            if mode=='parallel':entries.append(('parallel',0o100400,b'1',0,0))
            if workers>1:entries.append((f'workers{workers}',0o100400,b'1',0,0))
            entries+=native_modules if mode=='ntfs3'else [('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
            rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries))
            with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
            assert 'WARNING:' not in log and 'BUG:' not in log and 'CONCURRENT_READ_EXACT=PASS'in log
            raw=im.read_bytes();assert raw==seed and sm.native_records(raw,f['ids'])==before
            opened=orig.fields(log,'CONCURRENT_OPEN');assert opened['write_sectors']==opened['flushes']==0
            phases=[]
            for i in (0,1):
                ph=orig.fields(log,f'CONCURRENT_PHASE phase={i}');assert ph['calls']==256 and ph['bytes']==1<<20 and ph['workers']==workers,ph
                assert ph['write_sectors']==ph['flushes']==0 and ph['read_sectors']==(2048 if i==0 else 0),ph
                calls=[(int(idx),int(t))for idx,t in re.findall(rf'^CONCURRENT_CALL {i} (\d+) (\d+)',log,re.M)]
                assert [idx for idx,_ in calls]==list(range(256)) and all(t>0 for _,t in calls)
                ph['call_ns']=[t for _,t in calls];phases.append(ph)
            row=dict(density=density,workers=workers,trial=trial+1,mode=mode,order=order,source_bytes=1<<20,seed_sha256=sha(seed),module_sha256=sha(native_modules[-1][2]if mode=='ntfs3'else ko),guest_sha256=sha(exe.read_bytes()),open=opened,phases=phases,exact_read=True,image_unchanged=True)
            if mode!='ntfs3':
                su=orig.fields(log,'STANDARD_SUMMARY');sv=orig.fields(log,'STANDARD_FAST_SUMMARY');one=orig.fields(log,'STANDARD_LARGE_SINGLE_READ');g=orig.fields(log,'STANDARD_LARGE_READ_WAVE')
                assert su['batches']==su['pages']==su['errors']==0 and su['fill_reads']==256 and sv['acknowledgements']==sv['pending']==sv['observed_error']==0,su
                assert one==dict(mode=2,bypass=256,requested=256,direct=256,fallback=0,fail=0)and not any(g.values()),one
                row.update(standard=su,session=sv,single=one,grouped=g)
                if mode=='parallel':
                    pr=orig.fields(log,'STANDARD_PARALLEL_READ');assert pr['leases']==pr['released']==pr['submits']==pr['completed']==256 and pr['inflight']==pr['active']==0,pr
                    assert 1<=pr['peak']<=workers and (workers==1 or pr['peak']>1),pr
                    assert pr['admit_entries']==pr['publish_entries']==0 and pr['close_entries']==1 and pr['writer_checks']==sum(pr[k+'_entries']for k in ('admit','publish','fsync','close')),pr
                    row['parallel']=pr
                else:assert 'STANDARD_PARALLEL_READ 'not in log
            for name,val in [('stream.bin',v),('lab-reserved.bin',r),('$Bitmap',bitmap),('$LogFile',logfile)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
            assert im.read_bytes()==seed
            print('PARALLEL_COMPARE_ROW '+json.dumps(row),flush=True);im.unlink()
print('PARALLEL_COMPARE_PASS',flush=True)
