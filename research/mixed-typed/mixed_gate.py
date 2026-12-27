#!/usr/bin/env python3
"""A real but isolated fixed-home/ownership shared-ledger correctness experiment."""
from pathlib import Path
import tempfile,subprocess as sp,sys,os,struct,random,shutil,hashlib
H=Path(__file__).resolve().parent
sys.path.insert(0,str(H.parent/'ownership-typed'))
import ledger_gate as t
g=t.base;B=t.B;N=t.N;OFF=123*B;patch=bytes((17+i*29)%256 for i in range(B))
def once(s,old,new):
 assert s.count(old)==1,old;return s.replace(old,new)
def instrument(dst,f):
 t.instrument(dst,f)
 shutil.copy(H/'fixed_capture.rs',dst/'fixed_capture.rs')
 p=dst/'parser.rs';p.write_text(once(p.read_text(),'mod swap_group_lab;','mod swap_group_lab;\n#[path="fixed_capture.rs"] mod fixed_capture_lab;'))
 p=dst/'guest_swap_kernel.h';s=p.read_text()
 s=s.replace('RNSW4K02','RNMX4K03').replace('put_unaligned_le32(2,out+40);','put_unaligned_le32(3,out+40);')
 s=once(s,'#define LIMIT_EPOCH','#define FIX_GUARD 5U\n#define FIX_ACTIVE 6U\n#define FIX_CLEAN 7U\n#define FIX_ABORT 8U\n#define LIMIT_EPOCH')
 s=once(s,'return s->state<=CLEAN_NEW&&','return s->state<=FIX_ABORT&&')
 s=once(s,'static int select_marker(','''/* A valid immediately adjacent predecessor from either surviving bank cannot
 * describe another family, generation, attempt or decision. A bank may be
 * unreadable/absent while replacing the previous-previous decision, so
 * availability never rests on a fabricated third history. */
static bool mx_edge(const struct typed_choice *p,const struct typed_choice *n)
{
    if(n->seq!=p->seq+1)return false;
    if(n->state==GUARD||n->state==FIX_GUARD)
        return (p->state==INIT||p->state==CLEAN_NEW||p->state==CLEAN_OLD||
            p->state==FIX_CLEAN||p->state==FIX_ABORT)&&n->attempt==p->attempt+1&&n->old_epoch==current_epoch(p);
    if(n->attempt!=p->attempt||n->old_epoch!=p->old_epoch||n->digest!=p->digest)return false;
    return (p->state==GUARD&&(n->state==ACTIVE||n->state==CLEAN_OLD))||
        (p->state==ACTIVE&&n->state==CLEAN_NEW)||
        (p->state==FIX_GUARD&&(n->state==FIX_ACTIVE||n->state==FIX_ABORT))||
        (p->state==FIX_ACTIVE&&n->state==FIX_CLEAN);
}
static int select_marker(''')
 s=once(s,'    return found?0:-EUCLEAN;','''    if(!found)return -EUCLEAN;
    for(i=0;i<4;i++)if(valid[i]){
        if(latest->seq-seen[i].seq>2)return -EUCLEAN;
        for(j=0;j<4;j++)if(valid[j]&&seen[i].seq+1==seen[j].seq&&!mx_edge(&seen[i],&seen[j]))return -EUCLEAN;
    }
    return 0;''')
 s=once(s,'        if(memcmp(w->a,"RNMX4K03",8)','        if(!memcmp(w->a,"RNSW4K02",8))return -EUCLEAN; /* no silent old-format downgrade */\n        if(memcmp(w->a,"RNMX4K03",8)')
 s=once(s,'static int prepare_view(', (H/'fixed_ops.h').read_text()+'\nstatic int prepare_view(')
 s=once(s,'    if(s->state==INIT){','    if(s->state>=FIX_GUARD)return fx_prepare(sb,w,s,guard_clean);\n    if(s->state==INIT){')
 s=once(s,'if(s->state==ACTIVE||s->state==CLEAN_NEW){','if(s->state==ACTIVE){ /* only in-flight payload remains the active redo obligation */')
 s=once(s,'    if(s.state==GUARD){','''    if(s.state==FIX_ACTIVE){
        rc=fx_finish(sb,w,&s,false);if(rc)goto out;
    } else if(s.state==FIX_GUARD){
        s.seq++;s.state=FIX_ABORT;rc=pair(sb,w,&s);if(rc)goto out;
        if(!clean){rc=guard_write(sb,w,false,false);if(rc)goto out;}
    } else if(s.state==GUARD){''')
 s=once(s,'static ssize_t swap_write(', (H/'fixed_write.h').read_text()+'\nstatic ssize_t swap_write(')
 s=once(s,'    bool consumed=false,mutating=false,invalidating=false,clean=false;ssize_t rc=-EOPNOTSUPP;','    bool consumed=false,mutating=false,invalidating=false,clean=false;ssize_t rc=-EOPNOTSUPP;\n    if(count==B)return fx_write(iocb,from);')
 s=once(s,'selected.state==GUARD||selected.state==ACTIVE||selected.attempt','selected.state==GUARD||selected.state==ACTIVE||selected.state==FIX_GUARD||selected.state==FIX_ACTIVE||selected.attempt')
 p.write_text(s)
