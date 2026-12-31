#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual synthetic wide request qualification, independent full RAW/native oracle.
No actual devices, no current default writer, no benchmark until all planned tests.
"""
import argparse,fcntl,hashlib,importlib.util,json,os,re,subprocess,tempfile,sys
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-session-fast'/'fault_fast.py';sp=importlib.util.spec_from_file_location('std_fault_original',P);old=importlib.util.module_from_spec(sp);sp.loader.exec_module(old)
sm,rg,nt,B=old.sm,old.rg,old.nt,old.B
sys.path.insert(0,str(H.parent/'standard-large-folio-chunks'))
from chunk_native_console import attach as attach_native_console
attach_native_console(rg.base)
sha=lambda b:hashlib.sha256(b).hexdigest();F=old.fields
src=H.parent/'standard-direct-g1'/'test.py';raw=src.read_bytes();assert sha(raw)=='1fa8e256589cfd9c948cfbe47d56430d13968c7f5e8d119b2c92f91d58ae45c0';t=raw.decode()
exec(compile(t[t.index('def fault('):t.index('with tempfile.TemporaryDirectory(')],str(src),'exec'),globals())
base=H.parent/'standard-direct-group-kernel'/'guest.c';raw=base.read_bytes();assert sha(raw)=='40e9fed1db3dc488ca67a33197f502e1e282425e8010b220c1206e7ed4405f64';s=raw.decode().split('int main(void){')[0]
def replace(x,y):
 global s
 assert s.count(x)==1,(x,s.count(x));s=s.replace(x,y)
replace('static unsigned char data[33*B]','static unsigned char data[257*B]')
replace('static unsigned char race_data[4][B]','static unsigned char race_data[4][256*B]')
replace('memset(race_data[r->index],0xc0+r->index,B);','memset(race_data[r->index],0xc0+r->index,256*B);')
replace('pwrite(r->f,race_data[r->index],B,(off_t)(1600+r->index)*B)','pwrite(r->f,race_data[r->index],256*B,(off_t)(2048+r->index*256)*B)')
s+=(H/'guest_wide.inc').read_text()
MODES=('wide-open','wide-good','wide-cap','wide-write-fault','wide-flush-fault','wide-partial','wide-cache','wide-race')
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True);p.add_argument('--module-sha',required=True)
p.add_argument('--density',nargs='+',choices=['sparse','dense'],default=['sparse','dense'])
p.add_argument('--arm',nargs='+',choices=['full','bounded'],default=['bounded'])
p.add_argument('--mode',nargs='+',choices=MODES,default=MODES)
p.add_argument('--home-mode',choices=['exact','scalar'],default='exact');a=p.parse_args()
assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink() and re.fullmatch('[0-9a-f]{64}',a.module_sha)
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();assert sha(ko)==a.module_sha
vs,rs=rg.payload();v=vs[0];r=rs[:2048*B];exact=a.home_mode=='exact'
def plan(mode,start,one,two):
 # (logical page, count, byte); group-list, acknowledged group count.
 if mode=='wide-open':return [],0
 if mode=='wide-good':return [[(64,256,0x33),(128,65,0x44),(start,129,0x55),(3500,33,0x66)],[(0,63,0x77),(64,64,0x88),(1500,127,0x99),(2000,128,0xab),(3000,255,0xbc)]],2
 if mode=='wide-cap':return [[(i*256,256,0x40+i)for i in range(16)],[(0,1,0x89)]],2
 if mode=='wide-write-fault':return [[(one,1,0x39)],[(two,1,0x6a)]],1
 if mode=='wide-flush-fault':return [[(one,1,0x39)],[(512,256,0x6a)]],1
 if mode in ('wide-partial','wide-cache'):return [[(one,1,0x39)]],0
 if mode=='wide-race':return [[(2048+i*256,256,0xc0+i)for i in range(4)]],1
 raise ValueError(mode)
def runvm(im,rd,readonly=False):
 assert im.is_file()and not im.is_symlink()and im.stat().st_nlink==1 and im.stat().st_size==128<<20
 with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
  fcntl.flock(lk,fcntl.LOCK_EX);return rg.base.runvm(k,im,rd,readonly=readonly)
def touched(ops):
 return {q for l,n,_ in ops for q in range(l,l+n)}
def totalpages(ops):return sum(n for _,n,_ in ops)
def check(log,mode,arm,groups,acks,native_groups):
 full_arm=arm=='full'
 ops=[op for gp in groups for op in gp];completed=len(ops);started=len(groups);durable=sum(map(len,groups[:acks]));pa=totalpages(ops)
 pending=groups[-1] if started!=acks else [];assert started-acks in (0,1)
 wrerr=mode=='wide-write-fault';flerr=mode=='wide-flush-fault';partial=mode=='wide-partial';cache=mode=='wide-cache'
 reqextra=2 if wrerr or partial else 1 if cache else 0
 extrapages=258 if wrerr else 130 if partial else 129 if cache else 0
 lease=completed+int(wrerr or partial);full=started+2*acks+int(flerr);bounded=2*completed-started+reqextra
 la=2*completed+2*acks+int(flerr)+reqextra;lp=2*pa+2*acks+int(flerr)+extrapages
 fm=2*acks+int(flerr);fp=2*sum(len(touched(gp))for gp in groups[:acks])+(len(touched(pending))if flerr else 0)
 ss=F(log,'DIRECT_G1_SUMMARY');g=F(log,'DIRECT_GROUP');b=F(log,'DIRECT_G1_BIO');l=F(log,'DIRECT_G1_LIVE');io=F(log,'DIRECT_GROUP_IO');hm=F(log,'DIRECT_GROUP_HOME');wd=F(log,'DIRECT_GROUP_WIDE')
 expected_s=dict(completed=completed,bytes=pa*B,seq=completed,durable=durable,pending=int(bool(pending)),flush_attempts=acks+int(flerr),fences=acks,acks=acks,implicit=0,full=full+(bounded if full_arm else 0),cache_pre=lease,cache_post=lease,errors=int(wrerr or flerr or partial or cache))
 assert ss==expected_s,(mode,ss,expected_s)
 expected_g=dict(bounded=int(not full_arm),started=started,serial=started,durable_serial=acks,active=int(bool(pending)),
  pending_requests=len(pending),pending_pages=totalpages(pending),pending_touched=len(touched(pending)),
  cap_rejects=int(mode=='wide-cap'),peak_requests=max(map(len,groups),default=0),peak_pages=max(map(totalpages,groups),default=0),
  peak_touched=max((len(touched(gp))for gp in groups),default=0),bounded_home=0 if full_arm else bounded,
  fence_maps=fm,fence_pages=fp,fence_cache_pre=acks+int(flerr),fence_cache_post=acks+int(flerr),fence_probe_rejects=0,fence_range_rejects=0)
 assert g==expected_g,(mode,g,expected_g)
 assert b['submitted']==b['callbacks'] and b['post']==lease and b['user_partial']==int(partial) and all(b[n]==0 for n in ('rejected','protocol','wait_anomaly')),b
 if wrerr:
  assert pa<b['pages']<=pa+129 and b['errors']>=1,b
 else:
  assert b['pages']==pa+(64 if partial else 0)and b['errors']==b['cancelled']==0,b
 assert (l['attempts'],l['success'],l['pages'],l['fail'],l['poison'])==(la,la,lp,0,0)and l['reads']==la*native_groups and l['bytes']==l['reads']*B,l
 assert io['flushes']==acks+int(flerr),io
 if wrerr:assert pa*B//512<=io['write_sectors']<=b['pages']*B//512,io
 else:assert io['write_sectors']==b['pages']*B//512,io
 passes=ss['full']+g['bounded_home'];assert hm['exact']==int(exact) and hm['shadow']==hm['shadow_calls']==hm['poison']==0 and hm['calls']==hm['success']==passes,hm
 if exact:assert (hm['blocks'],hm['bytes'],hm['hits'])==(passes*(4+native_groups),passes*(512+(3+native_groups)*B),passes*(4+native_groups)),hm
 else:assert all(hm[n]==0 for n in ('blocks','bytes','hits')),hm
 peak=max([n for _,n,_ in ops]+[129 if wrerr else 65 if partial else 0])
 assert wd['wide']==1 and wd['cap_pages']==256 and wd['max_request']==peak,wd
 assert (0<wd['max_parent']<=peak if b['submitted'] else wd['max_parent']==0),wd
 assert wd['high_parent']<=b['submitted'] and wd['cross_word']<=wd['high_parent'],wd
 if peak>32:assert wd['high_parent']>0,wd
 else:assert wd['high_parent']==wd['cross_word']==0,wd
 return dict(summary=ss,group=g,bio=b,live=l,io=io,home=hm,wide_stats=wd)
with tempfile.TemporaryDirectory(prefix='rntfs-direct-wide-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=z/'pid1';gp=z/'wide_guest.c';gp.write_text(s)
 subprocess.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror',str(gp),'-o',str(exe)],check=True)
 for density in a.density:
  d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
  seed=f['image'].read_bytes();assert len(seed)==128<<20
  records=sm.native_records(seed,f['ids']);runs=records[0][0];pages={vcn+j:l+j for vcn,l,n in runs for j in range(n)}
  assert len(pages)==len(set(pages.values()))==4096 and set(pages)==set(range(4096))
  bounds=[r2[0]for r1,r2 in zip(runs,runs[1:])if r1[0]+r1[2]==r2[0] and r1[1]+r1[2]!=r2[1] and r1[2]>=64 and r2[2]>=65 and r2[0]-64+256<=4096]
  assert bounds,('no eligible independent wide boundary',runs)
  boundary=bounds[0];start=boundary-64;anchors=[q for q in (1200,1500,3800,3900)if not start<=q<start+256];assert len(anchors)>=2;one,two=anchors[:2]
  assert all(pages[start+i]==pages[start]+i for i in range(64))and pages[boundary]!=pages[boundary-1]+1
  mft_at=nt.get(seed,48,'Q')*B;mr=nt.rec_decode(seed[mft_at:mft_at+1024],512);mft_runs=nt.data(mr)[3]
  native_groups=len({nt.mapstart(mft_runs,(ino//4)*B,B,B)for ino in f['ids'][:2]});assert native_groups in (1,2)
  prior={name:nt.cli('ntfscat',str(f['image']),'/'+name)for name in ('stream.bin','lab-reserved.bin','lab-control.bin','$Bitmap','$LogFile')}
  assert prior['stream.bin']==v and prior['lab-reserved.bin']==r and prior['$LogFile']==bytes([255])*512*B
  entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
  entries+=[(name,0o100400,num.to_bytes(8,'little'),0,0)for name,num in [('wide-start',start),('anchor-one',one),('anchor-two',two),('wide-cache-offset',pages[start+128]*B)]]
  print('WIDE_FIXTURE '+json.dumps(dict(density=density,start=start,boundary=boundary,one=one,two=two,native_groups=native_groups,runs=runs)),flush=True)
  for arm in a.arm:
   flags=([('bounded',0o100400,b'1',0,0)]if arm=='bounded'else[])+([('home-exact',0o100400,b'1',0,0)]if exact else[])
   for mode in a.mode:
    w=d/f'{arm}-{mode}';w.mkdir();im=w/'disk.img'
    with im.open('xb')as fp:fp.write(seed);fp.flush();os.fsync(fp.fileno())
    rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries+flags+[(mode,0o100400,b'1',0,0)]))
    sector=pages[boundary]*B//512 if mode=='wide-write-fault'else None
    try:
     log=fault(k,im,rd,sector,w)if mode in ('wide-write-fault','wide-flush-fault')else runvm(im,rd)
    except Exception:
     raw=im.read_bytes();print('WIDE_EXCLUDED '+json.dumps(dict(mode=mode,arm=arm,density=density,seed_sha256=sha(seed),raw_sha256=sha(raw),whole_unchanged=raw==seed)),flush=True);raise
    assert 'WARNING:'not in log and 'BUG:'not in log and 'STANDARD_MOUNT native_initial=1 log_empty=1 metadata_immutable=1'in log
    assert F(log,'DIRECT_GROUP_WIDE_MODE')==dict(enabled=1,bounded=int(arm=='bounded'),exact=int(exact))
    groups,acks=plan(mode,start,one,two);e=check(log,mode,arm,groups,acks,native_groups)
    expected=bytearray(seed);target=bytearray(v);changes={}
    for gp in groups:
     for first,n,byte in gp:
      for q in range(first,first+n):changes[q]=byte
    if mode=='wide-partial':
     changes.update({q:0x7b for q in range(start,start+64)})
     assert F(log,'DIRECT_GROUP_WIDE_PARTIAL')==dict(start=start,sectors=64*B//512)
    for q,byte in changes.items():
     off=pages[q]*B;expected[off:off+B]=target[q*B:(q+1)*B]=bytes([byte])*B
    raw=im.read_bytes();fault_changed=[]
    if mode=='wide-write-fault':
     # Failed direct syscall may have actually modified some authorized
     # DATA sectors. Do not invent a rollback guarantee or derive any
     # permission from the observed changed bytes. The entire allowable
     # range and payload are known independently before submission.
     anchor=pages[boundary]*B;assert raw[anchor:anchor+512]==expected[anchor:anchor+512],('injected sector mutated',boundary)
     fill=bytes([0xd1])*512
     for q in range(start,start+129):
      off=pages[q]*B
      for j in range(0,B,512):
       x=raw[off+j:off+j+512]
       if x!=expected[off+j:off+j+512]:
        assert x==fill,(q,j)
        expected[off+j:off+j+512]=target[q*B+j:q*B+j+512]=x;fault_changed.append(q*B//512+j//512)
     assert F(log,'DIRECT_GROUP_WIDE_FAULT')['sectors']>=len(fault_changed)
     assert e['io']['write_sectors']>=len(fault_changed)+totalpages([op for gp in groups for op in gp])*B//512
    assert raw==expected and sm.native_records(raw,f['ids'])==records,('whole raw exact failed',mode,arm)
    for name,val in prior.items():assert nt.cli('ntfscat',str(im),'/'+name)==(target if name=='stream.bin'else val),name
    nrd=rg.typed.native_init(w,k,native,[bytes(target),r]);ro=runvm(im,nrd,True)
    assert 'WARNING:'not in ro and 'BUG:'not in ro and im.read_bytes()==raw
    if mode=='wide-open':assert 'DIRECT_GROUP_WIDE_NEGATIVES=PASS'in log
    else:
     reopen=w/'wide-reopen.gz';reopen.write_bytes(rg.typed.newc(entries+flags+[('wide-open',0o100400,b'1',0,0)]))
     relog=runvm(im,reopen);assert 'DIRECT_GROUP_WIDE_NEGATIVES=PASS'in relog and 'STANDARD_MOUNT native_initial=1 log_empty=1 metadata_immutable=1'in relog
     assert F(relog,'DIRECT_GROUP_WIDE_MODE')==dict(enabled=1,bounded=int(arm=='bounded'),exact=int(exact))
     check(relog,'wide-open',arm,[],0,native_groups);assert im.read_bytes()==raw
    row=dict(density=density,mode=mode,arm=arm,home_mode=a.home_mode,module_sha256=sha(ko),guest_sha256=sha(exe.read_bytes()),
     seed_sha256=sha(seed),raw_sha256=sha(raw),fault_sector=sector,fault_changed_sectors=fault_changed,known_changed_pages=sorted(changes),
     independent_native_groups=native_groups,start=start,boundary=boundary,exact_raw=True,native_records=True,control_log_bitmap_reserve_unchanged=True,stock_native_readonly=True,fresh_direct_no_write_admission=True,**e)
    print('DIRECT_GROUP_WIDE_SPECIAL_ROW '+json.dumps(row),flush=True);im.unlink()
print('DIRECT_GROUP_WIDE_SPECIAL_PASS',flush=True)
