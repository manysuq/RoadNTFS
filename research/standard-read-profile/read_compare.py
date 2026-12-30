#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Cold and warm ordinary Standard file read against native ntfs3; synthetic only."""
import argparse,fcntl,hashlib,json,os,re,sys,subprocess,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent
sys.path.insert(0,str(H.parent/'standard-data-only'))
import compare_session_shadow as c
sm,rg,nt,B=c.sm,c.rg,c.nt,c.B
def fields(log,tag):
    found=re.findall(r'^'+tag+r' ([^\r\n]+)',log,re.M)
    assert len(found)==1,(tag,found)
    return {k:int(v)for k,v in re.findall(r'(\w+)=(\d+)',found[0])}
a=argparse.ArgumentParser(description=__doc__);a.add_argument('--module',type=Path,required=True)
a.add_argument('--density',choices=['sparse','dense'],nargs='+',default=['sparse','dense'])
a.add_argument('--workload',choices=['seq','random'],nargs='+',default=['seq','random'])
a.add_argument('--trials',type=int,default=3);a=a.parse_args()
assert os.geteuid()!=0 and a.trials>0 and a.module.is_file()and not a.module.is_symlink()
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
native_modules=[(Path(rel).name[:-4],0o100400,subprocess.check_output(['zstd','-dc',k/'kernel'/rel]),0,0)for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst')]
with tempfile.TemporaryDirectory(prefix='rntfs-read-equal-')as tmp:
 z=Path(tmp);exe=sm.cc(z,'read-guest',(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+'\n'+(H/'read_guest.c').read_text())
 for density in a.density:
    d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
    seed=f['image'].read_bytes();assert len(seed)==128<<20
    before=sm.native_records(seed,f['ids']);assert c.exact_image(seed,before[0][0],v)==seed
    assert nt.cli('ntfscat',str(f['image']),'/stream.bin')==v
    bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap')
    for workload in a.workload:
     for trial in range(a.trials):
        order=['road','ntfs3']
        if (trial+(density=='dense')+(workload=='random'))%2:order.reverse()
        for mode in order:
            w=d/f'{workload}-{trial}-{mode}';w.mkdir();im=w/'disk.img'
            with im.open('wb')as fp:fp.write(seed);fp.flush();os.fsync(fp.fileno())
            entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),
                     ('init',0o100755,exe,0,0),('expected',0o100400,v,0,0)]
            if workload=='random':entries.append(('random',0o100400,b'1',0,0))
            entries+=native_modules if mode=='ntfs3'else [('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
            rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries))
            with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
               fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
            assert 'WARNING:' not in log and 'BUG:' not in log and 'READ_EXACT=PASS' in log
            raw=im.read_bytes();opened=fields(log,'READ_OPEN');phases=[];wantcalls=128 if workload=='seq'else 256
            for phase in (0,1):
                ph=fields(log,f'READ_PHASE phase={phase}');assert ph['calls']==wantcalls and ph['bytes']==(16<<20 if workload=='seq'else 1<<20),ph
                calls=[(int(i),int(t))for i,t in re.findall(rf'^READ_CALL {phase} (\d+) (\d+)',log,re.M)]
                assert [i for i,_ in calls]==list(range(wantcalls)) and all(t>0 for _,t in calls)
                if mode=='road':assert ph['write_sectors']==0 and ph['flushes']==0,ph
                ph.update(call_ns=[t for _,t in calls]);phases.append(ph)
            row=dict(density=density,workload=workload,trial=trial+1,mode=mode,order=order,
                     seed_sha256=hashlib.sha256(seed).hexdigest(),module_sha256=hashlib.sha256(ko if mode=='road'else native_modules[-1][2]).hexdigest(),
                     guest_sha256=hashlib.sha256(exe).hexdigest(),open=opened,phases=phases,exact_read=True,image_unchanged=raw==seed)
            if mode=='road':
                assert raw==seed and sm.native_records(raw,f['ids'])==before
                su=fields(log,'STANDARD_SUMMARY');assert su['batches']==su['pages']==su['errors']==0 and su['fill_reads']>=sum(p['bytes'] for p in phases[:1])//B,su
                sv=fields(log,'STANDARD_FAST_SUMMARY');assert all(sv[k]==0 for k in ('maps','map_pages','acknowledgements','pending','observed_error')),sv
                row.update(standard=su,session=sv,cold_capture=fields(log,'COLD_MFT_CAPTURE'))
            for name,val in [('stream.bin',v),('lab-reserved.bin',r),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
            print('READ_COMPARE_ROW '+json.dumps(row),flush=True);im.unlink()
print('READ_COMPARE_PASS',flush=True)
