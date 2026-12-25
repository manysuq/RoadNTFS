#!/usr/bin/env python3
"""Real listed WOF data stream fixtures; synthetic regular NTFS images only."""
import pathlib,struct,tempfile,re,importlib.util
import run as vm
def load(name):
 s=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
w=load('wof-test');ls=load('streams-listed-test');at=ls.at
def extend(seed,out,mode,nonresident=False,mut=None):
 raw=bytearray(vm.regular(seed).read_bytes());c=at.u16(raw,11)*raw[13];code=struct.unpack_from('<b',raw,64)[0];rs=(1<<-code) if code<0 else code*c
 assert c==4096 and rs==1024
 mft_text=vm.run('ntfscluster','-I','0',seed,capture_output=True,text=True).stdout;mft=ls.lr.runs_text(mft_text,0x80);bitmap=ls.lr.runs_text(mft_text,0xb0)
 def phys(runs,off,n):return ls.phys(runs,off,n,c)
 mft0=at.decoded(raw,phys(mft,0,rs),rs);mftdata=next(a for a in at.attrs(mft0) if at.u32(a,0)==0x80);count=at.u64(mftdata,56)//rs
 num=int(re.search(r'Dumping Inode (\d+)',vm.run('ntfsinfo','-F','/wof.bin',seed,capture_output=True,text=True).stdout)[1]);loc=phys(mft,num*rs,rs);base=at.decoded(raw,loc,rs);seq=at.u16(base,16);attrs=list(at.attrs(base))
 a=w.data(attrs) if mode=='unnamed' else w.rp(attrs) if mode=='reparse' else w.st.named(attrs,'Notes') if mode=='other' else w.named(attrs)
 ex=next(i for i in range(24,count) if not raw[phys(bitmap,i//8,1)]&(1<<(i%8)))
 xloc=phys(mft,ex*rs,rs);xseq=(at.u16(raw,xloc+16)+1)&65535 or 1
 if mode=='unnamed':
  runs=ls.pairs(a);end=at.u64(a,24);cut=2;assert end>cut
  first=ls.extent(a,0,cut-1,runs,True);rest=ls.extent(a,cut,end,runs,False)
 else:first=None;rest=bytearray(a);at.p16(rest,14,0)
 new=[];listing=[]
 for x in attrs:
  if x is a:
   if first is not None:new.append(first);listing.append(ls.entry(first,num,seq))
   listing.append(ls.entry(rest,ex,xseq))
  else:new.append(x);listing.append(ls.entry(x,num,seq))
 if mut=='omitted-extension':listing=[e for e in listing if at.u64(e,16)&((1<<48)-1)!=ex]
 if mut=='bad-parent':pass
 if mut=='point-provider':at.p32(rest,at.u16(rest,20)+12,1)
 if mut=='point-tag':at.p32(rest,at.u16(rest,20),0xa000000c)
 if mut=='duplicate-row':listing.append(next(e for e in listing if at.u64(e,16)&((1<<48)-1)==ex))
 if mut=='extension-identity':
  # Extension records must not hold standard/file-name/reparse metadata in this subset.
  hidden=bytearray(next(x for x in attrs if at.u32(x,0)==0xc0));at.p16(hidden,14,1)
  extattrs=[rest,hidden]
 else:extattrs=[rest]
 if mut=='sparse-nonzero':
  assert mode=='unnamed'
  lcn=ls.pairs(w.named(attrs))[0][1]
  rest=ls.extent(a,2,at.u64(a,24),[(2,lcn,at.u64(a,24)-1)],False)
  extattrs=[rest]
 listing=b''.join(listing);ident=at.u16(base,40);at.p16(base,40,ident+1)
 if nonresident:
  lc=at.allocate_cluster(raw,seed);raw[lc*c:(lc+1)*c]=listing+bytes(c-len(listing));new.insert(1,at.nonresident_list(listing,ident,lc))
 else:new.insert(1,at.listattr(listing,ident))
 raw[loc:loc+rs]=at.install(base,new)
 x=bytearray(rs);x[:at.u16(base,20)]=base[:at.u16(base,20)];at.p16(x,16,xseq);at.p16(x,18,0);at.p16(x,22,1);at.p64(x,32,num|(((seq+1 if mut=='bad-parent' else seq)&65535)<<48));at.p16(x,40,len(extattrs));at.p32(x,44,ex)
 raw[xloc:xloc+rs]=at.install(x,extattrs);raw[phys(bitmap,ex//8,1)]|=1<<(ex%8)
 vm.exclusive(out,data=raw);print(mode,mut,'base',num,'extension',ex,'nonresident list',nonresident)
def check_native(p,unit,mode):
 before=vm.sha(p);vm.run('ntfsfix','-n',p);assert vm.sha(p)==before
 assert vm.run('ntfscat','-n','WofCompressedData',p,'/wof.bin',capture_output=True).stdout==w.payload(unit,mode)[0]
def main():
 vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);assert vm.os.geteuid()!=0;vm.run('make','-j2')
 with tempfile.TemporaryDirectory(prefix='wof-fixture-listed-',dir=vm.TMP) as path:
  d=pathlib.Path(path);p,_=w.fixture(d/'complex',8192);r,_=w.fixture(d/'resident',4096,'resident');valid=d/'valid';valid.mkdir()
  a=valid/'split-resident-list.img';ls.split(p,a,'/wof.bin','WofCompressedData',1,'good');b=valid/'split-nonresident-list.img';ls.split(p,b,'/wof.bin','WofCompressedData',1,'good',True)
  z=valid/'resident-extent.img';extend(r,z,'named');m=valid/'nonresident-extent.img';extend(p,m,'named');n=valid/'unnamed-split.img';extend(p,n,'unnamed',True)
  point=valid/'reparse-extent.img';extend(p,point,'reparse',True);paths=[a,b,z,m,n,point]
  for q,u,mode in zip(paths,[8192,8192,4096,8192,8192,8192],['complex','complex','resident','complex','complex','complex']):check_native(q,u,mode)
  w.guest('wof-listed',paths)
  bad=d/'bad';bad.mkdir();paths=[]
  for mode in ('bad-sequence','bad-name','bad-vcn','omitted-base','bad-map-overlap'):
   q=bad/(mode+'.img');ls.split(p,q,'/wof.bin','WofCompressedData',1,mode);paths.append(q)
  for mode in ('omitted-extension','bad-parent','duplicate-row','extension-identity','sparse-nonzero'):
   q=bad/(mode+'.img');extend(p,q,'unnamed' if mode=='sparse-nonzero' else 'named',False,mode);paths.append(q)
  for mode in ('point-provider','point-tag','omitted-extension','bad-parent'):
   q=bad/('point-'+mode+'.img');extend(p,q,'reparse',False,mode);paths.append(q)
  w.guest('wof-listed-bad',paths)
 print('WOF_LISTED_SUITE=PASS: all original synthetic images unchanged')
if __name__=='__main__':main()
