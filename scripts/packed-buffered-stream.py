#!/usr/bin/env python3
"""Matched ordinary unique sequential DATA write, 16 MiB existing allocated
file, one/four persistent caller lanes. Same explicit final fsync/drain.
Private synthetic regular images only, no host mount/device.
"""
import argparse,csv,hashlib,importlib.util,json,os,pathlib,random,re,shutil,tempfile
import run as vm
def load(name):
 p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
bench=load('packed-buffered-bench');a=bench.a;m2=bench.m2;frag=bench.frag;pck=bench.pck;B=4096;PART=32*B;SIZE=128*PART;N={'serial':1,'multi':4};NAME='stream.bin'
SOURCE=bench.SOURCES[False]/'seed-1/volume.img';SOURCE_SHA=bench.HASHES[False][1]
MODES=('buffered','fast','wide','max','native')
def owner(path):
 text=vm.run('ntfsinfo','-F','/'+NAME,path,capture_output=True,text=True).stdout
 num=int(re.search(r'Dumping Inode (\d+)',text).group(1));seq=int(re.search(r'MFT Record Seq\. Numb\.:\s*(\d+)',text).group(1));runs=m2.mapping(path,NAME);ds=[];off=0
 for v,l,n in runs:
  assert v==off and n>0 and l%B==0 and n%B==0;ds.extend(range(l,l+n,B));off+=n
 assert off==SIZE and len(ds)==SIZE//B==len(set(ds)) and num>=16 and seq>0
 return num,seq,tuple(ds),runs
def original():return bytes((17*i+9)%251+1 for i in range(SIZE))
def prepare():
 assert vm.sha(vm.regular(SOURCE))==SOURCE_SHA;frag.guard();root=pathlib.Path(tempfile.mkdtemp(prefix='packed-buffered-stream-seed-',dir=vm.TMP));img=vm.clone(SOURCE,root/'volume.img');data=original();blob=root/'stream-source.bin';vm.exclusive(blob,data=data)
 assert vm.regular(img)==img;vm.run('ntfscp','-f',img,blob,'/'+NAME);raw=img.read_bytes();o=owner(img);assert a.raw_data(raw,o)==data and vm.run('ntfscat',img,'/'+NAME,capture_output=True).stdout==data
 jr=m2.mapping(img,m2.JNAME);base=jr[0][1];assert jr==[(0,base,m2.JLEN)] and not any(raw[base:base+m2.JLEN]);assert not set(o[2])&set(range(base,base+m2.JLEN,B));frag.layout_info(img,frag.oldbytes)
 ident={'seed_sha':vm.sha(img),'source_sha':SOURCE_SHA,'data_sha':hashlib.sha256(data).hexdigest(),'owner':o[0],'sequence':o[1],'runs':o[3],'base':base}
 vm.exclusive(root/'identity.json',data=(json.dumps(ident,indent=2)+'\n').encode());assert vm.sha(SOURCE)==SOURCE_SHA;print('STREAM_SEED',img,'IDENTITY',ident,flush=True)
