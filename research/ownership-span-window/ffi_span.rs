#[no_mangle]
pub unsafe extern "C" fn rntfs_sl_span(a:*const u8,first:usize,n:usize,b:*mut u8)->i32{
 if a.is_null() || b.is_null() || n==0 || n>pool_map::K{return EINVAL;}
 let src=unsafe{&*a.cast::<[u8;PS_MASK]>()};
 let got=(||{let m=ps_map(src)?;m.exchange(first,n).map_err(|e|match e{pool_map::Error::Capacity=>EOPNOTSUPP,_=>EUCLEAN})})();
 match got{Ok(m)=>{unsafe{*b.cast::<[u8;PS_MASK]>()=m.wire();}0},Err(e)=>e}
}
