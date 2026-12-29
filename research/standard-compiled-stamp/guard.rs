// SPDX-License-Identifier: GPL-2.0-only
// Compile exactly the old mirrored $Volume admission into raw spans.
// The mutable flag never touches the USA replacement array or trailers.
#[derive(Clone,Copy)]
struct GuardSpan { start:u16, len:u16 }
impl GuardSpan { const EMPTY:Self=Self{start:0,len:0}; }
pub struct RawGuardProof {
    usa:usize,flag:usize,count:usize,spans:[GuardSpan;5],
}
impl RawGuardProof {
    pub fn bind(seed:&[u8;GROUP],primary:&[u8;GROUP],mirror:&[u8;GROUP],
                w:&mut GuardWorkspace)->Result<Self>{
        check_guard_in(seed,primary,mirror,false,w)?;
        let flag=w.base.volume()?;let u=w.base.usa;
        require(u+6<=510&&flag>=u+6&&flag+2<=RECORD&&
            [510usize,1022].iter().all(|&x|flag+2<=x||flag>=x+2),Error::Unsupported)?;
        let mut p=Self{usa:3*RECORD+u,flag:3*RECORD+flag,count:0,spans:[GuardSpan::EMPTY;5]};
        let fixed=|i:usize| !([p.usa,p.flag,3*RECORD+510,3*RECORD+1022]
            .iter().any(|&a|(a..a+2).contains(&i)));
        let mut i=0;
        while i<GROUP {
            if !fixed(i){i+=1;continue}
            let start=i;i+=1;
            while i<GROUP&&fixed(i){i+=1}
            require(p.count<p.spans.len(),Error::Shape)?;
            p.spans[p.count]=GuardSpan{start:start as u16,len:(i-start)as u16};p.count+=1;
        }
        require(p.count>0&&p.spans[..p.count].iter().map(|s|s.len as usize).sum::<usize>()==GROUP-8,Error::Shape)?;
        p.check(seed,primary,mirror,false)?;
        Ok(p)
    }
    fn tag(&self,raw:&[u8;GROUP])->Result<u16>{
        let tag=u16le(raw,self.usa)?;
        require(tag!=0&&tag!=u16::MAX&&[3*RECORD+510,3*RECORD+1022]
            .iter().all(|&x|u16le(raw,x)==Ok(tag)),Error::Fixup)?;
        Ok(tag)
    }
    pub fn check(&self,seed:&[u8;GROUP],primary:&[u8;GROUP],mirror:&[u8;GROUP],dirty:bool)->Result<()>{
        require(primary==mirror,Error::Changed)?;
        self.tag(seed)?;self.tag(primary)?;
        require(u16le(seed,self.flag)?==0&&u16le(primary,self.flag)?==u16::from(dirty),Error::State)?;
        require(self.count>0&&self.count<=self.spans.len(),Error::Shape)?;
        for s in &self.spans[..self.count] {
            let at=s.start as usize;let n=s.len as usize;
            require(n>0&&at<=GROUP&&n<=GROUP-at,Error::Shape)?;
            require(seed[at..at+n]==primary[at..at+n],Error::Changed)?;
        }
        // Every immutable raw byte, including both replacement words,
        // is exact. All three raw tags were checked above. Thus decoded
        // equality outside the dirty word is exactly the old proof.
        Ok(())
    }
}
#[cfg(test)]
mod compiled_guard_tests{
    use super::*;
    fn seed(usa:usize,first:usize,vol:usize,tag:u16)->[u8;GROUP]{
        let mut g=[0xa5;GROUP];let r=&mut g[3*RECORD..];r.fill(0);
        r[..4].copy_from_slice(b"FILE");w16(r,4,usa as u16);w16(r,6,3);w16(r,16,1);
        w16(r,20,first as u16);w16(r,22,1);r[24..28].copy_from_slice(&((vol+48)as u32).to_le_bytes());
        r[28..32].copy_from_slice(&(RECORD as u32).to_le_bytes());r[44..48].copy_from_slice(&3u32.to_le_bytes());
        if vol>first {
            r[first..first+4].copy_from_slice(&0x60u32.to_le_bytes());
            r[first+4..first+8].copy_from_slice(&((vol-first)as u32).to_le_bytes());
        }
        r[vol..vol+4].copy_from_slice(&VOLUME_INFO.to_le_bytes());r[vol+4..vol+8].copy_from_slice(&40u32.to_le_bytes());
        r[vol+16..vol+20].copy_from_slice(&12u32.to_le_bytes());w16(r,vol+20,24);
        r[vol+32..vol+34].copy_from_slice(&[3,1]);r[vol+40..vol+44].copy_from_slice(&u32::MAX.to_le_bytes());
        w16(r,usa,tag);
        for(j,i)in[510usize,1022].into_iter().enumerate(){let v=u16le(r,i).unwrap();w16(r,usa+2+2*j,v);w16(r,i,tag);}
        g
    }
    #[test]
    fn exact_mirrored_guard_for_every_mutated_raw_byte(){
        let mut work=GuardWorkspace::EMPTY;
        for (u,f,v) in [(48,56,56),(96,112,464),(48,56,480),(48,56,936)]{
            let seed=seed(u,f,v,65534);
            let proof=RawGuardProof::bind(&seed,&seed,&seed,&mut work).unwrap();
            let dirty=next_guard(&seed,&seed,&seed,false).unwrap();
            assert_eq!(u16le(&dirty,3*RECORD+u).unwrap(),1);
            let clean=next_guard(&seed,&dirty,&dirty,true).unwrap();
            for (base,flag) in [(&seed,false),(&dirty,true),(&clean,false)]{
                assert!(proof.check(&seed,base,base,flag).is_ok());
                for i in 0..GROUP{
                    let mut changed=*base;changed[i]^=1;
                    let old=check_guard_in(&seed,&changed,&changed,flag,&mut work);
                    let new=proof.check(&seed,&changed,&changed,flag);
                    assert_eq!(old.is_ok(),new.is_ok(),"usa={u} vol={v} at={i}");
                    assert!(proof.check(&seed,base,&changed,flag).is_err());
                }
            }
        }
    }
}
