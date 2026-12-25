#!/usr/bin/env python3
"""Exhaust observed metadata transaction write ordinals after batched submission.

No intra-batch ordering assumptions: independent metadata-specific oracles
supply the verified exact old/new block images and plan. Only actual pending
images and private clones are changed; original synthetic seed never mounted
writable. Each iteration removes its own temp clones, not unrelated files.
"""
import importlib.util
import pathlib
import tempfile
import struct
import run as vm

def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+".py"))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod

jt=load("journal-test")
B=4096
COMPLETE="METADATA_FAULT_SWEEP_COMPLETE"

def ordinal_conf(path,ordinal):
    text=f'[inject-error]\nevent = "write_aio"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nstate = "{ordinal}"\n'
    for i in range(1,ordinal):
        text+=f'\n[set-state]\nevent = "write_aio"\nstate = "{i}"\nnew_state = "{i+1}"\n'
    vm.exclusive(path,data=text.encode())
    return path

def sector_conf(path,sector):
    text=f'[inject-error]\nevent = "write_aio"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nsector = "{sector}"\n'
    vm.exclusive(path,data=text.encode())
    return path

def check_plan(baseline,plan,old,new,base):
    assert len(plan)==len(old)==len(new)>=2 and len(set(plan))==len(plan)
    for disk,a,b in zip(plan,old,new):
        assert disk%B==0 and 0<=disk<=len(baseline)-B
        assert disk+B<=base or disk>=base+jt.JLEN
        assert len(a)==len(b)==B and baseline[disk:disk+B]==a

def classify_image(actual,baseline,plan,old,new,committed):
    """No byte outside the independently proven targets may change.

    Before COMMITTED every target byte can match either exact old or new
    (including sector-torn writes). After COMMITTED all metadata except
    the dirty marker must be byte-for-byte new. Dirty marker can be old,
    new, or their mixture during its final restoration.
    """
    exact=baseline.copy()
    for i,(disk,a,b) in enumerate(zip(plan,old,new)):
        got=actual[disk:disk+B]
        if committed and i:
            assert got==b, f"Committed metadata block {i} is not exact new"
        else:
            assert all(x==y or x==z for x,y,z in zip(got,a,b)), f"Invalid mixed block {i}"
        exact[disk:disk+B]=got
    assert actual==exact, "Unrelated raw bytes modified"

def final_image(baseline,plan,new):
    result=baseline.copy()
    for disk,b in zip(plan[1:],new[1:]):
        result[disk:disk+B]=b
    return result

def write_blocks(path,plan,blocks):
    assert len(plan)==len(blocks)
    with vm.regular(path).open("r+b") as f:
        size=path.stat().st_size
        for off,block in zip(plan,blocks):
            assert off%B==0 and 0<=off<=size-B and len(block)==B
            f.seek(off);f.write(block)
        f.flush();vm.os.fsync(f.fileno())

def torn(a,b):
    # Choose half of the differing bytes, regardless of record alignment;
    # ensure both old and new changes are truly present.
    out=bytearray(a)
    diffs=[i for i,(x,y) in enumerate(zip(a,b)) if x!=y]
    assert len(diffs)>=2
    for i in diffs[::2]:out[i]=b[i]
    assert bytes(out) not in (a,b)
    return bytes(out)

