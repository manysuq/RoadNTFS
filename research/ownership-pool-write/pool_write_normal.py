#!/usr/bin/env python3
"""Actual compact S buffered writes on a fresh generated NTFS regular image.
Stock and independent host readers see complete exact native files after close.
Positive normal operation only, never takes an external image."""
from pathlib import Path
import tempfile,subprocess as sp,os,struct,fcntl
import pool_write_gate as pg
import session_cycles as cg
B=pg.B;rg=pg.rg;nt=rg.nt;N=4096;K=64
def mapped(slots,base):
    rev={v:j for j,v in enumerate(slots) if v is not None}
    return [[base[0]+v if v not in rev else base[1]+rev[v] for v in range(N)],
            [base[1]+j if v is None else base[0]+v for j,v in enumerate(slots)]]
def runs(p):
    z=[]
    for i,x in enumerate(p):
        if z and x==z[-1][1]+z[-1][2]:v,l,n=z[-1];z[-1]=(v,l,n+1)
        else:z.append((i,x,1))
    return z
def mask(slots):return struct.pack('<64H',*[0 if v is None else v+1 for v in slots]).ljust(512,b'\0')
def positive(split):
    v,res=rg.payload();v0=v[0];res=res[:K*B];k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    with tempfile.TemporaryDirectory(prefix='rntfs-private-compact-writer-') as name:
        t=Path(name);c=t/'pid1.c';exe=t/'pid1';stock=t/'stock.c';native=t/'stock'
        s=(rg.HERE/'range_bench_init.c').read_text();s=s[:s.index('int main(void)')]
        c.write_text(s+cg.BODY);s=(rg.HERE.parent/'ownership-swap'/'guest_native_init.c').read_text()
        stock.write_text(s.replace('st.st_size==16777216&&st.st_size==ref.st_size','st.st_size==(!strcmp(native,"/mnt/stream.bin")?16777216:262144)&&st.st_size==ref.st_size').replace('for(int j=0;j<256;j++)','for(off_t j=0;j<st.st_size;j+=sizeof(a))'))
        for src,dst in [(c,exe),(stock,native)]:sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function',src,'-o',dst],check=True)
        f=pg.generate(t,split,v,res);img=f['image'];seed=img.read_bytes();bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
        src=t/'module';pg.instrument(src,f);ko=rg.base.build(src,k)
        rd=rg.base.mkinit(t,[v0],ko,exe.read_bytes(),0,0,0)
        def run():
            log=rg.base.runvm(k,img,rd);assert 'SESSION_TWO_WRITERS=PASS' in log
            for tok in ('SS_OPEN epoch=0 serial=1','SUPER_HOME epoch=2 cursor=1','SS_CLOSED epoch=2 serial=2','SS_OPEN epoch=2 serial=3','SUPER_HOME epoch=4 cursor=2','SS_CLOSED epoch=4 serial=4'):assert tok in log,tok
            base=[p//B for p in f['ranges'][:2]];mft=nt.data(nt.rec_decode(seed[nt.get(seed,48,'Q')*B:nt.get(seed,48,'Q')*B+1024],512))[3]
            pos=[nt.mapstart(mft,i*1024,1024,B) for i in f['ids'][:2]]
            rec=[seed[p:p+1024] for p in pos];target=bytearray(v0);spare=bytearray(res);physical=[bytearray(v0),bytearray(res)]
            slots=[None]*K;tags={0:0};ms=[mask(slots)];pages={}
            for epoch,changed in enumerate(cg.EDITS,1):
                old=slots[:];avail=iter(j for j,x in enumerate(old) if x is None);delta=[]
                priorloc=mapped(old,base)
                for n,q in enumerate(changed):
                    if q in old:j=old.index(q);slots[j]=None
                    else:j=next(avail);slots[j]=q
                    block=bytes(((epoch-1)*61+n*37+b*11)%256 for b in range(B));delta.append(block)
                    spare[j*B:j*B+B]=target[q*B:q*B+B];target[q*B:q*B+B]=block
                    phys_owner,offset=(0,q) if q in old else (1,j)
                    physical[phys_owner][offset*B:offset*B+B]=block
                nextloc=mapped(slots,base)
                assert {i for i in range(N) if priorloc[0][i]!=nextloc[0][i]}==set(changed)
                assert set(nextloc[0]).isdisjoint(nextloc[1]) and set(nextloc[0]+nextloc[1])==set(priorloc[0]+priorloc[1])
                rec=[rg.pairs.new_record(rec[i],runs(nextloc[i]),[N,K][i]) for i in (0,1)]
                whole=rg.typed.crc(b''.join(struct.pack('<I',rg.typed.crc(target[i:i+B])) for i in range(0,len(target),B)))
                at=0 if epoch<=2 else 2;ms.append(mask(slots))
                raw=pg.wire(f['cookie'],0,1 if epoch<=2 else 3,epoch,rg.typed.crc(b''.join(delta)),ms[-2],ms[-1],
                            base_epoch=at,base_serial=at//2,base_tag=tags[at],whole=whole,prev=tags[epoch-1],base_mask=ms[at])
                tags[epoch]=struct.unpack_from('<I',raw,B-4)[0];pages[4+2*(epoch%2)]=raw
            raw=img.read_bytes();c=f['ranges'][2]
            for z,p in zip(rec,pos):assert raw[p:p+1024]==z
            for z,p in zip(physical,f['ranges'][:2]):assert raw[p:p+len(z)]==z
            for knd,serial,e in [(1,3,2),(1,4,4),(2,1,2),(2,2,4)]:
                pages[(0 if knd==1 else 8)+2*(serial%2)]=pg.wire(f['cookie'],knd,serial,e,tags[e],after=ms[e])
            for i,page in pages.items():assert raw[c+i*B:c+(i+2)*B]==page*2,(i,split)
            intervals=sorted([(p,p+1024) for p in pos]+[(p,p+len(z)) for p,z in zip(f['ranges'],physical)]+[(c,c+12*B)])
            end=0
            for p,q in intervals:assert raw[end:p]==seed[end:p];end=q
            assert raw[end:]==seed[end:]
            for p,val in [('stream.bin',target),('lab-reserved.bin',spare),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+p)==val
            rd2=rg.typed.native_init(t,k,native.read_bytes(),[target,spare]);rg.base.runvm(k,img,rd2,readonly=True)
            assert img.read_bytes()==raw
            if dest:=os.getenv('POOL_FREEZE_DIR'):
                # Optional private cross-reader handoff, only AFTER stock NTFS
                # verifies both complete files. Refuse existing names.
                import hashlib,json
                root=Path(dest);root.mkdir(exist_ok=True);assert root.is_dir() and not root.is_symlink()
                im=root/'native-clean.img';mf=root/'native-clean.json';assert not im.exists() and not mf.exists()
                sha=lambda b:hashlib.sha256(b).hexdigest()
                info={'kind':'CLOSED compact buffered S, actual RoadNTFS fsyncs and native HOME',
                      'epoch':4,'cursor':2,'guard_serial':4,'sha256':sha(raw),'volume_bytes':len(raw),
                      'sector_bytes':512,'cluster_bytes':B,'record_bytes':1024,
                      'target_ino':f['ids'][0],'reserve_ino':f['ids'][1],'target_sequence':f['seq'][0],'reserve_sequence':f['seq'][1],
                      'target_initial_lcn':base[0],'reserve_initial_lcn':base[1],'target_clusters':N,'reserve_clusters':K,
                      'mft_positions_bytes':pos,'slot_to_vcn':slots,'target_runs':runs(mapped(slots,base)[0]),
                      'reserve_runs':runs(mapped(slots,base)[1]),'target_sha256':sha(target),'reserve_sha256':sha(spare),
                      'bitmap_sha256':sha(bitmap),'stock_ntfs3_read_only':True,'control_ino':f['ids'][2],
                      'control_lcn':f['ranges'][2]//B,'control_cookie':f['cookie'].hex(),'decision_tag':tags[4]}
                with im.open('xb') as fd:fd.write(raw);fd.flush();os.fsync(fd.fileno())
                im.chmod(0o444);assert sha(im.read_bytes())==info['sha256']
                with mf.open('x') as fd:fd.write(json.dumps(info,indent=2)+'\n')
                mf.chmod(0o444)
            print(f'POOL_WRITER_PASS split={split} target=16MiB reserve=256KiB actual_fsyncs=4 changed_bytes=32768 exact_physical_and_native=True scratch_bindings={slots[:6]}',flush=True)
        if path:=os.getenv('POOL_TIMING_LOCK'):
            with open(path,'a') as lock:fcntl.flock(lock,fcntl.LOCK_EX);run()
        else:run()
if __name__=='__main__':
    import sys
    assert sys.argv[1:] in (['shared'],['split'])
    positive(sys.argv[1]=='split')
