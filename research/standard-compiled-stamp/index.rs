// SPDX-License-Identifier: GPL-2.0-only
// Compiled physical spans of the one 56-byte logical I30 duplicate.
// Unlike parsing the entry for every stamp, its complete immutable
// identity is checked by the existing IndexProof at every epoch.
#[derive(Clone,Copy)]
struct DupSpan{raw:u16,logical:u8,len:u8}
impl DupSpan{const EMPTY:Self=Self{raw:0,logical:0,len:0};}
pub struct IndexTape{node:usize,dup:usize,usa:usize,count:usize,spans:[DupSpan;3]}
impl IndexTape{
    fn bind(p:&IndexProof)->Result<Self>{
        require(p.usa>=40&&p.usa+18<=510&&p.dup>=p.usa+18&&p.dup<=GROUP-56,Error::Shape)?;
        let mut s=Self{node:p.node,dup:p.dup,usa:p.usa,count:0,spans:[DupSpan::EMPTY;3]};
        let map=|j:usize|{let i=s.dup+j;if i%512>=510{s.usa+2+2*(i/512)+(i%512-510)}else{i}};
        let mut j=0;
        while j<56 {
            let start=j;let raw=map(j);j+=1;
            while j<56&&map(j)==raw+j-start{j+=1}
            require(s.count<s.spans.len(),Error::Shape)?;
            s.spans[s.count]=DupSpan{raw:raw as u16,logical:start as u8,len:(j-start)as u8};s.count+=1;
        }
        require(s.count>0&&s.spans[..s.count].iter().map(|x|x.len as usize).sum::<usize>()==56,Error::Shape)?;
        // Independent complement check: each writable raw byte must
        // be exactly outside the immutable span mask and tag positions.
        for x in &s.spans[..s.count]{
            let a=x.raw as usize;let end=a+x.len as usize;
            require(end<=GROUP&&(end<=s.usa||a>=s.usa+2)&&
                (a..end).all(|i|i%512<510)&&p.spans[..p.count].iter().all(|r|
                    end<=r.start as usize||a>=r.start as usize+r.len as usize),Error::Shape)?;
        }
        Ok(s)
    }
    fn matches(&self,p:&IndexProof)->bool{self.node==p.node&&self.dup==p.dup&&self.usa==p.usa}
    fn read(&self,raw:&[u8;GROUP])->Result<[u8;56]>{
        let mut out=[0;56];
        require(self.count>0&&self.count<=self.spans.len(),Error::Shape)?;
        for x in &self.spans[..self.count]{
            let a=x.raw as usize;let j=x.logical as usize;let n=x.len as usize;
            require(n>0&&a<=GROUP&&n<=GROUP-a&&j<=56&&n<=56-j,Error::Shape)?;
            out[j..j+n].copy_from_slice(&raw[a..a+n]);
        }
        Ok(out)
    }
    fn patch(&self,cur:&[u8;GROUP],dup:&[u8;56],out:&mut[u8;GROUP])->Result<u16>{
        let tag=u16le(cur,self.usa)?;
        require(tag!=0&&tag!=u16::MAX&&self.count>0&&self.count<=self.spans.len(),Error::Fixup)?;
        let next=next_tag(tag);out.copy_from_slice(cur);
        for x in &self.spans[..self.count]{
            let a=x.raw as usize;let j=x.logical as usize;let n=x.len as usize;
            require(n>0&&a<=GROUP&&n<=GROUP-a&&j<=56&&n<=56-j,Error::Shape)?;
            out[a..a+n].copy_from_slice(&dup[j..j+n]);
        }
        w16(out,self.usa,next);
        for i in (510..GROUP).step_by(512){w16(out,i,next);}
        require(self.read(out)?==*dup,Error::Changed)?;
        Ok(next)
    }
}
pub fn bind_index_tape(loc:&SelectedLocator,p:&IndexProof,file:&RawFileProof,
    seed:&[u8;GROUP],cur:&[u8;GROUP])->Result<IndexTape>{
    require(p.matches(loc)&&file.binding==loc.binding,Error::Identity)?;
    p.equal(seed,cur)?;
    let t=IndexTape::bind(p)?;
    // The full old selected entry parse is invoked at bind. Key shape,
    // boundaries/name/references and their restored USA bytes are
    // outside the only mutable field; equality below preserves them.
    for raw in [seed,cur]{
        require(t.read(raw)?==locator_entry(&Block{lcn:loc.lcn,bytes:raw},loc,&file.name)?,Error::Changed)?;
    }
    Ok(t)
}
pub fn next_compiled_pages(loc:&SelectedLocator,p:&IndexProof,file:&RawFileProof,tape:&IndexTape,
    seed_target:&[u8;GROUP],cur_target:&[u8;GROUP],
    seed_index:&[u8;GROUP],cur_index:&[u8;GROUP],t:Times,
    out_target:&mut[u8;GROUP],out_index:&mut[u8;GROUP])->Result<()>{
    check_time(t)?;
    require(p.matches(loc)&&tape.matches(p),Error::Identity)?;
    let(old_tag,_,actual,mut canonical)=file.check(seed_target,cur_target,loc)?;
    p.equal(seed_index,cur_index)?;
    let dup=tape.read(cur_index)?;
    if seed_target!=cur_target||seed_index!=cur_index{
        require(actual==canonical&&dup==canonical,Error::Changed)?;
    }
    w64(&mut canonical,8,t.mtime);w64(&mut canonical,16,t.ctime);
    out_target.copy_from_slice(cur_target);
    let at=file.slot;
    file.spans.patch(&cur_target[at..at+RECORD],t,&canonical,&mut out_target[at..at+RECORD])?;
    let tag=tape.patch(cur_index,&canonical,out_index)?;
    let(ftag,after,dup,expected)=file.check(seed_target,out_target,loc)?;
    require(ftag==next_tag(old_tag)&&after==t&&dup==canonical&&expected==canonical,Error::Changed)?;
    p.equal(seed_index,out_index)?;
    require(u16le(out_index,tape.usa)?==tag&&tag==next_tag(u16le(cur_index,tape.usa)?)&&
        tape.read(out_index)?==canonical,Error::Changed)
}
#[cfg(test)]
mod compiled_index_tests{
    use super::*;
    fn raw(usa:usize,tag:u16)->[u8;GROUP]{
        let mut a=[0u8;GROUP];
        for(i,x)in a.iter_mut().enumerate(){*x=((i*43+11)%251)as u8;}
        a[..4].copy_from_slice(b"INDX");w16(&mut a,4,usa as u16);w16(&mut a,6,9);
        w64(&mut a,16,3);a[24..28].copy_from_slice(&((usa+18-24)as u32).to_le_bytes());
        w16(&mut a,usa,tag);
        for(j,i)in(510..GROUP).step_by(512).enumerate(){
            let val=u16le(&a,i).unwrap();w16(&mut a,usa+2+2*j,val);w16(&mut a,i,tag);
        }
        a
    }
    #[test]
    fn compiled_index_every_offset_exact_reseal(){
        let mut data=[0;56];for(i,x)in data.iter_mut().enumerate(){*x=(i*17+2)as u8;}
        for usa in [40,48,96,256,492]{
            let seed=raw(usa,65534);
            for dup in usa+18..=GROUP-56{
                let p=IndexProof::bind(&seed,3,dup).unwrap();
                let t=IndexTape::bind(&p).unwrap();
                assert_eq!(t.read(&seed).unwrap(),View::indx(&seed,3).unwrap().array::<56>(dup).unwrap());
                let mut out=[0;GROUP];let mut old=[0;GROUP];
                assert_eq!(t.patch(&seed,&data,&mut out).unwrap(),1);
                patch_indx_into(&seed,3,dup,&data,&mut old).unwrap();
                assert_eq!(out,old);
                p.equal(&seed,&out).unwrap();
            }
        }
    }
}
