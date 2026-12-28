#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Matched clean ordinary S/F1/F4 and multi-page native capacity fallback."""
from pathlib import Path
import tempfile,hashlib,os,re,fcntl,json,shutil
import multi as gate
import f4_oracle as oracle
from geometry_positive import stock_init,cc
fw=gate.fw;rg=fw.rg;nt=fw.nt;B=4096
def run(module,select=None):
    assert os.geteuid()!=0 and module.is_file()and not module.is_symlink()
    k=Path(os.environ['RK_SWAP_MODULES']);vs,rs=rg.payload();ko=module.read_bytes()
    with tempfile.TemporaryDirectory(prefix='rntfs-private-joint-f4-normal-')as tmp:
        z=Path(tmp);native=stock_init(z);proof=[]
        for shape,(n,q,tail)in enumerate([(1537,47,0),(4099,83,777)]):
            t=z/str(shape);t.mkdir();a=(n-1)*B+(tail or B);b=(q-1)*B+(tail or B)
            v=(vs[0]*2)[:a];r=rs[:b];f=gate.prep(t,bool(shape),[v]*3,r,shape);seed=f['image'].read_bytes()
            x=f['origins'][0][1][0];edge=(n-1)*B
            assert x>1 and f['origins'][0][0][1]+f['origins'][0][0][2]!=f['origins'][0][1][1]
            ordinary=[[(x*B-B+11,4*B-22)],[(x*B-7,B+14)],[(a-1,1)],[(edge-B+11,a-edge+B-11)],[(170*B+3,5*B-6)],[(x*B+1,23),(a-5,5)],[(edge-3*B+19,a-edge+3*B-19)]]
            cases=[('s',0,1,False,ordinary),('f1',2,1,False,ordinary),('f4',2,4,False,ordinary),('pressure',1,4,False,None)]
            if shape:cases.append(('staged',2,4,True,ordinary))
            # Exercise multi-block F not just on original native extents,
            # but across S's immediately selected native reserve-origin
            # coordinates and their neighboring unchanged target block.
            after=list(ordinary);after[5]=[(169*B+9,4*B-18),(a-5,5)]
            cases.append(('after-s',2,4,False,after))
            for name,policy,cap,staged,jobs in cases:
                case=f'{shape}-{name}'
                if select is not None and case!=select:continue
                if jobs is None:jobs=oracle.pressure(f,seed,[a,b])
                cdir=t/name;cdir.mkdir();img=cdir/'normal.img';shutil.copyfile(f['image'],img)
                assert img.read_bytes()==seed
                strj='{'+','.join('{'+','.join('{'+str(x)+','+str(y)+'}'for x,y in row)+'}'for row in jobs)+'}'
                half=len(jobs)//2
                opts=f'typed_delay_ms=60000 s_window_pages=2048 joint_policy={policy} joint_fixed_pages={cap}'
                if not staged:opts+=' extent_submit=1 borrow_folios=1'
                body=(fw.D/'tail_guest.c').read_text().replace('typed_delay_ms=60000',opts).replace('VISIBLE',str(a)).replace('JOBS',strj)
                body=body.replace('groups[6][2]',f'groups[{len(jobs)}][2]').replace('g=m?3:0;g<(m?6:3)',f'g=m?{half}:0;g<(m?{len(jobs)}:{half})')
                body=body.replace('ck(!fsync(f),"durable DATA");','struct timespec ta,tb;ck(!clock_gettime(CLOCK_MONOTONIC,&ta)&&!fsync(f)&&!clock_gettime(CLOCK_MONOTONIC,&tb),"durable DATA");printf("F4_FSYNC_NS %u %llu\\n",g,(unsigned long long)((tb.tv_sec-ta.tv_sec)*1000000000LL+tb.tv_nsec-ta.tv_nsec));')
                body=body.replace('  ck(!close(f)&&!umount("/mnt"),"normal close");','  unsigned char end=0x5a;ck(pwrite(f,&end,1,'+str(a)+')<0&&errno==EOPNOTSUPP,"fixed EOF refusal");ck(!close(f)&&!umount("/mnt"),"normal close");')
                # Guest serial stdout and printk can interleave at individual
                # characters. Submit each exact measurement as one printk
                # record instead, preserving the route log and SI witnesses.
                body=body.replace('printf("EOF_MARK','report("EOF_MARK').replace('printf("F4_FSYNC_NS','report("F4_FSYNC_NS')
                report=r'''#include <stdarg.h>
static void report(const char *fmt,...){
 char b[160]="<6>";va_list ap;va_start(ap,fmt);int n=vsnprintf(b+3,sizeof(b)-3,fmt,ap);va_end(ap);
 int fd=open("/dev/kmsg",O_WRONLY);ck(fd>=0&&n>0&&n<(int)sizeof(b)-3&&write(fd,b,n+3)==n+3&&!close(fd),"witness");
}
'''
                c=(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+'\n#include <sys/stat.h>\n'+report+body
                entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,cc(cdir,'multi-guest',c),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),('expected',0o100400,v,0,0)]
                rd=cdir/'init.gz';rd.write_bytes(rg.typed.newc(entries));bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
                with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                    fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,img,rd);assert 'MATCHED_EOF=PASS' in log
                    stamps={int(i):(int(s)+11644473600)*10**7+int(ns)//100 for i,s,ns in re.findall(r'EOF_MARK (\d+) (\d+) (\d+)',log)}
                    times=[(int(i),int(ns))for i,ns in re.findall(r'F4_FSYNC_NS (\d+) (\d+)',log)]
                    assert list(stamps)==list(range(1,1+sum(map(len,jobs)))) and [i for i,_ in times]==list(range(len(jobs)))
                    truth,(target,scratch),routes,checkpoints=oracle.model(f,seed,[a,b],jobs,stamps,policy,cap)
                    obs=[(int(e),m,int(first),int(pages),w)for e,m,first,pages,w in re.findall(r'JOINT_ROUTE epoch=(\d+) ([SF]) first=(\d+) pages=(\d+) reason=([\w-]+)',log)]
                    assert obs==routes,(obs,routes)
                    assert [int(e)for e in re.findall(r'SUPER_HOME epoch=(\d+) cursor=',log)]==checkpoints
                    if name=='s':assert {r[1]for r in obs}=={'S'}
                    else:assert {r[1]for r in obs}=={'S','F'}
                    if name in ('f4','staged','after-s'):
                        assert {r[3]for r in obs if r[1]=='F'}=={1,2,3,4}
                        assert obs[0][1:4]==('F',x-1,4) and obs[-1][1:4]==('F',n-4,4)
                        if name=='after-s':assert obs[4][1:4]==('S',170,5) and obs[5][1:4]==('F',169,4)
                    if policy==1:
                        assert any(r[1]=='F'and r[3]==4 and r[4].endswith('capacity')for r in obs) and any(x[1]=='S'and y[1]=='F'for x,y in zip(obs[1:],obs[:-1]))
                    raw=img.read_bytes()
                    if raw!=truth:
                        off=next(i for i,(l,r)in enumerate(zip(raw,truth))if l!=r);raise AssertionError(('physical expected',case,off,raw[off:off+16].hex(),truth[off:off+16].hex()))
                    for filename,val in [('stream.bin',target),('lab-reserved.bin',scratch),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+filename)==val
                    stockrd=rg.typed.native_init(cdir,k,native,[target,scratch]);rg.base.runvm(k,img,stockrd,readonly=True);assert img.read_bytes()==truth
                record=dict(case=case,module_sha256=hashlib.sha256(ko).hexdigest(),seed_sha256=hashlib.sha256(seed).hexdigest(),logical_bytes=[a,b],allocated_pages=[n,q],opts=opts,origin=f['origins'],call_ranges=jobs,actual_routes=routes,checkpoints=checkpoints,clocks=stamps,pwrite=sum(map(len,jobs)),fsync=len(jobs),fsync_ns=[v for _,v in times],ordinary_mounts=4,full_image_sha256=hashlib.sha256(truth).hexdigest())
                proof.append(record);print('JOINT_F4_NATIVE '+json.dumps(record),flush=True)
        assert len(proof)==(11 if select is None else 1);print('JOINT_F4_ORDINARY_PASS',flush=True)
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--s-module',type=Path,required=True);p.add_argument('--case');a=p.parse_args();run(a.s_module,a.case)
