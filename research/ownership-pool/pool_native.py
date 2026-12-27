#!/usr/bin/env python3
"""Positive native layout/footprint verification only, not a kernel writer.
Generate a NEW 128MiB regular image; modify the two named fixtures under an
offline trusted decision; after every publication ntfscat must agree. Stock
ntfs3 then reads both the 16MiB target and its actual 256KiB reserve."""
from pathlib import Path
import tempfile,sys,struct,os,subprocess as sp,random,re,shlex,json,hashlib
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-range'))
import range_gate as rg
nt=rg.nt;B=rg.B;N=4096;K=64;FREE=65535;V=128<<20
def main(native):
    bin=Path(os.environ['POOL_PLAN_BIN']).resolve();cmd=shlex.split(os.environ.get('POOL_PLAN_LOADER',''))+[str(bin)]
    with tempfile.TemporaryDirectory(prefix='rntfs-private-limited-pool-') as name:
        t=Path(name);img=t/'fresh.img'
        with img.open('xb') as f:f.truncate(V)
        assert img.is_file() and not img.is_symlink() and img.stat().st_nlink==1 and img.stat().st_size==V
        nt.cli('mkntfs','-F','-q','-Q','-s','512','-c','4096','-L','ROADPOOL',str(img))
        def add(n,b):
            p=t/n;p.write_bytes(b);nt.cli('ntfscp','-q',str(img),str(p),'/'+n)
            return int(re.search(rb'Dumping Inode (\d+)',nt.cli('ntfsinfo','-F','/'+n,str(img)))[1])
        rng=random.Random(2861);user=bytearray(rng.randbytes(N*B));reserve=bytearray(rng.randbytes(K*B));alien=rng.randbytes(51837)
        a=add('stream.bin',user)
        for i in range(3):add(f'pad{i}',bytes([i])*84)
        b=add('lab-reserved.bin',reserve);alias=add('neighbor.bin',alien)
        cat=lambda n:nt.cli('ntfscat',str(img),'/'+n)
        bitmap=cat('$Bitmap');seed=img.read_bytes()
        mft_base=nt.get(seed,48,'Q')*B;mft=nt.data(nt.rec_decode(seed[mft_base:mft_base+1024],512))[3]
        pos=[nt.mapstart(mft,i*1024,1024,B) for i in (a,b)]
        assert pos[0]//B!=pos[1]//B and a!=b and alias not in (a,b)
        rec=[seed[p:p+1024] for p in pos]
        oldruns=[nt.data(nt.rec_decode(r,512))[3] for r in rec]
        assert [len(r) for r in oldruns]==[1,1] and [r[0][2] for r in oldruns]==[N,K]
        base=[r[0][1] for r in oldruns]
        assert base[0]+N<=base[1] or base[1]+K<=base[0]
        if os.getenv('POOL_POLICY')=='1':
            import pool_policy
            ids=[(ino,nt.get(nt.rec_decode(r,512),16,'H')) for ino,r in zip((a,b),rec)]
            pool_policy.measure(seed[:512],V,base,ids,rec)
        def loc(s,owner):
            if owner:return [base[1]+j if v==FREE else base[0]+v for j,v in enumerate(s)]
            inv={v:j for j,v in enumerate(s) if v!=FREE}
            return [base[0]+i if i not in inv else base[1]+inv[i] for i in range(N)]
        def runs(p):
            x=[]
            for i,l in enumerate(p):
                if x and x[-1][1]+x[-1][2]==l:v,k,j=x[-1];x[-1]=(v,k,j+1)
                else:x.append((i,l,1))
            return x
        def chk(raw,p,hexpair):
            o,n,rel,_=nt.data(nt.rec_decode(raw,512))
            expect=bytes.fromhex(hexpair);actual=nt.rec_decode(raw,512)[o+rel:o+rel+len(expect)]
            assert actual==expect and len(p)>0
        steps=([17,3000],[17,2999],[90,91,92,93],[2999,4000],[90,91,92,93],[17,4001],list(range(500,508)),list(range(501,507)))
        sectors=0;slots=[FREE]*K;report=[]
        with img.open('r+b',buffering=0) as f:
            for ep,edit in enumerate(steps,1):
                edit=sorted(edit);out=sp.check_output(cmd+[*map(str,base),','.join(map(str,slots)),','.join(map(str,edit))],text=True).splitlines()
                assert out[0]=='FIT',out;after=list(map(int,out[1].split(',')));assert len(after)==K
                target,spare=loc(after,0),loc(after,1);before=loc(slots,0);available=loc(slots,1)
                assert len(set(target))==N and len(set(spare))==K and set(target).isdisjoint(spare)
                assert set(target+spare)==set(before+available)
                assert {i for i in range(N) if before[i]!=target[i]}==set(edit)
                assert all(target[i] in available for i in edit)
                r=[runs(target),runs(spare)];post=[rg.pairs.new_record(rec[j],r[j],[N,K][j]) for j in range(2)]
                if recbin:=os.environ.get('POOL_RECORD_BIN'):
                    args=shlex.split(os.environ.get('POOL_PLAN_LOADER',''))+[recbin,
                        *map(str,[V,*base,a,nt.get(nt.rec_decode(rec[0],512),16,'H'),
                                     b,nt.get(nt.rec_decode(rec[1],512),16,'H')]),
                        ','.join(map(str,slots)),','.join(map(str,edit))]
                    inp=seed[:512]+b''.join(rec)
                    msg=sp.check_output(args,input=inp)
                    assert msg[:4]==b'FIT\n' and len(msg)==4+2*K+2048,msg[:40]
                    assert list(struct.unpack_from('<64H',msg,4))==after
                    assert msg[4+2*K:]==b''.join(post),'Rust kernel parser disagrees with ntfs-3g native postimages'
                    # A further valid but widely scattered write would exceed the
                    # existing 32-run record envelope. Baseline remains valid,
                    # so this is a capacity handoff, not a bad-source verdict.
                    capargs=args[:-1]+[','.join(map(str,range(40,4000,90)))]
                    assert sp.check_output(capargs,input=inp)==b'REFUSE Capacity\n'
                for j in range(2):
                    nr,h=out[2+j].split();assert len(r[j])==int(nr)<=32;chk(post[j],r[j],h)
                nxt=bytearray(user);newspare=bytearray(reserve)
                for v in edit:
                    patch=rng.randbytes(B);j=slots.index(v) if v in slots else after.index(v)
                    newspare[j*B:j*B+B]=user[v*B:v*B+B];nxt[v*B:v*B+B]=patch
                    f.seek(target[v]*B);assert f.write(patch)==B
                f.flush();os.fsync(f.fileno());assert cat('stream.bin')==user
                # A trusted offline *normal* publication, not an atomic recovery claim.
                for p,z in zip(pos,post):f.seek(p);assert f.write(z)==len(z)
                f.flush();os.fsync(f.fileno())
                slots=after;rec=post;user=nxt;reserve=newspare;sectors+=len(edit)*B
                assert cat('stream.bin')==user and cat('lab-reserved.bin')==reserve and cat('$Bitmap')==bitmap and cat('neighbor.bin')==alien
                report.append({'epoch':ep,'pages':len(edit),'bound_slots':K-slots.count(FREE),'target_runs':len(r[0]),'reserve_runs':len(r[1])})
        raw=img.read_bytes();regions=sorted([(p,p+1024) for p in pos]+[(base[0]*B,(base[0]+N)*B),(base[1]*B,(base[1]+K)*B)])
        at=0
        for p,q in regions:assert at<=p and raw[at:p]==seed[at:p];at=q
        assert raw[at:]==seed[at:]
        if os.getenv('POOL_GUEST')=='1':
            import pool_guest
            ids=[(ino,nt.get(nt.rec_decode(r,512),16,'H')) for ino,r in zip((a,b),rec)]
            pool_guest.run(t,img,[user,reserve],ids,base,slots,rec,loc,runs,os.getenv('POOL_TIMING_LOCK'))
            assert img.read_bytes()==raw
        if native:
            k=Path(os.environ['RK_SWAP_MODULES']).resolve();reader=t/'reader.c';exe=t/'reader'
            s=(HERE.parent/'ownership-swap'/'guest_native_init.c').read_text()
            s=s.replace('st.st_size==16777216&&st.st_size==ref.st_size','st.st_size==(!strcmp(native,"/mnt/stream.bin")?16777216:262144)&&st.st_size==ref.st_size')
            s=s.replace('for(int j=0;j<256;j++)','for(off_t j=0;j<st.st_size;j+=sizeof(a))')
            reader.write_text(s);sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',reader,'-o',exe],check=True)
            rd=rg.typed.native_init(t,k,exe.read_bytes(),[user,reserve]);rg.base.runvm(k,img,rd,readonly=True)
            assert img.read_bytes()==raw
            # Explicitly requested private, read-only fixture handoff; optional,
            # refuses existing names. No ordinary/test-user symlinks or devices.
            dest=os.getenv('POOL_FREEZE_DIR')
            if dest:
                dest=Path(dest);dest.mkdir(exist_ok=True)
                assert dest.is_dir() and not dest.is_symlink()
                im=dest/'native-clean.img';mf=dest/'native-clean.json'
                assert not im.exists() and not mf.exists()
                sha=lambda z:hashlib.sha256(z).hexdigest()
                info={'kind':'positive synthesized native-clean fixture; offline representation, no WAL',
                      'sha256':sha(raw),'volume_bytes':V,'sector_bytes':512,'cluster_bytes':B,'record_bytes':1024,
                      'target_ino':a,'reserve_ino':b,'target_sequence':nt.get(nt.rec_decode(rec[0],512),16,'H'),
                      'reserve_sequence':nt.get(nt.rec_decode(rec[1],512),16,'H'),'mft_positions_bytes':pos,
                      'target_initial_lcn':base[0],'reserve_initial_lcn':base[1],'target_clusters':N,'reserve_clusters':K,
                      'slot_to_vcn':[None if v==FREE else v for v in slots],
                      'target_runs':[list(x) for x in r[0]],'reserve_runs':[list(x) for x in r[1]],
                      'target_sha256':sha(user),'reserve_sha256':sha(reserve),'bitmap_sha256':sha(bitmap),'stock_ntfs3_read_only':True}
                with im.open('xb') as fd:fd.write(raw);fd.flush();os.fsync(fd.fileno())
                im.chmod(0o444);assert sha(im.read_bytes())==info['sha256']
                with mf.open('x') as fd:fd.write(json.dumps(info,indent=2)+'\n')
                mf.chmod(0o444)
                print('POOL_NATIVE_FROZEN',info['sha256'],flush=True)
        print(json.dumps({'scope':'offline regular fixture; NOT an integrated writer or durability proof','target':N*B,'reserve':K*B,'payload_bytes':sectors,'steps':report,'stock_ntfs3_read_only':native,'checked_real_parser':bool(os.environ.get('POOL_RECORD_BIN'))}))
        print('POOL_NATIVE_POSITIVE_PASS' if native else 'POOL_NTFSCAT_POSITIVE_PASS',flush=True)
if __name__=='__main__':main(sys.argv[1:]==['native'])