def mkmarker(cookie,state,seq,attempt,epoch,digest):
 x=(b'RNMX4K03'+cookie+struct.pack('<IIQQQI',3,state,seq,attempt,epoch,digest)).ljust(B-4,b'\0')
 return x+struct.pack('<I',t.crc(x))
def exactmeta(img,seed,f,ep,vals,bitmap):
 # existing oracle independently reads actual complete target+scratch through
 # NTFS userspace tools, then checks every other byte and all MFT groups.
 t.exact(img,seed,f,ep,vals,bitmap)
def descfx(f,oldpage,newpage):
 h=bytearray(B);h[:8]=b'RNFXPG03';h[8:40]=f['cookie']
 struct.pack_into('<IIQQQQH',h,40,3,2,4,2,1,f['ids'][0],f['seq'][0])
 struct.pack_into('<QQQII',h,88,OFF,B,f['ranges'][1]+OFF,t.crc(oldpage),t.crc(newpage))
 return bytes(h)+oldpage+newpage+bytes(6*B)
def wire(img,f,oldpage,cut):
 r=img.read_bytes();c=f['ranges'][2];d=descfx(f,oldpage,patch);assert r[c+4*B:c+13*B]==d
 old=t.desc(f,1,1,0,values[1]);assert r[c+13*B:c+22*B]==old
 st,seq={30:(5,4),31:(5,4),32:(6,5),33:(6,5),34:(7,6),35:(6,5),36:(7,6)}[cut]
 m=mkmarker(f['cookie'],st,seq,2,1,t.crc(d));bank=c+(seq%2)*2*B;assert r[bank:bank+2*B]==m*2
 guarddirty=cut in (31,32,33,34,35)
 for j,p in enumerate((f['guard'],f['mirror'])):assert r[p:p+B]==f['dirty' if guarddirty else 'clean'][j]
 p=f['ranges'][1]+OFF;assert r[p:p+B]==(patch if cut in (33,34,35,36) else oldpage)
 assert all(r[o:o+B]==z for o,z in zip(f['plans'],f['groups'][1]))
 return d
def guestexe(tmp):
 src=(H.parent/'ownership-swap/guest_swap_init.c').read_text()
 src=src[:src.index('  check(mmap(')]+'''
  if(mode==3){check(pwrite(w,expected[1],N,0)==N&&!fsync(w),"first ownership");same(r,1,buf);}
  else if(mode==4){unsigned long long before=written_sectors();unsigned char pg[4096];for(int i=0;i<4096;i++)pg[i]=(unsigned char)(17+i*29);
    check(pwrite(w,pg,sizeof(pg),123*4096)==4096&&!fsync(w),"fixed pwrite+fsync");
    unsigned long long after=written_sectors();check(after>=before,"monotone fixed sectors");printf("MIXED_FIXED_SECTORS=%llu\\n",after-before);
    same(r,2,buf);printf("MIXED_FIXED_FSYNC_ACK=1\\n");
    if(cut==36){printf("OWNERSHIP_CUT=36\\n");for(;;)pause();}}
  else if(mode==5){check(pwrite(w,expected[2],N,0)==N&&!fsync(w),"second ownership");same(r,2,buf);}
  else if(mode==7){
    check(pwrite(w,expected[1],N,0)==N&&!fsync(w),"warm S1");same(r,1,buf);
    unsigned char pg[4096];for(int i=0;i<4096;i++)pg[i]=(unsigned char)(17+i*29);
    check(pwrite(w,pg,sizeof(pg),123*4096)==4096&&!fsync(w),"warm fixed");
    memcpy(expected[1]+123*4096,pg,4096);same(r,1,buf);
    check(!posix_fadvise(r,0,0,POSIX_FADV_DONTNEED),"drop warm target folios");same(r,1,buf);
    check(pwrite(w,expected[2],N,0)==N&&!fsync(w),"warm S2");same(r,2,buf);
    printf("MIXED_WARM_PINNED_READS=PASS\\n");}
  else check(0,"unknown mode");
  close(r);close(w);free(buf);check(!umount("/mnt"),"clean umount");stop(1);
}
'''
 q=tmp/'pid1.c';q.write_text(src);exe=tmp/'pid1'
 sp.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function',q,'-o',exe],check=True)
 return exe.read_bytes()
