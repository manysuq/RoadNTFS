#!/usr/bin/env python3
"""Normal ntfscp growth -> genuinely fragmented native inputs, positive
relative-ownership model and two independent read-only kernel consumers.
Only creates disposable regular images; never accepts a device or source image.
This is NOT a writable module or recovery test."""
from pathlib import Path
import tempfile, hashlib, subprocess as sp, os, re, sys, shlex, shutil, fcntl, json
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-range'))
import range_gate as rg
nt=rg.nt; B=4096; N=4096; K=64; FREE=65535; SIZE=128<<20
H=lambda b:hashlib.sha256(b).hexdigest()
NORMAL=((511,512),(2047,2048),tuple(range(3000,3014)),(511,2048),(512,3003),(2030,3100))
def fresh(t):
    target,res=rg.payload(); target=target[0];res=res[:K*B]
    data={'stream.bin':target,'lab-reserved.bin':res}
    anchors={k:bytes([20+i])*p*B for i,(k,p) in enumerate((('anchorA',1024),('anchorB',512),('anchorC',512),('anchorD',256)))}
    data.update(anchors)
    img=t/'origins.img'
    with img.open('xb') as f:f.truncate(SIZE)
    nt.cli('mkntfs','-F','-q','-Q','-s','512','-c','4096','-L','ROADFRAG',str(img))
    for name,pages in [('stream.bin',512),('anchorA',1024),('lab-reserved.bin',16),('anchorB',512),('stream.bin',2048),('anchorC',512),('lab-reserved.bin',64),('anchorD',256),('stream.bin',4096)]:
        src=t/'input';src.write_bytes(data[name][:pages*B]);nt.cli('ntfscp','-q',str(img),str(src),'/'+name)
    ids={n:int(re.search(r'Dumping Inode (\d+)',nt.cli('ntfsinfo','-F','/'+n,str(img)).decode())[1]) for n in data}
    return img,data,ids
def flatten(r):
    a=[]
    for v,l,n in r:
        assert v==len(a) and n>0 and l>0;a.extend(range(l,l+n))
    return a
def compact(a):
    s=[]
    for v,p in enumerate(a):
        if s and s[-1][1]+s[-1][2]==p:
            at,q,n=s[-1];s[-1]=(at,q,n+1)
        else:s.append((v,p,1))
    return s
def rust_basis(volume,raw,slots):
    numbers=[volume]
    for rs in raw:numbers.extend([len(rs),*[k for r in rs for k in r]])
    numbers.extend(slots);cmd=shlex.split(os.environ.get('ORIGIN_LOADER',''))+[os.environ['ORIGIN_BIN']]
    lines=iter(sp.check_output(cmd,input=(' '.join(map(str,numbers))+'\n').encode()).decode().splitlines())
    ss=[ [tuple(map(int,next(lines).split())) for _ in range(int(next(lines)))] for _ in (0,1)]
    assert next(lines,None) is None
    return ss
