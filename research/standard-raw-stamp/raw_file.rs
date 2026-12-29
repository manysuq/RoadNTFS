// SPDX-License-Identifier: GPL-2.0-only
// Mount-bound FILE stamp authority. It is intentionally distinct from the
// existing bound producer: no per-epoch attribute walk or decoded FILE
// workspace. The complete mount-time attribute/identity proof and exact
// raw immutable comparison jointly establish the same current shape.
struct FileSpans{usa:usize,si:usize,dup:usize,n:usize,range:[RawCmp;16]}
impl FileSpans{
    fn bind(usa:usize,first:usize,used:usize,si:usize,dup:usize)->Result<Self>{
        require(usa>=48&&usa%2==0&&usa+6<=first&&usa+6<=510&&
            first<=used&&used<=RECORD&&si>=first&&si<=used&&16<=used-si&&
            dup>=first&&dup<=used&&56<=used-dup&&
            (si+16<=dup||dup+56<=si)&&
            [510usize,1022].iter().all(|&x|si+16<=x||si>=x+2),Error::Shape)?;
        let mut p=Self{usa,si,dup,n:0,range:[RawCmp::EMPTY;16]};
        let immutable=|r:usize|{
            if r%512>=510||(usa..usa+2).contains(&r){return false}
            let logical=if (usa+2..usa+6).contains(&r){
                let j=r-(usa+2);510+512*(j/2)+(j%2)
            }else{r};
            !(si..si+16).contains(&logical)&&!(dup..dup+56).contains(&logical)
        };
        let mut i=0;
        while i<RECORD{
            if !immutable(i){i+=1;continue}
            let start=i;i+=1;
            while i<RECORD&&immutable(i){i+=1;}
            require(p.n<p.range.len(),Error::Shape)?;
            p.range[p.n]=RawCmp{start:start as u16,len:(i-start)as u16};p.n+=1;
        }
        require(p.n>0&&p.range[..p.n].iter().map(|x|x.len as usize).sum::<usize>()==RECORD-6-16-56,Error::Shape)?;
        Ok(p)
    }
    fn tag(&self,raw:&[u8])->Result<u16>{
        require(raw.len()==RECORD&&&raw[..4]==b"FILE"&&
            u16le(raw,4)?as usize==self.usa&&u16le(raw,6)?==3,Error::Shape)?;
        let tag=u16le(raw,self.usa)?;
        require(tag!=0&&tag!=u16::MAX&&[510usize,1022].iter().all(|&x|u16le(raw,x)==Ok(tag)),Error::Fixup)?;
        Ok(tag)
    }
    fn equal(&self,seed:&[u8],cur:&[u8])->Result<u16>{
        self.tag(seed)?;
        let tag=self.tag(cur)?;
        require(self.n>0&&self.n<=self.range.len(),Error::Shape)?;
        for p in &self.range[..self.n]{
            let at=p.start as usize;let n=p.len as usize;
            require(n>0&&at<=RECORD&&n<=RECORD-at,Error::Shape)?;
            require(seed[at..at+n]==cur[at..at+n],Error::Changed)?;
        }
        Ok(tag)
    }
    fn duplicate(&self,raw:&[u8])->Result<[u8;56]>{
        let mut b=[0;56];
        require(raw.len()==RECORD&&self.dup<=RECORD-56,Error::Shape)?;
        for(j,v)in b.iter_mut().enumerate(){
            let i=self.dup+j;
            let at=if i%512>=510{self.usa+2+2*(i/512)+(i%512-510)}else{i};
            *v=*raw.get(at).ok_or(Error::Shape)?;
        }
        Ok(b)
    }
    fn times(&self,raw:&[u8])->Result<Times>{
        // FILE::si proved these two fields never cross a sector trailer.
        let t=Times{mtime:u64le(raw,self.si)?,ctime:u64le(raw,self.si+8)?};
        check_time(t)?;Ok(t)
    }
    fn patch(&self,cur:&[u8],t:Times,dup:&[u8;56],out:&mut[u8])->Result<()>{
        require(out.len()==RECORD,Error::Shape)?;
        let tag=self.tag(cur)?;let next=next_tag(tag);
        out.copy_from_slice(cur);
        // Restore logical words before updating the selected bytes. FN
        // duplicate can cross a USA trailer even though SI cannot.
        for(j,i)in[510usize,1022].into_iter().enumerate(){
            w16(out,i,u16le(cur,self.usa+2+2*j)?);
        }
        w64(out,self.si,t.mtime);w64(out,self.si+8,t.ctime);
        out[self.dup..self.dup+56].copy_from_slice(dup);
        w16(out,self.usa,next);
        for(j,i)in[510usize,1022].into_iter().enumerate(){
            let val=u16le(out,i)?;
            w16(out,self.usa+2+2*j,val);w16(out,i,next);
        }
        require(self.tag(out)?==next&&self.times(out)?==t&&self.duplicate(out)?==*dup,Error::Changed)
    }
}
/// No media/folio references. Only a fully validated mount-owned locator,
/// exact slot and FILE mask, and immutable canonical/name components.
pub struct RawFileProof{binding:Binding,slot:usize,spans:FileSpans,name:Name,canonical:[u8;56]}
impl RawFileProof{
    pub fn bind(seed:&[u8;GROUP],cur:&[u8;GROUP],loc:&SelectedLocator,w:&mut Workspace)->Result<Self>{
        require(loc.is_bound_to(loc.binding),Error::Identity)?;
        let now=locator_target(seed,cur,loc,w)?;
        let slot=(loc.binding.file as usize%4)*RECORD;
        let f=&w.target_seed;
        let spans=FileSpans::bind(f.usa,f.first,f.used,loc.si,loc.fn_dup)?;
        spans.equal(&seed[slot..slot+RECORD],&cur[slot..slot+RECORD])?;
        Ok(Self{binding:loc.binding,slot,spans,name:now.name,canonical:now.canonical})
    }
    fn check(&self,seed:&[u8;GROUP],cur:&[u8;GROUP],loc:&SelectedLocator)->Result<(u16,Times,[u8;56],[u8;56])>{
        require(self.binding==loc.binding&&loc.is_bound_to(self.binding)&&
            self.slot==(loc.binding.file as usize%4)*RECORD&&self.spans.si==loc.si&&self.spans.dup==loc.fn_dup,Error::Identity)?;
        let at=self.slot;
        // Exact complete bystander FILE records as in file_group_into.
        require(seed[..at]==cur[..at]&&seed[at+RECORD..]==cur[at+RECORD..],Error::Changed)?;
        let raw=&cur[at..at+RECORD];
        let tag=self.spans.equal(&seed[at..at+RECORD],raw)?;
        let times=self.spans.times(raw)?;
        let actual=self.spans.duplicate(raw)?;
        let mut canonical=self.canonical;
        w64(&mut canonical,8,times.mtime);w64(&mut canonical,16,times.ctime);
        Ok((tag,times,actual,canonical))
    }
}
pub fn next_raw_bound_pages(loc:&SelectedLocator,proof:&IndexProof,file:&RawFileProof,
    seed_target:&[u8;GROUP],current_target:&[u8;GROUP],
    seed_index:&[u8;GROUP],current_index:&[u8;GROUP],t:Times,
    out_target:&mut[u8;GROUP],out_index:&mut[u8;GROUP])->Result<()>{
    check_time(t)?;
    require(proof.matches(loc),Error::Identity)?;
    let(old_tag,_,actual,mut canonical)=file.check(seed_target,current_target,loc)?;
    proof.equal(seed_index,current_index)?;
    let old=Block{lcn:loc.lcn,bytes:seed_index};let cur=Block{lcn:loc.lcn,bytes:current_index};
    let _=locator_entry(&old,loc,&file.name)?;
    let duplicate=locator_entry(&cur,loc,&file.name)?;
    if seed_target!=current_target||seed_index!=current_index{
        require(actual==canonical&&duplicate==canonical,Error::Changed)?;
    }
    let old_indx_usa=View::indx(current_index,loc.node)?.usa.ok_or(Error::Shape)?;
    let old_indx_tag=u16le(current_index,old_indx_usa)?;
    w64(&mut canonical,8,t.mtime);w64(&mut canonical,16,t.ctime);
    out_target.copy_from_slice(current_target);
    let at=file.slot;
    file.spans.patch(&current_target[at..at+RECORD],t,&canonical,&mut out_target[at..at+RECORD])?;
    patch_indx_into(current_index,loc.node,loc.dup,&canonical,out_index)?;
    let(tag,after,dup,expected)=file.check(seed_target,out_target,loc)?;
    require(tag==next_tag(old_tag)&&after==t&&dup==canonical&&expected==canonical,Error::Changed)?;
    proof.equal(seed_index,out_index)?;
    let selected=Block{lcn:loc.lcn,bytes:out_index};let view=View::indx(out_index,loc.node)?;
    require(view.usa==Some(old_indx_usa)&&u16le(out_index,old_indx_usa)?==next_tag(old_indx_tag)&&
        locator_entry(&selected,loc,&file.name)?==canonical,Error::Changed)
}
#[cfg(test)]
mod raw_file_tests{
    use super::*;
    fn raw(usa:usize,tag:u16)->[u8;RECORD]{
        let mut a=[0u8;RECORD];
        for(i,x)in a.iter_mut().enumerate(){*x=((i*41+19)%251)as u8;}
        a[..4].copy_from_slice(b"FILE");w16(&mut a,4,usa as u16);w16(&mut a,6,3);
        w16(&mut a,16,1);w16(&mut a,20,(usa+13&!7)as u16);w16(&mut a,22,1);
        a[24..28].copy_from_slice(&(RECORD as u32).to_le_bytes());
        a[28..32].copy_from_slice(&(RECORD as u32).to_le_bytes());w64(&mut a,32,0);
        a[44..48].copy_from_slice(&20u32.to_le_bytes());w16(&mut a,usa,tag);
        for(j,i)in[510usize,1022].into_iter().enumerate(){let v=u16le(&a,i).unwrap();w16(&mut a,usa+2+2*j,v);w16(&mut a,i,tag);}
        a
    }
    fn compare(seed:&[u8],cur:&[u8],si:usize,dup:usize)->Result<()>{
        let a=File::parse(seed)?;let b=File::parse(cur)?;
        file_eq(&a,&b,&[(si,16),(dup,56)])
    }
    #[test]
    fn raw_file_every_byte_equivalent(){
        for(usa,si,dup)in[(48,88,160),(48,88,500),(48,88,510),(96,140,505),(48,88,968)]{
            let seed=raw(usa,71);
            let f=File::parse(&seed).unwrap();
            let proof=FileSpans::bind(usa,f.first,f.used,si,dup).unwrap();
            for i in 0..RECORD{
                let mut changed=seed;changed[i]^=1;
                assert_eq!(proof.equal(&seed,&changed).is_ok(),compare(&seed,&changed,si,dup).is_ok(),"usa={usa},si={si},dup={dup},i={i}");
            }
        }
    }
    #[test]
    fn raw_file_patch_matches_decoded_reseal(){
        for(usa,si,dup)in[(48,88,160),(48,88,500),(48,88,510),(96,140,505),(48,88,968)]{
            let seed=raw(usa,65534);let mut f=File::parse(&seed).unwrap();
            let proof=FileSpans::bind(usa,f.first,f.used,si,dup).unwrap();
            let t=Times{mtime:123,ctime:456};let duplicate=[0x71;56];let mut actual=[0;RECORD];
            proof.patch(&seed,t,&duplicate,&mut actual).unwrap();
            w64(&mut f.decoded,si,t.mtime);w64(&mut f.decoded,si+8,t.ctime);
            f.decoded[dup..dup+56].copy_from_slice(&duplicate);
            let want=f.reseal().unwrap();assert_eq!(actual,want);
            assert_eq!(proof.equal(&seed,&actual).unwrap(),1);
        }
    }
}