def run():
 global values
 assert __debug__ and os.geteuid()!=0
 k=Path(os.environ['RK_SWAP_MODULES']).resolve(); values=[random.Random(seed).randbytes(N) for seed in (3102,8673,404)]
 v0,v1,v2=values;oldpage=v1[OFF:OFF+B];vfix=v1[:OFF]+patch+v1[OFF+B:];assert v1!=vfix
 reserved=random.Random(91).randbytes(N)
 with tempfile.TemporaryDirectory(prefix='rntfs-fx-mixed-') as name:
  z=Path(name);exe=guestexe(z);native=z/'native'
  sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',H.parent/'ownership-swap/guest_native_init.c','-o',native],check=True)
  arg=sys.argv[1:];assert arg in ([],['shared'],['split'],['shared','smoke'],['split','smoke'])
  for split in ([False,True] if not arg else [arg[0]=='split']):
   root=z/('split' if split else 'shared');root.mkdir();f=t.generate(root,split,values,reserved);image=f['image']
   c=f['ranges'][2]; t.write_at(image,c,mkmarker(f['cookie'],0,0,0,0,0)*2)
   seed=image.read_bytes();bmp=t.nt.cli('ntfscat',str(image),'/$Bitmap')
   src=root/'src';instrument(src,f);ko=g.build(src,k)
   def boot(img,vals,mode,limit=0,first=0):
    rd=g.mkinit(root,vals,ko,exe,mode,limit,first)
    try:return g.runvm(k,img,rd,limit)
    finally:rd.unlink()
   s1=root/'swap1.img';shutil.copyfile(image,s1);boot(s1,values,3);exactmeta(s1,seed,f,1,values,bmp)
   fi=root/'fixed.img';shutil.copyfile(s1,fi);log=boot(fi,[v0,v1,vfix],4,first=1);assert 'MIXED_FIXED_FSYNC_ACK=1' in log
   exactmeta(fi,seed,f,1,[v0,vfix,v2],bmp);wire(fi,f,oldpage,36)
   # Independent cold mount with the old S payload no longer matching; next
   # S must preserve modified logical file as the now-reserved file.
   cold=fi.read_bytes();boot(fi,[v0,vfix,v2],1,first=1);assert fi.read_bytes()==cold
   boot(fi,[v0,vfix,v2],5,first=1);exactmeta(fi,seed,f,2,[v0,vfix,v2],bmp)
   nr=t.native_init(root,k,native.read_bytes(),[v2,vfix]);before=hashlib.sha256(fi.read_bytes()).digest();g.runvm(k,fi,nr,readonly=True)
   assert hashlib.sha256(fi.read_bytes()).digest()==before;nr.unlink();fi.unlink()
   print('MIXED_COLD_NATIVE_PASS',split,'S1 -> F partial -> cold mount -> S2 -> native ntfs3; target, reservation, MFT, bitmap, bystanders exact',flush=True)
   if len(arg)==2:continue
   warm=root/'warm.img';shutil.copyfile(image,warm);assert 'MIXED_WARM_PINNED_READS=PASS' in boot(warm,values,7)
   exactmeta(warm,seed,f,2,[v0,vfix,v2],bmp);warm.unlink()
   # Genuine nonmatching legacy wire must never be treated as empty/unowned.
   bad=root/'old.img';shutil.copyfile(image,bad);t.write_at(bad,c,t.marker(f['cookie'],0,0,0,0,0)*2)
   h=hashlib.sha256(bad.read_bytes()).digest();boot(bad,[],2);assert hashlib.sha256(bad.read_bytes()).digest()==h;bad.unlink()
   for cut in (30,31,32,33,34,36):
    test=root/'cut.img';shutil.copyfile(s1,test);log=boot(test,[v0,v1,vfix],4,cut,1)
    assert ('MIXED_FIXED_FSYNC_ACK=1' in log)==(cut==36)
    d=wire(test,f,oldpage,cut)
    if cut==32:
     # Fresh sealed descriptor with forged physical address: must refuse
     # before *any* disk byte changes, despite internally correct CRCs.
     bad=root/'bad.img';shutil.copyfile(test,bad);op=bytearray(d)
     struct.pack_into('<Q',op,104,f['ranges'][0]+OFF)
     t.write_at(bad,c+4*B,op);t.write_at(bad,c+2*B,mkmarker(f['cookie'],6,5,2,1,t.crc(op))*2)
     h=hashlib.sha256(bad.read_bytes()).digest();boot(bad,[],2);assert hashlib.sha256(bad.read_bytes()).digest()==h;bad.unlink()
     # Replace *both* predecessor replicas with a valid same-sequence wrong
     # family. Individually well-formed decisions, impossible adjacent edge.
     shutil.copyfile(test,bad);t.write_at(bad,c,mkmarker(f['cookie'],1,4,2,1,t.crc(d))*2)
     h=hashlib.sha256(bad.read_bytes()).digest();boot(bad,[],2);assert hashlib.sha256(bad.read_bytes()).digest()==h;bad.unlink()
     # Explicit sub-4K torn HOME; rekill after real recovery HOME fence.
     t.write_at(test,f['ranges'][1]+OFF,patch[:512]+oldpage[512:1536]+patch[1536:2048]+oldpage[2048:])
     boot(test,[v0,v1,vfix],1,35,2);wire(test,f,oldpage,35)
    result=v1 if cut in (30,31) else vfix
    boot(test,[v0,result,v2],1,first=1);exactmeta(test,seed,f,1,[v0,result,v2],bmp)
    print('MIXED_CUT_PASS',split,cut, 'old' if result==v1 else 'new',flush=True)
    test.unlink()
if __name__=='__main__':run()
