#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary-only cold capture: coalesce identical proofs, never skip live reads."""
import argparse, hashlib, importlib.util, json
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('scatter', HERE.parent/'standard-scatter-epochs'/'stage.py')
base = importlib.util.module_from_spec(spec); spec.loader.exec_module(base)

def stage(out):
    origin = base.stage(out)
    def sub(name, old, new):
        p = out/name; s = p.read_text()
        assert s.count(old) == 1, (name, old[:80], s.count(old))
        p.write_text(s.replace(old, new))
    k = 'standard_kernel.h'; c = 'direct_native/capture.rs'; ffi = 'direct_capture_ffi.rs'; h = 'direct_writer_kernel.h'
    sub(k, 'module_param(ordinary_scatter_epochs,bool,0400);',
        '''module_param(ordinary_scatter_epochs,bool,0400);
/* 0: two full admissions, 1: coalesce only two equal clean images,
 * 2: shadow that equivalence against full live audit. No device input. */
static unsigned int ordinary_cold_policy;
module_param(ordinary_cold_policy,uint,0400);''')
    marker = '    if(ordinary_scope_shadow!=direct_projection_shadow'
    sub(k, marker, '    if(ordinary_cold_policy>2||(ordinary_cold_policy&&!ordinary_scatter_epochs))return -EOPNOTSUPP;\n'+marker)
    sub(c, 'dirty,None).map', 'dirty,None,0,&mut false).map')
    sub(c, 'dirty,Some(plan))\n}', '''dirty,Some(plan),0,&mut false)
}
/// Only the exact clean seed and fully reread live bundle may share an audit.
/// Dirty, previously written, or otherwise distinct live bytes always re-audit.
pub fn capture_plan_cold<'a,H:TrustedSha256>(seed:&'a[u8],current:&'a mut[u8],expected:[u8;32],
    layout:Layout,hash:H,reader:&mut impl ReadExact,w:&mut Workspace<'a>,dirty:bool,
    plan:&mut[ReadSpan],policy:u32,matched:&mut bool)->Result<(Summary,usize)>{
    require(policy<=2,Error::Unsupported)?;
    run_capture(seed,current,expected,layout,hash,reader,w,dirty,Some(plan),policy,matched)
}''')
    sub(c, '    plan:Option<&mut[ReadSpan]>)->Result<(Summary,usize)>{',
        '    plan:Option<&mut[ReadSpan]>,policy:u32,matched:&mut bool)->Result<(Summary,usize)>{\n    *matched=false;')
    sub(c, '''    let c=shape.snapshot(current,&mut w.current_blocks)?;
    let summary=a::audit(&pin,c,dirty,&mut w.spans,&mut w.record,&mut w.audit)?;''',
        '''    // The full seed audit produced both first and its concrete run list.
    // Above, every live payload was zeroed and independently read, and only
    // immutable framing was copied. No digest-only or sampled equality.
    *matched=policy!=0&&!dirty&&current==seed;
    let summary=if *matched&&policy==1{first}else{
        let c=shape.snapshot(current,&mut w.current_blocks)?;
        let second=a::audit(&pin,c,dirty,&mut w.spans,&mut w.record,&mut w.audit)?;
        if *matched{require(first==second,Error::Changed)?;}
        second
    };''')
    sub(ffi,'plan_count:*mut usize)->i32{','plan_count:*mut usize,policy:u32)->i32{')
    sub(ffi, '12-word','13-word')
    sub(ffi, '    match capture::capture_plan(', '    let mut matched=false;\n    match capture::capture_plan_cold(')
    sub(ffi, '&mut reader,w,false,spans){','&mut reader,w,false,spans,policy,&mut matched){')
    sub(ffi, 'mut(report,12)', 'mut(report,13)')
    sub(ffi, 'u64::from(x.parent.initial_exact)]','u64::from(x.parent.initial_exact),u64::from(matched)]')
    sub('direct_capture_kernel.h','struct direct_read_span *,size_t,size_t *);','struct direct_read_span *,size_t,size_t *,u32);')
    sub(h,'u64 report[12]={},loc[8]={},start=ktime_get_ns(),t0;', 'u64 report[13]={},loc[8]={},start=ktime_get_ns(),t0,capture_ns;')
    sub(h, '    rc=rntfs_direct_capture_verify(', '    t0=ktime_get_ns();\n    rc=rntfs_direct_capture_verify(')
    sub(h,'        d->plan,d->plan_cap,&d->count);if(rc)goto out;', '        d->plan,d->plan_cap,&d->count,ordinary_cold_policy);if(rc)goto out;\n    capture_ns=ktime_get_ns()-t0;')
    sub(h, 'initial=%llu bytes=%zu ns=%llu current_sha=', 'initial=%llu bytes=%zu ns=%llu capture_ns=%llu cold_policy=%u cold_match=%llu current_sha=')
    sub(h,'d->len,ktime_get_ns()-start,32,digest);','d->len,ktime_get_ns()-start,capture_ns,ordinary_cold_policy,report[12],32,digest);')
    return {'baseline':origin,'staged':{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.rglob('*')) if p.is_file()}}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))
