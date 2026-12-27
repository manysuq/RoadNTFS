#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Balanced 27 mixed O_DSYNC calls at identical locations; include drain, plus checked native records."""
import layout
import normal,policy_oracle as o
from pathlib import Path
import tempfile,subprocess as sp,os,shutil,re,json,struct,hashlib,statistics,math
rg=layout.rg;p=layout.policy;j=layout.j;nt=rg.nt;B=4096
def app(t):
    s=(rg.HERE/'range_bench_init.c').read_text();s=s[:s.index('int main(void)')]+r'''
int main(void){if(getpid()!=1)return 125;setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");ctl("/proc/sys/vm/dirty_bytes","134217728\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 int native=access("/nls_utf8.ko",F_OK)==0;
 if(native){module("/nls_utf8.ko","");module("/ntfs3.ko","");}else module("/rust_ntfs.ko",access("/s-only",F_OK)?"typed_delay_ms=60000 joint_auto=1":"typed_delay_ms=60000");
 unsigned ops[]={OFFSETS};unsigned char bytes[2*B];uint64_t ack[27];
 struct io pre=used();uint64_t begin=ns();
 ck(!mount("/dev/vda","/mnt",native?"ntfs3":"rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,native?"iocharset=utf8":"experimental_overwrite"),"mount");
 int f=open("/mnt/stream.bin",O_RDWR|O_DSYNC);ck(f>=0,"target");struct io warm=used();uint64_t start=ns();
 for(unsigned ix=0;ix<27;ix++){unsigned v=ops[ix];
  for(unsigned j=0;j<2*B;j++)bytes[j]=(unsigned char)((ix+1)*31+(v+j/B)*13+(j%B)*7);
  uint64_t before=ns();ck(pwrite(f,bytes,sizeof(bytes),(off_t)v*B)==(ssize_t)sizeof(bytes),"single O_DSYNC");ck(!fsync(f),"explicit fsync");ack[ix]=ns()-before;
 }
 struct io a=used();uint64_t fs=ns();ck(!close(f),"close");ck(!umount("/mnt"),"drain");struct io z=used();uint64_t end=ns();
 printf("JTIME mount_ns=%llu ack_window_ns=%llu total_ns=%llu mount_to_drain_ns=%llu mount_rd=%llu work_rd=%llu work_wr=%llu work_fl=%llu drain_wr=%llu drain_fl=%llu\n",(unsigned long long)(start-begin),(unsigned long long)(fs-start),(unsigned long long)(end-start),(unsigned long long)(end-begin),warm.rd-pre.rd,z.rd-warm.rd,z.wr-warm.wr,z.fl-warm.fl,z.wr-a.wr,z.fl-a.fl);
 for(unsigned i=0;i<27;i++)printf("ACK_CLOCK e=%u ns=%llu\n",i+1,(unsigned long long)ack[i]);stop(1);return 0;}
'''
    c=t/'pid1.c';exe=t/'pid1';c.write_text(s.replace('OFFSETS',','.join(str(v) for v,_ in o.ops)))
    sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror','-Wno-misleading-indentation',c,'-o',exe],check=True)
    return exe.read_bytes()
