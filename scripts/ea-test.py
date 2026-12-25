#!/usr/bin/env python3
"""Stock-created EA fixtures + independent raw NTFS EA oracle, native vs
Rust xattrs, malformed resident/nonresident/Windows byte names and AD streams.
Only disposable ordinary files and private QEMU guest block images."""
import argparse,importlib.util,pathlib,struct,tempfile
import run as vm

def load(name):
 s=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
sf=load('statfs-test');rt=load('resident-test');st=load('streams-test');at=sf.at
B=4096

def guest(kind,paths,writable=False):
 d=paths[0].parent;arc=vm.initramfs(kind,d);log=d/(kind+'.log');before=[vm.sha(p) for p in paths];vm.qemu(arc,paths,log,writable=writable);assert 'EA_GUEST=PASS' in log.read_text()
 if not writable:assert before==[vm.sha(p) for p in paths]
 vm.persist(log,kind);return log.read_text()
def entries(raw):
 out=[];off=0
 while off<len(raw):
  nxt,flags,nl,vl=struct.unpack_from('<IBBH',raw,off);used=8+nl+1+vl;assert nxt==(used+3)&~3 and off+nxt<=len(raw);name=bytes(raw[off+8:off+8+nl]);assert raw[off+8+nl]==0;out.append((name,bytes(raw[off+9+nl:off+used]),flags));off+=nxt
 assert off==len(raw);return out

def getattr_bytes(f,h,a):
 if not a[8]:return bytes(a[at.u16(a,20):at.u16(a,20)+at.u32(a,16)])
 assert at.u64(a,48)==at.u64(a,56);return bytes(sf.read_runs(f,sf.runlist(a,h[0]),0,at.u64(a,48)))
def attrs_for(p,file):
 n=rt.inode(p,file)
 with p.open('rb') as f:
  h=sf.header(f);r=sf.record(f,h,n);attrs=list(at.attrs(r));list_attrs=[a for a in attrs if at.u32(a,0)==0x20]
  refs=[];found={}
  if list_attrs:
   assert len(list_attrs)==1;raw=getattr_bytes(f,h,list_attrs[0]);pos=0
   while pos<len(raw):
    kind=at.u32(raw,pos);size=at.u16(raw,pos+4);assert size>=26 and pos+size<=len(raw);ref=at.u64(raw,pos+16);ident=at.u16(raw,pos+24);vcn=at.u64(raw,pos+8);number=ref&((1<<48)-1)
    if kind in (0xd0,0xe0):
     assert vcn==0 and at.u16(sf.record(f,h,number),16)==ref>>48;matches=[a for a in at.attrs(sf.record(f,h,number)) if at.u16(a,14)==ident and at.u32(a,0)==kind];assert len(matches)==1 and kind not in found;found[kind]=matches[0];refs.append((hex(kind),number,ident))
    pos+=size
  else:
   found={at.u32(a,0):a for a in attrs if at.u32(a,0) in (0xd0,0xe0)}
  i=getattr_bytes(f,h,found[0xd0]);raw=getattr_bytes(f,h,found[0xe0]);packed,need,unpacked=struct.unpack('<HHI',i);rows=entries(raw);assert unpacked==len(raw) and packed==sum(5+len(n)+len(v) for n,v,_ in rows) and need==sum(bool(fl&0x80) for _,_,fl in rows)
  print('EA_RAW_ORACLE',file,'info',(packed,need,unpacked),'resident',not found[0xe0][8],'listed',refs,'rows',[(n,len(v),fl) for n,v,fl in rows]);return dict((n,v) for n,v,_ in rows),refs

def prepare(root):
 d=root/'native';d.mkdir();p=vm.clone(vm.IMAGES/'good.img',d/'volume.img');guest('ea-prepare',[p],True)
 st.put(p,d,'/hello.txt','Meta',b'ads');rows,_=attrs_for(p,'hello.txt');assert rows=={b'user.alpha':b'alpha',b'user.empty':b''}
 rows,_=attrs_for(p,'large.bin');assert rows[b'user.blob']==bytes((i*37+19)%251 for i in range(4200)) and rows[b'user.Case']==b'upper' and rows[b'user.case']==b'lower' and rows[b'trusted.hidden']==b'secret' and rows[b'user.'+b'n'*135]==b'long'
 rows,_=attrs_for(p,'ea-dir');assert rows[b'user.dir']==b'directory' and b'$LXUID' in rows
 return p

def clone(root,name,p):d=root/name;d.mkdir();return vm.clone(p,d/'volume.img')
def resident(a,value):
 off=24;n=(off+len(value)+7)&~7;raw=bytearray(a[:off])+bytes(n-off);at.p32(raw,4,n);at.p32(raw,16,len(value));at.p16(raw,20,off);raw[off:off+len(value)]=value;return raw

