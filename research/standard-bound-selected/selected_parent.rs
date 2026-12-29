// SPDX-License-Identifier: GPL-2.0-only
// Mount-only immutable comparison spans for a previously selected INDX.
// The logical proof is the same as compare_index; each sector trailer's
// logical bytes live in the USA replacement array, not at raw trailer.
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
struct RawCmp{start:u16,len:u16}
impl RawCmp{const EMPTY:Self=Self{start:0,len:0};}
pub struct IndexProof{node:usize,dup:usize,usa:usize,count:usize,spans:[RawCmp;32]}
impl IndexProof{
    pub fn bind(seed:&[u8;GROUP],node:usize,dup:usize)->Result<Self>{
        let v=View::indx(seed,node)?;
        let usa=v.usa.ok_or(Error::Shape)?;
        require(dup>=usa+18&&dup<=GROUP-56,Error::Shape)?;
        let mut p=Self{node,dup,usa,count:0,spans:[RawCmp::EMPTY;32]};
        // Inverse mapping from raw byte to its unique logical byte,
        // ignoring the tag and all 8 physical sector trailer tags.
        let immutable=|r:usize|{
            if r%512>=510||(usa..usa+2).contains(&r){return false}
            let logical=if (usa+2..usa+18).contains(&r){
                let j=r-(usa+2);510+512*(j/2)+(j%2)
            }else{r};
            !(dup..dup+56).contains(&logical)
        };
        let mut i=0;
        while i<GROUP{
            if !immutable(i){i+=1;continue}
            let start=i;i+=1;
            while i<GROUP&&immutable(i){i+=1;}
            require(p.count<p.spans.len(),Error::Shape)?;
            p.spans[p.count]=RawCmp{start:start as u16,len:(i-start)as u16};p.count+=1;
        }
        // Exactly GROUP - (two tag bytes + 16 physical trailer bytes)
        // - 56 mutable logical duplicate bytes.
        require(p.count>0&&p.spans[..p.count].iter().map(|x|x.len as usize).sum::<usize>()==GROUP-18-56,Error::Shape)?;
        Ok(p)
    }
    fn matches(&self,loc:&SelectedLocator)->bool{self.node==loc.node&&self.dup==loc.dup}
    fn equal(&self,seed:&[u8;GROUP],current:&[u8;GROUP])->Result<()>{
        let a=View::indx(seed,self.node)?;let b=View::indx(current,self.node)?;
        require(a.usa==Some(self.usa)&&b.usa==Some(self.usa)&&self.count>0&&self.count<=self.spans.len(),Error::Identity)?;
        for p in &self.spans[..self.count]{
            let at=p.start as usize;let n=p.len as usize;
            require(n>0&&at<=GROUP&&n<=GROUP-at,Error::Shape)?;
            require(seed[at..at+n]==current[at..at+n],Error::Changed)?;
        }
        Ok(())
    }
}
impl SelectedLocator{
    pub fn is_bound_to(&self,b:Binding)->bool{
        self.binding==b&&b.check().is_ok()&&self.pages>0&&self.pages<=MAX_NODES&&
        self.node<self.pages&&self.keys>0&&self.depth>1&&self.depth<=MAX_DEPTH&&
        self.ordinary_path().last()==Some(&self.node)
    }
}
/// Same exact selected predecessor/successor checks as next_local_in, but
/// the complete immutable root/tree and canonical-wire plan were already
/// bound at mount and never mutate under this restricted ordinary contract.
pub fn next_bound_pages(loc:&SelectedLocator,proof:&IndexProof,
    seed_target:&[u8;GROUP],current_target:&[u8;GROUP],
    seed_index:&[u8;GROUP],current_index:&[u8;GROUP],t:Times,
    w:&mut Workspace,out_target:&mut[u8;GROUP],out_index:&mut[u8;GROUP])->Result<()>{
    check_time(t)?;
    require(loc.is_bound_to(loc.binding)&&proof.matches(loc),Error::Identity)?;
    let target=locator_target(seed_target,current_target,loc,w)?;
    proof.equal(seed_index,current_index)?;
    let old=Block{lcn:loc.lcn,bytes:seed_index};let cur=Block{lcn:loc.lcn,bytes:current_index};
    let _=locator_entry(&old,loc,&target.name)?;
    let duplicate=locator_entry(&cur,loc,&target.name)?;
    if seed_target!=current_target||seed_index!=current_index{
        require(target.dup==target.canonical&&duplicate==target.canonical,Error::Changed)?;
    }
    let old_file_tag=w.target_cur.tag;
    let v=View::indx(current_index,loc.node)?;
    let old_indx_usa=v.usa.ok_or(Error::Shape)?;let old_indx_tag=u16le(current_index,old_indx_usa)?;
    let mut dup=target.canonical;
    w64(&mut dup,8,t.mtime);w64(&mut dup,16,t.ctime);
    w64(&mut w.target_cur.decoded,loc.si,t.mtime);
    w64(&mut w.target_cur.decoded,loc.si+8,t.ctime);
    w.target_cur.decoded[loc.fn_dup..loc.fn_dup+56].copy_from_slice(&dup);
    out_target.copy_from_slice(current_target);
    let at=(loc.binding.file as usize%4)*RECORD;
    w.target_cur.reseal_to(&mut out_target[at..at+RECORD],&mut w.target_seed)?;
    patch_indx_into(current_index,loc.node,loc.dup,&dup,out_index)?;
    let after=locator_target(seed_target,out_target,loc,w)?;
    require(after.times==t&&after.dup==dup&&after.canonical==dup&&w.target_cur.tag==next_tag(old_file_tag),Error::Changed)?;
    proof.equal(seed_index,out_index)?;
    let selected=Block{lcn:loc.lcn,bytes:out_index};let again=View::indx(out_index,loc.node)?;
    require(again.usa==Some(old_indx_usa)&&u16le(out_index,old_indx_usa)?==next_tag(old_indx_tag)&&
        locator_entry(&selected,loc,&after.name)?==dup,Error::Changed)
}
#[cfg(test)]
mod bound_index_tests{
    use super::*;
    fn raw(usa:usize,tag:u16)->[u8;GROUP]{
        let mut a=[0u8;GROUP];
        for(i,x)in a.iter_mut().enumerate(){*x=((i*37+13)%251)as u8;}
        a[..4].copy_from_slice(b"INDX");w16(&mut a,4,usa as u16);w16(&mut a,6,9);
        w64(&mut a,16,3);a[24..28].copy_from_slice(&((usa+18-24)as u32).to_le_bytes());
        w16(&mut a,usa,tag);
        for(j,i)in(510..GROUP).step_by(512).enumerate(){
            let val=u16le(&a,i).unwrap();w16(&mut a,usa+2+2*j,val);w16(&mut a,i,tag);
        }
        a
    }
    #[test]
    fn all_duplicate_offsets_several_fixup_shapes(){
        for usa in [40,48,96,256,492]{
            let seed=raw(usa,65534);
            for dup in usa+18..=GROUP-56 {
                let proof=IndexProof::bind(&seed,3,dup).unwrap();
                let mut after=[0;GROUP];
                patch_indx_into(&seed,3,dup,&[0x5a;56],&mut after).unwrap();
                assert_eq!(u16le(&after,usa).unwrap(),1);
                assert!(proof.equal(&seed,&after).is_ok());
                assert_eq!(proof.equal(&seed,&after),compare_index(&Block{lcn:5,bytes:&seed},&Block{lcn:5,bytes:&after},3,dup));
                // Mutate a nonmechanical immutable byte outside the header.
                let pick=proof.spans[..proof.count].iter().rev().map(|p|p.start as usize+p.len as usize-1)
                    .find(|&x|x>=40).unwrap();
                after[pick]^=1;
                assert_eq!(proof.equal(&seed,&after),Err(Error::Changed));
            }
        }
    }
    #[test]
    fn every_raw_byte_matches_logical_oracle(){
        for(usa,dup)in [(40,58),(48,500),(48,510),(96,1000),(492,512),(48,4040)]{
            let seed=raw(usa,37);let proof=IndexProof::bind(&seed,3,dup).unwrap();
            for i in 0..GROUP{
                let mut changed=seed;changed[i]^=1;
                let old=compare_index(&Block{lcn:5,bytes:&seed},&Block{lcn:5,bytes:&changed},3,dup);
                let bound=proof.equal(&seed,&changed);
                assert_eq!(bound.is_ok(),old.is_ok(),"usa={usa} dup={dup} byte={i}");
            }
        }
    }
}
