// SPDX-License-Identifier: GPL-2.0-only
//! Bounded exact cold capture transport plan. No validation certificate.
pub(crate) const PAGE:usize=4096;
const REC:usize=1024;
const MAX_GROUPS:usize=32;
const MAX_RAW:usize=4096*REC;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct Wave { pub disk:u64, pub logical:usize, pub len:usize, pub groups:usize }

pub(crate) struct Plan { total:usize, volume:u64, next:usize, pending:Option<Wave> }
impl Plan {
    pub(crate) fn new(total:usize,volume:u64)->Result<Self,()> {
        if total==0||total>MAX_RAW||total%REC!=0||volume<PAGE as u64||volume%512!=0{return Err(());}
        Ok(Self{total,volume,next:0,pending:None})
    }
    // Each group was independently resolved by the original census_group,
    // including explicit protected sources and the exact final partial tail.
    // Logical coverage can never skip or overlap. Physical discontinuity
    // terminates a wave; no monotonic-physical assumption beyond one wave.
    pub(crate) fn offer(&mut self,logical:usize,disk:u64,len:usize,protected:bool)->Result<Option<Wave>,()> {
        if logical!=self.next||logical%PAGE!=0||logical>=self.total||
           len!=(self.total-logical).min(PAGE)||disk==0||disk%(PAGE as u64)!=0||
           disk.checked_add(PAGE as u64).ok_or(())?>self.volume{return Err(());}
        self.next=logical.checked_add(len).ok_or(())?;
        if protected{return Ok(self.pending.take());}
        let mut next=Wave{disk,logical,len,groups:1};
        if let Some(p)=self.pending{
            if p.groups<MAX_GROUPS&&p.len%PAGE==0&&
               p.logical.checked_add(p.len)==Some(logical)&&
               p.disk.checked_add(p.len as u64)==Some(disk){
                next=Wave{disk:p.disk,logical:p.logical,len:p.len.checked_add(len).ok_or(())?,
                    groups:p.groups.checked_add(1).ok_or(())?};
                self.pending=Some(next);return Ok(None);
            }
        }
        Ok(self.pending.replace(next))
    }
    pub(crate) fn finish(self)->Result<Option<Wave>,()> {
        if self.next!=self.total{return Err(());}
        Ok(self.pending)
    }
}

#[cfg(test)]
mod tests{
    use super::*;
    fn run(total:usize,physical:&[u64],protected:&[usize])->Vec<Wave>{
        let mut p=Plan::new(total,1<<28).unwrap();let mut out=Vec::new();
        for(i,disk)in physical.iter().copied().enumerate(){
            let at=i*PAGE;let len=(total-at).min(PAGE);
            if let Some(w)=p.offer(at,disk,len,protected.contains(&i)).unwrap(){out.push(w);}
        }
        if let Some(w)=p.finish().unwrap(){out.push(w);}
        out
    }
    #[test]fn full_and_partial_waves(){
        let phys:Vec<_>=(1..=68).map(|p|p*PAGE as u64).collect();
        let got=run(67*PAGE+REC,&phys,&[]);
        assert_eq!(got.iter().map(|w|w.groups).collect::<Vec<_>>(),[32,32,4]);
        assert_eq!(got[2].len,3*PAGE+REC);
        assert_eq!(got[2].logical,64*PAGE);
    }
    #[test]fn protected_and_fragments(){
        let b=PAGE as u64;
        let got=run(7*PAGE+2*REC,&[b,2*b,3*b,30*b,31*b,8*b,9*b,10*b],&[1,6]);
        assert_eq!(got,[
            Wave{disk:b,logical:0,len:PAGE,groups:1},
            Wave{disk:3*b,logical:2*PAGE,len:PAGE,groups:1},
            Wave{disk:30*b,logical:3*PAGE,len:2*PAGE,groups:2},
            Wave{disk:8*b,logical:5*PAGE,len:PAGE,groups:1},
            Wave{disk:10*b,logical:7*PAGE,len:2*REC,groups:1}]);
    }
    #[test]fn exact_source_bytes(){
        for n in 1..129{
            let total=n*REC;let groups=total.div_ceil(PAGE);
            let phys:Vec<_>=(0..groups).map(|i|((i*13)%251+1)as u64*PAGE as u64).collect();
            let protected:Vec<_>=(0..groups).filter(|i|i%5==1).collect();
            let plan=run(total,&phys,&protected);let mut scalar=vec![0;total];let mut wave=vec![0;total];
            let data=|off:u64| (off.wrapping_mul(31).wrapping_add(off>>11))as u8;
            for i in 0..total{let p=i/PAGE;scalar[i]=if protected.contains(&p){0x55}else{data(phys[p]+(i%PAGE)as u64)};}
            for &p in &protected{let start=p*PAGE;let end=(start+PAGE).min(total);wave[start..end].fill(0x55);}
            for w in plan{assert!(w.groups<=32);for j in 0..w.len{wave[w.logical+j]=data(w.disk+j as u64);}}
            assert_eq!(scalar,wave);
        }
    }
    #[test]fn rejects_bad_coverage_and_bounds(){
        for (total,volume) in [(0,1<<20),(1,1<<20),(MAX_RAW+REC,1<<20),(REC,0),(REC,5000)]{assert!(Plan::new(total,volume).is_err());}
        let b=PAGE as u64;let mut p=Plan::new(PAGE+REC,8*b).unwrap();
        for (logical,disk,len)in [(1,b,PAGE),(PAGE,b,PAGE),(0,0,PAGE),(0,b+1,PAGE),(0,8*b,PAGE),(0,u64::MAX&!(b-1),PAGE),(0,b,REC)]{
            assert!(p.offer(logical,disk,len,false).is_err());
        }
        assert!(p.offer(0,b,PAGE,false).unwrap().is_none());
        assert!(p.offer(0,b,PAGE,false).is_err());
        assert!(p.offer(PAGE,2*b,PAGE,false).is_err());
        assert!(p.finish().is_err());
        let mut p=Plan::new(REC,8*b).unwrap();
        assert_eq!(p.offer(0,b,REC,true).unwrap(),None);assert_eq!(p.finish().unwrap(),None);
        // mkntfs may exclude the final 512-byte backup boot sector from
        // geometry. Require sector alignment, not an entire final cluster;
        // every accepted read STILL fits a whole page inside that limit.
        let mut p=Plan::new(REC,8*b-512).unwrap();
        assert!(p.offer(0,7*b,REC,false).is_err());
        assert!(p.offer(0,6*b,REC,false).unwrap().is_none());
        assert_eq!(p.finish().unwrap().unwrap().disk,6*b);
    }
}
