#!/usr/bin/env python3
"""Two independently formatted/cloud generated regular lab images in one QEMU guest."""
from pathlib import Path
import tempfile,hashlib,os,subprocess as sp,fcntl,re,json
import per_mount as pm
import positive
fw=pm.fw;rg=fw.rg;nt=fw.nt;B=4096
def cc(t,n,src):
 p=t/(n+'.c');q=t/n;p.write_text(src);sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function',p,'-o',q],check=True);return q.read_bytes()
def run():
 k=Path(os.environ['RK_SWAP_MODULES']);v,res=rg.payload();res=res[:64*B]
 with tempfile.TemporaryDirectory(prefix='rntfs-private-two-mounts-')as tmp:
  z=Path(tmp);src=z/'module';pm.mount_build(src);ko=rg.base.build(src,k);dests=[];pins=[];goals=[];counts=[];roots=[]
  for shape in (0,1):
   t=z/str(shape);t.mkdir();f=fw.prepare(t,bool(shape),v,res,shape);img=f['image']
   assert img.is_file()and not img.is_symlink()and img.stat().st_nlink==1 and img.stat().st_size==128*1024*1024 and img.parent==t
   a,b=[r[0]for r in f['origins'][0][1:]]
   goal=positive.snapshot(f,img.read_bytes(),v[0],res,[[a-16,a+16],[b-16],[b-16],[a-16],[a-8,b-16],[4032]])
   goals.append(goal[:3]);counts.append(goal[-1]);dests.append(img);pins.append(hashlib.sha256(fw.e.profile(f)).digest());roots.append(f['origins'])
  assert pins[0]!=pins[1]and goals[0][1]!=goals[1][1]
  entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('a',0o40755,b'',0,0),('b',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('rust_ntfs.ko',0o100400,ko,0,0),('expected',0o100400,v[0],0,0),('roadntfs-test-pin',0o100400,b''.join(reversed(pins)),0,0)]
  base=(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0];exe=cc(z,'both',base+(fw.D/'two_mounts.c').read_text());entries.append(('init',0o100755,exe,0,0))
  init=z/'dual.gz';init.write_bytes(rg.typed.newc(entries))
  cmd=['qemu-system-x86_64','-machine','pc,accel=tcg','-cpu','max','-smp','2','-m','768','-nodefaults','-display','none','-serial','stdio','-monitor','none','-nic','none','-no-reboot']
  for key,flag in [('RK_SWAP_BIOS','-bios'),('RK_SWAP_QEMU_L','-L')]:
   if key in os.environ:cmd += [flag,os.environ[key]]
  cmd+=['-kernel',k/'vmlinuz','-initrd',init,'-append','console=ttyS0 rdinit=/init panic=3 loglevel=7']
  for i,img in enumerate(dests):cmd+=['-drive',f'if=none,id=rd{i},file={img},format=raw,cache=none','-device',f'virtio-blk-pci,drive=rd{i},logical_block_size=512,physical_block_size=4096']
  with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
   fcntl.flock(lk,fcntl.LOCK_EX);p=sp.run(cmd,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=240)
   log=p.stdout.decode(errors='replace');print(log[-2200:],flush=True);assert p.returncode==0 and 'MOUNT_LOCAL_DUAL_PASS' in log and '=FAIL'not in log
   assert log.count('NATIVE_ENROLLMENT_LOOKUP ino=')==8 and len(re.findall(r'DUAL_ACK [01] [0-5]',log))==12
   stock=(rg.HERE.parent/'ownership-swap'/'guest_native_init.c').read_text().replace('st.st_size==16777216&&st.st_size==ref.st_size','st.st_size==(!strcmp(native,"/mnt/stream.bin")?16777216:262144)&&st.st_size==ref.st_size').replace('int j=0;j<256;j++','off_t j=0;j<st.st_size/65536;j++')
   native=cc(z,'native',stock)
   proof=[]
   for i,(img,(goal,target,scratch)) in enumerate(zip(dests,goals)):
    assert img.read_bytes()==goal
    rd=rg.typed.native_init(z/str(i),k,native,[target,scratch]);rg.base.runvm(k,img,rd,readonly=True);assert img.read_bytes()==goal
    proof.append(dict(volume=hashlib.sha256(goal).hexdigest(),target=hashlib.sha256(target).hexdigest(),scratch=hashlib.sha256(scratch).hexdigest(),origin=roots[i],per_decision_run_counts=counts[i]))
  print('NATIVE_TWO_SIMULTANEOUS '+json.dumps(dict(cases=proof,distinct_pins=True,shared_kernel_module_sha256=hashlib.sha256(ko).hexdigest(),fsync=12,pwrite_128KiB=16,cold_root_lookups=8,full_images_exact=True)),flush=True)
if __name__=='__main__':run()
