#!/usr/bin/env python3
"""Actual ordinary DATA grouping faults, mixed sectors and independent undo.
All inputs are private regular-file images in guarded QEMU guest directories.
"""
import importlib.util,os,pathlib,shutil,struct,tempfile
import run as vm

p=pathlib.Path(__file__).with_name('fragment-write-bench.py')
sp=importlib.util.spec_from_file_location('fragment_bench',p)
f=importlib.util.module_from_spec(sp);sp.loader.exec_module(f)
jt,a,B,SIZE=f.jt,f.a,f.B,f.SIZE

def check_pending(seed,img,jbase,complete=False):
    """Independent ordinary DATA header, only OLD log payload is present."""
    clean_generation,clean_state,clean_slot=jt.latest(seed,jbase)
    generation,state,slot=jt.latest(img,jbase)
    assert clean_state==0 and state==1 and generation==clean_generation+1 and slot==1-clean_slot
    raw=img.read_bytes()
    h=raw[jbase+slot*B:jbase+(slot+1)*B]
    version,hs,hg=struct.unpack_from('<IIQ',h,8)
    assert version==3 and hs==1 and hg==generation
    assert struct.unpack_from('<I',h,B-4)[0]==jt.crc32c(h[:-4])
    count=struct.unpack_from('<I',h,68)[0]
    v,num,ds,runs=f.layout_info(seed,f.oldbytes)
    expected_seq=struct.unpack_from('<H',v.record(num),16)[0]
    assert count==32 and struct.unpack_from('<QH',h,72)==(num,expected_seq)
    assert struct.unpack_from('<QQI',h,88)==(0,SIZE,1)
    entries=[struct.unpack_from('<QII',h,128+i*16) for i in range(count)]
    assert [e[0] for e in entries]==[d*B for d in ds]
    original=jt.normalized(seed,jbase);actual=jt.normalized(img,jbase);allowed=original.copy()
    for i,(off,crc,newcrc) in enumerate(entries):
        old=f.oldbytes[i*B:(i+1)*B];new=f.firstbytes[i*B:(i+1)*B]
        logged=raw[jbase+(i+2)*B:jbase+(i+3)*B]
        assert original[off:off+B]==old==logged
        assert jt.crc32c(old)==crc and jt.crc32c(new)==newcrc
        got=actual[off:off+B]
        if complete:assert got==new,('incomplete target before CLEAN',i)
        else:
            for sec in range(0,B,512):
                assert got[sec:sec+512] in (old[sec:sec+512],new[sec:sec+512]),('unexpected target sector',i,sec)
        allowed[off:off+B]=got
    assert actual==allowed,'mutation outside verified ordinary data targets'
    return ds

def recovered(seed,img,jbase):
    assert jt.latest(img,jbase)[1]==0
    assert jt.normalized(seed,jbase)==jt.normalized(img,jbase)
    f.layout_info(img,f.oldbytes)
    vm.run('ntfsfix','-n',img)

