#!/usr/bin/env python3
"""Warm empty retired-tail recovery guard, bounded private regular QEMU images only."""
import importlib.util,os,pathlib,re,tempfile
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
e=load('redo-epoch-test');m2=e.m2;frag=e.frag;B=m2.B;packed=load('redo-packed-test');info=packed.q.source_info()
SOURCE=e.SEED
INIT=pathlib.Path.home()/'projects/rust-ntfs-kernel-packed/tmp/redo-packed-normal-suite-_v4x5qab/options/volume.img'
INIT_SHA='4b1265dcb5c4ba17bd58d59414245e9a2e95318c98ee33a5a07998ff45790ed4'
def stages(path):
    # Sequential phases: descriptor/payload -> barrier1 -> cert -> barrier2
    # -> HOME -> home flush -> retired tail -> failing final tail flush.
    s=''
    for i in range(1,8):s+=f'[set-state]\nevent = "{"write_aio" if i%2 else "flush_to_disk"}"\nstate = "{i}"\nnew_state = "{i+1}"\n'
    s+='[inject-error]\nevent = "flush_to_disk"\niotype = "flush"\nstate = "8"\nerrno = "5"\nonce = "on"\nimmediately = "on"\n'
    vm.exclusive(path,data=s.encode())
def guest(root,tag,seed,mode,fault=None,cut=False):
    img=m2.clone(root,tag,seed);d=img.parent;cfg=None
    if fault:
        cfg=d/'fault.conf'
        if fault=='tail':stages(cfg)
        else:vm.exclusive(cfg,data=b'[inject-error]\nevent = "flush_to_disk"\niotype = "flush"\nerrno = "5"\nonce = "on"\nimmediately = "on"\n')
    arc=vm.initramfs('redo-packed-tail-'+mode,d);log=d/(mode+'.log');vm.qemu(arc,[img],log,writable=True,fault_config=cfg,cut_marker='TAIL_GUARD_CUT_READY' if cut else None)
    s=log.read_text();assert ('TAIL_GUARD_CUT_READY' if cut else 'TAIL_GUARD_GUEST=PASS') in s,s[-3000:];vm.persist(log,'redo-packed-tail-'+mode);return img,s

def trace(s,label):
    t=s.split(f'TAIL_{label}_TRACE_BEGIN',1)[1].split(f'TAIL_{label}_TRACE_END',1)[0]
    fs=list(re.finditer(r'block_rq_complete: \d+,\d+ F\w* \(\) \d+ \+ 0 .*?\[(-?\d+)\]',t))
    w=list(re.finditer(r'block_rq_complete: \d+,\d+ W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',t))
    writes=[]
    for x in w:
        sec,n,err=map(int,x.groups())
        if n==0:assert sec==0 and any(f.start()<x.start() and int(f.group(1))==err for f in fs);continue
        writes.append((x,sec,n,err))
    return t,fs,writes

def main():
    if os.geteuid()==0:raise RuntimeError('No host root tests')
    os.chdir(vm.ROOT);frag.guard();assert vm.sha(vm.regular(SOURCE))==e.SEED_SHA and vm.sha(vm.regular(INIT))==INIT_SHA
    module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes();assert b'RNTFS_TEST_EPOCH_QUEUE_DELAY' not in mod and b'RNTFS_REDO_TEST_SNAPSHOT_DELAY' not in mod and b'RNTFS_REDO_TEST_PACKED_CAPACITY' not in mod
    base=m2.mapping(SOURCE,m2.JNAME)[0][1];packed.exact(info,INIT,info[4],0);assert m2.mapping(SOURCE,'occupied.bin')==[(0,8768*B,B)];assert INIT.read_bytes()[8768*B:8769*B]==b'O'*B
    _,num,ds,runs=frag.layout_info(SOURCE,frag.oldbytes);assert len(runs)==32
    root=pathlib.Path(tempfile.mkdtemp(prefix='redo-packed-tail-guard-suite-',dir=vm.TMP));print('TAIL_GUARD_ROOT',root,'MODULE_SHA',module,flush=True)
    img,s=guest(root,'warm',INIT,'warm','tail');t,fs,w=trace(s,'FAILED');assert [x.group(1) for x in fs]==['0','0','0','-5'],t
    # Exact complete address coverage within each phase, allowing block layer splits/merges.
    offsets=[set(range(packed.payload(base,0)//512,packed.payload(base,0)//512+16)),set(range(packed.marker(base,1)//512,packed.marker(base,1)//512+8)),set(range(ds[0]*B//512,ds[0]*B//512+8)),set(range((base+(1-packed.tail(INIT.read_bytes(),base)[4])*B)//512,(base+(1-packed.tail(INIT.read_bytes(),base)[4])*B)//512+8))]
    seen=[set() for _ in offsets]
    for x,sec,n,err in w:
        i=sum(f.start()<x.start() for f in fs);covered=set(range(sec,sec+n));assert i<4 and err==0 and covered<=offsets[i] and not seen[i]&covered,t;seen[i]|=covered
    assert seen==offsets,t
    t,fs,w=trace(s,'REOPEN');assert [x.group(1) for x in fs]==['0'] and not w,t
    assert 'PASS: prior original write plus fences ACK' in s and 'PASS: background retired-tail flush EIO after ACK' in s and 'PASS: warm remount succeeded without reboot' in s
    wanted=bytearray(frag.oldbytes)
    for i in range(9):wanted[i*B:(i+1)*B]=bytes((37*j+19*i+51)%251+1 for j in range(B))
    packed.exact(info,img,{packed.a.A:bytes(wanted)},9);assert packed.tail(img.read_bytes(),base)[1:4]==(9,9,18)
    print('actual four precise phases: payload FF0, cert FF0, HOME FF0, retired-tail FF-5; same-device EMPTY reopen FF0/no writes; 8 subsequent ACKs wrap/reuse, exact native',flush=True)
    img,s=guest(root,'empty-fail',INIT,'empty-fail','empty',True);t,fs,w=trace(s,'EMPTY');assert [x.group(1) for x in fs]==['-5'] and not w,t
    assert 'PASS: empty selected tail stabilization EIO refuses exposure' in s and img.read_bytes()==INIT.read_bytes()
    rec,_=guest(root,'empty-recovery',img,'empty-recover');packed.exact(info,rec,info[4],0)
    assert vm.sha(SOURCE)==e.SEED_SHA and vm.sha(INIT)==INIT_SHA and vm.sha(vm.ROOT/'rust_ntfs.ko')==module
    print('TAIL_GUARD_SUITE=PASS',root,'empty attach FF-5 NO WRITE exact whole image, subsequent native recovery',flush=True)
if __name__=='__main__':main()