def run(plugins=None):
    assert __debug__ and os.geteuid()!=0;k=Path(os.environ['RK_SWAP_MODULES']).resolve();v,res=rg.payload();res=res[:64*B]
    with tempfile.TemporaryDirectory(prefix='rntfs-private-layout-') as name:
        d=Path(name);exe=app(d);f=j.generate(d,True,v,res);seed=f['image'];raw=seed.read_bytes();c=f['ranges'][2];bitmap=nt.cli('ntfscat',str(seed),'/$Bitmap')
        mft=nt.data(nt.rec_decode(raw[nt.get(raw,48,'Q')*B:nt.get(raw,48,'Q')*B+1024],512))[3];pos=[nt.mapstart(mft,i*1024,1024,B) for i in f['ids'][:2]]
        records=[raw[q:q+1024] for q in pos];bases=[q//B for q in f['ranges'][:2]]
        if plugins is None:
            engines={'joint':(p.setup,j.wire,j.MAGIC,False),'layout':(layout.setup,layout.wire,layout.MAGIC,True)}
            masters={mode:o.plan(records,bases,stable_native_layout=mode=='layout') for mode in engines}
            assert masters['joint'][0]==masters['layout'][0] and ''.join(z[0] for z in masters['joint'][0])=='S'*15+'F'*8+'S'*4
            events=[(*z,[]) for z in masters['joint'][0]]
        else:
            engines,planner=plugins;ev,recs=planner(records,bases);events=ev;masters={mode:(ev,recs) for mode in engines}
        target=bytearray(v[0]);reserve=bytearray(res)
        for e,(kind,first,n,old,new,keep) in enumerate(events,1):
            for vx in sorted(list(range(first,first+n))+keep):
                sl=slice(vx*B,(vx+1)*B);oldpage=target[sl]
                if kind=='S':
                    ix=old.index(vx) if vx in old else new.index(vx);reserve[ix*B:(ix+1)*B]=oldpage
                if first<=vx<first+n:target[sl]=bytes((e*31+vx*13+z*7)&255 for z in range(B))
        modes=[*engines,'ntfs3'];rds={};cases=[];dig=hashlib.sha256(target).hexdigest();assert dig=='5657b654c331e07bafaac5f184e08f9abfc8e9853cd994b025bf9900f86c3050'
        for mode in modes:
            ents=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0)]
            if mode=='ntfs3':
                for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):ents.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
            else:
                src=d/mode;engines[mode][0](src,f);ents.append(('rust_ntfs.ko',0o100400,rg.base.build(src,k),0,0))
                if mode=='combined':ents.append(('s-only',0o100400,b'1',0,0))
            rd=d/(mode+'.gz');rd.write_bytes(rg.typed.newc(ents));rds[mode]=rd
        for trial in range(3):
            for mode in modes[trial:]+modes[:trial]:
                img=d/'case.img';shutil.copyfile(seed,img)
                if mode!='ntfs3' and engines[mode][2]!=j.MAGIC:
                    with img.open('r+b') as out:
                        for kind,n in [(1,0),(0,4),(2,8)]:out.seek(c+n*B);out.write(engines[mode][1](f['cookie'],kind,0,0)*2)
                        out.flush();os.fsync(out.fileno())
                log=rg.base.runvm(k,img,rds[mode]);mt=re.search(r'JTIME ([^\r\n]+)',log);assert mt
                q={a:int(x) for a,x in re.findall(r'(\w+)=(\d+)',mt[1])};cl=[(int(a),int(b)) for a,b in re.findall(r'ACK_CLOCK e=(\d+) ns=(\d+)',log)];assert [a for a,_ in cl]==list(range(1,28))
                if mode!='ntfs3':
                    result=img.read_bytes();assert all(result[x:x+1024]==y for x,y in zip(pos,masters[mode][1]))
                    dp=c+6*B;dec=result[dp:dp+B];magic=engines[mode][2]
                    assert result[dp+B:dp+2*B]==dec and dec[:8]==magic[0] and struct.unpack_from('<Q',dec,48)[0]==27 and dec[576:1088]==normal.pool.mask(events[-1][4])
                    crc=rg.typed.crc;tag=crc(dec[:-4]);assert tag==struct.unpack_from('<I',dec,B-4)[0] and struct.unpack_from('<I',dec,1108)[0]==crc(b''.join(struct.pack('<I',crc(target[b:b+B])) for b in range(0,len(target),B)))
                    for typ,off in [(1,0),(2,8)]:
                        banks=[result[c+(off+bank*2)*B:c+(off+bank*2+2)*B] for bank in (0,1)]
                        best=max(banks,key=lambda b:struct.unpack_from('<Q',b,40)[0]);h=best[:B]
                        assert best[B:]==h and h[:8]==magic[typ] and crc(h[:-4])==struct.unpack_from('<I',h,B-4)[0] and struct.unpack_from('<QI',h,48)==(27,tag) and h[576:1088]==dec[576:1088]
                        if engines[mode][3]:assert struct.unpack_from('<Q',h,1648)[0]==sum(r[0]=='S' for r in events)==struct.unpack_from('<Q',dec,1648)[0]
                for n,z in [('stream.bin',target),('lab-reserved.bin',res if mode=='ntfs3' else reserve),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+n)==z
                times=[b for a,b in cl];row=dict(driver=mode,trial=trial+1,**q,per_ack_ns=times,p50_ns=statistics.median(times),p95_ns=sorted(times)[math.ceil(.95*len(times))-1]);cases.append(row);img.unlink();print('JLAYOUT_ROW',json.dumps(row),flush=True)
        for other in [modes[0],'ntfs3']:
            ratio=[next(a['total_ns']for a in cases if a['driver']==modes[1] and a['trial']==n)/next(a['total_ns']for a in cases if a['driver']==other and a['trial']==n) for n in (1,2,3)];print('JLAYOUT_RATIO',other,statistics.median(ratio),ratio,flush=True)
if __name__=='__main__':run()
