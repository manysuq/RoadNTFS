#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary timed worker checkpoint witness, not a fault test."""
import argparse,fcntl,hashlib,json,os,re,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'s-separate-layout'))
import layout as gate
import layout_oracle as oracle
from geometry_positive import stock_init,cc
fw=gate.fw;rg=fw.rg;nt=fw.nt;B=4096
def sha(x):return hashlib.sha256(x).hexdigest()
def run(module,packing=False):
    assert os.geteuid()!=0 and module.is_file()and not module.is_symlink()
    k=Path(os.environ['RK_SWAP_MODULES']);vs,rs=rg.payload();ko=module.read_bytes()
    a=4098*B+777;b=82*B+777;v=(vs[0]*2)[:a];r=rs[:b]
    with tempfile.TemporaryDirectory(prefix='rntfs-private-fixed-worker-')as tmp:
        z=Path(tmp);native=stock_init(z);p=z/'input';p.mkdir()
        f=gate.prep(p,True,[v]*3,r,1);img=f['image'];seed=img.read_bytes()
        x=f['origins'][0][1][0]
        jobs=[[(x*B-B+11,4*B-22)],[(x*B-7,B+14)],[(a-1,1)],[(a-5,5)]]
        rawjobs='{'+','.join('{'+str(off)+','+str(n)+'}'for [(off,n)]in jobs)+'}'
        body=Path(__file__).with_name('worker_guest.c').read_text().replace('JOBS',rawjobs).replace('VISIBLE',str(a)).replace('PACK_OPTION','joint_fixed_pack=1'if packing else '')
        exe=cc(z,'worker',(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+'\n'+body)
        rd=z/'worker.gz';rd.write_bytes(rg.typed.newc([('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),('expected',0o100400,v,0,0)]))
        bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
        with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
            fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,img,rd)
            assert 'WORKER_ORDINARY=PASS'in log
            stamps={int(i):int(s)for i,s in re.findall(r'WORKER_TIME (\d+) (\d+)',log)}
            drains=[int(i)for i in re.findall(r'WORKER_DRAIN (\d+)',log)]
            assert list(stamps)==drains==list(range(1,1+len(jobs)))
            truth,(target,scratch),routes,checkpoints,homes,layouts=oracle.model(f,seed,[a,b],jobs,stamps,2,4,True,one_mount=True,fixed_pipeline=True,fixed_worker=True,fixed_pack=packing)
            assert drains==checkpoints and all(q[1]=='F'for q in routes)
            assert img.read_bytes()==truth
            for name,want in [('stream.bin',target),('lab-reserved.bin',scratch),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+name)==want
            stockrd=rg.typed.native_init(z,k,native,[target,scratch]);rg.base.runvm(k,img,stockrd,readonly=True);assert img.read_bytes()==truth
        print('WORKER_RESULT '+json.dumps(dict(module_sha256=sha(ko),guest_sha256=sha(exe),seed_sha256=sha(seed),full_image_sha256=sha(truth),logical_bytes=[a,b],call_ranges=jobs,clocks=stamps,route=routes,checkpoints=checkpoints,observed_worker_drains=drains,packed=packing,stock_readonly=True,exact_image=True)))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--s-module',type=Path,required=True);p.add_argument('--packing',action='store_true');a=p.parse_args();run(a.s_module,a.packing)
