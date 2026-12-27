#!/usr/bin/env python3
"""Read the transaction decision from bytes actually stored in a fresh NTFS fixture.
The one external Trust document binds volume identity, MFT records, file geometries
and hashes of two immutable initial standard records. It never contains user data
or a current/desired transaction. This prototype does not implement Windows replay.
"""
from pathlib import Path
from dataclasses import dataclass
import binascii,hashlib,json,os,random,stat,struct,tempfile
import ownership_swap_fixture as nt

D=4096
SECTOR=512
def h(b):return hashlib.sha256(b).digest()
def csum(b):return struct.pack('<I',binascii.crc32(b)&0xffffffff)
def form(magic,cookie,body,size):
    raw=magic+cookie+body
    nt.ck(len(raw)<=size-4,'oversized envelope')
    raw=raw.ljust(size-4,b'\x00');return raw+csum(raw)
def valid(b,magic,cookie): return b[:8]==magic and b[8:40]==cookie and b[-4:]==csum(b[:-4])
def safeio(p):
    nt.ck(p.is_file() and not p.is_symlink() and stat.S_ISREG(p.stat().st_mode),'nonregular')
    return p.open('r+b',buffering=0)
@dataclass(frozen=True)
class Trust:
    boot_hash:bytes
    positions:tuple
    ids:tuple
    ranges:tuple
    record_hashes:tuple
    control:int
    length:int
    def key(self):
        return h(self.boot_hash+struct.pack('<8Q',*self.positions,*self.ids,*self.ranges,self.control,self.length)+b''.join(self.record_hashes))
