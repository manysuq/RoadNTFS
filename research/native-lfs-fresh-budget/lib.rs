// SPDX-License-Identifier: GPL-2.0-only
//! Hypothetical sealed-page admission envelope, not a native writer.
//! No page bytes, storage calls, mutation, transaction state, or durable
//! authority. The opaque sizes must eventually be bounded by a separately
//! verified native protocol. No existing publication gate is relaxed.
#![no_std]

use native_lfs_placement::{EndPolicy,Error as PlacementError,PayloadSpec,Planner,Retention};
use native_lfs_wire::DATA_OFF;

#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub enum Error { EmptyPhase, CrossesPage, Arithmetic, Placement(PlacementError) }
impl From<PlacementError> for Error {
    fn from(e:PlacementError)->Self{Self::Placement(e)}
}
type Result<T> = core::result::Result<T,Error>;

/// Each admission phase is deliberately bounded to one fresh page. The
/// records are just client lengths, never an assertion of their opcodes.
#[derive(Clone,Copy,Debug)]
pub struct OpaqueLengths<'a>{
    pub intent:&'a[u32],
    pub decision:&'a[u32],
    pub contingency:&'a[u32],
    pub checkpoint:&'a[u32],
}

#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct Envelope {
    pub first_lsn:u64,
    pub intent_records:usize,
    pub decision_records:usize,
    pub contingency_records:usize,
    pub checkpoint_records:usize,
    pub ordinary_pages:usize,
    pub reserved_pages:usize,
    pub spare_after_reservation:usize,
    // These are estimates, not append positions granted to a caller.
    pub ordinary_end_lsn:u64,
    pub reservation_end_lsn:u64,
}

fn phase(mut cursor:Planner,lengths:&[u32])->Result<Planner>{
    if lengths.is_empty(){return Err(Error::EmptyPhase)}
    let start=cursor.cursor();
    let before=cursor.remaining_pages()?;
    if start.offset!=DATA_OFF{return Err(Error::CrossesPage)}
    for (i,&client_bytes) in lengths.iter().enumerate(){
        let here=cursor.cursor();
        if here.page!=start.page||here.seq!=start.seq{return Err(Error::CrossesPage)}
        let final_record=i+1==lengths.len();
        let r=cursor.reserve(PayloadSpec{client_bytes,
            policy:if final_record{EndPolicy::Seal}else{EndPolicy::Pack}})?;
        if r.placement.page_count()!=1{return Err(Error::CrossesPage)}
        cursor=r.next();
    }
    // Skipping a live suffix is a hypothetical layout choice, not
    // sufficient evidence of a native reader's gap traversal semantics.
    if cursor.cursor().offset!=DATA_OFF ||
        before.checked_sub(cursor.remaining_pages()?)!=Some(1){
        return Err(Error::CrossesPage)
    }
    Ok(cursor)
}

/// Estimate a pessimistic full transaction space commitment before any
/// mutation. Even if the ordinary intent/decision/checkpoint path fits,
/// reject unless a full additional contingency page fits as well. The
/// contingency is *capacity escrow*: not instructions to undo a committed
/// transaction, not a written gap, and not a definition of native abort.
/// Retention holds both roots and unresolved inputs throughout.
pub fn estimate(retention:Retention,sizes:OpaqueLengths<'_>)->Result<Envelope>{
    let start=retention.start(EndPolicy::Seal)?;
    let free=start.remaining_pages()?;
    let after_intent=phase(start,sizes.intent)?;
    let after_decision=phase(after_intent,sizes.decision)?;
    let ordinary=phase(after_decision,sizes.checkpoint)?;
    let after_escrow=phase(after_decision,sizes.contingency)?;
    let reserved=phase(after_escrow,sizes.checkpoint)?;
    let ordinary_pages=free.checked_sub(ordinary.remaining_pages()?).ok_or(Error::Arithmetic)?;
    let spare_after_reservation=reserved.remaining_pages()?;
    let reserved_pages=free.checked_sub(spare_after_reservation).ok_or(Error::Arithmetic)?;
    if ordinary_pages!=3||reserved_pages!=4{return Err(Error::Arithmetic)}
    Ok(Envelope{first_lsn:start.cursor_lsn()?,intent_records:sizes.intent.len(),
        decision_records:sizes.decision.len(),contingency_records:sizes.contingency.len(),
        checkpoint_records:sizes.checkpoint.len(),ordinary_pages,reserved_pages,spare_after_reservation,
        ordinary_end_lsn:ordinary.cursor_lsn()?,reservation_end_lsn:reserved.cursor_lsn()?})
}