def exercise(root,seed,jbase,layout):
    before=vm.sha(seed)
    v,num,ds,runs=f.layout_info(seed,f.oldbytes)
    generation,state,slot=jt.latest(seed,jbase);assert state==0
    cases=[('old-log',jbase+2*B,False),('prepared',jbase+(1-slot)*B,False)]
    # For 4 groups inject starts of three different physical runs. 32 runs
    # consist of independently placed blocks, so every selected offset is a
    # separate native request, not the ordinal of a merged bio.
    cases += [(f'target-{i}',ds[i]*B,True) for i in (0,16,24 if layout==4 else 31)]
    cases += [('clean',jbase+slot*B,True)]
    cuts=repeated=mixed=0
    for name,off,pending in cases:
        f.guard();d,img=jt.new_guest_dir(root,f'{layout}-{name}',seed)
        f.guest('fragment-write-fail',img,cfg=jt.conf(d/'fault.conf',off//512),cut=True)
        if pending:check_pending(seed,img,jbase,complete=name=='clean')
        else:
            assert jt.latest(img,jbase)==(generation,state,slot)
            assert jt.normalized(seed,jbase)==jt.normalized(img,jbase)
        _,ok=jt.new_guest_dir(root,f'{layout}-{name}-recover',img)
        f.guest('fragment-write-recover',ok);recovered(seed,ok,jbase);cuts+=1
        print('FRAGMENT_ACTUAL_CUT=PASS',layout,name,'normal serial mount recovers exact entire nonjournal image',flush=True)
        if name=='clean':
            # Real PREPARED image with all writes complete, followed by
            # independent sector mixtures at every data block. Interrupt
            # serial rollback and prove repeat recovery, without grouping.
            _,torn=jt.new_guest_dir(root,f'{layout}-mixed-sectors',img)
            for i,lcn in enumerate(ds):
                old=f.oldbytes[i*B:(i+1)*B];new=f.firstbytes[i*B:(i+1)*B]
                mixedbytes=b''.join((new if (s+i)%2 else old)[s*512:(s+1)*512] for s in range(8))
                a.write_patch(torn,lcn*B,mixedbytes)
            check_pending(seed,torn,jbase)
            md,interrupted=jt.new_guest_dir(root,f'{layout}-mixed-interrupted',torn)
            f.guest('fragment-write-recovery-fail',interrupted,cfg=jt.conf(md/'fault.conf',ds[16]*B//512),cut=True)
            check_pending(seed,interrupted,jbase)
            _,retry=jt.new_guest_dir(root,f'{layout}-mixed-retry',interrupted)
            f.guest('fragment-write-recover',retry);recovered(seed,retry,jbase);repeated+=1;mixed+=1
            print('FRAGMENT_REPEAT_MIXED=PASS',layout,'exact sector mixtures and interrupted serial recovery',flush=True)
            for x in (torn,interrupted,retry):shutil.rmtree(x.parent)
            # Corrupt one actual old payload byte without changing its
            # checksum; mount must refuse before any target mutation.
            _,bad=jt.new_guest_dir(root,f'{layout}-bad-payload',img)
            a.write_patch(bad,jbase+(2+17)*B+21,bytes([f.oldbytes[17*B+21]^0x80]))
            badsha=vm.sha(bad);f.guest('fragment-write-refuse',bad);assert vm.sha(bad)==badsha
            print('FRAGMENT_BAD_LOG_REFUSED=PASS',layout,'whole image SHA unchanged',flush=True)
            shutil.rmtree(bad.parent)
        shutil.rmtree(d);shutil.rmtree(ok.parent)
    assert vm.sha(seed)==before
    return cuts,repeated,mixed

def main():
    if os.geteuid()==0:raise RuntimeError('No host root')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');f.guard()
    vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
    root=pathlib.Path(tempfile.mkdtemp(prefix='fragment-write-faults-',dir=vm.TMP));passed=False
    try:
        seeds,jbase=f.seeds(root,(4,32))
        _,opt=jt.new_guest_dir(root,'option-guards',seeds[4]);sha=vm.sha(opt)
        f.guest('fragment-write-options',opt);assert vm.sha(opt)==sha
        print('FRAGMENT_OPTION_GUARDS=PASS exact image SHA unchanged',flush=True)
        shutil.rmtree(opt.parent)
        # Unaligned RMW across individual fragmented runs, single-block
        # and EOF boundary, with O_SYNC and independent byte picture.
        _,partial=jt.new_guest_dir(root,'ordinary-partial',seeds[32])
        f.guest('fragment-write-partial',partial)
        want=bytearray(f.oldbytes)
        for off,n in ((17,41),(B-23,2*B+41),(19*B+101,9*B+19),(SIZE-4097,4097)):
            want[off:off+n]=f.firstbytes[off:off+n]
        _,_,ds,_=f.layout_info(seeds[32],f.oldbytes)
        _,_,actual_ds,_=f.layout_info(partial,bytes(want));assert actual_ds==ds
        full=jt.normalized(seeds[32],jbase)
        for i,lcn in enumerate(ds):full[lcn*B:(lcn+1)*B]=want[i*B:(i+1)*B]
        assert jt.normalized(partial,jbase)==full and jt.latest(partial,jbase)[1]==0
        vm.run('ntfsfix','-n',partial);shutil.rmtree(partial.parent)
        print('FRAGMENT_PARTIAL_O_SYNC=PASS exact outside-write bytes and original allocation',flush=True)
        totals=[0,0,0]
        for layout,seed in seeds.items():
            totals=[a+b for a,b in zip(totals,exercise(root,seed,jbase,layout))]
        assert totals==[12,2,2]
        print('FRAGMENT_FAULT_SUITE=PASS cuts/repeated/mixed',totals,'2 bad-log refusals, 1 option-guard boot',flush=True);passed=True
    finally:
        if passed:shutil.rmtree(root)
        else:print('Preserved disposable failed fixture',root,flush=True)

if __name__=='__main__':main()
