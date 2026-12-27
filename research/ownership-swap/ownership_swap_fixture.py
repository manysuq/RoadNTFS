#!/usr/bin/env python3
"""Synthetic regular-image ownership exchange feasibility. Never accepts an image path.
No FUSE, mount, kernel driver or block devices. Requires Debian ntfs-3g CLI on PATH.
This is NOT a journal, guest proof, or benchmark: crash cuts are explicit disk byte subsets.
"""
from pathlib import Path
import tempfile, os, struct, random, subprocess as sp, re, hashlib, stat, json, itertools, shutil

def ck(p, msg):
    if not p: raise ValueError(msg)
def get(b,o,fmt): return struct.unpack_from('<'+fmt,b,o)[0]
def p16(b,o,x): struct.pack_into('<H',b,o,x)
def cli(*cmd, quiet=True):
    return sp.run(cmd, check=True, stdout=sp.PIPE, stderr=sp.PIPE).stdout
def digest(b): return hashlib.sha256(b).hexdigest()
def rec_decode(d,bs):
    b=bytearray(d); ck(b[:4]==b'FILE','bad file signature'); u,n=struct.unpack_from('<HH',b,4)
    ck(0<u and u+2*n<=bs-2 and n==len(b)//bs+1, 'bad USA geometry')
    for i in range(1,n):
        end=i*bs-2; ck(b[end:end+2]==b[u:u+2],'torn USA')
        b[end:end+2]=b[u+2*i:u+2*i+2]
    return b
def rec_encode(b,bs):
    b=bytearray(b); u,n=struct.unpack_from('<HH',b,4); old=get(b,u,'H'); gen=1 if old>=65534 else old+1; p16(b,u,gen)
    for i in range(1,n):
        end=i*bs-2; b[u+2*i:u+2*i+2]=b[end:end+2]; p16(b,end,gen)
    return bytes(b)
def attrs(b):
    pos=get(b,20,'H'); used=get(b,24,'I')
    while pos+8<=used and get(b,pos,'I')!=0xffffffff:
        ty,n=struct.unpack_from('<II',b,pos); ck(n>=24 and n%8==0 and pos+n<=used, 'attribute bounds')
        yield ty,pos,n
        pos+=n
def data(b):
    allattrs=list(attrs(b)); ck(not any(t==0x20 for t,p,n in allattrs),'attribute list')
    a=[(p,n) for t,p,n in allattrs if t==0x80 and b[p+9]==0]; ck(len(a)==1,'unnamed DATA count')
    p,n=a[0]; ck(n>=64 and b[p+8]==1 and get(b,p+12,'H')==0 and get(b,p+16,'Q')==0 and get(b,p+34,'H')==0,'not plain base nonresident')
    off=get(b,p+32,'H'); j=p+off; ck(64<=off<n,'mapping offset')
    vcn=0; last=0; runs=[]
    while j<p+n and b[j]:
        num=b[j]&15; disp=b[j]>>4; j+=1
        ck(1<=num<=8 and 1<=disp<=8 and j+num+disp<p+n,'invalid mapping pair')
        length=int.from_bytes(b[j:j+num],'little');j+=num
        last+=int.from_bytes(b[j:j+disp],'little',signed=True); j+=disp
        ck(length>0 and last>0, 'nonregular run'); runs.append((vcn,last,length)); vcn+=length
    ck(j<p+n and b[j]==0 and vcn==get(b,p+24,'Q')+1,'mapping end')
    return p,n,off,runs
def mapstart(runs, offset, length, cluster):
    for v,l,k in runs:
        lo=v*cluster; hi=(v+k)*cluster
        if lo<=offset and offset+length<=hi: return l*cluster+offset-lo
    raise ValueError('record straddles run or outside mapped MFT')
def minimal(i,signed):
    for n in range(1,9):
        try:return i.to_bytes(n,'little',signed=signed)
        except OverflowError:continue
    raise ValueError('integer out of range')
def rename_run(rec,bs,old,new,expected_size,cl):
    b=rec_decode(rec,bs); ck(get(b,22,'H')==1 and get(b,32,'Q')==0,'not single base file');p,n,off,runs=data(b)
    ck(len(runs)==1 and runs[0][1]==old,'wrong extent')
    v,l,k=runs[0]; ck(v==0 and k*cl==expected_size and all(get(b,p+x,'Q')==expected_size for x in (40,48,56)), 'not complete initialized one-run file')
    a=minimal(k,False); d=minimal(new,True); mp=bytes([(len(d)<<4)|len(a)])+a+d+b'\x00'
    ck(len(mp)<=n-off, 'new mapping needs record growth')
    block=mp+b'\x00'*(n-off-len(mp)); b[p+off:p+n]=block
    post=rec_encode(b,bs);ck(data(rec_decode(post,bs))[3]==[(0,new,k)],'invalid new record');return post
def powerset(n):
    for i in range(1<<n):yield tuple(j for j in range(n) if i>>j&1)

def run():
    for t in ('mkntfs','ntfscp','ntfscat','ntfsinfo'): ck(shutil.which(t), 'missing '+t)
    size=16<<20
    with tempfile.TemporaryDirectory(prefix='roadntfs-img-proof-') as td:
        t=Path(td); im=t/'fixture.ntfs'
        with im.open('xb') as f:f.truncate(128<<20)
        ck(stat.S_ISREG(im.stat().st_mode) and not im.is_symlink(),'not scratch regular file')
        cli('mkntfs','-F','-q','-Q','-s','512','-c','4096','-L','ROADNTFS_LAB',str(im))
        old=random.Random(3102).randbytes(size); new=random.Random(8673).randbytes(size)
        for name,val in [('stream.bin',old),('lab-reserved.bin',random.Random(223).randbytes(size))]:
            src=t/name; src.write_bytes(val); cli('ntfscp','-q',str(im),str(src),'/'+name)
        read=lambda name:cli('ntfscat',str(im),'/'+name)
        bitmap_before=read('$Bitmap'); ck(read('stream.bin')==old,'fixture contents')
        def ino(name):
            out=cli('ntfsinfo','-F','/'+name,str(im)).decode()
            m=re.search(r'Dumping Inode (\d+)',out); ck(m, 'cannot parse inode number'); return int(m[1])
        ids=[ino('stream.bin'),ino('lab-reserved.bin')]
        with im.open('r+b',buffering=0) as f:
            def rd(off,n):f.seek(off); b=f.read(n); ck(len(b)==n,'short read');return b
            def wr(off,b):ck(0<=off<=im.stat().st_size-len(b),'write bound');f.seek(off);ck(f.write(b)==len(b),'short write')
            boot=rd(0,512); ck(boot[3:11]==b'NTFS    ','not NTFS')
            bs=get(boot,11,'H'); cl=bs*boot[13]; mft=get(boot,48,'Q'); raw=get(boot,64,'b'); rs=2**(-raw) if raw<0 else raw*cl
            rec0=rec_decode(rd(mft*cl,rs),bs); mft_runs=data(rec0)[3]
            pos=[mapstart(mft_runs,i*rs,rs,cl) for i in ids]; ck(pos[0]!=pos[1], 'records overlap')
            before=[rd(p,rs) for p in pos]; files=[rec_decode(b,bs) for b in before]
            ck([get(b,44,'I') for b in files]==ids,'file record identity')
            runs=[data(b)[3] for b in files]; ck(all(len(r)==1 for r in runs),'fixture fragmented')
            a,b=[r[0][1] for r in runs]; ck(abs(a-b)*cl>=size,'extent collision')
            # lab-reserved.bin is an EXCLUSIVE scratch file in this fixture. Old content is not preserved.
            wr(b*cl,new); os.fsync(f.fileno())
            ck(read('stream.bin')==old,'preselect main changed'); ck(read('lab-reserved.bin')==new,'preselect scratch mismatch')
            after=[rename_run(before[0],bs,a,b,size,cl),rename_run(before[1],bs,b,a,size,cl)]
            witness=tuple((off,digest(z)) for off,z in zip(pos,after))
            def recover_selected(posts, locs):
                ck(tuple((off,digest(z)) for off,z in zip(locs,posts))==witness,'descriptor/locator does not match independent witness')
                ck(rd(b*cl,size)==new,'payload damaged')
                for i in range(2):wr(locs[i],posts[i])
                os.fsync(f.fileno())
            corrupt=bytearray(after[0]); corrupt[10]^=1
            for posts,locs in (([bytes(corrupt),after[1]],pos),(after,pos[::-1])):
                try:recover_selected(posts,locs)
                except ValueError:pass
                else:raise AssertionError('bad witness accepted')
            ck([rd(p,rs) for p in pos]==before,'fail-closed wrote homes')
            sectors=rs//bs; cut_count=0; independent=0
            for cut in powerset(2*sectors):
                for i in range(2):wr(pos[i],before[i])
                for ix in cut:
                    i,k=divmod(ix,sectors);wr(pos[i]+k*bs,after[i][k*bs:(k+1)*bs])
                # Header trust/redo modeled: valid ACTIVE decision + external verified identifiers.
                recover_selected(after,pos)
                if read('stream.bin')!=new or read('lab-reserved.bin')!=old:raise AssertionError('native postrecovery mismatch')
                ck(read('$Bitmap')==bitmap_before,'allocated bitmap changed')
                cut_count+=1; independent+=2
            # Prove clean recovery idempotence; scratch now holds previous contents and must stay inaccessible.
            recover_selected(after,pos); ck([rd(p,rs) for p in pos]==after, 'not idempotent')
            print(json.dumps({'scope':'one full overwrite, one run per file, trusted ACTIVE supplied by harness; no kernel or timing','ntfs_cluster':cl,'file_record':rs,'inodes':ids,'old_target_lcn':a,'shadow_lcn':b,'bytes_written_to_scratch':size,'data_copied_home':0,'home_file_record_bytes':2*rs,'sector_cut_cases':cut_count,'independent_ntfscat_file_decodes':independent,'bitmap_unchanged':True,'target_old_sha256':digest(old),'target_new_sha256':digest(new)},indent=2))
if __name__=='__main__':run()
