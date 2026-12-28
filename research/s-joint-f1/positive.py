#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""One module, matched ordinary mixed routes and exact capacity fallback."""
from pathlib import Path
import tempfile,hashlib,os,re,fcntl,json
import joint as gate
import oracle
from geometry_positive import stock_init,cc
fw=gate.fw;rg=fw.rg;nt=fw.nt;B=4096
def run(module,select,staged=False):
    assert os.geteuid()!=0 and module.is_file()and not module.is_symlink()
    k=Path(os.environ['RK_SWAP_MODULES']);vs,rs=rg.payload();ko=module.read_bytes()
    with tempfile.TemporaryDirectory(prefix='rntfs-private-joint-f1-normal-')as tmp:
        z=Path(tmp);native=stock_init(z);proof=[]
        cases=[(1537,47,0,2),(4099,83,777,2),(1537,47,0,1),(4099,83,777,1)]
        for idx,(n,q,tail,policy)in enumerate(cases):
            if select is not None and idx!=select:continue
            shape=idx%2;t=z/str(idx);t.mkdir();a=(n-1)*B+(tail or B);b=(q-1)*B+(tail or B)
            v=(vs[0]*2)[:a];r=rs[:b];f=gate.prep(t,bool(shape),[v]*3,r,shape);img=f['image'];seed=img.read_bytes()
            if policy==1:jobs=oracle.pressure(f,seed,[a,b])
            else:
                edge=a-(tail or B);x=f['origins'][0][1][0]*B
                jobs=[[(edge-17,17+(tail or B))],[(x-3,13)],[(a-1,1),(edge,1)],[(edge-2*B+33,2*B-33+(tail or B))],[(a-3,3)],[(x+7,17),(a-5,5)]]
            strj='{'+','.join('{'+','.join('{'+str(x)+','+str(y)+'}'for x,y in row)+'}'for row in jobs)+'}'
            half=len(jobs)//2
            opts=f'typed_delay_ms=60000 s_window_pages=2048 joint_policy={policy}'
            if not staged:opts+=' extent_submit=1 borrow_folios=1'
            body=(fw.D/'tail_guest.c').read_text().replace('typed_delay_ms=60000',opts).replace('VISIBLE',str(a)).replace('JOBS',strj)
            body=body.replace('groups[6][2]',f'groups[{len(jobs)}][2]').replace('g=m?3:0;g<(m?6:3)',f'g=m?{half}:0;g<(m?{len(jobs)}:{half})')
            body=body.replace('  ck(!close(f)&&!umount("/mnt"),"normal close");','  unsigned char end=0x5a;ck(pwrite(f,&end,1,'+str(a)+')<0&&errno==EOPNOTSUPP,"fixed EOF refusal");ck(!close(f)&&!umount("/mnt"),"normal close");')
            c=(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+'\n#include <sys/stat.h>\n'+body
            entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,cc(t,'joint-guest',c),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),('expected',0o100400,v,0,0)]
            rd=t/'init.gz';rd.write_bytes(rg.typed.newc(entries));bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
            with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,img,rd);assert 'MATCHED_EOF=PASS' in log
                stamps={int(i):(int(s)+11644473600)*10**7+int(ns)//100 for i,s,ns in re.findall(r'EOF_MARK (\d+) (\d+) (\d+)',log)}
                assert list(stamps)==list(range(1,1+sum(map(len,jobs))))
                truth,(target,scratch),routes,checkpoints=oracle.model(f,seed,[a,b],jobs,stamps,policy)
                obs=[(int(e),m,int(first),int(pages),w)for e,m,first,pages,w in re.findall(r'JOINT_ROUTE epoch=(\d+) ([SF]) first=(\d+) pages=(\d+) reason=([\w-]+)',log)]
                assert obs==routes,(obs,routes)
                assert [int(e)for e in re.findall(r'SUPER_HOME epoch=(\d+) cursor=',log)]==checkpoints
                assert {r[1]for r in obs}=={'S','F'}
                if policy==1:assert any(r[1]=='F'and r[4].endswith('capacity')for r in obs) and any(x[1]=='S'and y[1]=='F'for x,y in zip(obs[1:],obs[:-1]))
                raw=img.read_bytes()
                if raw!=truth:
                    off=next(i for i,(l,r)in enumerate(zip(raw,truth))if l!=r);raise AssertionError(('physical expected',idx,off,raw[off:off+16].hex(),truth[off:off+16].hex()))
                for name,val in [('stream.bin',target),('lab-reserved.bin',scratch),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+name)==val
                stockrd=rg.typed.native_init(t,k,native,[target,scratch]);rg.base.runvm(k,img,stockrd,readonly=True);assert img.read_bytes()==truth
            record=dict(case=idx,module_sha256=hashlib.sha256(ko).hexdigest(),logical_bytes=[a,b],allocated_pages=[n,q],opts=opts,origin=f['origins'],call_ranges=jobs,actual_routes=routes,checkpoints=checkpoints,clocks=stamps,pwrite=sum(map(len,jobs)),fsync=len(jobs),ordinary_mounts=4,full_image_sha256=hashlib.sha256(truth).hexdigest())
            proof.append(record);print('JOINT_F1_NATIVE '+json.dumps(record),flush=True)
        assert len(proof)==(4 if select is None else 1);print('JOINT_F1_ORDINARY_PASS',flush=True)
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--s-module',type=Path,required=True);p.add_argument('--case',choices=range(4),type=int)
    p.add_argument('--staged',action='store_true');a=p.parse_args();run(a.s_module,a.case,a.staged)
