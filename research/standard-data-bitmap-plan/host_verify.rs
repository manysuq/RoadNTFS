// SPDX-License-Identifier: GPL-2.0-only
// Included ONLY by host_verify.py in an isolated test copy, not kernel sources.
// Exact warm-path differential over an in-memory native-record fixture.
// The admission witness is constructed directly: not a mount/typed audit test.
#[cfg(test)]
mod bitmap_host_verify {
    use super::*;
    use std::{vec, vec::Vec, sync::atomic::{AtomicU32,AtomicUsize,Ordering}};
    static FLAGS:AtomicU32=AtomicU32::new(0);
    static HITS:AtomicUsize=AtomicUsize::new(0);
    static SHADOWS:AtomicUsize=AtomicUsize::new(0);
    static BIT_BYTES:AtomicUsize=AtomicUsize::new(0);
    static COMPARES:AtomicUsize=AtomicUsize::new(0);
    #[no_mangle] extern "C" fn rntfs_standard_bitmap_flags(_ctx:*mut c_void)->u32 {
        FLAGS.load(Ordering::SeqCst)
    }
    #[no_mangle] extern "C" fn rntfs_standard_bitmap_observed(_ctx:*mut c_void,bytes:usize,shadow:u32) {
        HITS.fetch_add(1,Ordering::SeqCst);
        BIT_BYTES.fetch_add(bytes,Ordering::SeqCst);
        if shadow!=0{SHADOWS.fetch_add(1,Ordering::SeqCst);}
    }
    #[no_mangle] unsafe extern "C" fn rntfs_compare_native_extent(ctx:*mut c_void,off:u64,expected:*const u8,len:usize,observed:*mut usize)->i32{
        COMPARES.fetch_add(1,Ordering::SeqCst);
        let img=unsafe{&*ctx.cast::<Vec<u8>>()};
        let Some(src)=img.get(off as usize..off as usize+len)else{return EIO};
        unsafe{*observed=len.div_ceil(B);}
        (src==unsafe{slice::from_raw_parts(expected,len)})as i32
    }
    #[no_mangle] unsafe extern "C" fn rntfs_compare_native_block(ctx:*mut c_void,off:u64,expected:*const u8,len:usize)->i32{
        let mut observed=0;unsafe{rntfs_compare_native_extent(ctx,off,expected,len,&mut observed)}
    }
    const RECORDS:usize=32;
    const VOLUME:u64=(1<<20)-512; // native BPB bound, not rounded device bytes
    const MFT:u64=0x10000;
    const BP:[u64;4]=[0x20000,B as u64,0x30000,B as u64];
    const MN:usize=(RECORDS+7)/8;
    const VN:usize=(VOLUME as usize/B+7)/8;
    const OWNERS:[u64;3]=[16,20,24];
    const SEQ:[u16;3]=[1;3];
    const RANGES:[u64;3]=[0x40000,0x50000,0x60000];
    const PL:[u64;2]=[MFT+4*B as u64,MFT+5*B as u64];
    fn put16(p:&mut[u8],o:usize,v:u16){p[o..o+2].copy_from_slice(&v.to_le_bytes());}
    fn put32(p:&mut[u8],o:usize,v:u32){p[o..o+4].copy_from_slice(&v.to_le_bytes());}
    fn put64(p:&mut[u8],o:usize,v:u64){p[o..o+8].copy_from_slice(&v.to_le_bytes());}
    fn record(kind:u32,loc:u64,len:usize)->[u8;RS]{
        let mut p=[0u8;RS];p[..4].copy_from_slice(b"FILE");
        put16(&mut p,4,48);put16(&mut p,6,3);put16(&mut p,16,1);
        put16(&mut p,20,56);put16(&mut p,22,1);put32(&mut p,24,136);
        put32(&mut p,28,RS as u32);
        p[48..54].copy_from_slice(&[0x91,0x57,0,0,0,0]);
        for off in [510,1022]{p[off..off+2].copy_from_slice(&[0x91,0x57]);}
        let a=&mut p[56..128];
        put32(a,0,kind);put32(a,4,72);a[8]=1;put16(a,32,64);
        put64(a,40,B as u64);put64(a,48,len as u64);put64(a,56,len as u64);
        a[64..68].copy_from_slice(&[0x11,1,(loc/B as u64)as u8,0]);
        put32(&mut p,128,END_ATTR);p
    }
    struct Fixture {
        image:Vec<u8>, v:Volume, bound:OriginState, guard:Vec<u8>,homes:Vec<u8>,saved:Vec<u8>,
    }
    impl Fixture {
        fn new()->Self{
            let mut image=vec![0;VOLUME as usize+512];
            image[MFT as usize..MFT as usize+RS].copy_from_slice(&record(BITMAP,BP[0],MN));
            let off=MFT as usize+6*RS;
            image[off..off+RS].copy_from_slice(&record(DATA,BP[2],VN));
            for i in 0..MN{image[BP[0]as usize+i]=(9+i)as u8;}
            for i in 0..VN{image[BP[2]as usize+i]=(129+i)as u8;}
            let mut runs=Runs::empty([EMPTY_RUN;MAX_RUNS]);runs.count=1;
            runs.covered=(RECORDS*RS)as u64;
            runs.values[0]=Run{logical:0,bytes:runs.covered,disk:MFT};
            let v=Volume{geometry:Geometry{volume_bytes:VOLUME,cluster:B as u64,sector:512,record_size:RS,mft_offset:MFT,serial:0xabc},
                mft:runs,records:RECORDS as u64,mft_listed:false,root_listed:false,large_boot_index:false};
            let mut spans=[[pool_map::Span{vcn:0,lcn:0,pages:0};32];2];
            spans[0][0]=pool_map::Span{vcn:0,lcn:64,pages:4};
            spans[1][0]=pool_map::Span{vcn:0,lcn:80,pages:4};
            let bound=OriginState{logical:[4*B as u64;2],pages:[4;2],count:[1;2],spans};
            let guard=image[MFT as usize..MFT as usize+B].to_vec();
            let homes=image[PL[0]as usize..PL[1]as usize+B].to_vec();
            let size=CENSUS_KEY+RECORDS*RS+8192+B;
            let mut saved=vec![0;size+CENSUS_SCHEDULE_BYTES];
            let (body,schedule)=saved.split_at_mut(size);
            let (key,rest)=body.split_at_mut(CENSUS_KEY);
            let (raw,bits)=rest.split_at_mut(RECORDS*RS);
            let (mb,vb)=bits.split_at_mut(8192);
            raw.copy_from_slice(&image[MFT as usize..MFT as usize+RECORDS*RS]);
            mb[..MN].copy_from_slice(&image[BP[0]as usize..BP[0]as usize+MN]);
            vb[..VN].copy_from_slice(&image[BP[2]as usize..BP[2]as usize+VN]);
            let (context,schedule)=schedule.split_at_mut(CENSUS_KEY);
            let (plan,bitmap)=schedule.split_at_mut(standard_plan::PLAN_BYTES);
            let key_at=census_key(&v,&bound,OWNERS,SEQ,RANGES,4*B as u64,38*B as u64,&PL,MFT,MFT+0x8000,MFT+6*B as u64,BP,key).unwrap();
            assert_eq!(key_at,census_key(&v,&bound,OWNERS,SEQ,RANGES,4*B as u64,38*B as u64,&PL,MFT,MFT+0x8000,MFT+6*B as u64,[0;4],context).unwrap());
            standard_plan::build(plan,raw.len(),VOLUME,|at|{
                let d=MFT+at as u64;
                let kind=if d==MFT{1}else if d==PL[0]{2}else if d==PL[1]{3}else{0};
                Ok(standard_plan::Group{disk:d,len:B,kind})
            }).unwrap();
            standard_bitmap_plan::build(bitmap,VOLUME,MN,VN,BP).unwrap();
            Self{image,v,bound,guard,homes,saved}
        }
        fn run(&mut self,flag:u32)->(Res<bool>,Vec<u8>,Vec<u8>,Vec<u8>,[u64;8]){
            FLAGS.store(flag,Ordering::SeqCst);HITS.store(0,Ordering::SeqCst);SHADOWS.store(0,Ordering::SeqCst);
            BIT_BYTES.store(0,Ordering::SeqCst);COMPARES.store(0,Ordering::SeqCst);
            let mut current=vec![0;self.saved.len()];let mut mb=vec![0;8192];let mut vb=vec![0;B];
            let mut all=[Protected::new(0,0,0,0,false);72];let mut scratch=vec![0;B];let mut stats=[0;8];
            let ctx=(&mut self.image as *mut Vec<u8>).cast::<c_void>();
            let result=census_snapshot(&self.v,&self.bound,&mut all,ctx,OWNERS,SEQ,RANGES,4*B as u64,38*B as u64,
                &PL,&self.homes,MFT,MFT+0x8000,MFT+6*B as u64,&self.guard,&mut scratch,&mut mb,&mut vb,
                2,&mut current,&mut self.saved,true,&mut stats);
            (result,current[..CENSUS_KEY].to_vec(),mb[..MN].to_vec(),vb[..VN].to_vec(),stats)
        }
    }
    #[test] fn actual_warm_path_old_compiled_shadow_exact_and_fail_closed(){
        let mut f=Fixture::new();let witness=f.saved.clone();
        let base=f.run(0);assert_eq!(base.0,Ok(true));assert_eq!(base.4[4],1);
        assert!(COMPARES.load(Ordering::SeqCst)>0);
        let compiled=f.run(1);assert_eq!((&compiled.0,&compiled.1,&compiled.2,&compiled.3),(&base.0,&base.1,&base.2,&base.3));
        assert_eq!(base.4[3],compiled.4[3]);assert_eq!(HITS.load(Ordering::SeqCst),1);assert_eq!(BIT_BYTES.load(Ordering::SeqCst),MN+VN);
        let shadow=f.run(3);assert_eq!((&shadow.0,&shadow.1,&shadow.2,&shadow.3),(&base.0,&base.1,&base.2,&base.3));
        assert_eq!(HITS.load(Ordering::SeqCst),1);assert_eq!(SHADOWS.load(Ordering::SeqCst),1);
        assert_eq!(f.saved,witness);
        // Current bitmap mutation must fail even when MFT and locators stayed exact.
        for off in [BP[0],BP[2]]{f.image[off as usize]^=1;assert_eq!(f.run(1).0,Err(EUCLEAN));assert_eq!(HITS.load(Ordering::SeqCst),0);assert_eq!(f.saved,witness);f.image[off as usize]^=1;}
        // MFT mismatch and context mismatch are rejected, not recaptured.
        let off=MFT as usize+6*RS+100;f.image[off]^=1;
        assert_eq!(f.run(1).0,Err(EUCLEAN));assert_eq!(f.saved,witness);f.image[off]^=1;
        f.bound.logical[0]+=B as u64;assert_eq!(f.run(1).0,Err(EUCLEAN));assert_eq!(COMPARES.load(Ordering::SeqCst),0);assert_eq!(f.saved,witness);f.bound.logical[0]-=B as u64;
        // An in-volume, aligned but untrusted plan locator fails closed.
        let off=f.saved.len()-standard_bitmap_plan::BYTES+32;
        put64(&mut f.saved,off,BP[0]+B as u64);assert_eq!(f.run(1).0,Err(EUCLEAN));assert_eq!(HITS.load(Ordering::SeqCst),0);
        f.saved.copy_from_slice(&witness);
        // A short in-memory backing image triggers actual disk_read EIO at each prefix.
        let full=f.image.clone();
        for end in [BP[0] as usize+MN-1,BP[2]as usize+VN-1]{
            f.image.truncate(end);assert_eq!(f.run(1).0,Err(EIO));assert_eq!(f.saved,witness);f.image=full.clone();
        }
        assert_eq!(f.run(3).0,Ok(true));assert_eq!(f.saved,witness);
    }
}
