fn ps_map(bytes:&[u8;PS_MASK])->Res<pool_map::WindowMap>{pool_map::WindowMap::parse(bytes).map_err(|_|EUCLEAN)}
#[no_mangle]
pub unsafe extern "C" fn rntfs_window_valid(a:*const u8)->i32{
 let Some(a)=(unsafe{a.cast::<[u8;PS_MASK]>().as_ref()})else{return EINVAL;};ps_map(a).map_or_else(|e|e,|_|0)
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_window_relation(a:*const u8,b:*const u8)->i32{
 let(Some(a),Some(b))=(unsafe{(a.cast::<[u8;PS_MASK]>().as_ref(),b.cast::<[u8;PS_MASK]>().as_ref())})else{return EINVAL;};
 let got=(||ps_map(a)?.relation(&ps_map(b)?).map_err(|_|EUCLEAN))();got.map_or_else(|e|e,|_|0)
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_window_propose(a:*const u8,v:usize,n:usize,out:*mut u8)->i32{
 if a.is_null()||out.is_null(){return EINVAL;}
 let got=(||ps_map(unsafe{&*a.cast::<[u8;PS_MASK]>()})?.proposed(v,n).map_err(|e|match e{pool_map::Error::Capacity=>EOPNOTSUPP,_=>EUCLEAN}))();
 match got{Ok(b)=>{unsafe{*out.cast::<[u8;PS_MASK]>()=b};0},Err(e)=>e}
}
