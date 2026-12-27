#[cfg(test)]
mod twin_normal {
    use super::*;
    use std::{boxed::Box, vec, vec::Vec};
    struct Flat { bytes:Vec<u8>, fences:u32 }
    impl Io for Flat {
        fn read(&mut self,off:u64,buf:&mut[u8])->Res<()>{let i=usize::try_from(off).map_err(|_|OVERFLOW)?;
            let n=buf.len();buf.copy_from_slice(self.bytes.get(i..i.checked_add(n).ok_or(OVERFLOW)?).ok_or(EINVAL)?);Ok(())}
        fn write(&mut self,off:u64,buf:&[u8])->Res<()>{let i=usize::try_from(off).map_err(|_|OVERFLOW)?;
            self.bytes.get_mut(i..i.checked_add(buf.len()).ok_or(OVERFLOW)?).ok_or(EINVAL)?.copy_from_slice(buf);Ok(())}
        fn flush(&mut self)->Res<()>{self.fences+=1;Ok(())}
    }
    const SPACE:usize=32*1024*1024;
    fn home(owner:usize,v:usize)->usize{(512+owner*128+v)*BLOCK}
    fn check(pipe:bool,group:bool){
        let d=Desc{base:12*1024*1024,volume_bytes:SPACE as u64,serial:713744,number:25,sequence:1};
        let mut io=Flat{bytes:vec![0;SPACE],fences:0};
        let mut expected=vec![0;2*128*BLOCK];let mut wb=[0u8;BLOCK];let mut cache=vec![0;CACHE];
        let mut j=Box::new(State::new());j.open_mode(&mut io,d,true,true,&mut wb).unwrap();j.pipeline_policy(pipe).unwrap();
        let initial=io.fences;let mut pos=0u32;
        for epoch in 1..=64usize{
            let owners=if group{2}else{1};let pages=1+(epoch*7)%9;
            // Deliberately repeats logical ranges in adjacent epochs and across both native owners.
            let v=if epoch%5<3{17}else{(epoch*11)%112};
            if !j.can_admit(owners,owners*pages).unwrap(){j.checkpoint_cached(&mut io,&cache,&mut wb,false).unwrap();}
            j.begin_draft(owners,owners*pages).unwrap();
            for oid in 0..owners{
                let plan=(v..v+pages).map(|p|home(oid,p)as u64).collect::<Vec<_>>();
                let data=(0..pages*BLOCK).map(|k|(epoch*31+oid*53+k*3+k/BLOCK)as u8).collect::<Vec<_>>();
                j.add_member(64+oid as u64,1,(v*BLOCK)as u64,data.len()as u64,&plan,&data,&mut cache).unwrap();
                let start=(128*oid+v)*BLOCK;expected[start..start+data.len()].copy_from_slice(&data);
            }
            j.commit_draft(&mut io,&mut wb,&cache).unwrap();
            let mut observed=[0u8;2*BLOCK];
            for oid in 0..owners{for vcn in [v,(v+127)%128,17,42]{
                let vcn=vcn.min(125);let start=(128*oid+vcn)*BLOCK+79;
                j.read_visible(&mut io,&cache,(home(oid,vcn)+79)as u64,&mut observed).unwrap();
                assert_eq!(&observed[..],&expected[start..start+2*BLOCK]);
            }}
            if epoch%13==0||epoch==64{
                j.checkpoint_cached(&mut io,&cache,&mut wb,false).unwrap();pos+=1;
                for oid in 0..owners{let i=home(oid,0); assert_eq!(&io.bytes[i..i+128*BLOCK],&expected[oid*128*BLOCK..(oid+1)*128*BLOCK]);}
                // Ordinary close/remount of the complete and clean record, no injected interrupts.
                let mut next=Box::new(State::new());next.open_mode(&mut io,d,false,true,&mut wb).unwrap();
                assert_eq!(next.count(),0);next.pipeline_policy(pipe).unwrap();j=next;
            }
        }
        assert_eq!(io.fences-initial,if pipe{128+2*pos}else{256});
    }
    #[test]fn separate_positive(){check(false,false)}
    #[test]fn pipe_visible_positive(){check(true,false)}
    #[test]fn pipe_multiowner_positive(){check(true,true)}
}