def mixed_recovery(root,failed,base,baseline,plan,old,new,guest,recover_old,recovery_fail,rollback_order=None):
    # This is an explicitly engineered PREPARED image, not a claim that the
    # actual virtual device persisted the same torn pattern. Keep its header
    # and independently proven old/new log payloads unchanged.
    d,mixed=jt.new_guest_dir(root,"engineered-torn",failed)
    blocks=[new[0],torn(old[1],new[1]),*new[2:]]
    write_blocks(mixed,plan,blocks)
    assert jt.latest(mixed,base)[1]==1
    pending=jt.normalized(mixed,base)
    classify_image(pending,baseline,plan,old,new,False)

    # Real interrupted undo on the engineered state. Rollback remains
    # sequential, so preceding metadata blocks must be exact restored old.
    d,interrupted=jt.new_guest_dir(root,"interrupted-undo",mixed)
    order=list(range(1,len(plan))) if rollback_order is None else list(rollback_order)
    assert sorted(order)==list(range(1,len(plan)))
    point=order[min(1,len(order)-1)]
    guest(recovery_fail,interrupted,sector_conf(d/"fault.conf",plan[point]//512),cut=True)
    assert jt.latest(interrupted,base)[1]==1
    want=pending.copy()
    for i in order[:order.index(point)]:
        want[plan[i]:plan[i]+B]=old[i]
    assert jt.normalized(interrupted,base)==want
    d,recovered=jt.new_guest_dir(root,"retried-undo",interrupted)
    guest(recover_old,recovered)
    assert jt.latest(recovered,base)[1]==0
    assert jt.normalized(recovered,base)==baseline

    # A byte which belongs to neither image is not a torn-write history.
    # Recovery must fail closed *before* touching any disk byte.
    d,corrupt=jt.new_guest_dir(root,"impossible-byte",mixed)
    bad=bytearray(blocks[1]);off=0
    bad[off]=next(x for x in range(256) if x not in (old[1][off],new[1][off]))
    write_blocks(corrupt,[plan[1]],[bad])
    checksum=vm.sha(corrupt)
    guest(recovery_fail,corrupt,cut=True)
    assert vm.sha(corrupt)==checksum
    print("Engineered mixed/torn PREPARED exact retry rollback; impossible-byte history refused without mutation.")

def sweep(root,clean,base,tag,guest,fail_variant,recover_old,recover_new,recovery_fail,inspect,rollback_order=None):
    """Inspect(img, slot=None) -> (state, plan, exact old blocks, new blocks)."""
    original=jt.latest(clean,base)
    assert original[1]==0
    baseline=jt.normalized(clean,base)
    before=vm.sha(clean)
    states=set()
    mixed_done=False
    finished=False
    # The operation has bounded 2*MAX_BLOCKS payload writes and a bounded
    # number of metadata/barrier writes. This guard is intentionally generous
    # for allocation variants, never silently skips unobserved completions.
    for ordinal in range(1,96):
        with tempfile.TemporaryDirectory(prefix=f"{tag}-{ordinal:02d}-",dir=root) as tmp:
            case=pathlib.Path(tmp)
            d,failed=jt.new_guest_dir(case,"fault",clean)
            cut=guest(fail_variant,failed,ordinal_conf(d/"fault.conf",ordinal),cut=True,allow_complete=True)
            generation,state,slot=jt.latest(failed,base)
            actual=jt.normalized(failed,base)
            if generation==original[0]:
                assert cut and state==0, "Not-published transaction must still report failure"
                assert actual==baseline, "Targets touched before PREPARED"
                expected=baseline
                recovery=recover_old
                states.add("not-published")
            elif state in (1,2):
                assert cut
                assert generation==original[0]+state
                st,plan,old,new=inspect(failed)
                assert st==state
                check_plan(baseline,plan,old,new,base)
                classify_image(actual,baseline,plan,old,new,state==2)
                expected=final_image(baseline,plan,new) if state==2 else baseline
                recovery=recover_new if state==2 else recover_old
                states.add("committed" if state==2 else "prepared")
                if state==1 and not mixed_done:
                    mixed_recovery(case,failed,base,baseline,plan,old,new,guest,recover_old,recovery_fail,rollback_order)
                    mixed_done=True
            elif generation==original[0]+3 and state==0:
                # A higher valid CLEAN header proves commit. Previous
                # COMMITTED slot remains authenticated; inspect it directly.
                with vm.regular(failed).open("rb") as f:
                    f.seek(base+(1-slot)*B)
                    prev=f.read(B)
                assert struct.unpack_from("<IQ",prev,12)==(2,original[0]+2)
                st,plan,old,new=inspect(failed,1-slot)
                assert st==2
                check_plan(baseline,plan,old,new,base)
                expected=final_image(baseline,plan,new)
                assert actual==expected
                recovery=recover_new
                if not cut:
                    finished=True
                    print(f"{tag}: all actual write ordinals 1..{ordinal-1} exercised; ordinal {ordinal} had no write to inject")
                else:
                    states.add("clean-reported-error")
            else:
                raise AssertionError(f"Unexpected journal generation/state {generation},{state}")
            if cut:
                d,recovered=jt.new_guest_dir(case,"recovered",failed)
                guest(recovery,recovered)
                assert jt.latest(recovered,base)[1]==0
                assert jt.normalized(recovered,base)==expected
                print(f"{tag} ordinal {ordinal}: exact rollback/finalize after state {state}, generation {generation}")
            if finished:break
    assert finished and {"not-published","prepared","committed"}<=states and mixed_done
    assert vm.sha(clean)==before
    print(f"{tag.upper()}_SWEEP=PASS: all observed write ordinals, exact independent recovery and torn fixture")