def mutate(seed,out,file,op):
 raw=bytearray(vm.regular(seed).read_bytes());n=rt.inode(seed,file)
 with seed.open('rb') as f:
  h=sf.header(f);rec=sf.record(f,h,n);loc=sf.physical(h[4],n*h[3],h[3]);attrs=list(at.attrs(rec))
 op(raw,attrs);raw[loc:loc+h[3]]=at.install(rec,attrs);vm.exclusive(out,data=raw)
def ea_attr(attrs,kind):return next(a for a in attrs if at.u32(a,0)==kind)
def info_bad(raw,attrs):
 a=ea_attr(attrs,0xd0);off=at.u16(a,20);at.p16(a,off,at.u16(a,off)+1)
def duplicate(raw,attrs):
 a=ea_attr(attrs,0xe0);off=at.u16(a,20);nxt=at.u32(a,off);nl=a[off+5];assert nl==a[off+nxt+5];a[off+nxt+8:off+nxt+8+nl]=a[off+8:off+8+nl]
def zero_mid(raw,attrs):
 a=ea_attr(attrs,0xe0);at.p32(a,at.u16(a,20),0)
def invalid_flag(raw,attrs):
 a=ea_attr(attrs,0xe0);a[at.u16(a,20)+4]=1
def missing_info(raw,attrs):attrs.remove(ea_attr(attrs,0xd0))
def short_init(raw,attrs):
 a=ea_attr(attrs,0xe0);assert a[8];at.p64(a,56,at.u64(a,48)-1)
def bad_alloc(raw,attrs):
 a=ea_attr(attrs,0xe0);assert a[8];at.p64(a,40,at.u64(a,40)+B)
def sparse_flag(raw,attrs):
 a=ea_attr(attrs,0xe0);assert a[8];at.p16(a,12,0x8000)
def win(raw,attrs):
 rows=[(b'WIN\xff',b'data',0x80),(b'bare',b'',0)];r=bytearray()
 for name,value,flags in rows:
  size=(8+len(name)+1+len(value)+3)&~3;row=bytearray(size);struct.pack_into('<IBBH',row,0,size,flags,len(name),len(value));row[8:8+len(name)]=name;row[9+len(name):9+len(name)+len(value)]=value;r+=row
 a=ea_attr(attrs,0xe0);attrs[attrs.index(a)]=resident(a,r);i=ea_attr(attrs,0xd0);attrs[attrs.index(i)]=resident(i,struct.pack('<HHI',sum(5+len(n)+len(v) for n,v,_ in rows),1,len(r)))

def list_entry(a,num,seq):
 name=bytes(a[at.u16(a,10):at.u16(a,10)+a[9]*2]) if a[9] else b'';size=(26+len(name)+7)&~7;e=bytearray(size);at.p32(e,0,at.u32(a,0));at.p16(e,4,size);e[6]=a[9];e[7]=26;at.p64(e,8,at.u64(a,16) if a[8] else 0);at.p64(e,16,num|(seq<<48));at.p16(e,24,at.u16(a,14));e[26:26+len(name)]=name;return e

