#!/usr/bin/env python3
"""Matched high-entropy 128KiB O_DSYNC strict bank vs packed v1 vs native."""
import argparse,csv,os,pathlib,random,re,shutil,tempfile,importlib.util
import run as vm
def load(name):
 p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
bank=load('redo-bank-test');b=load('packed-adaptive-bench');a=bank.a;m2=bank.m2;frag=bank.frag
FIELDS=b.FIELDS+('BANK_COMMITS','BANK_DATA_BLOCKS','BANK_CLEAN')
MODES=('bank','refadaptive','native')
def guest(mode,img):
 d=img.parent;kind='bank-dsync-bench-'+mode+'-serial';arc=vm.initramfs(kind,d,bank.OLD if mode=='refadaptive' else None);log=d/(mode+'.log')
 vm.qemu(arc,[img],log,writable=True);s=log.read_text();assert 'EPOCH_QUEUE_BENCH_GUEST=PASS' in s,s[-3000:];vm.persist(log,kind);return s
def values(s):
 row=b.values(s)
 for k in FIELDS[-3:]:
  m=re.findall(r'^'+re.escape(k)+r'=(\d+)\s*$',s,re.M);assert len(m)==1;row[k]=int(m[0])
 return row
def validate(row,mode):
 if mode!='bank':
  b.verify_row(row,'adaptive' if mode=='refadaptive' else 'native','serial',1,32*bank.B,False)
  assert all(row[k]==0 for k in FIELDS[-3:]);return
 assert tuple(row[k] for k in FIELDS[-3:])==(18,576,1)
 assert not any(row[k] for k in b.FIELDS if k.startswith(('EPOCH_','QH','QUEUE_','MAX_','TICKET_','PACK_','PARTIAL_','RMW_','ADAPT_')))
 for phase in ('FIRST','WARM','SUSTAIN'):
  for u in ('ACK','PWRITE'):
   v=[row[f'{phase}_{u}_{q}_NS'] for q in ('P50','P95','MAX')];assert 0<v[0]<=v[1]<=v[2]<=row[phase+'_TOTAL_NS']
  for q in ('P50','P95','MAX'):assert row[f'{phase}_PWRITE_{q}_NS']<=row[f'{phase}_ACK_{q}_NS']
 assert row['SUSTAIN_TOTAL_NS']==row['SUSTAIN_WRITE_NS']+row['DRAIN_NS']
 assert row['FIRST_WRITE_SECTORS']==row['WARM_WRITE_SECTORS']==272 and row['FIRST_FLUSH_IOS']==row['WARM_FLUSH_IOS']==2
 assert row['SUSTAIN_WRITE_SECTORS']==4616 and row['SUSTAIN_FLUSH_IOS']==34
def main():
 assert os.geteuid()!=0;p=argparse.ArgumentParser();p.add_argument('--rounds',type=int,default=6);p.add_argument('--layouts',nargs='+',type=int,choices=(1,32),default=(1,32));o=p.parse_args();assert 1<=o.rounds<=6 and len(set(o.layouts))==len(o.layouts)
 os.chdir(vm.ROOT);frag.guard();module=vm.sha(vm.ROOT/'rust_ntfs.ko');assert vm.sha(vm.regular(bank.OLD))==bank.OLD_SHA
 root=pathlib.Path(tempfile.mkdtemp(prefix='bank-dsync-bench-suite-',dir=vm.TMP));print('BANK_MATCHED_PRIVATE',root,'SHA',module,flush=True)
 seeds={layout:bank.source(layout) for layout in o.layouts};original={layout:frag.layout_info(info[0],info[4][a.A])[0] for layout,info in seeds.items()}
 rng=random.Random(92083)
 with (root/'matrix.csv').open('x',newline='') as f:
  w=csv.DictWriter(f,fieldnames=('round','runs','mode')+FIELDS);w.writeheader()
  for i in range(1,o.rounds+1):
   order=[(layout,mode) for layout in o.layouts for mode in MODES];rng.shuffle(order)
   for layout,mode in order:
    info=seeds[layout];src,seed,base,owners,old=info;want=b.wanted(old,'serial');img=m2.clone(root,f'bench-{i}-{layout}-{mode}',src);s=guest(mode,img);row=values(s);assert row['DSYNC_ONLY']==1;validate(row,mode)
    raw=img.read_bytes()
    if mode=='native':
     assert a.owner(img,a.A)==owners[a.A] and a.raw_data(raw,owners[a.A])==want[a.A] and raw[base:base+m2.JLEN]==seed[base:base+m2.JLEN]
     v,_,_,_=frag.layout_info(img,want[a.A]);oldv=original[layout];assert v.total==oldv.total and all(v.bit(k)==oldv.bit(k) for k in range(v.total))
    else:
     a.exact_data(seed,raw,base,owners,want);assert a.owner(img,a.A)==owners[a.A]
     if mode=='bank':bank.selected(raw,info,gen=21,clean=True)
     else:assert b.pck.tail(raw,base)[2]==18
    assert m2.mapping(img,m2.JNAME)==[(0,base,m2.JLEN)] and vm.sha(src)==a.SOURCE_SHA[layout] and vm.sha(vm.ROOT/'rust_ntfs.ko')==module and vm.sha(bank.OLD)==bank.OLD_SHA
    w.writerow(dict(round=i,runs=layout,mode=mode,**row));f.flush();print('BANK_MATCHED_EXACT',i,layout,mode,row['SUSTAIN_TOTAL_NS'],row['SUSTAIN_WRITE_SECTORS'],row['SUSTAIN_FLUSH_IOS'],flush=True)
    shutil.rmtree(img.parent) # only exact verified own disposable clone
 print('BANK_MATCHED_MATRIX',root/'matrix.csv',flush=True)
if __name__=='__main__':main()
