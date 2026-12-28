#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Same RTL5 module/seed: legacy/grouped/exact live native census witness."""
from pathlib import Path
import tempfile,hashlib,os,re,fcntl,json,shutil,sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"s-separate-layout"))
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
def native_counts(f,logical,routes):
    n,k=((a+B-1)//B for a in logical);tail=logical[0]%B
    lcn=oracle.flatten(f['origins'][0])+oracle.flatten(f['origins'][1])
    T=list(range(n));Q=list(range(n,n+k));result=[]
    for _,kind,start,count,_ in routes:
        if kind=='S':
            for j in range(count):
                v=start+j;slot=k-1 if tail and v==n-1 else j
                T[v],Q[slot]=Q[slot],T[v]
        result.append(len(oracle.compact([lcn[c]for c in T])))
    return result
def run(module,select=None,reverse=False,dual=False,fixed_wave=False,fixed_pipeline=False,fixed_pack=False,fixed_late=False,late_pair=False,s_layout=0):
    assert os.geteuid()!=0 and module.is_file()and not module.is_symlink()
    k=Path(os.environ['RK_SWAP_MODULES']);vs,rs=rg.payload();ko=module.read_bytes()
    with tempfile.TemporaryDirectory(prefix='rntfs-private-census-ordinary-')as tmp:
        z=Path(tmp);native=stock_init(z);results=[]
        for shape,(n,q,tail)in enumerate([(1537,47,0),(4099,83,777),(4099,83,777),(4099,2048,2049)]):
            if select is not None and not select.startswith(f'{shape}-'):continue
            t=z/str(shape);t.mkdir();a=(n-1)*B+(tail or B);b=(q-1)*B+(tail or B)
            v=(vs[0]*2)[:a];r=rs[:b];f=gate.prep(t,shape in (1,2),[v]*3,r,1 if shape in (1,2)else 0,bystanders=1024 if shape==2 else 0);seed=f['image'].read_bytes()
            x=f['origins'][0][1][0];edge=(n-1)*B
            assert x>1 and f['origins'][0][0][1]+f['origins'][0][0][2]!=f['origins'][0][1][1]
            ordinary=[[(x*B-B+11,4*B-22)],[(x*B-7,B+14)],[(a-1,1)],[(edge-B+11,a-edge+B-11)],[(170*B+3,5*B-6)],[(169*B+9,4*B-18),(a-5,5)],[(edge-3*B+19,a-edge+3*B-19)]]
            cases=[('mixed',2,4,False,ordinary)]if shape==0 else [(('dense'if shape==2 else 'pressure'),1,4,False,None)]
            if shape==3:
                huge=list(ordinary)
                huge[4]=[(edge-2046*B+33,2046*B-33+tail)]
                huge[5]=[(edge-2047*B+9,4*B-18),(a-5,5)]
                cases=[('wide',2,4,True,huge)]
            for name,policy,cap,staged,jobs in cases:
                case=f'{shape}-{name}'
                if select is not None and case!=select:continue
                if jobs is None:jobs=oracle.pressure(f,seed,[a,b])
                cdir=t/name;cdir.mkdir()
                strj='{'+','.join('{'+','.join('{'+str(x)+','+str(y)+'}'for x,y in row)+'}'for row in jobs)+'}'
                half=len(jobs)//2
                opts=f'typed_delay_ms=60000 s_window_pages=2048 joint_policy={policy} joint_fixed_pages={cap} admission_mode=1 census_mode=CENSUS_MODE census_trace=1 admission_trace=1'
                if not staged:opts+=' extent_submit=1 borrow_folios=1'
                if fixed_wave or fixed_pipeline:opts+=' joint_fixed_wave=1 joint_fixed_trace=1'
                if fixed_pipeline:opts+=' joint_fixed_pipeline=1'
                if fixed_pack:opts+=' joint_fixed_pack=1'
                if fixed_late or late_pair:opts+=' joint_fixed_late_checkpoint=LATE_MODE'
                if s_layout:opts+=f' joint_s_layout={s_layout}'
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
                body=body.replace('printf("EOF_MARK','report("EOF_MARK').replace('printf("EOF_ACK %u\\n",g);','')
                if fixed_pipeline:
                    # Drop clean cache pages after each ordinary fsync;
                    # the subsequent full read must reconstruct native
                    # current data even with C lagging. Next partial RMW
                    # cannot rely on stale pre-write pagecache bytes.
                    readback=f'ck(pread(f,actual,{a}+1,0)=={a}&&!memcmp(actual,expect,{a}),"post-ACK data");'
                    assert body.count(readback)==1
                    body=body.replace(readback,'ck(!posix_fadvise(f,0,0,POSIX_FADV_DONTNEED),"clean cache drop");'+readback)
                c=(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+'\n#include <sys/stat.h>\n'+REPORT+body
                pair=[]
                # Alternate order by case and layout so new does not
                # always receive the second warmed QEMU invocation.
                order=[0,1,2]if shape%2==0 else [2,0,1]
                if reverse:order.reverse()
                if dual:order=[3]
                if fixed_wave or fixed_pipeline:order=[2]
                variants=[(mode,fixed_late)for mode in order]
                if late_pair:variants=[(2,v)for v in ([True,False]if reverse else [False,True])]
                for mode,late in variants:
                    d=cdir/(str(mode)+('-late'if late else '-early'));d.mkdir();img=d/'normal.img';shutil.copyfile(f['image'],img)
                    active=dict(f,image=img)
                    initial=img.read_bytes();assert initial==seed
                    exe=cc(d,'affine-guest',c.replace('CENSUS_MODE',str(mode)).replace('LATE_MODE',str(int(late))))
                    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,active['regpin'],0,0),('expected',0o100400,v,0,0)]
                    rd=d/'init.gz';rd.write_bytes(rg.typed.newc(entries));bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
                    with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                        fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,img,rd);assert 'MATCHED_EOF=PASS' in log
                        stamps={int(i):(int(s)+11644473600)*10**7+int(ns)//100 for i,s,ns in re.findall(r'EOF_MARK (\d+) (\d+) (\d+)',log)}
                        times=[(int(i),int(ns))for i,ns in re.findall(r'LAYOUT_FSYNC (\d+) (\d+)',log)]
                        ios=[tuple(map(int,row))for row in re.findall(r'LAYOUT_IO (\d+) (\d+) (\d+) (\d+) (\d+) (\d+) (\d+)',log)]
                        assert list(stamps)==list(range(1,1+sum(map(len,jobs)))) and [i for i,_ in times]==list(range(len(jobs))) and [x[0]for x in ios]==list(range(4))
                        assert all(stamp//10**7==11644473600+2000000000-i*7200 for i,stamp in stamps.items())
                        packs=[];slots=[];nruns=[]
                        truth,(target,scratch),routes,checkpoints,homes,layouts=oracle.model(active,initial,[a,b],jobs,stamps,policy,cap,True,fixed_pipeline=fixed_pipeline,fixed_pack=fixed_pack,fixed_late=late,packed_witness=packs,s_layout=s_layout,slot_witness=slots,native_run_witness=nruns)
                        obs=[(int(e),m,int(first),int(pages),w)for e,m,first,pages,w in re.findall(r'JOINT_ROUTE epoch=(\d+) ([SF]) first=(\d+) pages=(\d+) reason=([\w-]+)',log)]
                        assert obs==routes,(case,mode,obs,routes)
                        if fixed_wave or fixed_pipeline:
                            transport=[tuple(map(int,x))for x in re.findall(r'F4_TRANSPORT wave=(\d+) payload_pages=(\d+) home_pages=(\d+) completion_groups=(\d+)',log)]
                            assert transport==[(1,stored,n,2)for (_,raw,stored,used),n in zip(packs,[r[3]for r in routes if r[1]=='F'])]
                            assert len(packs)==sum(r[1]=='F'for r in routes)
                        refault=[];stable=[]
                        if fixed_pipeline:
                            assert [int(e)for e in re.findall(r'F_PIPE_ACK epoch=(\d+) checkpoint=',log)]==[e for e,m,_,_,_ in routes if m=='F']
                            stable=[int(e)for e in re.findall(r'F_PIPE_PRIOR_STABLE epoch=(\d+)',log)]
                            refault=[tuple(map(int,x))for x in re.findall(r'F_PIPE_REFAULT epoch=(\d+) vcn=(\d+)',log)]
                            assert (refault or all(r[1]=='S'for r in routes)) and all(any(e==gen and m=='F' and v<=page<v+n for e,m,v,n,why in routes)for gen,page in refault)
                        assert [int(e)for e in re.findall(r'SUPER_HOME epoch=(\d+) cursor=',log)]==checkpoints
                        assert [(int(w),int(s))for w,s in re.findall(r'JOINT_NATIVE_HOME pages=(\d+) skipped=(\d+)',log)]==homes
                        expected_runs=[x[0]for x in nruns]
                        if s_layout:assert [(int(e),int(q))for e,q in re.findall(r'S_INTERVAL epoch=(\d+) reserve=(\d+)',log)]==slots
                        else:assert expected_runs==native_counts(active,[a,b],routes)
                        proof=[tuple(map(int,x))for x in re.findall(r'NATIVE_PROOF mode=(\d+) pages=(\d+) runs=(\d+) lookups=(\d+) ns=(\d+)',log)]
                        admit=[tuple(map(int,x))for x in re.findall(r'NATIVE_ADMIT checkpoint_ns=(\d+) parser_ns=(\d+) proof_ns=(\d+) audit_ns=(\d+) total_ns=(\d+)',log)]
                        assert len(admit)==len(routes) and len(proof)==len(routes)
                        assert [x[2]for x in proof]==expected_runs and all(x[0]==1 and x[1]==n for x in proof)
                        census=[tuple(map(int,x))for x in re.findall(r'CENSUS_AUDIT mode=(\d+) records=(\d+) reads=(\d+) decoded=(\d+) compared=(\d+) hit=(\d+) full=(\d+) blocks=(\d+) memory=(\d+) ns=(\d+) rc=(-?\d+)',log)]
                        assert len(census)==len(routes)+4 and all(x[0]==mode and x[-1]==0 for x in census),(case,mode,census)
                        assert len({x[1]for x in census})==1 and (shape!=2 or census[0][1]>=1024)
                        if mode in (0,1):assert all(x[5]==0 and x[6]==1 for x in census)
                        else:
                            assert sum(x[5]for x in census)==len(routes),(mode,census)
                            assert sum(x[6]for x in census)==(4 if mode==2 else len(routes)+8)
                            assert all((x[3]==2 and x[6]==0 and x[4]>0)for x in census if mode==2 and x[5])
                        if mode==0:assert all(x[7]==0 and x[8]==0 for x in census)
                        if mode==1:assert all(x[7]==x[2] and x[2]>0 and x[8]>0 for x in census)
                        if name in ('pressure','dense'):
                            if s_layout:assert max(expected_runs)>32
                            else:assert any(r[1]=='F'and r[3]==4 and r[4].endswith('capacity')for r in obs)
                        if name=='wide':assert any(r[1]=='S'and r[3]==2047 for r in obs)
                        raw=img.read_bytes()
                        if raw!=truth:
                            off=next(i for i,(l,r)in enumerate(zip(raw,truth))if l!=r);raise AssertionError(('physical expected',case,separate,off,raw[off:off+16].hex(),truth[off:off+16].hex()))
                        for filename,val in [('stream.bin',target),('lab-reserved.bin',scratch),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+filename)==val
                        stockrd=rg.typed.native_init(d,k,native,[target,scratch]);rg.base.runvm(k,img,stockrd,readonly=True);assert img.read_bytes()==truth
                    record=dict(case=case,mode=mode,module_sha256=hashlib.sha256(ko).hexdigest(),common_source_sha256=hashlib.sha256(seed).hexdigest(),logical_bytes=[a,b],allocated_pages=[n,q],groups=len(f['plans']),opts=opts.replace("CENSUS_MODE",str(mode)).replace("LATE_MODE",str(int(late))),fixed_pack=fixed_pack,late_checkpoint=late,s_layout=s_layout,slot_witness=slots,native_runs=nruns,pack_witness=packs,refault=refault,prior_home_stable=stable,origin=f['origins'],call_ranges=jobs,actual_routes=routes,checkpoints=checkpoints,home_groups=homes,layout_counts=layouts,clocks=stamps,pwrite=sum(map(len,jobs)),fsync=len(jobs),fsync_ns=[v for _,v in times],per_mount_io=ios,ordinary_mounts=4,proof=proof,admit=admit,census=census,native_logical_sha256=[hashlib.sha256(x).hexdigest()for x in (target,scratch)],full_image_sha256=hashlib.sha256(truth).hexdigest())
                    pair.append(record);results.append(record);print('CENSUS_NATIVE '+json.dumps(record),flush=True)
                if late_pair:
                    early,late=sorted(pair,key=lambda r:r['late_checkpoint'])
                    assert len(pair)==2 and not early['late_checkpoint']and late['late_checkpoint']
                    assert all(early[k]==late[k]for k in ('common_source_sha256','actual_routes','layout_counts','call_ranges','native_logical_sha256'))
                    assert len(late['prior_home_stable'])>=len(early['prior_home_stable'])
                    print('LATE_PAIR '+json.dumps(dict(case=case,checkpoints=[x['checkpoints']for x in [early,late]],prior_stable=[x['prior_home_stable']for x in [early,late]],total_write_sectors=[sum(y[4]for y in x['per_mount_io'])for x in [early,late]],total_flush=[sum(y[5]for y in x['per_mount_io'])for x in [early,late]],fsync_ns=[sum(x['fsync_ns'])for x in [early,late]],warm_ns=[sum(y[3]for y in x['per_mount_io'])for x in [early,late]])),flush=True)
                    continue
                if dual or fixed_wave or fixed_pipeline:
                    assert len(pair)==1;continue
                base,grouped,witness=sorted(pair,key=lambda v:v['mode'])
                assert [x['mode']for x in (base,grouped,witness)]==[0,1,2]
                for other in (grouped,witness):
                    assert all(base[k]==other[k]for k in ('actual_routes','layout_counts','checkpoints','call_ranges','common_source_sha256','native_logical_sha256','home_groups'))
                rows=(base,grouped,witness)
                print('CENSUS_PAIR '+json.dumps(dict(case=case,records=base['census'][0][1],reads=[sum(y[2]for y in x['census'])for x in rows],decode=[sum(y[3]for y in x['census'])for x in rows],hits=[sum(y[5]for y in x['census'])for x in rows],full=[sum(y[6]for y in x['census'])for x in rows],memory=[max(y[8]for y in x['census'])for x in rows],census_ns=[sum(y[9]for y in x['census'])for x in rows],audit_ns=[sum(y[3]for y in x['admit'])for x in rows],admit_ns=[sum(y[4]for y in x['admit'])for x in rows],total_write_sectors=[sum(y[4]for y in x['per_mount_io'])for x in rows],total_flush=[sum(y[5]for y in x['per_mount_io'])for x in rows],fsync_ns=[sum(x['fsync_ns'])for x in rows],warm_ns=[sum(y[3]for y in x['per_mount_io'])for x in rows])),flush=True)
        assert len(results)==(2 if late_pair else (4 if dual or fixed_wave or fixed_pipeline else 12)if select is None else (1 if dual or fixed_wave or fixed_pipeline else 3))
        print('CENSUS_ORDINARY_PASS',flush=True)
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--s-module',type=Path,required=True);p.add_argument('--case');p.add_argument('--reverse',action='store_true');p.add_argument('--dual',action='store_true');p.add_argument('--fixed-wave',action='store_true');p.add_argument('--fixed-pipeline',action='store_true');p.add_argument('--fixed-pack',action='store_true');p.add_argument('--fixed-late',action='store_true');p.add_argument('--late-pair',action='store_true');p.add_argument('--s-layout',type=int,choices=(0,1,2),default=0);a=p.parse_args();assert sum((a.dual,a.fixed_wave,a.fixed_pipeline))<=1;assert not(a.fixed_pack or a.fixed_late or a.late_pair)or a.fixed_pipeline;assert not a.late_pair or a.case in ('1-pressure','2-dense');assert not(a.fixed_late and a.late_pair);run(a.s_module,a.case,a.reverse,a.dual,a.fixed_wave,a.fixed_pipeline,a.fixed_pack,a.fixed_late,a.late_pair,a.s_layout)
