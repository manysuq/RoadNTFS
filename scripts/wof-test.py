#!/usr/bin/env python3
"""Synthetic native WOF fixture, raw and independently encoded XPRESS chunks.
No external WIM files, actual system files, host modules or physical disks."""
import argparse,importlib.util,pathlib,struct,tempfile
import run as vm

def load(name):
 s=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
sf=load('statfs-test');rt=load('resident-test');st=load('streams-test');at=sf.at
B=4096

def rep(byte,size):
 # Canonical two-symbol Huffman code: literal (0), long offset-one match
 # (1). Two little-endian bit words maintain the specified lookahead; the
 # long-length byte and u16 follow the words. Independent simple encoder.
 assert size>=273 and size<=65535;table=bytearray(256)
 for sym in (byte,271):table[sym//2]|=1<<(4*(sym%2))
 return bytes(table)+struct.pack('<HHBH',0x4000,0,255,size-4)
def varied(unit):
 # Independent fixed complete 9-bit canonical alphabet (symbol code=value).
 # Reserve two bit words; raw length extensions are interleaved after the
 # reserved lookahead words as described in MS-XCA final encoding phase.
 data=bytearray(4);p1,p2,free,word=0,2,16,0
 def bits(n,v):
  nonlocal p1,p2,free,word
  assert 0<=n<=16 and 0<=v<(1<<n)
  if n<=free:word=(word<<n)|v;free-=n;return
  word=(word<<free)|(v>>(n-free));struct.pack_into('<H',data,p1,word&65535);p1,p2=p2,len(data);data.extend(b'\0\0');n-=free;word=v&((1<<n)-1);free=16-n
 def value(i):return ((i%73)*17+23)%251
 pos=0
 for pos in range(73):bits(9,value(pos))
 pos=73;k=0;lengths=[3,7,17,18,38,100,272,273,511]
 while pos<unit:
  if k%5==0 or unit-pos<3:bits(9,value(pos));pos+=1;k+=1;continue
  length=min(lengths[k%len(lengths)],unit-pos);distance=73*min(1+k%4,pos//73);slot=distance.bit_length()-1;header=min(length-3,15);bits(9,256+slot*16+header)
  if header==15:
   extra=length-18
   if extra<255:data.append(extra)
   else:data.append(255);data.extend(struct.pack('<H',length-3))
  bits(slot,distance-(1<<slot));pos+=length;k+=1
 bits(9,256);struct.pack_into('<H',data,p1,(word<<free)&65535);struct.pack_into('<H',data,p2,0)
 packed=bytes([0x99])*256+data;expected=bytes(value(i) for i in range(unit));assert len(packed)<unit
 return packed,expected

def payload(unit,mode='complex'):
 if mode=='resident':return rep(65,unit),b'A'*unit
 if mode=='raw-single':
  raw=bytes((i*37+19)%251 for i in range(unit));return raw,raw
 raw=bytes((i*37+19)%251 for i in range(unit));tail=bytes((i*13+3)%251 for i in range(123));third,third_raw=varied(unit) if mode=='complex' else (rep(66,unit),b'B'*unit);chunks=[rep(65,unit),raw,third,tail];offsets=[];pos=0
 for c in chunks[:-1]:pos+=len(c);offsets.append(pos)
 compressed=b''.join(struct.pack('<I',x) for x in offsets)+b''.join(chunks);expected=b'A'*unit+raw+third_raw+tail
 return compressed,expected
def make_sparse(seed,out,logical_override=None):
 raw=bytearray(vm.regular(seed).read_bytes());num=rt.inode(seed,'wof.bin')
 with seed.open('rb') as f:
  h=sf.header(f);c,blocks,count,rs,runs,*_=h;rec=sf.record(f,h,num);loc=sf.physical(runs,num*rs,rs);attrs=list(at.attrs(rec));a=next(a for a in attrs if at.u32(a,0)==0x80 and not a[9]);allocated=at.u64(a,40);data=sf.runlist(a,c);vb=sf.runlist(sf.attr(sf.record(f,h,6),0x80),c)
 for _,disk,length in data:
  for lcn in range(disk//c,(disk+length)//c):
   off=sf.physical(vb,lcn//8,1);mask=1<<(lcn%8);assert raw[off]&mask;raw[off]&=~mask
 logical=at.u64(a,48) if logical_override is None else logical_override;clusters=(logical+c-1)//c;pairs=at.native_pairs([(0,-1,clusters)],0,clusters-1);n=(72+len(pairs)+7)&~7;b=bytearray(n);b[:64]=a[:64];at.p32(b,4,n);at.p16(b,12,0x8000);at.p16(b,32,72);at.p16(b,34,4);at.p64(b,24,clusters-1);at.p64(b,40,clusters*c);at.p64(b,48,logical);at.p64(b,56,logical);at.p64(b,64,0);b[72:72+len(pairs)]=pairs;attrs[attrs.index(a)]=b
 # Set sparse flags on authoritative file metadata. Native reparse API
 # will set the reparse tag/flag and corresponding index metadata.
 for a in attrs:
  kind=at.u32(a,0)
  if kind in (0x10,0x30):off=at.u16(a,20)+(32 if kind==0x10 else 56);at.p32(a,off,at.u32(a,off)|0x200)
 raw[loc:loc+rs]=at.install(rec,attrs);vm.exclusive(out,data=raw)
def fixture(d,unit=4096,mode='complex',encoded=None,cluster=4096):
 d.mkdir();p=d/'seed.img'
 if cluster==4096:vm.format_image(p,32*1024**2)
 else:
  vm.exclusive(p,size=32*1024**2);vm.run('mkntfs','-F','-Q','-s','512','-c',str(cluster),p)
 compressed,expected=payload(unit,mode) if encoded is None else encoded;st.put(p,d,'/wof.bin',None,bytes(len(expected)));st.put(p,d,'/wof.bin','WofCompressedData',compressed);q=d/'volume.img';make_sparse(p,q)
 helper=d/'wof-tag';vm.run('cc','-Wall','-Wextra','-O2',vm.ROOT/'scripts/fixtures-src/wof-tag.c','-lntfs-3g','-o',helper);vm.run(helper,q,{4096:0,8192:2,16384:3,32768:1}[unit]);assert vm.run('ntfscat','-n','WofCompressedData',q,'/wof.bin',capture_output=True).stdout==compressed
 print(vm.run('ntfsinfo','-F','/wof.bin',q,capture_output=True,text=True).stdout);before=vm.sha(q);vm.run('ntfsfix','-n',q);assert vm.sha(q)==before;return q,expected


def guest(kind,paths,writable=False):
 d=paths[0].parent;before=[vm.sha(p) for p in paths];log=d/(kind+'.log');vm.qemu(vm.initramfs(kind,d),paths,log,writable=writable);assert 'WOF_GUEST=PASS' in log.read_text() and before==[vm.sha(p) for p in paths];vm.persist(log,kind)
def mutate(seed,out,op):
 raw=bytearray(vm.regular(seed).read_bytes());num=rt.inode(seed,'wof.bin')
 with seed.open('rb') as f:h=sf.header(f);rec=sf.record(f,h,num);loc=sf.physical(h[4],num*h[3],h[3]);attrs=list(at.attrs(rec));vb=sf.runlist(sf.attr(sf.record(f,h,6),0x80),B)
 op(raw,attrs,vb);raw[loc:loc+h[3]]=at.install(rec,attrs);vm.exclusive(out,data=raw)
def rp(attrs):return next(a for a in attrs if at.u32(a,0)==0xc0)
def data(attrs):return next(a for a in attrs if at.u32(a,0)==0x80 and not a[9])
def named(attrs):return st.named(attrs,'WofCompressedData')
def rp_field(attrs,off,val):a=rp(attrs);at.p32(a,at.u16(a,20)+off,val)
def stream_offset(attrs,off,n):return sf.physical(sf.runlist(named(attrs),B),off,n)
def table(raw,attrs,index,value):at.p32(raw,stream_offset(attrs,index*4,4),value)
def source_replace(attrs,newruns):
 a=named(attrs);start=at.u16(a,32);clusters=at.u64(a,40)//B;pairs=at.native_pairs(newruns,0,clusters-1);b=bytearray(a[:start])+pairs;b+=bytes((-len(b))%8);at.p32(b,4,len(b));attrs[attrs.index(a)]=b

def fragmented(raw,attrs,vbr):
 a=named(attrs);runs=sf.runlist(a,B);clusters=at.u64(a,40)//B;assert clusters>=3
 def bit(lcn):return bool(raw[sf.physical(vbr,lcn//8,1)]&(1<<(lcn%8)))
 def setbit(lcn,value):
  off=sf.physical(vbr,lcn//8,1);m=1<<(lcn%8);assert bit(lcn)!=value;raw[off]=(raw[off]|m) if value else raw[off]&~m
 old=sf.physical(runs,B,B)//B;target=next(n for n in range(2500,8190) if not bit(n));raw[target*B:(target+1)*B]=raw[old*B:(old+1)*B];setbit(target,True);setbit(old,False);new=[]
 for i in range(clusters):
  l=target if i==1 else sf.physical(runs,i*B,B)//B
  if new and new[-1][1]+new[-1][2]==l:new[-1]=(new[-1][0],new[-1][1],new[-1][2]+1)
  else:new.append((i,l,1))
 source_replace(attrs,new);print('WOF_FRAGMENTED_STREAM',new,'old LCN',old,'new',target)
def bad_unnamed(raw,attrs,vb):
 a=data(attrs);clusters=at.u64(a,40)//B;off=at.u16(a,32);first=sf.runlist(named(attrs),B)[0][1]//B;pairs=at.runpair(first,clusters);b=bytearray(a[:off])+pairs;b+=bytes((-len(b))%8);at.p32(b,4,len(b));attrs[attrs.index(a)]=b
def alias_map(raw,attrs,vb):
 a=named(attrs);runs=sf.runlist(a,B);clusters=at.u64(a,40)//B;first=runs[0][1]//B;assert clusters>=2;source_replace(attrs,[(0,first,1),(1,first,clusters-1)])
def bad_fn(raw,attrs,vb):
 a=next(a for a in attrs if at.u32(a,0)==0x30);off=at.u16(a,20);at.p32(a,off+56,at.u32(a,off+56)|0x400);at.p32(a,off+60,0xa000000c)
def bad_si(raw,attrs,vb):
 a=next(a for a in attrs if at.u32(a,0)==0x10);off=at.u16(a,20);at.p32(a,off+32,at.u32(a,off+32)&~0x400)
def bad_init(raw,attrs,vb):a=named(attrs);at.p64(a,56,at.u64(a,48)-1)
def bad_codebook(raw,attrs,vb):raw[stream_offset(attrs,12,1)]=0x11
def bad_backref(raw,attrs,vb):off=stream_offset(attrs,12+256,2);raw[off:off+2]=b'\x00\x80'
def bad_match_len(raw,attrs,vb):off=stream_offset(attrs,12+261,2);raw[off:off+2]=b'\xff\xff'

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--smoke-only',action='store_true');args=ap.parse_args();assert vm.os.geteuid()!=0;vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.run('make','-j2')
 with tempfile.TemporaryDirectory(prefix='wof-fixture-suite-',dir=vm.TMP) as path:
  d=pathlib.Path(path);paths=[]
  for unit,mode in [(4096,'complex'),(8192,'complex'),(16384,'complex'),(4096,'resident'),(4096,'raw-single')]:
   p,e=fixture(d/f'{unit}-{mode}',unit,mode);paths.append(p)
  f=d/'fragmented';f.mkdir();frag=f/'volume.img';mutate(paths[1],frag,fragmented);before=vm.sha(frag);vm.run('ntfsfix','-n',frag);assert vm.sha(frag)==before;assert vm.run('ntfscat','-n','WofCompressedData',frag,'/wof.bin',capture_output=True).stdout==payload(8192)[0];paths.append(frag)
  guest('wof-all',paths);print('WOF_ALL_NATIVE_AND_RUST_PASS')
  if not args.smoke_only:
   bad=d/'bad-meta';bad.mkdir();ops=[lambda r,a,v:rp_field(a,12,1),lambda r,a,v:rp_field(a,20,99),lambda r,a,v:rp_field(a,24,1),lambda r,a,v:rp_field(a,8,2),lambda r,a,v:table(r,a,0,0),lambda r,a,v:table(r,a,0,0xffffffff),lambda r,a,v:table(r,a,1,1),lambda r,a,v:table(r,a,0,4097),bad_unnamed,alias_map,bad_fn,bad_si,bad_init,lambda r,a,v:a.remove(named(a))]
   malformed=[]
   for i,op in enumerate(ops):q=bad/(str(i)+'.img');mutate(paths[0],q,op);malformed.append(q)
   guest('wof-bad-meta',malformed)
   bad=d/'bad-data';bad.mkdir();malformed=[]
   for i,op in enumerate([bad_codebook,bad_backref,bad_match_len]):q=bad/(str(i)+'.img');mutate(paths[0],q,op);malformed.append(q)
   guest('wof-bad-data',malformed)
   m=d/'mutable';m.mkdir();q=vm.clone(paths[0],m/'volume.img');guest('wof-rw',[q],True)
 print('WOF_SUITE=PASS: all original fixtures unchanged')
if __name__=='__main__':main()
