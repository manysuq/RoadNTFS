const PS_MASK:usize=pool_map::W;
fn ps_map(bytes:&[u8;PS_MASK])->Res<pool_map::Map>{
 pool_map::Map::parse(bytes).map_err(|_|EUCLEAN)
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_sl_valid(p:*const u8)->i32{
 let Some(b)=(unsafe{p.cast::<[u8;PS_MASK]>().as_ref()}) else{return EINVAL;};
 ps_map(b).map_or_else(|e|e,|_|0)
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_sl_relation(a:*const u8,b:*const u8)->i32{
 let (Some(a),Some(b))=(unsafe{(a.cast::<[u8;PS_MASK]>().as_ref(),b.cast::<[u8;PS_MASK]>().as_ref())})else{return EINVAL;};
 let res=(||{let old=ps_map(a)?;let new=ps_map(b)?;old.exact_successor(&new).map_err(|_|EUCLEAN)})();
 res.map_or_else(|e|e,|_|0)
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_sl_plan(a:*const u8,changed:*const u16,n:usize,b:*mut u8)->i32{
 if a.is_null()||b.is_null()||changed.is_null()||!changed.is_aligned()||n==0||n>pool_map::K{return EINVAL;}
 // Caller owns nonoverlapping fixed marker and bounded sorted cluster array.
 let src=unsafe{&*a.cast::<[u8;PS_MASK]>()};let list=unsafe{slice::from_raw_parts(changed,n)};
 let got=(||{let m=ps_map(src)?;m.candidate(list).map_err(|e|match e{pool_map::Error::Capacity=>EOPNOTSUPP,_=>EUCLEAN})})();
 match got{Ok(m)=>{unsafe{*b.cast::<[u8;PS_MASK]>()=m.wire();}0},Err(e)=>e}
}