def fixture(t):
    img,data,ids=fresh(t);orig=img.read_bytes();raw=bytearray(orig)
    m0=nt.get(raw,48,'Q')*B; mrs=nt.data(nt.rec_decode(raw[m0:m0+1024],512))[3]
    positions={n:nt.mapstart(mrs,i*1024,1024,B) for n,i in ids.items()}
    owned=set();runset={}
    bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
    for n,p in positions.items():
        d=nt.rec_decode(raw[p:p+1024],512);assert nt.get(d,44,'I')==ids[n] and nt.get(d,16,'H')>0
        rs=nt.data(d)[3]; a=flatten(rs);assert len(a)*B==len(data[n]) and len(set(a))==len(a) and owned.isdisjoint(a)
        assert all(bitmap[q//8] & (1<<(q%8)) for q in a)
        assert b''.join(raw[q*B:(q+1)*B] for q in a)==data[n]
        owned.update(a);runset[n]=rs
    names=('stream.bin','lab-reserved.bin');native=[runset[n] for n in names]
    assert len(native[0])>=3 and len(native[1])>=2
    roots=[flatten(r) for r in native]
    assert any(q>p for (p,q) in zip(roots[0][1:],roots[0][:-1])) or any(roots[0][i+1]>roots[0][i]+1 for i in range(N-1))
    slots=[FREE]*K;target=bytearray(data[names[0]]); touched=set();peak=[0,0];views=[]
    for e,req in enumerate([(),*NORMAL]):
        old=slots.copy();available=iter(i for i,v in enumerate(old) if v==FREE)
        for v in req:
            if v in old:slots[old.index(v)]=FREE
            else:slots[next(available)]=v
        current=[roots[0].copy(),roots[1].copy()]
        for j,v in enumerate(slots):
            if v!=FREE:current[0][v],current[1][j]=roots[1][j],roots[0][v]
        rs=rust_basis(SIZE//B,native,slots)
        assert rs==list(map(compact,current)) and all(len(r)<=32 for r in rs)
        assert len(set(current[0]+current[1]))==N+K
        old_selected={roots[1][old.index(v)] if v in old else roots[0][v] for v in range(N)}
        for v in req:
            a=current[0][v];assert a not in old_selected
            block=bytes((17*e + 29*v+i)%256 for i in range(B))
            raw[a*B:(a+1)*B]=block;target[v*B:(v+1)*B]=block;touched.add(a)
        for o,(name,spans) in enumerate(zip(names,rs)):
            p=positions[name]
            if e:raw[p:p+1024]=rg.pairs.new_record(raw[p:p+1024],spans,(N,K)[o])
            assert nt.data(nt.rec_decode(raw[p:p+1024],512))[3]==spans
            peak[o]=max(peak[o],len(spans))
        views.append([len(r) for r in rs])
    scratch=b''.join(raw[a*B:(a+1)*B] for a in current[1])
    assert b''.join(raw[a*B:(a+1)*B] for a in current[0])==target
    unchanged=raw.copy()
    for a in touched:unchanged[a*B:(a+1)*B]=orig[a*B:(a+1)*B]
    for name in names:
        p=positions[name];unchanged[p:p+1024]=orig[p:p+1024]
    assert unchanged==orig
    del unchanged,orig
    img.write_bytes(raw)
    for name,expected in [(names[0],target),(names[1],scratch),*((n,data[n]) for n in data if n not in names)]:
        assert nt.cli('ntfscat',str(img),'/'+name)==expected
    assert nt.cli('ntfscat',str(img),'/$Bitmap')==bitmap
    return img,[bytes(target),scratch],{'original_native_runs':native,'native_run_counts_by_view':views,'peak_native_runs':peak,'exchanges':len(NORMAL),'target_sha256':H(target),'scratch_sha256':H(scratch),'unchanged_anchor_files':4}
def read_guest(t,k,img,values):
    template=(HERE.parent/'ownership-swap'/'guest_native_init.c').read_text()
    template=template.replace('st.st_size==16777216&&st.st_size==ref.st_size','(st.st_size==16777216||st.st_size==262144)&&st.st_size==ref.st_size').replace('int j=0;j<256;j++','off_t j=0;j<st.st_size/65536;j++')
    src=t/'src';src.mkdir()
    for p in HERE.parents[1].iterdir():
        if p.suffix in ('.rs','.c') or p.name=='Makefile':shutil.copyfile(p,src/p.name)
    ko=rg.base.build(src,k);digest=H(img.read_bytes())
    for name in ('stock','road'):
        s=template
        if name=='road':s=s.replace('module("/nls_utf8.ko");module("/ntfs3.ko");','module("/rust_ntfs.ko");').replace('"ntfs3",MS_RDONLY|MS_NOSUID|MS_NODEV,"iocharset=utf8"','"rustntfs",MS_RDONLY|MS_NOSUID|MS_NODEV,NULL')
        p=t/'reader.c';p.write_text(s);exe=t/'reader';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',p,'-o',exe],check=True)
        if name=='stock':rd=rg.typed.native_init(t,k,exe.read_bytes(),values)
        else:
            ents=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('target-expected',0o100400,values[0],0,0),('scratch-expected',0o100400,values[1],0,0)]
            rd=t/'road-read.cpio.gz';rd.write_bytes(rg.base.newc(ents))
        log=rg.base.runvm(k,img,rd,readonly=True)
        assert H(img.read_bytes())==digest and 'SWAP_NTFS3_READONLY=PASS' in log
        print('FRAGMENTED_NATIVE_READER_PASS '+name,flush=True)
def main():
    with tempfile.TemporaryDirectory(prefix='rntfs-native-origins-') as tmp:
        t=Path(tmp);img,v,result=fixture(t)
        if os.environ.get('ORIGIN_HOST_ONLY')!='1':
            with open(os.environ['POOL_TIMING_LOCK'],'a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX);read_guest(t,Path(os.environ['RK_SWAP_MODULES']),img,v)
        print('FRAGMENTED_ORIGIN_PASS '+json.dumps(result),flush=True)
if __name__=='__main__':main()