def external_pair(seed,out):
 # Independently build ordinary valid ATTRIBUTE_LIST with the two EA
 # attributes in DISTINCT extension FILE records. EA nonresident physical
 # mapping is unchanged. Set only the four preallocated free MFT bitmap bits.
 raw=bytearray(vm.regular(seed).read_bytes());numbers=[rt.inode(seed,n) for n in ('hello.txt','large.bin')]
 with seed.open('rb') as f:
  h=sf.header(f);c,blocks,count,rs,runs,*_=h;assert c==B and rs==1024;mb=sf.attr(sf.record(f,h,0),0xb0);br=sf.runlist(mb,c)
 def claim():
  n=next(n for n in range(24,count) if not raw[sf.physical(br,n//8,1)]&(1<<(n%8)));loc=sf.physical(runs,n*rs,rs);seq=(at.u16(raw,loc+16)+1)&65535 or 1;raw[sf.physical(br,n//8,1)]|=1<<(n%8);return n,loc,seq
 for num in numbers:
  loc=sf.physical(runs,num*rs,rs);base=at.decoded(raw,loc,rs);seq=at.u16(base,16);attrs=list(at.attrs(base));assert not any(at.u32(a,0)==0x20 for a in attrs);retained=[];listing=bytearray();extensions=[]
  for a in attrs:
   if at.u32(a,0) in (0xd0,0xe0):
    n,xloc,xseq=claim();a=bytearray(a);at.p16(a,14,0);listing+=list_entry(a,n,xseq);x=bytearray(rs);x[:at.u16(base,20)]=base[:at.u16(base,20)];at.p16(x,16,xseq);at.p16(x,18,0);at.p16(x,22,1);at.p64(x,32,num|(seq<<48));at.p16(x,40,1);at.p32(x,44,n);raw[xloc:xloc+rs]=at.install(x,[a]);extensions.append(n)
   else:retained.append(a);listing+=list_entry(a,num,seq)
  assert len(extensions)==2;ident=at.u16(base,40);at.p16(base,40,ident+1);retained.insert(1,at.listattr(listing,ident));raw[loc:loc+rs]=at.install(base,retained)
  print('EA_EXTERNAL_PAIR',num,extensions)
 vm.exclusive(out,data=raw);before=vm.sha(out);vm.run('ntfsfix','-n',out);assert vm.sha(out)==before
 for name in ('hello.txt','large.bin'):
  expected,_=attrs_for(seed,name);actual,refs=attrs_for(out,name);assert expected==actual and len(refs)==2 and len({x[1] for x in refs})==2 and all(x[1]!=rt.inode(seed,name) for x in refs)

def modify_list(raw,attrs,kind,mode):
 a=ea_attr(attrs,0x20);assert not a[8];value=bytearray(a[at.u16(a,20):at.u16(a,20)+at.u32(a,16)]);pos=0
 while pos<len(value):
  n=at.u16(value,pos+4)
  if at.u32(value,pos)==kind:
   if mode=='bad-seq':at.p16(value,pos+22,(at.u16(value,pos+22)+1)&65535 or 1)
   elif mode=='bad-vcn':at.p64(value,pos+8,1)
   elif mode=='omit':del value[pos:pos+n]
   elif mode=='duplicate':value[pos:pos]=value[pos:pos+n]
   else:raise AssertionError(mode)
   attrs[attrs.index(a)]=resident(a,value);return
  pos+=n
 raise AssertionError('missing list entry')

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--smoke-only',action='store_true');args=ap.parse_args()
 assert vm.os.geteuid()!=0;vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.simple();vm.run('make','-j2');original=vm.sha(vm.IMAGES/'good.img')
 with tempfile.TemporaryDirectory(prefix='ea-suite-',dir=vm.TMP) as path:
  d=pathlib.Path(path);p=prepare(d);before=vm.sha(p);guest('ea-check',[clone(d,'check',p)])
  listed=clone(d,'listed',p)
  for i in range(10):st.put(listed,listed.parent,'/hello.txt',f'extra{i}',bytes([i])*200)
  rows,refs=attrs_for(listed,'hello.txt');assert refs and rows=={b'user.alpha':b'alpha',b'user.empty':b''};guest('ea-listed',[listed]);print('EA_LISTED_REFS',refs)
  extdir=d/'external';extdir.mkdir();ext=extdir/'volume.img';external_pair(p,ext);guest('ea-check',[ext]);print('EA_EXTERNAL_RESIDENT_AND_NONRESIDENT_PASS')
  q=clone(d,'mutable',p);h=vm.sha(q);guest('ea-rw',[q],True);assert vm.sha(q)==h
  if not args.smoke_only:
   bad=d/'bad';bad.mkdir();paths=[]
   for idx,op in enumerate((info_bad,duplicate,zero_mid,invalid_flag,missing_info,short_init,bad_alloc,sparse_flag)):
    q=bad/(str(idx)+'.img');mutate(p,q,'hello.txt' if idx<5 else 'large.bin',op);paths.append(q)
   guest('ea-malformed',paths)
   b=d/'bad-list';b.mkdir();paths=[]
   for idx,(file,kind,mode) in enumerate((('hello.txt',0xd0,'bad-seq'),('hello.txt',0xd0,'omit'),('hello.txt',0xe0,'duplicate'),('large.bin',0xe0,'bad-vcn'))):
    q=b/(str(idx)+'.img');mutate(ext,q,file,lambda raw,attrs,k=kind,m=mode:modify_list(raw,attrs,k,m));paths.append(q)
   guest('ea-listed-malformed',paths)
   w=d/'raw-win';w.mkdir();q=w/'volume.img';mutate(p,q,'hello.txt',win);rows,_=attrs_for(q,'hello.txt');assert rows=={b'WIN\xff':b'data',b'bare':b''};guest('ea-win-raw',[q]);assert vm.run('ntfscat',q,'/hello.txt',capture_output=True).stdout==vm.PAYLOAD['hello.txt']
  assert vm.sha(p)==before
 assert vm.sha(vm.IMAGES/'good.img')==original;print('EA_SUITE=PASS: all original fixtures unchanged')
if __name__=='__main__':main()
