#!/usr/bin/env python3
"""Independent multi-extent nonresident $EA fixture and native xattr oracle.
Relocates one EA tail cluster in a disposable regular image and constructs
separate extension records for info, VCN0 and VCN1. No user/physical disk."""
import importlib.util,pathlib,struct,tempfile
spec=importlib.util.spec_from_file_location('et',pathlib.Path(__file__).with_name('ea-test.py'));et=importlib.util.module_from_spec(spec);spec.loader.exec_module(et)
vm,sf,rt,at=et.vm,et.sf,et.rt,et.at
B=4096

def split(seed,out):
 raw=bytearray(vm.regular(seed).read_bytes());num=rt.inode(seed,'large.bin')
 with seed.open('rb') as f:
  h=sf.header(f);c,blocks,count,rs,runs,*_=h;assert c==B and rs==1024;mb=sf.attr(sf.record(f,h,0),0xb0);mbr=sf.runlist(mb,c);vb=sf.attr(sf.record(f,h,6),0x80);vbr=sf.runlist(vb,c)
 def claim():
  n=next(n for n in range(24,count) if not raw[sf.physical(mbr,n//8,1)]&(1<<(n%8)));loc=sf.physical(runs,n*rs,rs);seq=(at.u16(raw,loc+16)+1)&65535 or 1;raw[sf.physical(mbr,n//8,1)]|=1<<(n%8);return n,loc,seq
 def bit(lcn):return bool(raw[sf.physical(vbr,lcn//8,1)]&(1<<(lcn%8)))
 def setbit(lcn,value):
  loc=sf.physical(vbr,lcn//8,1);m=1<<(lcn%8);assert bit(lcn)!=value;raw[loc]=(raw[loc]|m) if value else raw[loc]&~m
 loc=sf.physical(runs,num*rs,rs);base=at.decoded(raw,loc,rs);seq=at.u16(base,16);attrs=list(at.attrs(base));assert not any(at.u32(a,0)==0x20 for a in attrs);retained=[];listing=bytearray();extensions=[]
 a=et.ea_attr(attrs,0xe0);assert a[8] and at.u64(a,40)==2*B;ea_runs=sf.runlist(a,c);first=sf.physical(ea_runs,0,B)//B;old_tail=sf.physical(ea_runs,B,B)//B
 target=next(n for n in range(2500,blocks-1) if not bit(n));raw[target*B:(target+1)*B]=raw[old_tail*B:(old_tail+1)*B];setbit(target,True);setbit(old_tail,False)
 newruns=[(0,first,1),(1,target,1)];new_attrs=[at.extent(a,0,0,newruns,True),at.extent(a,1,1,newruns,False)]
 def ext(a):
  n,xloc,xseq=claim();a=bytearray(a);at.p16(a,14,0);listing.extend(et.list_entry(a,n,xseq));x=bytearray(rs);x[:at.u16(base,20)]=base[:at.u16(base,20)];at.p16(x,16,xseq);at.p16(x,18,0);at.p16(x,22,1);at.p64(x,32,num|(seq<<48));at.p16(x,40,1);at.p32(x,44,n);raw[xloc:xloc+rs]=at.install(x,[a]);extensions.append(n)
 for a in attrs:
  if at.u32(a,0)==0xd0:ext(a)
  elif at.u32(a,0)==0xe0:
   for e in new_attrs:ext(e)
  else:retained.append(a);listing+=et.list_entry(a,num,seq)
 assert len(extensions)==3;ident=at.u16(base,40);at.p16(base,40,ident+1);retained.insert(1,at.listattr(listing,ident));raw[loc:loc+rs]=at.install(base,retained)
 vm.exclusive(out,data=raw);before=vm.sha(out);vm.run('ntfsfix','-n',out);assert vm.sha(out)==before;assert vm.run('ntfscat',out,'/large.bin',capture_output=True).stdout==vm.PAYLOAD['large.bin']
 print('EA_SPLIT_EXTENTS',num,extensions,'physical first/tail',first,target,'old tail',old_tail);return extensions,first

def pairs(a):
 raw=a[at.u16(a,32):];pos=0;vcn=at.u64(a,16);lcn=0;out=[]
 while raw[pos]:
  head=raw[pos];pos+=1;nb=head&15;ob=head>>4;length=int.from_bytes(raw[pos:pos+nb],'little');pos+=nb;lcn+=int.from_bytes(raw[pos:pos+ob],'little',signed=True);pos+=ob;assert length and ob and lcn>=0;out.append((vcn*B,lcn*B,length*B));vcn+=length
 assert vcn==at.u64(a,24)+1;return out

def oracle(p,expected):
 num=rt.inode(p,'large.bin')
 with p.open('rb') as f:
  h=sf.header(f);r=sf.record(f,h,num);a=sf.attr(r,0x20);raw=et.getattr_bytes(f,h,a);pos=0;data=[];info=None;refs=[]
  while pos<len(raw):
   kind=at.u32(raw,pos);size=at.u16(raw,pos+4);vcn=at.u64(raw,pos+8);ref=at.u64(raw,pos+16);ident=at.u16(raw,pos+24);n=ref&((1<<48)-1)
   if kind in (0xd0,0xe0):
    rec=sf.record(f,h,n);assert at.u16(rec,16)==ref>>48 and at.u64(rec,32)==num|(at.u16(r,16)<<48);a=next(a for a in at.attrs(rec) if at.u32(a,0)==kind and at.u16(a,14)==ident);refs.append((hex(kind),n,vcn))
    if kind==0xd0:info=et.getattr_bytes(f,h,a)
    else:assert at.u64(a,16)==vcn;data.append(a)
   pos+=size
  assert len(data)==2 and len({n for _,n,_ in refs})==3;runmap=[];nextpos=0
  for a in data:
   for v,l,n in pairs(a):assert v==nextpos;runmap.append((v,l,n));nextpos+=n
  assert nextpos==at.u64(data[0],40)==2*B;size=at.u64(data[0],48);assert size==at.u64(data[0],56);value=sf.read_runs(f,runmap,0,size);rows=et.entries(value);packed,need,unpacked=struct.unpack('<HHI',info);assert len(value)==unpacked and packed==sum(5+len(n)+len(v) for n,v,_ in rows) and need==sum(bool(fl&0x80) for _,_,fl in rows)
 assert dict((n,v) for n,v,_ in rows)==expected;print('EA_SPLIT_RAW_ORACLE',refs,runmap,'bytes',size)

def corrupt_ext(p,out,number,op):
 raw=bytearray(vm.regular(p).read_bytes())
 with p.open('rb') as f:h=sf.header(f);rec=sf.record(f,h,number);loc=sf.physical(h[4],number*h[3],h[3]);attrs=list(at.attrs(rec))
 op(attrs);raw[loc:loc+h[3]]=at.install(rec,attrs);vm.exclusive(out,data=raw)
def cont_alias(attrs,first):
 a=et.ea_attr(attrs,0xe0);off=at.u16(a,32);raw=bytearray(a[:off])+at.runpair(first,1);raw+=bytes((-len(raw))%8);at.p32(raw,4,len(raw));attrs[attrs.index(a)]=raw

def high(attrs):at.p64(et.ea_attr(attrs,0xe0),24,2)
def first_alloc(attrs):at.p64(et.ea_attr(attrs,0xe0),40,3*B)
def first_init(attrs):a=et.ea_attr(attrs,0xe0);at.p64(a,56,at.u64(a,48)-1)
def edit_cont_entry(raw,attrs,mode):
 a=et.ea_attr(attrs,0x20);v=bytearray(a[at.u16(a,20):at.u16(a,20)+at.u32(a,16)]);pos=0
 while pos<len(v):
  n=at.u16(v,pos+4)
  if at.u32(v,pos)==0xe0 and at.u64(v,pos+8)==1:
   if mode=='gap':at.p64(v,pos+8,2)
   else:assert mode=='omit';del v[pos:pos+n]
   attrs[attrs.index(a)]=et.resident(a,v);return
  pos+=n
 raise AssertionError('continuation missing')

def main():
 assert vm.os.geteuid()!=0;vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.simple();vm.run('make','-j2');original=vm.sha(vm.IMAGES/'good.img')
 with tempfile.TemporaryDirectory(prefix='ea-split-suite-',dir=vm.TMP) as path:
  d=pathlib.Path(path);p=et.prepare(d);before=vm.sha(p);expected,_=et.attrs_for(p,'large.bin');q=d/'split';q.mkdir();q=q/'volume.img';ext,first=split(p,q);oracle(q,expected);et.guest('ea-check',[q]);print('EA_SPLIT_NATIVE_STOCK_AND_RUST_PASS')
  bad=d/'bad';bad.mkdir();paths=[]
  for idx,mode in enumerate(('gap','omit')):
   t=bad/(str(idx)+'.img');et.mutate(q,t,'large.bin',lambda raw,attrs,m=mode:edit_cont_entry(raw,attrs,m));paths.append(t)
  for idx,(number,op) in enumerate(((ext[2],lambda attrs:cont_alias(attrs,first)),(ext[2],high),(ext[1],first_alloc),(ext[1],first_init)),2):
   t=bad/(str(idx)+'.img');corrupt_ext(q,t,number,op);paths.append(t)
  et.guest('ea-split-malformed',paths);assert vm.sha(p)==before
 assert vm.sha(vm.IMAGES/'good.img')==original;print('EA_SPLIT_SUITE=PASS: all original fixtures unchanged')
if __name__=='__main__':main()