def wanted(work):
 n=N[work];repeat=128//n;out=bytearray(SIZE)
 for i in range(n):
  for k in range(repeat):
   off=i*(SIZE//n)+k*PART;out[off:off+PART]=bench.entropy(i,k+2,PART)
 return bytes(out)
def verify_row(row,mode,work):
 n=N[work];repeat=128//n;calls=n*(repeat+2);assert row['ORDINARY_FLAGS']==1 and row['CALLS']==128 and row['ACCEPTED_BYTES']==SIZE
 assert row['SUSTAIN_TOTAL_NS']==row['SUSTAIN_WRITE_NS']+row['FENCE_NS']+row['DRAIN_NS']
 for phase in ('FIRST','WARM','SUSTAIN'):
  p=[row[f'{phase}_{k}'] for k in bench.LAT];assert 0<p[0]<=p[1]<=p[2]<=row[phase+'_WRITE_NS']
 for k in bench.IO:assert row['SUSTAIN_'+k]==sum(row[p+'_'+k] for p in ('SUSTAIN_WRITE','FENCE','DRAIN'))
 ep,hdr,pl,ret,pe,pm,pp,g,m=(row[k] for k in ('PACK_EPOCHS','PACK_HEADERS','PACK_PAYLOAD','PACK_RETIRES','PACK_PEAK_EPOCHS','PACK_PEAK_MEMBERS','PACK_PEAK_PAYLOAD','EPOCH_GROUPS','EPOCH_MEMBERS'));wb=tuple(row['WB_'+k] for k in ('CALLS','BYTES','EPOCHS','MEMBERS','PAGES','ERRORS','MAX_PAGES','MAX_MEMBERS'))
 if mode=='native':assert not any((ep,hdr,pl,ret,pe,pm,pp,g,m,*wb,*(row[k] for k in ('WB_CAPACITY','WB_FULL_NEW','WB_SHORT_FIX','WB_FILL_READS'))));return
 c,bytes_,epochs,nm,pages,err,mp,mm=wb;assert c==calls and bytes_==calls*PART and ep==epochs>0 and hdr>=ep and pl==hdr+pages and 0<ret<=ep and 0<pe<=14 and 0<pm<=112 and 0<pp<=258 and not g and not m and not err;assert row['WB_CAPACITY']=={'buffered':32,'fast':32,'wide':128,'max':256}[mode] and 0<mp<=row['WB_CAPACITY'] and 0<mm<=8 and SIZE//B<=pages<=calls*32 and ep<=nm<=pages
 if mode=='buffered':assert not row['WB_FULL_NEW'] and not row['WB_SHORT_FIX'] and row['WB_FILL_READS']>0
 else:assert SIZE//B<=row['WB_FULL_NEW']<=calls*32 and not row['WB_SHORT_FIX']

def main():
 p=argparse.ArgumentParser();p.add_argument('--prepare',action='store_true');p.add_argument('--seed',type=pathlib.Path);p.add_argument('--rounds',type=int,default=6);p.add_argument('--workloads',nargs='+',choices=N,default=list(N));p.add_argument('--modes',nargs='+',choices=MODES,default=MODES);o=p.parse_args();assert os.geteuid()!=0 and 1<=o.rounds<=6 and all(len(set(xs))==len(xs) for xs in (o.workloads,o.modes));os.chdir(vm.ROOT);frag.guard()
 if o.prepare:assert o.seed is None;prepare();return
 assert o.seed is not None;src=vm.regular(o.seed.resolve());assert src.name=='volume.img' and src.parent.parent==vm.TMP.resolve() and src.parent.name.startswith('packed-buffered-stream-seed-');ident=json.loads(vm.regular(src.parent/'identity.json').read_text());seedsha=vm.sha(src);assert seedsha==ident['seed_sha'] and ident['source_sha']==SOURCE_SHA and vm.sha(SOURCE)==SOURCE_SHA;seed=src.read_bytes();o_map=owner(src);assert o_map[0:2]==(ident['owner'],ident['sequence']) and [list(x) for x in o_map[3]]==ident['runs'];assert hashlib.sha256(a.raw_data(seed,o_map)).hexdigest()==ident['data_sha'];base=ident['base'];assert m2.mapping(src,m2.JNAME)==[(0,base,m2.JLEN)] and not any(seed[base:base+m2.JLEN]);volume,*_=frag.layout_info(src,frag.oldbytes)
 # Generate exact deterministic unique final data before timed samples.
 desired={w:wanted(w) for w in o.workloads};expected={w:m2.norm(seed,base) for w in o.workloads}
 for w in o.workloads:m2.patch(expected[w],o_map[3],0,desired[w])
 root=pathlib.Path(tempfile.mkdtemp(prefix='packed-buffered-stream-bench-suite-',dir=vm.TMP));module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes();assert b'RNTFS_TEST_PACKED_BUFFERED_CAPTURE' not in mod
 print('PRIVATE_STREAM_BENCH',root,'SEED',seedsha,'RUNS',len(o_map[3]),'MODULE_SHA',module,flush=True);rng=random.Random(92083);output=root/'matrix.csv'
 with output.open('x',newline='') as out:
  writer=csv.DictWriter(out,fieldnames=('round','runs','workload','mode')+bench.FIELDS+('WB_CAPACITY','WB_FULL_NEW','WB_SHORT_FIX','WB_FILL_READS'));writer.writeheader()
  for r in range(1,o.rounds+1):
   order=[(w,m) for w in o.workloads for m in o.modes];rng.shuffle(order)
   for w,mode in order:
    frag.guard();img=m2.clone(root,f'bench-{r}-{w}-{mode}',src);d=img.parent;kind='packed-buffered-stream-'+mode+'-'+w;arc=vm.initramfs(kind,d);assert vm.sha(d/'root'/'rust_ntfs.ko')==module;log=d/(mode+'.log');vm.qemu(arc,[img],log,writable=True)
    s=log.read_text();assert 'PACKED_BUFFERED_STREAM_GUEST=PASS' in s,s[-4000:];row=bench.values(s)
    for key in ('WB_CAPACITY','WB_FULL_NEW','WB_SHORT_FIX','WB_FILL_READS'):
     vals=re.findall(r'^'+key+r'=(\d+)\s*$',s,re.M);assert len(vals)==1;row[key]=int(vals[0])
    verify_row(row,mode,w);raw=img.read_bytes();assert owner(img)==o_map and a.raw_data(raw,o_map)==desired[w] and m2.mapping(img,m2.JNAME)==[(0,base,m2.JLEN)]
    if mode=='native':
     assert raw[base:base+m2.JLEN]==seed[base:base+m2.JLEN];v,*_=frag.layout_info(img,frag.oldbytes);assert v.total==volume.total and all(v.bit(i)==volume.bit(i) for i in range(v.total))
    else:assert m2.norm(raw,base)==expected[w] and pck.tail(raw,base)[2]==row['WB_MEMBERS']
    assert vm.sha(src)==seedsha and vm.sha(vm.ROOT/'rust_ntfs.ko')==module and vm.sha(SOURCE)==SOURCE_SHA;vm.persist(log,kind);print('PACKED_BUFFERED_STREAM_EXACT',r,w,mode,flush=True);writer.writerow(dict(round=r,runs=len(o_map[3]),workload=w,mode=mode,**row));out.flush();shutil.rmtree(d)
 print('PACKED_BUFFERED_STREAM_MATRIX',output,flush=True)
if __name__=='__main__':main()
