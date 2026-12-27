// SPDX-License-Identifier: GPL-2.0-only
// V4 bounded pilot; only two live native owners at once. All actual read/write
// calls come from the normal driver with the mount writer lock held.
const NIL_CLOCK:ContentClock=ContentClock{owner:0,seq:0,rank:0,ticks:0};
#[derive(Clone,Copy)]
struct ClockSlot {plan:GroupPlan,prior:[[u8;BLOCK];2],post:[u8;2*BLOCK]}
const NO_PLAN:GroupPlan=GroupPlan{owners:[NIL_CLOCK;2],n:0,homes:[0;2],groups:0};
const NO_TIME:ClockSlot=ClockSlot{plan:NO_PLAN,prior:[[0;BLOCK];2],post:[0;2*BLOCK]};
impl ClockSlot{
 fn native_home(&self,io:&mut impl Io,temp:&mut[u8;BLOCK])->Res<()>{
    if self.plan.groups==0||self.plan.groups>2{return Err(EUCLEAN);}
    for (i,&addr) in self.plan.homes[..self.plan.groups].iter().enumerate(){
       io.read(addr,temp)?;
       if *temp!=self.prior[i]{return Err(EUCLEAN);}
    }
    for (i,&addr) in self.plan.homes[..self.plan.groups].iter().enumerate(){
       io.write(addr,&self.post[i*BLOCK..(i+1)*BLOCK])?;
    }
    Ok(())
 }
}
impl State{
 pub(crate) fn stage_si(&mut self,v:&super::Volume,io:&mut impl Io,raw:&[ContentClock])->Res<()>{
    // Resolve the effective per-inode last operation independently; a
    // Worker's stale page cannot roll the timestamp backwards in *rank*.
    let mut picked=[NIL_CLOCK;2];let mut n=0;
    for s in raw{
       if s.owner<16||s.rank==0||s.seq==0||s.ticks>i64::MAX as u64{return Err(EINVAL);}
       let idx=if let Some(i)=picked[..n].iter().position(|p|p.owner==s.owner){i}else{if n==2{return Err(EINVAL);}n+=1;n-1};
       if picked[idx].rank!=0 && (picked[idx].seq!=s.seq||(picked[idx].rank==s.rank&&picked[idx].ticks!=s.ticks)){return Err(EUCLEAN);}
       if picked[idx].rank<s.rank{picked[idx]=*s;}
    }
    for s in &mut picked[..n]{
       if let Some(p)=self.si_seen.iter().find(|p|p.owner==s.owner){
          if p.seq!=s.seq || (p.rank==s.rank&&p.ticks!=s.ticks){return Err(EUCLEAN);}
          if p.rank>s.rank{*s=*p;}
       }
    }
    let fresh=picked[..n].iter().filter(|s|!self.si_seen.iter().any(|p|p.owner==s.owner)).count();
    if fresh>self.si_seen.iter().filter(|s|s.owner==0).count(){return Err(EOPNOTSUPP);}
    let active=self.sel.slot()?;let selected=self.sel.active();let next=1-active;let ctrl=self.desc.number;
    let (a,b)=self.si.split_at_mut(1);
    let (prev,stage)=if next==1{(&a[0],&mut b[0])}else{(&b[0],&mut a[0])};
    let mut slot=0;
    let got=co_time_stage(v,ctrl,&picked[..n],|addr,buf|{
       if selected&&prev.plan.homes[..prev.plan.groups].contains(&addr){
          let i=prev.plan.homes[..prev.plan.groups].iter().position(|&x|x==addr).ok_or(EUCLEAN)?;
          buf.copy_from_slice(&prev.post[i*BLOCK..(i+1)*BLOCK]);
       }else{io.read(addr,buf)?;}
       stage.prior.get_mut(slot).ok_or(EUCLEAN)?.copy_from_slice(buf);slot+=1;Ok(())
    },&mut stage.post)?;
    if got.groups!=slot{return Err(EUCLEAN);}stage.plan=got;Ok(())
 }
}
