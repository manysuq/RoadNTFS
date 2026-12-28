#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary paired RTJ4/RTL5: same native allocation and logical jobs."""
from pathlib import Path
import tempfile,hashlib,os,re,fcntl,json,shutil
import layout as gate
import layout_oracle as oracle
from geometry_positive import stock_init,cc
fw=gate.fw;rg=fw.rg;nt=fw.nt;B=4096
REPORT=r'''#include <stdarg.h>
static void report(const char *fmt,...){
 char b[256]="<6>";va_list ap;va_start(ap,fmt);int n=vsnprintf(b+3,sizeof(b)-3,fmt,ap);va_end(ap);
 int fd=open("/dev/kmsg",O_WRONLY);ck(fd>=0&&n>0&&n<(int)sizeof(b)-3&&write(fd,b,n+3)==n+3&&!close(fd),"witness");
}
'''
def run(base_module,module,select=None,reverse=False):
    assert os.geteuid()!=0 and all(p.is_file()and not p.is_symlink()for p in (base_module,module))
    k=Path(os.environ['RK_SWAP_MODULES']);vs,rs=rg.payload();mods=[base_module.read_bytes(),module.read_bytes()]
    with tempfile.TemporaryDirectory(prefix='rntfs-private-layout-ordinary-')as tmp:
        z=Path(tmp);native=stock_init(z);proof=[]
        for shape,(n,q,tail)in enumerate([(1537,47,0),(4099,83,777)]):
            t=z/str(shape);t.mkdir();a=(n-1)*B+(tail or B);b=(q-1)*B+(tail or B)
            v=(vs[0]*2)[:a];r=rs[:b];f=gate.multi.prep(t,bool(shape),[v]*3,r,shape);seed=f['image'].read_bytes()
            x=f['origins'][0][1][0];edge=(n-1)*B
            assert x>1 and f['origins'][0][0][1]+f['origins'][0][0][2]!=f['origins'][0][1][1]
            ordinary=[[(x*B-B+11,4*B-22)],[(x*B-7,B+14)],[(a-1,1)],[(edge-B+11,a-edge+B-11)],[(170*B+3,5*B-6)],[(169*B+9,4*B-18),(a-5,5)],[(edge-3*B+19,a-edge+3*B-19)]]
            only=[ordinary[0] if j%2==0 else ordinary[-1] for j in range(16)]
            cases=[('mixed',2,4,False,ordinary),('s',0,4,False,ordinary),('fixed-only',2,4,False,only),('pressure',1,4,False,None)]
            if shape:cases.append(('staged',2,4,True,ordinary))
            for name,policy,cap,staged,jobs in cases:
                case=f'{shape}-{name}'
                if select is not None and case!=select:continue
                if jobs is None:jobs=oracle.pressure(f,seed,[a,b])
                cdir=t/name;cdir.mkdir()
                strj='{'+','.join('{'+','.join('{'+str(x)+','+str(y)+'}'for x,y in row)+'}'for row in jobs)+'}'
                half=len(jobs)//2
                opts=f'typed_delay_ms=60000 s_window_pages=2048 joint_policy={policy} joint_fixed_pages={cap}'
                if not staged:opts+=' extent_submit=1 borrow_folios=1'
                body=(fw.D/'tail_guest.c').read_text().replace('typed_delay_ms=60000',opts).replace('VISIBLE',str(a)).replace('JOBS',strj)
                body=body.replace('groups[6][2]',f'groups[{len(jobs)}][2]').replace('g=m?3:0;g<(m?6:3)',f'g=m?{half}:0;g<(m?{len(jobs)}:{half})')
                body=body.replace('for (unsigned m=0;m<4;m++){','for (unsigned m=0;m<4;m++){\\n  struct io begin=used();uint64_t total_start=ns();'.replace('\\n','\n'))
                body=body.replace('  if(m==0||m==2)for','  struct io warm=used();uint64_t warm_start=ns();\n  if(m==0||m==2)for')
                body=body.replace('ck(!fsync(f),"durable DATA");','uint64_t t0=ns();ck(!fsync(f),"durable DATA");report("LAYOUT_FSYNC %u %llu\\n",g,(unsigned long long)(ns()-t0));')
                body=body.replace('  ck(!close(f)&&!umount("/mnt"),"normal close");','''  struct io part=used();uint64_t warm_ns=ns()-warm_start;
  unsigned char end=0x5a;ck(pwrite(f,&end,1,'''+str(a)+''')<0&&errno==EOPNOTSUPP,"fixed EOF refusal");
  ck(!close(f)&&!umount("/mnt"),"normal close");
  struct io all=used();report("LAYOUT_IO %u %llu %llu %llu %llu %llu %llu\\n",m,
   part.wr-warm.wr,part.fl-warm.fl,(unsigned long long)warm_ns,
   all.wr-begin.wr,all.fl-begin.fl,(unsigned long long)(ns()-total_start));''')
                body=body.replace('printf("EOF_MARK','report("EOF_MARK')
                c=(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+'\n#include <sys/stat.h>\n'+REPORT+body
                exe=cc(cdir,'layout-guest',c);pair=[]
                # Alternate order by case and layout so new does not
                # always receive the second warmed QEMU invocation.
                order=[False,True]if (shape+list(x[0]for x in cases).index(name))%2==0 else [True,False]
                if reverse:order.reverse()
                for separate in order:
                    d=cdir/('new' if separate else 'old');d.mkdir();img=d/'normal.img';shutil.copyfile(f['image'],img)
                    active=dict(f,image=img);ko=mods[int(separate)]
                    assert img.read_bytes()==seed
                    if separate:gate.convert(active)
                    initial=img.read_bytes()
                    if separate:
                        ctl=f['ranges'][2];assert initial[:ctl]==seed[:ctl] and initial[ctl+38*B:]==seed[ctl+38*B:]
                    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,active['regpin'],0,0),('expected',0o100400,v,0,0)]
                    rd=d/'init.gz';rd.write_bytes(rg.typed.newc(entries));bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
                    with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                        fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,img,rd);assert 'MATCHED_EOF=PASS' in log
                        stamps={int(i):(int(s)+11644473600)*10**7+int(ns)//100 for i,s,ns in re.findall(r'EOF_MARK (\d+) (\d+) (\d+)',log)}
                        times=[(int(i),int(ns))for i,ns in re.findall(r'LAYOUT_FSYNC (\d+) (\d+)',log)]
                        ios=[tuple(map(int,row))for row in re.findall(r'LAYOUT_IO (\d+) (\d+) (\d+) (\d+) (\d+) (\d+) (\d+)',log)]
                        assert list(stamps)==list(range(1,1+sum(map(len,jobs)))) and [i for i,_ in times]==list(range(len(jobs))) and [x[0]for x in ios]==list(range(4))
                        assert all(stamp//10**7==11644473600+2000000000-i*7200 for i,stamp in stamps.items())
                        truth,(target,scratch),routes,checkpoints,homes,layouts=oracle.model(active,initial,[a,b],jobs,stamps,policy,cap,separate)
                        obs=[(int(e),m,int(first),int(pages),w)for e,m,first,pages,w in re.findall(r'JOINT_ROUTE epoch=(\d+) ([SF]) first=(\d+) pages=(\d+) reason=([\w-]+)',log)]
                        assert obs==routes,(case,separate,obs,routes)
                        assert [int(e)for e in re.findall(r'SUPER_HOME epoch=(\d+) cursor=',log)]==checkpoints
                        if separate:assert [(int(w),int(s))for w,s in re.findall(r'JOINT_NATIVE_HOME pages=(\d+) skipped=(\d+)',log)]==homes
                        if name=='fixed-only':
                            assert set(x[1]for x in obs)=={'F'} and layouts[-1]==0
                            pos,base=oracle.records(active,initial)
                            assert (truth[pos[1]:pos[1]+1024]==base[1])==separate
                        if name=='s':assert len(set(layouts))==len(obs)
                        if name=='pressure':assert any(r[1]=='F'and r[3]==4 and r[4].endswith('capacity')for r in obs)
                        raw=img.read_bytes()
                        if raw!=truth:
                            off=next(i for i,(l,r)in enumerate(zip(raw,truth))if l!=r);raise AssertionError(('physical expected',case,separate,off,raw[off:off+16].hex(),truth[off:off+16].hex()))
                        for filename,val in [('stream.bin',target),('lab-reserved.bin',scratch),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+filename)==val
                        stockrd=rg.typed.native_init(d,k,native,[target,scratch]);rg.base.runvm(k,img,stockrd,readonly=True);assert img.read_bytes()==truth
                    record=dict(case=case,format='RTL5'if separate else 'RTJ4',module_sha256=hashlib.sha256(ko).hexdigest(),common_source_sha256=hashlib.sha256(seed).hexdigest(),logical_bytes=[a,b],allocated_pages=[n,q],groups=len(f['plans']),opts=opts,origin=f['origins'],call_ranges=jobs,actual_routes=routes,checkpoints=checkpoints,home_groups=homes,layout_counts=layouts,clocks=stamps,pwrite=sum(map(len,jobs)),fsync=len(jobs),fsync_ns=[v for _,v in times],per_mount_io=ios,ordinary_mounts=4,native_logical_sha256=[hashlib.sha256(x).hexdigest()for x in (target,scratch)],full_image_sha256=hashlib.sha256(truth).hexdigest())
                    pair.append(record);proof.append(record);print('LAYOUT_NATIVE '+json.dumps(record),flush=True)
                old,new=sorted(pair,key=lambda v:v['format'])
                assert old['format']=='RTJ4' and new['format']=='RTL5'
                # Each guest independently checks exact observed native SI; a VM tick can change its subsecond stamp between otherwise identical runs.
                assert all(old[k]==new[k]for k in ('actual_routes','layout_counts','checkpoints','call_ranges','common_source_sha256','native_logical_sha256'))
                print('LAYOUT_PAIR '+json.dumps(dict(case=case,home_pages=[sum(h[0]for h in x['home_groups']) for x in (old,new)],skip_pages=sum(h[1]for h in new['home_groups']),total_write_sectors=[sum(y[4]for y in x['per_mount_io'])for x in (old,new)],total_flush=[sum(y[5]for y in x['per_mount_io'])for x in (old,new)],warm_write_sectors=[sum(y[1]for y in x['per_mount_io'])for x in (old,new)],warm_flush=[sum(y[2]for y in x['per_mount_io'])for x in (old,new)],fsync_ns=[sum(x['fsync_ns'])for x in (old,new)],warm_ns=[sum(y[3]for y in x['per_mount_io'])for x in (old,new)])),flush=True)
        assert len(proof)==(18 if select is None else 2);print('LAYOUT_ORDINARY_PASS',flush=True)
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base-module',type=Path,required=True);p.add_argument('--s-module',type=Path,required=True);p.add_argument('--case');p.add_argument('--reverse',action='store_true');a=p.parse_args();run(a.base_module,a.s_module,a.case,a.reverse)