class Media:
    def __init__(self,img,root):
        self.f=safeio(img);self.root=root;self.size=img.stat().st_size;self.c=root.control;self.key=root.key()
        nt.ck(h(self.read(0,512))==root.boot_hash,'wrong volume')
        self.original=tuple(self.read(self.c+8192+1024*i,1024) for i in range(2))
        nt.ck(tuple(map(h,self.original))==root.record_hashes,'immutable seed/template identity')
    def close(self):self.f.close()
    def __enter__(self):return self
    def __exit__(self,*x):self.close()
    def read(self,off,n):
        nt.ck(0<=off<=self.size-n,'read bounds');self.f.seek(off);a=self.f.read(n);nt.ck(len(a)==n,'short read');return a
    def wr(self,off,data):
        nt.ck(0<=off<=self.size-len(data),'write bounds');self.f.seek(off);nt.ck(self.f.write(data)==len(data),'short write')
    def fence(self):os.fsync(self.f.fileno())
    def expected(self,e):
        nt.ck(0<=e<2**62,'epoch range')
        if e==0:return self.original
        a=self.root.ranges
        result=[]
        for i,b in enumerate(self.original):
            raw=nt.rename_run(b,SECTOR,a[i]//D,a[i^(e%2)]//D,self.root.length,D)
            # Every committed mapping switch advances USN once. Adjust in O(1)
            # without looping over or trusting an unbounded on-disk generation.
            rec=nt.rec_decode(raw,SECTOR);u=nt.get(rec,4,'H');base=nt.get(b,u,'H')
            nt.ck(1<=base<=65534,'seed USA generation unsupported')
            prev=1+(base-1+e-1)%65534;nt.p16(rec,u,prev)
            result.append(nt.rec_encode(rec,SECTOR))
        return tuple(result)
    def home(self):return tuple(self.read(p,1024) for p in self.root.positions)
    def cert(self,g,dh):
        nt.ck(len(dh)==32 and (g%2 or dh==bytes(32)),'invalid CLEAN binding')
        return form(b'RNSWCTL1',self.key,struct.pack('<Q',g)+dh,SECTOR)
    def select(self):
        found=[]
        for k in range(4):
            t=self.read(self.c+SECTOR*k,SECTOR)
            if not valid(t,b'RNSWCTL1',self.key):continue
            g=nt.get(t,40,'Q');dh=t[48:80]
            nt.ck(g<2**63-2 and (k//2==g%2) and self.cert(g,dh)==t,'bad certified selector')
            found.append((g,dh))
        nt.ck(found,'no valid decision')
        g,dh=max(found)
        nt.ck(all(other==dh for n,other in found if n==g),'conflicting certified generation')
        return g,dh
    def pair(self,g,c):
        nt.ck(c==self.cert(g,c[48:80]),'internal cert error')
        dest=self.c+(g%2)*2*SECTOR
        self.wr(dest,c);self.wr(dest+SECTOR,c)
    def checked_clean(self):
        g,_=self.select();nt.ck(g%2==0 and self.home()==self.expected(g//2),'CLEAN not exact')
        return g
    def stage(self,data):
        self.fence() # Warm media guard before reusing a slot/descriptor/data range.
        g=self.checked_clean();self.pair(g,self.cert(g,bytes(32)));self.fence()  # explicitly repair/re-stabilize both old CLEAN copies
        nt.ck(len(data)==self.root.length,'not whole range'); n=g+1;e=(n+1)//2
        ps=self.expected(e)
        d=form(b'RNSWDES1',self.key,struct.pack('<Q',n)+h(data)+b''.join(ps),D)
        self.wr(self.root.ranges[e%2],data);self.wr(self.c+D,d);self.fence()
        return self.cert(n,h(d))
    def mark_active(self,c):
        n=nt.get(c,40,'Q');nt.ck(n==self.checked_clean()+1 and n%2==1,'stale ACTIVE')
        d=self.read(self.c+D,D);nt.ck(c==self.cert(n,h(d)),'wrong prepared descriptor')
        self.pair(n,c);self.fence()  # only now an ACK; native records are still old until clean drain
    def recover(self):
        self.fence() # Includes dirty-but-visible decisions on warm attach.
        g,dh=self.select()
        if not g%2:
            self.checked_clean();return 'clean'
        e=(g+1)//2;d=self.read(self.c+D,D)
        nt.ck(valid(d,b'RNSWDES1',self.key) and h(d)==dh and nt.get(d,40,'Q')==g,'current descriptor damaged')
        posts=self.expected(e)
        nt.ck(d==form(b'RNSWDES1',self.key,struct.pack('<Q',g)+d[48:80]+b''.join(posts),D),'disallowed metadata delta')
        nt.ck(h(self.read(self.root.ranges[e%2],self.root.length))==d[48:80],'selected DATA damaged')
        # All independent checks precede any home write; never use addresses from descriptor.
        for off,post in zip(self.root.positions,posts):self.wr(off,post)
        self.fence();self.pair(g+1,self.cert(g+1,bytes(32)));self.fence();self.checked_clean()
        return 'replayed'

def create(td,size,old):
    t=Path(td);im=t/'generated-only.img'
    with im.open('xb') as f:f.truncate(128<<20)
    nt.cli('mkntfs','-F','-q','-Q','-s','512','-c','4096','-L','ROADSWAP',str(im))
    for name,val in [('stream.bin',old),('lab-reserved.bin',random.Random(91).randbytes(size)),('lab-control.bin',bytes(16384))]:
        src=t/name;src.write_bytes(val);nt.cli('ntfscp','-q',str(im),str(src),'/'+name)
    def ino(name):
        s=nt.cli('ntfsinfo','-F','/'+name,str(im)).decode();return int(nt.re.search(r'Dumping Inode (\d+)',s)[1])
    ids=tuple(ino(n) for n in ('stream.bin','lab-reserved.bin','lab-control.bin'))
    with safeio(im) as f:
        def rd(o,n):f.seek(o);return f.read(n)
        boot=rd(0,512);bs=nt.get(boot,11,'H');cl=bs*boot[13];r=nt.get(boot,64,'b');rs=(1<<-r) if r<0 else r*cl
        nt.ck((bs,cl,rs)==(512,4096,1024),'fixture-only geometry')
        mft=nt.data(nt.rec_decode(rd(nt.get(boot,48,'Q')*cl,rs),bs))[3]
        p=tuple(nt.mapstart(mft,i*rs,rs,cl) for i in ids);b=tuple(rd(i,rs) for i in p)
        run=[nt.data(nt.rec_decode(y,bs))[3] for y in b];nt.ck(all(len(rr)==1 and rr[0][0]==0 for rr in run),'requires contiguous ranges')
        a=[rr[0][1]*cl for rr in run]; length=[rr[0][2]*cl for rr in run]; nt.ck(length==[size,size,16384],'reserved size')
        blocks=sorted(zip(a,length));nt.ck(all(x+n<=y for (x,n),(y,_) in zip(blocks,blocks[1:])),'aliases')
        nt.ck(all(k+rs<=addr or addr+span<=k for k in p for addr,span in blocks),'MFT alias')
        root=Trust(h(boot),p[:2],ids[:2],tuple(a[:2]),tuple(map(h,b[:2])),a[2],size)
        f.seek(a[2]+8192);f.write(b[0]+b[1]);os.fsync(f.fileno())
    with Media(im,root) as m:m.pair(0,m.cert(0,bytes(32)));m.fence();m.checked_clean()
    return im,root
def main():
    old=random.Random(3102).randbytes(16<<20);new=random.Random(8673).randbytes(len(old));other=random.Random(404).randbytes(len(old))
    with tempfile.TemporaryDirectory(prefix='roadntfs-ledger-') as td:
        im,root=create(td,len(old),old);read=lambda n:nt.cli('ntfscat',str(im),'/'+n)
        bitmap=read('$Bitmap')
        with Media(im,root) as m:
            marker=m.stage(new)
            nt.ck(m.select()[0]==0 and m.recover()=='clean' and read('stream.bin')==old,'unpublished visible')
            m.mark_active(marker); nt.ck(m.select()[0]==1,'no on-image ACTIVE')
            snap=m.read(m.c,8192);hp=m.home();post=m.expected(1)
        # Reopen using immutable seed identity ONLY. No current desired bytes or Python selector injected.
        n=reads=0
        for bad_copy in (None,2,3):
            for cut in nt.powerset(4):
                with Media(im,root) as m:
                    m.wr(m.c,snap)
                    if bad_copy is not None:m.wr(m.c+bad_copy*SECTOR,b'X')
                    for p,z in zip(root.positions,hp):m.wr(p,z)
                    for k in cut:
                        ix,j=divmod(k,2);m.wr(root.positions[ix]+j*SECTOR,post[ix][j*SECTOR:(j+1)*SECTOR])
                    m.fence()
                with Media(im,root) as reopened:
                    nt.ck(reopened.recover()=='replayed' and reopened.recover()=='clean','fresh recovery failed')
                nt.ck(read('stream.bin')==new and read('lab-reserved.bin')==old and read('$Bitmap')==bitmap,'native view')
                n+=1;reads+=2
        refusals=0
        for where in ('actual DATA','descriptor','coherent wrong locator'):
            with Media(im,root) as m:
                m.wr(m.c,snap)
                for p,z in zip(root.positions,hp):m.wr(p,z)
                if where=='actual DATA':m.wr(root.ranges[1],bytes([new[0]^0xff]))
                elif where=='descriptor':m.wr(m.c+D+110,b'!')
                else:
                    # Include a valid recalculated descriptor CRC and both matching cert hashes;
                    # independent record template/ownership restrictions must still reject it.
                    orig=snap[D:2*D];body=orig[40:80]+orig[80+1024:80+2048]+orig[80:80+1024]
                    corrupt=form(b'RNSWDES1',m.key,body,D);m.wr(m.c+D,corrupt);m.pair(1,m.cert(1,h(corrupt)))
                m.fence()
            with Media(im,root) as m:
                try:m.recover()
                except ValueError:pass
                else:raise AssertionError('selected '+where+' fault accepted')
                nt.ck(m.home()==hp,'HOME modified on fault')
                if where=='actual DATA':m.wr(root.ranges[1],new[:1])
                m.wr(m.c,snap);m.fence();refusals+=1
        with Media(im,root) as m:m.recover();marker=m.stage(other)
        nt.ck(read('stream.bin')==new,'premature second-generation exposure')
        with Media(im,root) as m:m.mark_active(marker)
        with Media(im,root) as m:m.recover();nt.ck(m.select()[0]==4,'second clean generation')
        nt.ck(read('stream.bin')==other and read('lab-reserved.bin')==new and read('$Bitmap')==bitmap,'second native handoff')
        print(json.dumps({'scope':'real NTFS image with private on-image experimental controls; filesystem syncs in hosted lab, not a filesystem-kernel or device-power-loss test','on_image_ack_gen1_cases':n,'native_target_plus_reserved_file_decodes':reads,'second_generation_native_handoff':True,'pre_home_corruption_refusals':refusals,'selected_data_payload_bytes':len(new),'record_home_bytes':2048,'descriptor_bytes':4096,'dual_active_and_clean_control_bytes_per_epoch':2048,'extra_clean_repair_control_bytes_before_staging':1024,'bitmap_unchanged':True},indent=2))
if __name__=='__main__':main()
