// SPDX-License-Identifier: GPL-2.0-only
// Emit only synthetic fixture bytes + model outcomes to independent oracle.
use native_si_restart_model::*;
use std::io::{BufWriter,Write};
fn hex(out:&mut impl Write,label:&str,g:&Group){
    write!(out,"{label} ").unwrap();for b in g {write!(out,"{b:02x}").unwrap();}writeln!(out).unwrap();
}
fn result(p:&Plan,d:&Durable)->char{
    match restart(p,d){
        Ok(x)=>match x.kind{
            RecoveryKind::Old=>{assert_eq!(&x.exact,p.before());'O'}
            RecoveryKind::Redo=>{assert_eq!(&x.exact,p.after());'N'}
            RecoveryKind::Already=>{assert_eq!(&x.exact,p.after());'A'}
        },
        Err(_)=>'R',
    }
}
const GOOD:Checked=Checked{completion:true,fence:true,errseq:true};
fn decided(p:&Plan)->Durable{Durable{log:*p.intent(),decision:Some(p.decision()),home:*p.before()}}
fn phase(s:Phase)->u8{match s{
    Phase::Prepared=>0,Phase::IntentStable=>1,Phase::DecisionStable=>2,
    Phase::HomeStable=>3,Phase::Acked=>4,Phase::Poisoned=>5}}
fn main(){
    let p=Plan::new(&fixture()).unwrap();
    let mut out=BufWriter::new(std::io::stdout().lock());
    hex(&mut out,"OLD",p.before());hex(&mut out,"NEW",p.after());hex(&mut out,"INTENT",p.intent());
    for m in 0..=255u8{
        let mut d=Durable::initial(&p);d.log=mix(&d.log,p.intent(),m);
        writeln!(out,"L {m} {}",result(&p,&d)).unwrap();
        // An early abstract decision without complete stable intent violates
        // the needed dependency; never pretend this is a native marker.
        d.decision=Some(p.decision());
        writeln!(out,"V {m} {}",result(&p,&d)).unwrap();
        d=decided(&p);d.home=mix(p.before(),p.after(),m);
        writeln!(out,"H {m} {}",result(&p,&d)).unwrap();
        d.decision=None;
        writeln!(out,"U {m} {}",result(&p,&d)).unwrap();
        d.decision=Some(p.decision());
        for r in 0..=255u8{
            let mut interrupted=d.clone();interrupted.home=mix(&d.home,p.after(),r);
            writeln!(out,"I {m} {r} {}",result(&p,&interrupted)).unwrap();
        }
    }
    for i in 0..4096{
        let mut d=decided(&p);d.log[i]^=1;
        writeln!(out,"C L {i} {}",result(&p,&d)).unwrap();
        d=decided(&p);d.home[i]^=1;
        writeln!(out,"C O {i} {}",result(&p,&d)).unwrap();
        d.home=*p.after();d.home[i]^=1;
        writeln!(out,"C N {i} {}",result(&p,&d)).unwrap();
    }
    // Complete actual persistence despite a failed return is deliberate:
    // ACK must reflect checks, restart must observe bytes independently.
    for stage in 0..3{
        for mask in 0..8{
            let mut d=Durable::initial(&p);
            let mut t=Runtime::new(&p,&d.home,true).unwrap();
            let c=Checked{completion:mask&1!=0,fence:mask&2!=0,errseq:mask&4!=0};
            d.log=*p.intent();
            if stage>0{t.observe(&p,&d,GOOD).unwrap();d.decision=Some(p.decision());}
            if stage>1{t.observe(&p,&d,GOOD).unwrap();assert!(t.may_write_home());d.home=*p.after();}
            let ok=t.observe(&p,&d,c).is_ok();
            let allowed=t.may_write_home();
            let ack=if stage==2||!ok{t.acknowledge()}else{false};
            writeln!(out,"F {stage} {mask} {} {} {} {} {}",u8::from(ok),phase(t.phase()),
                u8::from(allowed),u8::from(ack),result(&p,&d)).unwrap();
        }
    }
    out.flush().unwrap();
}
