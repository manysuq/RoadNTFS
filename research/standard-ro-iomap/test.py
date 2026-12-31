#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Fresh regular synthetic RO images only. Independent native cohort + RAW oracle."""
import argparse,fcntl,hashlib,importlib.util,json,os,re,subprocess,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-direct-capture'/'test.py'
spec=importlib.util.spec_from_file_location('cohort',P);co=importlib.util.module_from_spec(spec);spec.loader.exec_module(co)
sm,rg,nt,B=co.sm,co.rg,co.nt,co.B
sha=lambda x:hashlib.sha256(x).hexdigest()
def fields(log,tag):
 m=re.findall(r'^'+tag+r' ([^\r\n]+)',log,re.M);assert len(m)==1,(tag,m);return dict(re.findall(r'(\w+)=(\w+)',m[0]))
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True);p.add_argument('--density',nargs='+',choices=['sparse','dense'],default=['sparse','dense']);p.add_argument('--workload',nargs='+',choices=['seq','random'],default=['seq','random']);p.add_argument('--mode',nargs='+',choices=['road-direct','road-buffered','ntfs3-direct'],default=['road-direct','road-buffered','ntfs3-direct']);p.add_argument('--trials',type=int,default=3);p.add_argument('--negative',action='store_true');a=p.parse_args()
assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink() and a.trials>0 and (not a.negative or a.mode==['road-direct'])
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
native_modules=[(Path(rel).name[:-4],0o100400,subprocess.check_output(['zstd','-dc',k/'kernel'/rel]),0,0)for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst')]
with tempfile.TemporaryDirectory(prefix='rntfs-ro-iomap-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=sm.cc(z,'dio-guest',(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+'\n'+(H/'guest.c').read_text());nr=0
 for density in a.density:
  d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0);seed=f['image'].read_bytes();assert len(seed)==128<<20
  serial,counters,named,shape=co.bundle(f['image'],f['ids']);digest=hashlib.sha256(serial).digest();before=sm.native_records(seed,f['ids']);bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap');assert nt.cli('ntfscat',str(f['image']),'/stream.bin')==v
  for workload in a.workload:
   for trial in range(a.trials):
    arms=a.mode;rot=(trial+(density=='dense')+(workload=='random'))%len(arms);order=arms[rot:]+arms[:rot]
    for mode in order:
     w=d/f'{workload}-{trial}-{mode}';w.mkdir();im=w/'disk.img'
     with im.open('xb') as fp:fp.write(seed);fp.flush();os.fsync(fp.fileno())
     entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),('expected',0o100400,v,0,0)]
     if mode=='ntfs3-direct':entries+=native_modules
     else:entries += [('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),('roadntfs-direct-pin',0o100400,digest,0,0),('roadntfs-direct-seed',0o100400,serial,0,0)]
     for flag,yes in [('random',workload=='random'),('buffered',mode=='road-buffered'),('negative',a.negative)]:
      if yes:entries.append((flag,0o100400,b'1',0,0))
     initrd=w/'read.gz';initrd.write_bytes(rg.typed.newc(entries))
     with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
      fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,initrd,readonly=True)
      assert 'WARNING:'not in log and 'BUG:'not in log and 'READ_EXACT=PASS' in log
      raw=im.read_bytes();assert raw==seed and sm.native_records(raw,f['ids'])==before
      for name,val in [('stream.bin',v),('lab-reserved.bin',r),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
      phases=[];wantcalls=128 if workload=='seq'else 256;wantbytes=(16<<20 if workload=='seq'else 1<<20)
      for phase in (0,1):
       ph={k:int(v)for k,v in fields(log,f'READ_PHASE phase={phase}').items()};assert ph['calls']==wantcalls and ph['bytes']==wantbytes and ph['write_sectors']==ph['flushes']==0,ph
       calls=[(int(i),int(t))for i,t in re.findall(rf'^READ_CALL {phase} (\d+) (\d+)',log,re.M)];assert [i for i,_ in calls]==list(range(wantcalls)) and all(t>0 for _,t in calls)
       if mode=='road-direct':assert ph['read_sectors']==wantbytes//512,ph
       elif mode=='ntfs3-direct':assert ph['read_sectors']>=wantbytes//512,ph
       ph['call_ns']=[t for _,t in calls];phases.append(ph)
      row=dict(density=density,workload=workload,trial=trial+1,mode=mode,order=order,seed_sha256=sha(seed),bundle_sha256=digest.hex(),module_sha256=sha(native_modules[-1][2] if mode=='ntfs3-direct' else ko),guest_sha256=sha(exe),open={k:int(v)for k,v in fields(log,'READ_OPEN').items()},phases=phases,exact_read=True,image_unchanged=True,physically_readonly=True)
      if mode!='ntfs3-direct':
       cc=fields(log,'DIRECT_COHORT');names=['initialized','allocated','streams','physical','sparse','protected','clusters','comparisons','keys','index'];assert tuple(int(cc[n])for n in names)==counters and cc['sha']==digest.hex() and int(cc['initial'])==1 and int(cc['bytes'])==len(serial)
       zc={k:int(v) for k,v in fields(log,'RO_IOMAP').items()};assert 'DIRECT_RO_MOUNT native_initial=1 lab_readonly=1' in log
       if mode=='road-buffered':assert all(v==0 for v in zc.values()),zc
       elif a.negative:
        assert 'RO_IOMAP_NEGATIVE=PASS' in log and zc['completed']==wantcalls*2+2 and zc['bytes']==wantbytes*2+3*B and zc['errors']==1 and zc['declined']==5 and zc['pages']==(wantbytes*2+4*B)//B,zc
       else:assert zc['completed']==zc['calls']==wantcalls*2 and zc['bytes']==wantbytes*2 and zc['pages']==wantbytes*2//B and zc['declined']==zc['errors']==0 and zc['completed']<=zc['maps']<=zc['pages'],zc
       row.update(cohort=cc,direct=zc,negatives=a.negative)
       nrd=rg.typed.native_init(w,k,native,[v,r]);nlog=rg.base.runvm(k,im,nrd,readonly=True);assert 'WARNING:'not in nlog and 'BUG:'not in nlog and im.read_bytes()==seed
       row['stock_native_readonly']=True
      print('RO_IOMAP_ROW '+json.dumps(row),flush=True);nr+=1;im.unlink()
print(f'RO_IOMAP_PASS rows={nr}',flush=True)
