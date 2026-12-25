#!/usr/bin/env python3
"""Many-run WOF backing, including split extents, on small synthetic images."""
import pathlib,tempfile,importlib.util,struct,re
import run as vm
def load(name):
 s=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
w=load('wof-test');ls=load('streams-listed-test');lx=load('wof-lzx-test')
U=8192;CORE=4*1024**2;LOGICAL=CORE+123;B=4096;MOVES=96
def fixture(d):
 d.mkdir();p=d/'seed.img';vm.format_image(p,32*1024**2)
 raw=bytes((i*37+19)%251 for i in range(U));tail=bytes((i*13+3)%251 for i in range(123));chunks=[w.rep(65,U),raw,w.varied(U)[0],w.rep(66,U)]*(CORE//U//4)+[tail];packed=lx.combine(chunks)
 w.st.put(p,d,'/wof.bin',None,bytes(B));w.st.put(p,d,'/wof.bin','WofCompressedData',packed);q=d/'volume.img';w.make_sparse(p,q,LOGICAL)
 h=d/'wof-tag';vm.run('cc','-Wall','-Wextra','-O2',vm.ROOT/'scripts/fixtures-src/wof-tag.c','-lntfs-3g','-o',h);vm.run(h,q,2)
 return q,packed
def many(raw,attrs,vbr):
 a=w.named(attrs);old=w.sf.runlist(a,B);count=w.at.u64(a,40)//B;assert count>MOVES
 def bit(lcn):return bool(raw[w.sf.physical(vbr,lcn//8,1)]&(1<<(lcn%8)))
 def setbit(lcn,value):
  off=w.sf.physical(vbr,lcn//8,1);m=1<<(lcn%8);assert bit(lcn)!=value;raw[off]=(raw[off]|m) if value else raw[off]&~m
 # Select separated, actually free clusters, alternate low/high positions
 # to exercise signed mapping-pair deltas. Only original regular image.
 candidates=[n for n in range(2800,7900,3) if not bit(n)];assert len(candidates)>=MOVES
 selected=[];lo,hi=0,len(candidates)-1
 for i in range(MOVES):
  if i%2==0:selected.append(candidates[lo]);lo+=1
  else:selected.append(candidates[hi]);hi-=1
 new=[]
 for i in range(count):
  original=w.sf.physical(old,i*B,B)//B
  if i<MOVES:
   target=selected[i];raw[target*B:(target+1)*B]=raw[original*B:(original+1)*B];setbit(target,True);setbit(original,False);lcn=target
  else:lcn=original
  if new and new[-1][1]+new[-1][2]==lcn:
   v,l,n=new[-1];new[-1]=(v,l,n+1)
  else:new.append((i,lcn,1))
 assert len(new)>32
 w.source_replace(attrs,new);print('WOF_FRAG_MANY_RUNS',len(new),'clusters',count,'relocated',MOVES)
def packed_raw_oracle(p):
 num=w.rt.inode(p,'wof.bin')
 with p.open('rb') as f:
  h=w.sf.header(f);attrs=list(w.at.attrs(w.sf.record(f,h,num)));base=w.named(attrs);size=w.at.u64(base,48);runs=ls.pairs(base)
  listing=[a for a in attrs if w.at.u32(a,0)==0x20]
  if listing:
   a=listing[0]
   if a[8]:data=w.sf.read_runs(f,w.sf.runlist(a,h[0]),0,w.at.u64(a,48))
   else:off=w.at.u16(a,20);data=a[off:off+w.at.u32(a,16)]
   pos=0
   while pos<len(data):
    n=w.at.u16(data,pos+4);e=data[pos:pos+n];pos+=n
    if w.at.u32(e,0)!=0x80 or not e[6] or w.at.u64(e,8)==0:continue
    name=e[e[7]:e[7]+2*e[6]].decode('utf-16-le')
    if name!='WofCompressedData':continue
    ref=w.at.u64(e,16);number=ref&((1<<48)-1);ext=w.sf.record(f,h,number);assert w.at.u16(ext,16)==ref>>48
    a=next(x for x in w.at.attrs(ext) if w.at.u16(x,14)==w.at.u16(e,24));assert w.at.u64(a,16)==w.at.u64(e,8);runs.extend(ls.pairs(a))
  assert len(runs)>32;converted=[(v*B,l*B,n*B) for v,l,n in runs];out=w.sf.read_runs(f,converted,0,size)
  print('WOF_FRAG_RAW_ORACLE',p.name,len(runs),len(out));return out
def verify_native(p,packed):
 before=vm.sha(p);vm.run('ntfsfix','-n',p);assert vm.sha(p)==before
 assert packed_raw_oracle(p)==packed
 res=vm.run('ntfscat','-n','WofCompressedData',p,'/wof.bin',capture_output=True)
 if res.stdout!=packed:
  # libntfs may refuse this fragmented source even though the independent
  # mapping oracle is exact. Native kernel comparison remains mandatory.
  assert res.stdout==packed[:len(res.stdout)] and b'Input/output error' in res.stderr,res.stderr
  print('WOF_FRAG_LIBNTFS_LIMIT',p.name,'exact prefix',len(res.stdout),res.stderr.decode().strip())
def main():
 vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);assert vm.os.geteuid()!=0;vm.run('make','-j2')
 with tempfile.TemporaryDirectory(prefix='wof-fixture-frag-many-',dir=vm.TMP) as path:
  d=pathlib.Path(path);p,packed=fixture(d/'seed');a=d/'many.img';w.mutate(p,a,many);b=d/'listed-many.img';ls.split(a,b,'/wof.bin','WofCompressedData',48,'good',True);verify_native(a,packed);verify_native(b,packed)
  before=[vm.sha(q) for q in (a,b)];log=d/'frag-many.log';vm.qemu(vm.initramfs('wof-frag-many',d),[a,b],log);raw=log.read_text();assert 'WOF_GUEST=PASS' in raw and before==[vm.sha(q) for q in (a,b)]
  expected=((len(packed)+B-1)//B)*(B//512)
  blocks=[int(x) for x in re.findall(r'WOF_FRAG_STAT driver=rustntfs image=\d+ blocks=(\d+)',raw)];assert blocks==[expected,expected],(blocks,expected)
  vm.persist(log,'wof-frag-many');print('WOF_FRAG_MANY_SUITE=PASS original images unchanged, physical 512-byte blocks',expected)
if __name__=='__main__':main()
