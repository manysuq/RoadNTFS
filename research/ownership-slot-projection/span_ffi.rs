// SPDX-License-Identifier: GPL-2.0-only
// Enumerate complete native spans of a fully checked compact selector. C
// subsequently checks each span against the independent VFS cached parser.
#[no_mangle]
pub unsafe extern "C" fn rntfs_compact_current_spans(wire:*const u8,anchors:*const u64,
    out:*mut u64,cap:usize)->i32{
    if wire.is_null() || anchors.is_null() || !anchors.is_aligned() || out.is_null() || !out.is_aligned() || cap!=MAX_RUNS{return EINVAL;}
    // Trusted private callers supply backing storage for the two anchors and
    // three u64s per capacity slot; no disk block is fetched or modified.
    let bytes=unsafe{&*wire.cast::<[u8;PS_MASK]>()};
    let dirs=unsafe{&*anchors.cast::<[u64;2]>()};
    let o=unsafe{slice::from_raw_parts_mut(out,cap*3)};
    if dirs[0]%B as u64!=0||dirs[1]%B as u64!=0{return EINVAL;}
    let cpp=|e|match e{pool_map::Error::Capacity=>EOPNOTSUPP,_=>EUCLEAN};
    let result=(||->Res<usize>{
        let map=ps_map(bytes)?;let mut n=0;
        for span in map.spans(0,[dirs[0]/B as u64,dirs[1]/B as u64]).map_err(cpp)?{
            if n==cap{return Err(EOPNOTSUPP);}
            o[n*3]=span.vcn as u64;o[n*3+1]=span.lcn.checked_mul(B as u64).ok_or(OVERFLOW)?;o[n*3+2]=span.pages as u64;n+=1;
        }
        Ok(n)
    })();match result{Ok(n)=>n as i32,Err(e)=>e}
}
