#[cfg(test)]
mod cohort_time_native_fixture{
 use super::*;
 #[test]fn ordinary_merged_blocks(){
    use std::{fs,env,path::Path};
    let d=std::path::PathBuf::from(env::var_os("ROAD_TIME_FIXTURE").unwrap());
    assert!(d.is_dir()&&d.join("seed.img").is_file());let raw=fs::read(d.join("seed.img")).unwrap();
    let t=fs::read_to_string(d.join("owners")).unwrap();let num:Vec<u64>=t.split_whitespace().map(|x|x.parse().unwrap()).collect();
    let ctx=(&raw as *const Vec<u8>).cast_mut().cast::<c_void>();let mut tmp=[0u8;4096];let v=Volume::open(ctx,raw.len() as u64,&mut tmp).unwrap();
    let clk=|i:usize,rank:u64,ticks:u64|ContentClock{owner:num[i],seq:num[i+3] as u16,rank,ticks};
    let a=clk(0,81,138444736001234567);let b=clk(1,88,138444736103838383);
    let one=clk(0,92,138444730007654321); // Later successful write, clock turned backwards.
    let mut post=raw.clone();
    for (round,stamps) in [vec![b,a,b,a],vec![one,b,a,one,b]].iter().enumerate(){
      let mut buf=vec![0u8;8192];let mut visited=vec![];
      let p=co_time_stage(&v,num[2],stamps,|at,out|{visited.push(at);out.copy_from_slice(&post[at as usize..at as usize+4096]);Ok(())},&mut buf).unwrap();
      assert_eq!(p.n,2);assert_eq!(p.groups,num[6]as usize);assert_eq!(p.homes[..p.groups],visited[..]);
      assert_eq!(p.owners[0],if round==0{a}else{one});assert_eq!(p.owners[1],b);
      for (i,&at) in visited.iter().enumerate(){post[at as usize..at as usize+4096].copy_from_slice(&buf[i*4096..(i+1)*4096]);}
      // Persist bounded output for an *independent* oracle; no device path.
      let f=d.join(format!("actual-{}.bin",round));assert!(!Path::new(&f).exists());fs::write(f,&buf[..visited.len()*4096]).unwrap();
    }
 }
}
