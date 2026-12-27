#!/usr/bin/env python3
"""Actual same-volume 3×3 Latin buffered-plus-sync pressure and component accounting.
Each fresh case receives the exact same 27 O_DSYNC writes and final unmount."""
from pathlib import Path
import tempfile,subprocess as sp,os,shutil,re,json,fcntl,sys,struct,hashlib,statistics,math
import projection_gate as g
import file_pressure_bench as fb
rg=g.rg;nt=rg.nt;B=4096
def main():
    k=Path(os.environ['RK_SWAP_MODULES']);v,res=g.rg.payload();res=res[:64*B]
    with tempfile.TemporaryDirectory(prefix='rntfs-live-projected-') as name:
        t=Path(name);app=fb.common_app(t);f=g.pg.generate(t,True,v,res);img=f['image'];seed=img.read_bytes()
        m=nt.get(seed,48,'Q')*B;ml=nt.data(nt.rec_decode(seed[m:m+1024],512))[3]
        pos=[nt.mapstart(ml,i*1024,1024,B) for i in f['ids'][:2]]
        expected=fb.oracle([seed[p:p+1024] for p in pos],[p//B for p in f['ranges'][:2]],v[0],res,'combined')
        bitmap=nt.cli('ntfscat',str(img),'/$Bitmap');modes=['projected','prior','ntfs3'];rds={};cases=[];native_sha=None
        for d in modes:
            ents=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,app,0,0)]
            if d=='ntfs3':
                for z in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):
                    ents.append((Path(z).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/z]),0,0))
            else:
                src=t/d;g.instrument(src,f,d=='projected',True);ents.append(('rust_ntfs.ko',0o100400,rg.base.build(src,k),0,0))
            rd=t/(d+'.gz');rd.write_bytes(rg.typed.newc(ents));rds[d]=rd
        with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
            fcntl.flock(lk,fcntl.LOCK_EX)
            for trial in range(3):
                for d in modes[trial:]+modes[:trial]:
                    case=t/'case.img';shutil.copyfile(img,case);log=rg.base.runvm(k,case,rds[d])
                    mt=re.search(r'PRESSURE_TIME ([^\r\n]+)',log);assert mt
                    q={k:int(x) for k,x in re.findall(r'(\w+)=(\d+)',mt[1])}
                    per=[(int(e),int(n))for e,n in re.findall(r'ACK_CLOCK e=(\d+) ns=(\d+)',log)];assert [a for a,_ in per]==list(range(1,28))
                    if d!='ntfs3':
                        raw=case.read_bytes();assert all(raw[p:p+1024]==rec for p,rec in zip(pos,expected[2]))
                        h=hashlib.sha256(raw).hexdigest()
                        if native_sha is None:native_sha=h
                        else:assert h==native_sha,'ordinary projected and exhaustive driver volumes differ'
                        ctrl=f['ranges'][2];at=ctrl+(4+2*(27%2))*B;pick=raw[at:at+B];tag=rg.typed.crc(pick[:-4]);assert pick[:8]==g.pg.MAGIC[0] and pick==raw[at+B:at+2*B]
                        assert struct.unpack_from('<Q',pick,48)[0]==27 and struct.unpack_from('<I',pick,B-4)[0]==tag
                        assert pick[576:1088]==struct.pack('<64H',*[0 if a is None else a+1 for a in expected[3][-1]]).ljust(512,b'\0')
                        for kind,koff in [(1,0),(2,8)]:
                            copies=[raw[ctrl+(koff+2*i)*B:ctrl+(koff+2*i+2)*B]for i in (0,1)]
                            newest=max(copies,key=lambda z:struct.unpack_from('<Q',z,40)[0]);h=newest[:B]
                            assert newest[B:]==h and h[:8]==g.pg.MAGIC[kind] and rg.typed.crc(h[:-4])==struct.unpack_from('<I',h,B-4)[0]
                            assert struct.unpack_from('<QI',h,48)==(27,tag) and h[576:1088]==pick[576:1088]
                        ph=re.findall(r'SP_PHASE calls=(\d+) caps=(\d+) n=([\d,]+)',log);assert len(ph)==1
                        c,n,rr=ph[0];phases=list(map(int,rr.split(',')));assert len(phases)==len(g.PHASES) and int(c)==27+int(n)
                        q.update(attempts=int(c),capacity=int(n),phase_ns=dict(zip(g.PHASES,phases)))
                    for n,z in [('stream.bin',expected[0]),('lab-reserved.bin',res if d=='ntfs3'else expected[1]),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(case),'/'+n)==z
                    a=[x for _,x in per];cases.append(dict(driver=d,trial=trial+1,**q,per_ack_ns=a,p50_ns=statistics.median(a),p95_ns=sorted(a)[25]));case.unlink()
        print('RESULT '+json.dumps(dict(scope='27x8192 O_DSYNC+fsync, per-stage monotonic elapsed diagnosis, no timed refault, identical seed, identical complete Road images, 3x3 Latin TCG, no durability-edge changes',phase_order=g.PHASES,full_road_volume_sha256=native_sha,cases=cases)),flush=True)
if __name__=='__main__':main()
