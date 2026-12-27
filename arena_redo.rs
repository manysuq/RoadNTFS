// SPDX-License-Identifier: GPL-2.0-only
//! Experimental single-active bounded 16MiB DATA redo arena. Incompatible
//! private format. The rich descriptor is independently persisted before the
//! minimal active selector. No reuse until HOME and alternate CLEAN selector
//! are both durable. C/FFI owns the separate initialized stage/cache/workspaces
//! and exact fixed native mapping proof; all methods serialized. No allocator,
//! no worker/snapshot overlap, no native metadata mutation.
use super::journal::{self, Io};
#[cfg(not(test))]
unsafe extern "C" {
    pub(crate) fn rntfs_arena_trace_begin()->u64;
    pub(crate) fn rntfs_arena_trace_end(kind:u32,start:u64);
    fn rntfs_arena_kernel_crc_enabled() -> i32;
    fn rntfs_arena_kernel_crc(p:*const u8,n:usize) -> u32;
}
const fn slice_tables()->[[u32;256];8] {
    let mut t=[[0u32;256];8];let mut i=0;
    while i<256 {let mut v=i as u32;let mut k=0;
        while k<8 {v=(v>>1)^((0u32.wrapping_sub(v&1))&0x82f63b78);k+=1;}
        t[0][i]=v;i+=1;
    }
    let mut row=1;
    while row<8{let mut i=0;while i<256{
        let v=t[row-1][i];t[row][i]=(v>>8)^t[0][(v&255) as usize];i+=1;
    }row+=1;}t
}
static CRC_SLICES:[[u32;256];8]=slice_tables();
fn sliced_crc(data:&[u8])->u32 {
    let mut crc=!0u32;let mut chunks=data.chunks_exact(8);
    for a in &mut chunks{
        let l=u32::from_le_bytes([a[0],a[1],a[2],a[3]])^crc;
        crc=CRC_SLICES[7][(l&255)as usize]^CRC_SLICES[6][((l>>8)&255)as usize]^
            CRC_SLICES[5][((l>>16)&255)as usize]^CRC_SLICES[4][(l>>24)as usize]^
            CRC_SLICES[3][a[4]as usize]^CRC_SLICES[2][a[5]as usize]^
            CRC_SLICES[1][a[6]as usize]^CRC_SLICES[0][a[7]as usize];
    }
    for &b in chunks.remainder(){crc=(crc>>8)^CRC_SLICES[0][((crc as u8)^b)as usize];}
    !crc
}
#[test]
fn independent_crc_equivalence() {
    assert_eq!(sliced_crc(b"123456789"),0xe3069283);
    let mut x=1u64;let mut v=[0u8;4104];
    for b in &mut v{x^=x<<13;x^=x>>7;x^=x<<17;*b=x as u8;}
    for off in 0..8{for n in [0,1,3,7,8,9,15,16,31,128,255,512,1023,4095,4096]{
        assert_eq!(sliced_crc(&v[off..off+n]),journal::crc32c(&v[off..off+n]));
    }}
}
fn crc32c(data:&[u8])->u32 {
    // All on-disk fields retain identical CRC-32C convention. Only the
    // implementation may vary; no checks or repeated validation are removed.
    #[cfg(not(test))] {
        let start=unsafe{rntfs_arena_trace_begin()};
        let mode=unsafe{rntfs_arena_kernel_crc_enabled()};
        let result=if mode==2{sliced_crc(data)}else if mode==1 {
            unsafe{rntfs_arena_kernel_crc(data.as_ptr(),data.len())}
        }else{journal::crc32c(data)};
        unsafe{rntfs_arena_trace_end(0,start)};result
    }
    #[cfg(test)] {journal::crc32c(data)}
}
use super::{u16_at, u32_at, u64_at, Res, EINVAL, EOPNOTSUPP, EUCLEAN, OVERFLOW};
pub(crate) const BLOCK: usize = journal::BLOCK;
pub(crate) const MAX: usize = journal::MAX_BLOCKS;
pub(crate) const EPOCH_MAX: usize = 8; // legacy private queue ABI, NOT arena width
pub(crate) const ARENA_MEMBERS: usize = 128;
pub(crate) const ARENA_PAGES: usize = 4096;
pub(crate) const HEADER_PAGES: usize = 18;
pub(crate) const WORK: usize = MAX * BLOCK;
pub(crate) const CACHE: usize = ARENA_PAGES * BLOCK;
pub(crate) const RECOVER_BYTES: usize = CACHE;
pub(crate) const BYTES: u64 = ((2 + HEADER_PAGES + ARENA_PAGES) * BLOCK) as u64;
const MAGIC: &[u8; 8] = b"RNTFAS01";
const HEADER_MAGIC: &[u8; 8] = b"RNTFAD01";
pub(crate) const MIRRORED_BYTES:u64=BYTES+2*BLOCK as u64;
const SEAL: usize = BLOCK - 4;
const START: usize = 128;
const MEMBER: usize = 40;
const ITEM: usize = 16;
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct Desc {
    pub base: u64,
    pub volume_bytes: u64,
    pub serial: u64,
    pub number: u64,
    pub sequence: u16,
    pub mirrored: bool,
}
#[cfg(test)]
const EMPTY_DESC: Desc = Desc {
    base: 0,
    volume_bytes: 0,
    serial: 0,
    number: 0,
    sequence: 0,mirrored:false,
};
fn plus(a: u64, b: u64) -> Res<u64> {
    a.checked_add(b).ok_or(OVERFLOW)
}
fn copy(dst: &mut [u8], src: &[u8]) -> Res<()> {
    if dst.len() != src.len() {
        return Err(EINVAL);
    }
    for (d, &s) in dst.iter_mut().zip(src) {
        *d = s;
    }
    Ok(())
}
fn put16(b: &mut [u8], p: usize, v: u16) -> Res<()> {
    copy(b.get_mut(p..p + 2).ok_or(EINVAL)?, &v.to_le_bytes())
}
fn put32(b: &mut [u8], p: usize, v: u32) -> Res<()> {
    copy(b.get_mut(p..p + 4).ok_or(EINVAL)?, &v.to_le_bytes())
}
fn put64(b: &mut [u8], p: usize, v: u64) -> Res<()> {
    copy(b.get_mut(p..p + 8).ok_or(EINVAL)?, &v.to_le_bytes())
}
fn zeros(b: &[u8], p: usize, e: usize) -> Res<()> {
    if b.get(p..e).ok_or(EUCLEAN)?.iter().any(|&v| v != 0) {
        Err(EUCLEAN)
    } else {
        Ok(())
    }
}
impl Desc {
    pub(crate) fn bytes(&self)->u64{if self.mirrored{MIRRORED_BYTES}else{BYTES}}
    fn version(&self)->u32{if self.mirrored{2}else{1}}
    fn control_block(&self,slot:usize,replica:usize)->Res<u64>{
        if slot>1 || replica>usize::from(self.mirrored){return Err(EINVAL);}
        self.block(if replica==0 {slot}else{BYTES as usize/BLOCK+slot})
    }
    fn write_control(&self,io:&mut impl Io,slot:usize,bytes:&[u8])->Res<()>{
        for r in 0..=usize::from(self.mirrored){io.write(self.control_block(slot,r)?,bytes)?;}
        io.flush()
    }
    fn check(&self) -> Res<()> {
        if self.base % BLOCK as u64 != 0
            || self.sequence == 0
            || self.number < 16
            || plus(self.base, self.bytes())? > self.volume_bytes
        {
            return Err(EUCLEAN);
        }
        Ok(())
    }
    fn block(&self, i: usize) -> Res<u64> {
        if i >= self.bytes() as usize/BLOCK {
            return Err(EUCLEAN);
        }
        plus(self.base, (i * BLOCK) as u64)
    }
    fn data(&self, i: usize) -> Res<u64> {
        if i >= ARENA_PAGES {
            return Err(EUCLEAN);
        }
        self.block(2 + HEADER_PAGES + i)
    }
    fn target(&self, p: u64) -> Res<()> {
        let e = plus(p, BLOCK as u64)?;
        if p % BLOCK as u64 != 0
            || e > self.volume_bytes
            || (p < plus(self.base, self.bytes())? && e > self.base)
        {
            return Err(EUCLEAN);
        }
        Ok(())
    }
    fn encode(&self, b: &mut [u8], magic: &[u8; 8]) -> Res<()> {
        self.check()?;
        b.fill(0);
        copy(b.get_mut(..8).ok_or(EINVAL)?, magic)?;
        put32(b, 8, self.version())?;
        put64(b, 16, self.base)?;
        put64(b, 24, self.bytes())?;
        put64(b, 32, self.volume_bytes)?;
        put64(b, 40, self.serial)?;
        put64(b, 48, self.number)?;
        put16(b, 56, self.sequence)
    }
    fn decode(&self, b: &[u8], magic: &[u8; 8]) -> Res<()> {
        self.check()?;
        if b.get(..8) != Some(magic.as_slice())
            || u32_at(b, 8)? != self.version()
            || u64_at(b, 16)? != self.base
            || u64_at(b, 24)? != self.bytes()
            || u64_at(b, 32)? != self.volume_bytes
            || u64_at(b, 40)? != self.serial
            || u64_at(b, 48)? != self.number
            || u16_at(b, 56)? != self.sequence
        {
            return Err(EUCLEAN);
        }
        zeros(b, 12, 16)?;
        zeros(b, 58, 64)
    }
}
fn header_pages(m: usize, d: usize) -> Res<usize> {
    if m == 0
        || m > ARENA_MEMBERS
        || d < m
        || d > ARENA_PAGES
        || d > m.checked_mul(MAX).ok_or(OVERFLOW)?
    {
        return Err(EINVAL);
    }
    let bytes = START + m * MEMBER + d * ITEM;
    let n = bytes.div_ceil(BLOCK);
    if n > HEADER_PAGES {
        return Err(EINVAL);
    }
    Ok(n)
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Selector {
    generation: u64,
    members: usize,
    data: usize,
    headers: usize,
    header_crc: u32,
}
const EMPTY_SEL: Selector = Selector {
    generation: 0,
    members: 0,
    data: 0,
    headers: 0,
    header_crc: 0,
};
impl Selector {
    fn clean(generation: u64) -> Self {
        Self {
            generation,
            ..EMPTY_SEL
        }
    }
    fn active(&self) -> bool {
        self.members != 0
    }
    fn slot(&self) -> Res<usize> {
        if self.generation == 0 {
            return Err(EUCLEAN);
        }
        Ok(((self.generation - 1) % 2) as usize)
    }
    fn valid(&self) -> Res<()> {
        self.slot()?;
        if self.active() {
            if self.generation < 3
                || self.generation % 2 != 1
                || self.headers != header_pages(self.members, self.data).map_err(|_| EUCLEAN)?
                || self.generation == u64::MAX
            {
                return Err(EUCLEAN);
            }
        } else if (self.generation != 1 && self.generation % 2 != 0)
            || self.data != 0
            || self.headers != 0
            || self.header_crc != 0
        {
            return Err(EUCLEAN);
        }
        Ok(())
    }
    fn fields(&self, b: &mut [u8]) -> Res<()> {
        put64(b, 64, self.generation)?;
        put32(b, 72, self.members as u32)?;
        put32(b, 76, self.data as u32)?;
        put32(b, 80, self.headers as u32)
    }
    fn encode(&self, d: &Desc, b: &mut [u8]) -> Res<()> {
        if b.len() != BLOCK {
            return Err(EINVAL);
        }
        self.valid()?;
        d.encode(b, MAGIC)?;
        self.fields(b)?;
        put32(b, 84, self.header_crc)?;
        let c = crc32c(b.get(..SEAL).ok_or(EUCLEAN)?);
        put32(b, SEAL, c)
    }
    fn decode(d: &Desc, b: &[u8], slot: usize) -> Res<Option<Self>> {
        if b.len() != BLOCK {
            return Err(EINVAL);
        }
        if crc32c(b.get(..SEAL).ok_or(EUCLEAN)?) != u32_at(b, SEAL)? {
            return Ok(None);
        }
        d.decode(b, MAGIC)?;
        let s = Self {
            generation: u64_at(b, 64)?,
            members: u32_at(b, 72)? as usize,
            data: u32_at(b, 76)? as usize,
            headers: u32_at(b, 80)? as usize,
            header_crc: u32_at(b, 84)?,
        };
        s.valid()?;
        if s.slot() != Ok(slot) {
            return Err(EUCLEAN);
        }
        zeros(b, 88, SEAL)?;
        Ok(Some(s))
    }
    fn check_header(&self, d: &Desc, h: &[u8]) -> Res<()> {
        if !self.active() || h.len() != self.headers * BLOCK || crc32c(h) != self.header_crc {
            return Err(EUCLEAN);
        }
        d.decode(h, HEADER_MAGIC)?;
        if u64_at(h, 64)? != self.generation
            || u32_at(h, 72)? as usize != self.members
            || u32_at(h, 76)? as usize != self.data
            || u32_at(h, 80)? as usize != self.headers
        {
            return Err(EUCLEAN);
        }
        zeros(h, 84, START)
    }
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct Record {
    pub owner: u64,
    pub owner_seq: u16,
    pub off: u64,
    pub len: u64,
    pub count: usize,
    start: usize,
    targets: [u64; MAX],
    checks: [u32; MAX],
}
const EMPTY: Record = Record {
    owner: 0,
    owner_seq: 0,
    off: 0,
    len: 0,
    count: 0,
    start: 0,
    targets: [0; MAX],
    checks: [0; MAX],
};
impl Record {
    pub(crate) fn plan(&self) -> Res<&[u64]> {
        self.targets.get(..self.count).ok_or(EUCLEAN)
    }
    fn end(&self) -> Res<u64> {
        plus(self.off, (self.count * BLOCK) as u64)
    }
    fn verify(&self, d: &Desc, prev: Option<&Self>) -> Res<()> {
        if self.owner < 16
            || self.owner == d.number
            || self.owner_seq == 0
            || self.off % BLOCK as u64 != 0
            || self.count == 0
            || self.count > MAX
            || self.len == 0
            || self.len > WORK as u64
            || plus(self.len, BLOCK as u64 - 1)? / BLOCK as u64 != self.count as u64
            || self.start.checked_add(self.count).ok_or(OVERFLOW)? > ARENA_PAGES
        {
            return Err(EUCLEAN);
        }
        self.end()?;
        if let Some(p) = prev {
            if self.owner != p.owner
                || self.owner_seq != p.owner_seq
                || self.off < p.end()?
                || self.start != p.start + p.count
            {
                return Err(EUCLEAN);
            }
        } else if self.start != 0 {
            return Err(EUCLEAN);
        }
        for &p in self.plan()? {
            d.target(p)?;
        }
        Ok(())
    }
    fn cache<'a>(&self, c: &'a [u8]) -> Res<&'a [u8]> {
        c.get(self.start * BLOCK..(self.start + self.count) * BLOCK)
            .ok_or(EUCLEAN)
    }
}
#[derive(Clone, Copy)]
struct Index {
    target: u64,
    page: usize,
    crc: u32,
}
const EMPTY_INDEX: Index = Index {
    target: 0,
    page: 0,
    crc: 0,
};
pub(crate) struct State {
    pub desc: Desc,
    sel: Selector,
    attach_generation:u64,repairs:u64,
    repair:u8, /* missing or stale replicas of the selected generation only */
    count: usize,
    draft_count: usize,
    draft_pages: usize,
    want_count: usize,
    want_pages: usize,
    peak_members: u64,
    peak_payload: u64,
    commits: u64,
    headers: u64,
    payload: u64,
    retires: u64,
    records: [Record; ARENA_MEMBERS],
    index: [Index; ARENA_PAGES],
    header: [u8; HEADER_PAGES * BLOCK],
}
// A sealed epoch cannot extract or replace its source. Its per-page CRCs and
// the submitted data come from one shared slice held for the whole operation.
enum CommitPayload<'a> { Copied(&'a [u8]), Immutable(&'a [u8]) }
pub(crate) struct ImmutableEpoch<'a> { state:&'a mut State, source:&'a [u8] }
impl<'a> ImmutableEpoch<'a> {
    pub(crate) fn new(state:&'a mut State,source:&'a [u8],members:usize,pages:usize)->Res<Self>{
        if source.len()!=CACHE{return Err(EINVAL);}
        state.begin_draft(members,pages)?;Ok(Self{state,source})
    }
    pub(crate) fn member(&mut self,owner:u64,seq:u16,off:u64,len:u64,plan:&[u64])->Res<()>{
        let at=self.state.draft_pages.checked_mul(BLOCK).ok_or(OVERFLOW)?;
        let end=at.checked_add(plan.len().checked_mul(BLOCK).ok_or(OVERFLOW)?).ok_or(OVERFLOW)?;
        let data=self.source.get(at..end).ok_or(EINVAL)?;
        self.state.record_member(owner,seq,off,len,plan,data)
    }
    pub(crate) fn commit(self,io:&mut impl Io,scratch:&mut [u8])->Res<()>{
        self.state.commit_payload(io,scratch,CommitPayload::Immutable(self.source))
    }
}
impl State {
    #[cfg(test)]
    fn new() -> Self {
        Self {
            desc: EMPTY_DESC,
            sel: EMPTY_SEL,repair:0,attach_generation:0,repairs:0,
            count: 0,
            draft_count: 0,
            draft_pages: 0,
            want_count: 0,
            want_pages: 0,
            peak_members: 0,
            peak_payload: 0,
            commits: 0,
            headers: 0,
            payload: 0,
            retires: 0,
            records: [EMPTY; ARENA_MEMBERS],
            index: [EMPTY_INDEX; ARENA_PAGES],
            header: [0; HEADER_PAGES * BLOCK],
        }
    }
    pub(crate) fn pending(&self) -> Res<&[Record]> {
        self.records.get(..self.count).ok_or(EUCLEAN)
    }
    pub(crate) fn count(&self) -> usize {
        self.count
    }
    pub(crate) fn skipped(&self) -> u64 {
        0
    }
    pub(crate) fn stat(&self, i: usize) -> u64 {
        match i {
            0 => u64::from(self.commits != 0),
            1 => self.peak_members,
            2 => self.peak_payload,
            3 => self.commits,
            4 => self.headers,
            5 => self.payload,
            6 => self.retires,
            7=>self.attach_generation, 8=>self.repairs,
            _ => 0,
        }
    }
    pub(crate) fn can_admit(&self, m: usize, d: usize) -> Res<bool> {
        header_pages(m, d)?;
        self.sel.valid()?;
        if self.count != self.sel.members {
            return Err(EUCLEAN);
        }
        self.sel
            .generation
            .checked_add(if self.sel.active() { 3 } else { 2 })
            .ok_or(OVERFLOW)?;
        Ok(!self.sel.active())
    }
    pub(crate) fn should_checkpoint(&self, _: bool) -> Res<bool> {
        Ok(false)
    }
    pub(crate) fn open(&mut self, _: &mut impl Io, _: Desc, _: bool, _: &mut [u8]) -> Res<()> {
        Err(EOPNOTSUPP)
    }
    fn build_index(&mut self, m: usize, d: usize) -> Res<()> {
        header_pages(m, d)?;
        let rs = self.records.get(..m).ok_or(EUCLEAN)?;
        let idx = self.index.get_mut(..d).ok_or(EUCLEAN)?;
        let mut at = 0;
        let mut prev = None;
        for r in rs {
            r.verify(&self.desc, prev)?;
            if r.start != at {
                return Err(EUCLEAN);
            }
            for (i, &p) in r.plan()?.iter().enumerate() {
                *idx.get_mut(at).ok_or(EUCLEAN)? = Index {
                    target: p,
                    page: at,
                    crc: *r.checks.get(i).ok_or(EUCLEAN)?,
                };
                at += 1;
            }
            prev = Some(r);
        }
        if at != d {
            return Err(EUCLEAN);
        }
        idx.sort_unstable_by_key(|x| x.target);
        if idx.windows(2).any(|x| x[0].target == x[1].target) {
            return Err(EUCLEAN);
        }
        Ok(())
    }
    fn load_header(&mut self, io: &mut impl Io, s: Selector, scratch: &mut [u8]) -> Res<()> {
        let h = self.header.get_mut(..s.headers * BLOCK).ok_or(EUCLEAN)?;
        for (i, b) in h.chunks_exact_mut(BLOCK).enumerate() {
            io.read(self.desc.block(2 + i)?, b)?;
        }
        s.check_header(&self.desc, h)?;
        let mut at = 0;
        let mut item = START + s.members * MEMBER;
        for i in 0..s.members {
            let p = START + i * MEMBER;
            let mut r = EMPTY;
            r.owner = u64_at(h, p)?;
            r.owner_seq = u16::try_from(u64_at(h, p + 8)?).map_err(|_| EUCLEAN)?;
            r.off = u64_at(h, p + 16)?;
            r.len = u64_at(h, p + 24)?;
            r.count = u32_at(h, p + 32)? as usize;
            r.start = at;
            zeros(h, p + 36, p + 40)?;
            if r.count == 0 || r.count > MAX || at + r.count > s.data {
                return Err(EUCLEAN);
            }
            for k in 0..r.count {
                *r.targets.get_mut(k).ok_or(EUCLEAN)? = u64_at(h, item)?;
                *r.checks.get_mut(k).ok_or(EUCLEAN)? = u32_at(h, item + 8)?;
                zeros(h, item + 12, item + 16)?;
                io.read(self.desc.data(at)?, scratch)?;
                if crc32c(scratch) != *r.checks.get(k).ok_or(EUCLEAN)? {
                    return Err(EUCLEAN);
                }
                at += 1;
                item += ITEM;
            }
            *self.records.get_mut(i).ok_or(EUCLEAN)? = r;
        }
        if at != s.data {
            return Err(EUCLEAN);
        }
        zeros(h, item, h.len())?;
        self.build_index(s.members, s.data)
    }
    pub(crate) fn open_mode(
        &mut self,
        io: &mut impl Io,
        d: Desc,
        init: bool,
        epoch: bool,
        scratch: &mut [u8],
    ) -> Res<()> {
        if !epoch || scratch.len() != BLOCK {
            return Err(EINVAL);
        }
        d.check()?;
        self.desc = d;
        self.sel = EMPTY_SEL;self.repair=0;self.attach_generation=0;self.repairs=0;
        self.count = 0;
        self.peak_members = 0;
        self.peak_payload = 0;
        self.commits = 0;
        self.headers = 0;
        self.payload = 0;
        self.retires = 0;
        self.draft_count = 0;
        self.draft_pages = 0;
        self.want_count = 0;
        self.want_pages = 0;
        if init {
            for i in 0..d.bytes() as usize/BLOCK {
                io.read(d.block(i)?, scratch)?;
                if scratch.iter().any(|&v| v != 0) {
                    return Err(EUCLEAN);
                }
            }
            for i in 0..2 {
                let s = Selector::clean(i as u64 + 1);
                s.encode(&d, scratch)?;
                d.write_control(io,i,scratch)?;
                self.sel = s;
            }
            return Ok(());
        }
        let mut current=[None,None];
        let mut copies=[[None;2];2];
        for slot in 0..2{
            for replica in 0..=usize::from(d.mirrored){
                io.read(d.control_block(slot,replica)?,scratch)?; // real read errors propagate, never inferred torn
                let ctl=Selector::decode(&d,scratch,slot)?;
                copies[slot][replica]=ctl;
                if let Some(new)=ctl {
                    if let Some(old)=current[slot]{
                        let old:Selector=old;
                        if new.generation==old.generation && new!=old {return Err(EUCLEAN);}
                        // The same physical bank is not reused twice without a successful
                        // publication in the other bank and epoch-wide ownership validation.
                        if old.generation.abs_diff(new.generation)>2 {return Err(EUCLEAN);}
                        if old.generation>=new.generation{continue;}
                    }
                    current[slot]=Some(new);
                }
            }
        }
        let s=match (current[0],current[1]){
            (Some(a),Some(b))=>{
                let (old,new)=if a.generation<b.generation{(a,b)}else{(b,a)};
                if plus(old.generation,1)?!=new.generation{return Err(EUCLEAN);}
                new
            }
            (Some(a),None)|(None,Some(a))=>a,
            (None,None)=>return Err(EUCLEAN)
        };
        if d.mirrored{
            for (r,observed) in copies[s.slot()?].iter().enumerate(){
                if *observed!=Some(s){self.repair|=1<<r;}
            }
        }
        if s.generation < 2 {
            return Err(EUCLEAN);
        }
        if s.active() {
            self.load_header(io, s, scratch)?;
        }
        self.sel = s;self.attach_generation=s.generation;
        self.count = s.members;
        Ok(())
    }
    pub(crate) fn begin_draft(&mut self, m: usize, d: usize) -> Res<()> {
        if self.repair!=0{return Err(EUCLEAN);}
        if !self.can_admit(m, d)? {
            return Err(EOPNOTSUPP);
        }
        self.draft_count = 0;
        self.draft_pages = 0;
        self.want_count = m;
        self.want_pages = d;
        Ok(())
    }
    fn record_member(
        &mut self,
        owner: u64,
        seq: u16,
        off: u64,
        len: u64,
        plan: &[u64],
        data: &[u8],
    ) -> Res<()> {
        if self.count != 0
            || self.draft_count >= self.want_count
            || plan.is_empty()
            || plan.len() > MAX
            || data.len() != plan.len() * BLOCK
            || self.draft_pages.checked_add(plan.len()).ok_or(OVERFLOW)? > self.want_pages
        {
            return Err(EINVAL);
        }
        let mut r = EMPTY;
        r.owner = owner;
        r.owner_seq = seq;
        r.off = off;
        r.len = len;
        r.count = plan.len();
        r.start = self.draft_pages;
        for (i, (&p, b)) in plan.iter().zip(data.chunks_exact(BLOCK)).enumerate() {
            *r.targets.get_mut(i).ok_or(EINVAL)? = p;
            *r.checks.get_mut(i).ok_or(EINVAL)? = crc32c(b);
        }
        r.verify(
            &self.desc,
            self.draft_count
                .checked_sub(1)
                .and_then(|i| self.records.get(i)),
        )?;
        *self.records.get_mut(self.draft_count).ok_or(EINVAL)? = r;
        self.draft_count += 1;
        self.draft_pages += r.count;
        Ok(())
    }
    pub(crate) fn add_member(
        &mut self,
        owner: u64,
        seq: u16,
        off: u64,
        len: u64,
        plan: &[u64],
        data: &[u8],
        cache: &mut [u8],
    ) -> Res<()> {
        if cache.len()!=CACHE {return Err(EINVAL);}
        let start = self.draft_pages.checked_mul(BLOCK).ok_or(OVERFLOW)?;
        self.record_member(owner,seq,off,len,plan,data)?;
        copy(cache.get_mut(start..start.checked_add(data.len()).ok_or(OVERFLOW)?).ok_or(EINVAL)?,data)
    }
    pub(crate) fn commit_draft(
        &mut self,
        io: &mut impl Io,
        scratch: &mut [u8],
        cache: &[u8],
    ) -> Res<()> {
        self.commit_payload(io,scratch,CommitPayload::Copied(cache))
    }
    fn commit_payload(&mut self,io:&mut impl Io,scratch:&mut [u8],payload:CommitPayload<'_>)->Res<()> {
        let cache=match &payload {CommitPayload::Copied(c)|CommitPayload::Immutable(c)=>*c};
        if self.count != 0
            || self.draft_count != self.want_count
            || self.draft_pages != self.want_pages
            || scratch.len() != BLOCK
            || cache.len() != CACHE
            || !self.can_admit(self.want_count, self.want_pages)?
        {
            return Err(EINVAL);
        }
        let m = self.want_count;
        let d = self.want_pages;
        self.build_index(m, d)?;
        let mut s = Selector {
            generation: plus(self.sel.generation, 1)?,
            members: m,
            data: d,
            headers: header_pages(m, d)?,
            header_crc: 0,
        };
        s.valid()?;
        let h = self.header.get_mut(..s.headers * BLOCK).ok_or(EUCLEAN)?;
        self.desc.encode(h, HEADER_MAGIC)?;
        s.fields(h)?;
        let mut item = START + m * MEMBER;
        for (i, r) in self.records.get(..m).ok_or(EUCLEAN)?.iter().enumerate() {
            let p = START + i * MEMBER;
            put64(h, p, r.owner)?;
            put64(h, p + 8, r.owner_seq as u64)?;
            put64(h, p + 16, r.off)?;
            put64(h, p + 24, r.len)?;
            put32(h, p + 32, r.count as u32)?;
            for (k, &x) in r.plan()?.iter().enumerate() {
                put64(h, item, x)?;
                put32(h, item + 8, *r.checks.get(k).ok_or(EUCLEAN)?)?;
                item += ITEM;
            }
        }
        s.header_crc = crc32c(h);
        s.encode(&self.desc, scratch)?;
        let slot=s.slot()?;
        let data = cache.get(..d * BLOCK).ok_or(EUCLEAN)?;
        if let CommitPayload::Copied(_) = payload {
        for x in self.index.get(..d).ok_or(EUCLEAN)? {
            let b = cache
                .get(x.page * BLOCK..(x.page + 1) * BLOCK)
                .ok_or(EUCLEAN)?;
            if crc32c(b) != x.crc {
                return Err(EUCLEAN);
            }
        }
        }
        // Header and DATA complete before independent marker; no HOME or reuse.
        io.write_run(self.desc.block(2)?, h)?;
        io.arena_data_extent(self.desc.data(0)?,data,true)?;
        io.flush()?;
        self.desc.write_control(io,slot,scratch)?;
        self.sel = s;
        self.count = m;
        self.peak_members = self.peak_members.max(m as u64);
        self.peak_payload = self.peak_payload.max((d + s.headers) as u64);
        self.commits = self.commits.saturating_add(1);
        self.headers = self.headers.saturating_add(s.headers as u64);
        self.payload = self.payload.saturating_add((d + s.headers) as u64);
        self.draft_count = 0;
        self.draft_pages = 0;
        self.want_count = 0;
        self.want_pages = 0;
        Ok(())
    }
    fn cache_valid(&self, c: &[u8]) -> Res<()> {
        if c.len() != CACHE || self.count != self.sel.members {
            return Err(EINVAL);
        }
        self.sel.valid()?;
        for x in self.index.get(..self.sel.data).ok_or(EUCLEAN)? {
            if crc32c(c.get(x.page * BLOCK..(x.page + 1) * BLOCK).ok_or(EUCLEAN)?) != x.crc {
                return Err(EUCLEAN);
            }
        }
        Ok(())
    }
    pub(crate) fn read_visible(
        &self,
        io: &mut impl Io,
        cache: &[u8],
        mut off: u64,
        mut out: &mut [u8],
    ) -> Res<()> {
        if cache.len() != CACHE
            || plus(off, out.len() as u64)? > self.desc.volume_bytes
            || self.count != self.sel.members
        {
            return Err(EINVAL);
        }
        let idx = self.index.get(..self.sel.data).ok_or(EUCLEAN)?;
        while !out.is_empty() {
            let block = off & !(BLOCK as u64 - 1);
            let inner = (off - block) as usize;
            let n = out.len().min(BLOCK - inner);
            let (part, rest) = out.split_at_mut(n);
            if let Ok(i) = idx.binary_search_by_key(&block, |x| x.target) {
                let x = idx.get(i).ok_or(EUCLEAN)?;
                let b = cache
                    .get(x.page * BLOCK..(x.page + 1) * BLOCK)
                    .ok_or(EUCLEAN)?;
                if crc32c(b) != x.crc {
                    return Err(EUCLEAN);
                }
                copy(part, b.get(inner..inner + n).ok_or(EUCLEAN)?)?;
            } else {
                io.read(off, part)?;
            }
            off = plus(off, n as u64)?;
            out = rest;
        }
        Ok(())
    }
    pub(crate) fn checkpoint_cached(
        &mut self,
        io: &mut impl Io,
        cache: &[u8],
        scratch: &mut [u8],
        _: bool,
    ) -> Res<()> {
        if scratch.len() != BLOCK {
            return Err(EINVAL);
        }
        self.cache_valid(cache)?;
        if self.repair!=0{return Err(EUCLEAN);}
        if self.count == 0 {
            return Ok(());
        }
        let clean = Selector::clean(plus(self.sel.generation, 1)?);
        clean.encode(&self.desc, scratch)?;
        let slot=clean.slot()?;
        // A run is eligible only when every authenticated index entry maps
        // physical-target order to the SAME payload order. Never infer nominal
        // physical contiguity from adjacent file offsets or record ownership.
        let idx=self.index.get(..self.sel.data).ok_or(EUCLEAN)?;
        let first=idx.first().ok_or(EUCLEAN)?.target;
        let contiguous=idx.iter().enumerate().all(|(i,x)|
            x.page==i && first.checked_add((i*BLOCK) as u64)==Some(x.target));
        if contiguous {
            io.arena_data_extent(first,cache.get(..self.sel.data*BLOCK).ok_or(EUCLEAN)?,false)?;
        } else {
            for r in self.pending()? {io.write_blocks(r.plan()?,r.cache(cache)?)?;}
        }
        io.flush()?;
        self.desc.write_control(io,slot,scratch)?;
        self.sel = clean;
        self.count = 0;
        self.retires = self.retires.saturating_add(1);
        Ok(())
    }
    pub(crate) fn recover_all(
        &mut self,
        io: &mut impl Io,
        work: &mut [u8],
        scratch: &mut [u8],
    ) -> Res<()> {
        if scratch.len() != BLOCK || work.len() < RECOVER_BYTES {
            return Err(EINVAL);
        }
        let c = work.get_mut(..CACHE).ok_or(EINVAL)?;
        for (i, b) in c
            .get_mut(..self.sel.data * BLOCK)
            .ok_or(EUCLEAN)?
            .chunks_exact_mut(BLOCK)
            .enumerate()
        {
            io.read(self.desc.data(i)?, b)?;
        }
        self.cache_valid(c)?; /* Selected ACTIVE or CLEAN may be only volatile on warm attach. */
        io.flush()?; // stabilize the readable good witness before repair or reuse
        if self.repair!=0 {
            if !self.desc.mirrored || self.repair.count_ones()!=1{return Err(EUCLEAN);}
            let slot=self.sel.slot()?;self.sel.encode(&self.desc,scratch)?;
            for r in 0..2{if self.repair&(1<<r)!=0{io.write(self.desc.control_block(slot,r)?,scratch)?;}}
            io.flush()?; // never overwrite the sole good latest copy; failed repair cannot admit a draft
            self.repair=0;self.repairs+=1;
        }
        self.checkpoint_cached(io, c, scratch, false)
    }
    pub(crate) fn checkpoint_one(&mut self, _: &mut impl Io, _: &[u8], _: &mut [u8]) -> Res<()> {
        Err(EOPNOTSUPP)
    }
    pub(crate) fn append(
        &mut self,
        _: &mut impl Io,
        _: u64,
        _: u16,
        _: u64,
        _: u64,
        _: &[u64],
        _: &[u8],
        _: &mut [u8],
    ) -> Res<()> {
        Err(EOPNOTSUPP)
    }
    pub(crate) fn append_cached(
        &mut self,
        _: &mut impl Io,
        _: u64,
        _: u16,
        _: u64,
        _: u64,
        _: &[u64],
        _: &[u8],
        _: &mut [u8],
        _: &mut [u8],
        _: Option<Fusion<'_>>,
    ) -> Res<()> {
        Err(EOPNOTSUPP)
    }
    pub(crate) fn append_epoch_cached_fused(
        &mut self,
        _: &mut impl Io,
        _: &[EpochMember<'_>],
        _: &mut [u8],
        _: &mut [u8],
        _: Option<&mut [u8]>,
        _: Option<Fusion<'_>>,
    ) -> Res<()> {
        Err(EOPNOTSUPP)
    }
}
// Unavailable old ABI shapes retained for separate experimental binary only.
#[allow(dead_code)]
pub(crate) struct EpochMember<'a> {
    pub owner: u64,
    pub owner_seq: u16,
    pub off: u64,
    pub len: u64,
    pub plan: &'a [u64],
    pub new_data: &'a [u8],
}
#[allow(dead_code)]
pub(crate) struct Fusion<'a> {
    pub snapshot: &'a mut Snapshot,
    pub owned: &'a mut [u8],
    pub work: &'a mut [u8],
}
pub(crate) struct Snapshot {
    _unused: u8,
}
impl Snapshot {
    pub(crate) fn limit(&self) -> u64 {
        0
    }
    pub(crate) fn merged_omitted(&self) -> u64 {
        0
    }
    pub(crate) fn merged_batches(&self) -> u64 {
        0
    }
    pub(crate) fn capture(&mut self, _: &State, _: &[u8], _: &mut [u8]) -> Res<()> {
        Err(EOPNOTSUPP)
    }
    pub(crate) fn write_home(&mut self, _: &mut impl Io, _: &[u8], _: bool) -> Res<()> {
        Err(EOPNOTSUPP)
    }
    pub(crate) fn write_home_merged(&mut self, _: &mut impl Io, _: &[u8], _: &mut [u8]) -> Res<()> {
        Err(EOPNOTSUPP)
    }
    pub(crate) fn retire(&mut self, _: &mut State, _: &mut impl Io, _: &mut [u8]) -> Res<()> {
        Err(EOPNOTSUPP)
    }
}

#[cfg(test)]
mod tests {
    use super::super::EIO;
    use super::*;
    use std::collections::BTreeMap;
    use std::{boxed::Box, vec, vec::Vec};
    type Disk = BTreeMap<u64, Box<[u8; BLOCK]>>;
    const D: Desc = Desc {
        base: 4 * 1024 * 1024,
        volume_bytes: 64 * 1024 * 1024,
        serial: 123,
        number: 45,
        sequence: 1,mirrored:false,
    };
    const PH: [u64; 3] = [
        32 * 1024 * 1024,
        33 * 1024 * 1024,
        32 * 1024 * 1024 + BLOCK as u64,
    ];
    const OLD: [u8; 3] = [0x21, 0x32, 0x43];
    fn post(i: usize) -> [u8; BLOCK] {
        let mut b = [(0x71 + i) as u8; BLOCK];
        if i == 2 {
            b[BLOCK - 17..].fill(OLD[2]);
        }
        b
    }
    #[derive(Clone)]
    struct Sim {
        stable: Disk,
        pending: Vec<(u64, Box<[u8; BLOCK]>)>,
        cuts: Vec<Disk>,
        capture: bool,
        flushes: usize,
        fail_ff: Option<usize>,
        writes: usize,
        fail_write: Option<u64>,
        trace: Vec<(char, u64)>,
    }
    impl Sim {
        fn new() -> Self {
            Self {
                stable: Disk::new(),
                pending: Vec::new(),
                cuts: Vec::new(),
                capture: false,
                flushes: 0,
                fail_ff: None,
                writes: 0,
                fail_write: None,
                trace: Vec::new(),
            }
        }
        fn cold(d: Disk) -> Self {
            Self {
                stable: d,
                ..Self::new()
            }
        }
        fn block(&self, p: u64) -> [u8; BLOCK] {
            self.pending
                .iter()
                .rev()
                .find(|(k, _)| *k == p)
                .map(|(_, b)| **b)
                .or_else(|| self.stable.get(&p).map(|x| **x))
                .unwrap_or([0; BLOCK])
        }
        fn reset_trace(&mut self, capture: bool) {
            self.cuts.clear();
            self.capture = capture;
            self.flushes = 0;
            self.trace.clear();
            self.writes = 0;
            self.fail_ff = None;
            self.fail_write = None;
        }
        fn cut_phase(&mut self) {
            if !self.capture {
                return;
            }
            let n = self.pending.len();
            assert!(n <= 5);
            let base = &self.stable;
            for mask in 0..(1usize << n) {
                let mut d = base.clone();
                for (i, (p, b)) in self.pending.iter().enumerate() {
                    if mask & (1 << i) != 0 {
                        d.insert(*p, b.clone());
                    }
                }
                self.cuts.push(d);
            }
            // Model arbitrary completed requests and a torn request at 512-byte-sector
            // boundaries. All 256 possible masks for a sole selector request, diverse
            // torn masks combined with every subset of other requests for payload/HOME.
            for k in 0..n {
                let (p, b) = &self.pending[k];
                for mask in 0..(1usize << n) {
                    if mask & (1 << k) != 0 {
                        continue;
                    }
                    let mut d = base.clone();
                    for (i, (q, v)) in self.pending.iter().enumerate() {
                        if mask & (1 << i) != 0 {
                            d.insert(*q, v.clone());
                        }
                    }
                    let orig = d.get(p).map(|v| **v).unwrap_or([0; BLOCK]);
                    let masks: Vec<u8> = if n == 1 {
                        (1..255).map(|i| i as u8).collect()
                    } else {
                        vec![1, 128, 15, 240, 85, 170, 127, 254]
                    };
                    for sectors in masks {
                        let mut t = orig;
                        for i in 0..8 {
                            if sectors & (1 << i) != 0 {
                                t[i * 512..(i + 1) * 512]
                                    .copy_from_slice(&b[i * 512..(i + 1) * 512]);
                            }
                        }
                        let mut x = d.clone();
                        x.insert(*p, Box::new(t));
                        self.cuts.push(x);
                    }
                }
            }
        }
    }
    impl Io for Sim {
        fn read(&mut self, mut off: u64, mut buf: &mut [u8]) -> Res<()> {
            while !buf.is_empty() {
                let p = off & !(BLOCK as u64 - 1);
                let k = (off - p) as usize;
                let n = buf.len().min(BLOCK - k);
                let (a, b) = buf.split_at_mut(n);
                a.copy_from_slice(&self.block(p)[k..k + n]);
                buf = b;
                off += n as u64;
            }
            Ok(())
        }
        fn write(&mut self, off: u64, buf: &[u8]) -> Res<()> {
            assert_eq!(off % BLOCK as u64, 0);
            assert_eq!(buf.len(), BLOCK);
            self.writes += 1;
            self.trace.push(('W', off));
            if self.fail_write == Some(off) {
                return Err(EIO);
            }
            self.pending.push((off, Box::new(buf.try_into().unwrap())));
            Ok(())
        }
        fn flush(&mut self) -> Res<()> {
            self.flushes += 1;
            self.trace.push(('F', 0));
            self.cut_phase();
            if self.fail_ff == Some(self.flushes) {
                return Err(EIO);
            }
            for (p, b) in self.pending.drain(..) {
                self.stable.insert(p, b);
            }
            Ok(())
        }
    }
    fn init() -> (Sim, Box<State>, Vec<u8>, [u8; BLOCK]) {
        let mut d = Sim::new();
        for (i, &p) in PH.iter().enumerate() {
            d.stable.insert(p, Box::new([OLD[i]; BLOCK]));
        }
        let mut s = Box::new(State::new());
        let mut scratch = [0; BLOCK];
        s.open_mode(&mut d, D, true, true, &mut scratch).unwrap();
        d.reset_trace(false);
        (d, s, vec![0; CACHE], scratch)
    }
    fn stage(s: &mut State, c: &mut [u8]) {
        s.begin_draft(2, 3).unwrap();
        let mut two = [0; 2 * BLOCK];
        two[..BLOCK].copy_from_slice(&post(0));
        two[BLOCK..].copy_from_slice(&post(1));
        s.add_member(64, 1, 0, (2 * BLOCK) as u64, &PH[..2], &two, c)
            .unwrap();
        s.add_member(
            64,
            1,
            (3 * BLOCK) as u64,
            (BLOCK - 17) as u64,
            &PH[2..],
            &post(2),
            c,
        )
        .unwrap();
    }
    fn mapping(s: &State) -> Res<()> {
        for r in s.pending()? {
            if r.owner != 64 || r.owner_seq != 1 {
                return Err(EUCLEAN);
            }
            let expected = match r.off {
                0 => &PH[..2],
                x if x == (3 * BLOCK) as u64 => &PH[2..],
                _ => return Err(EUCLEAN),
            };
            if r.plan()? != expected {
                return Err(EUCLEAN);
            }
        }
        Ok(())
    }
    fn exact(d: &Sim, new: bool) {
        for (i, &p) in PH.iter().enumerate() {
            assert_eq!(d.block(p), if new { post(i) } else { [OLD[i]; BLOCK] });
        }
    }
    fn replay(
        disk: Disk,
        work: &mut [u8],
        scratch: &mut [u8],
        s: &mut State,
        expect: Option<bool>,
    ) -> bool {
        let mut d = Sim::cold(disk);
        s.open_mode(&mut d, D, false, true, scratch).unwrap();
        mapping(s).unwrap();
        let new = s.count() != 0 || d.block(PH[0]) == post(0);
        s.recover_all(&mut d, work, scratch).unwrap();
        assert_eq!(s.count(), 0);
        exact(&d, new);
        if let Some(v) = expect {
            assert_eq!(v, new);
        }
        new
    }
    #[test]
    fn mirror_two_banks_cut_fault_and_interrupted_repair() {
        let md=Desc{mirrored:true,..D};
        let (mut original,mut s,mut c,mut scratch)=init();
        let mut d=Sim::new();for &p in &PH {d.stable.insert(p,Box::new(original.block(p)));}
        s.open_mode(&mut d,md,true,true,&mut scratch).unwrap();d.reset_trace(true);
        assert!(md.target(md.control_block(1,1).unwrap()).is_err());
        stage(&mut s,&mut c);s.commit_draft(&mut d,&mut scratch,&c).unwrap();
        let active=d.stable.clone();let pre=core::mem::take(&mut d.cuts);
        assert_eq!(d.flushes,2);
        d.reset_trace(true);s.checkpoint_cached(&mut d,&c,&mut scratch,false).unwrap();
        let clean=d.stable.clone();let home=core::mem::take(&mut d.cuts);
        let mut w=vec![0;RECOVER_BYTES];let mut r=Box::new(State::new());
        let before=pre.len();let after=home.len();
        for (images,require_new) in [(pre,false),(home,true)]{
            for disk in images {
                let mut x=Sim::cold(disk);r.open_mode(&mut x,md,false,true,&mut scratch).unwrap();
                mapping(&r).unwrap();let new=r.count()!=0||x.block(PH[0])==post(0);
                assert!(new||!require_new);
                r.recover_all(&mut x,&mut w,&mut scratch).unwrap();exact(&x,new);
            }
        }
        let mut recuts=0;
        for (stable,slot,generation) in [(active,0,3),(clean,1,4)] {
            for missing in 0..2 {
                let mut x=Sim::cold(stable.clone());let p=md.control_block(slot,missing).unwrap();
                x.stable.insert(p,Box::new([0xab;BLOCK]));
                r.open_mode(&mut x,md,false,true,&mut scratch).unwrap();
                assert_eq!(r.attach_generation,generation);assert_eq!(r.repair,1<<missing);
                assert_eq!(r.begin_draft(1,1),Err(EUCLEAN));
                mapping(&r).unwrap();x.reset_trace(true);r.recover_all(&mut x,&mut w,&mut scratch).unwrap();
                assert_eq!(r.repairs,1);exact(&x,true);
                for disk in x.cuts.drain(..){
                    let mut y=Sim::cold(disk);
                    r.open_mode(&mut y,md,false,true,&mut scratch).unwrap();mapping(&r).unwrap();
                    r.recover_all(&mut y,&mut w,&mut scratch).unwrap();exact(&y,true);recuts+=1;
                }
            }
        }
        assert!(before>0&&after>0&&recuts>0);
        println!("v2 append cuts {before}, post-ACK HOME cuts {after}, interrupted repair+recovery recuts {recuts}");
        // v1 was not migrated in place: v2 parser refuses genuine v1 control bytes.
        assert_eq!(r.open_mode(&mut original,md,false,true,&mut scratch),Err(EUCLEAN));
    }
    #[test]
    fn immutable_epoch_exact_wire_and_cached_integrity() {
        let (mut d,mut live,mut c,mut scratch)=init();
        stage(&mut live,&mut c);
        live.commit_draft(&mut d,&mut scratch,&c).unwrap();
        let (mut other,mut owner,mut stage,mut b)=init();
        for i in 0..3{stage[i*BLOCK..(i+1)*BLOCK].copy_from_slice(&post(i));}
        let mut partial=ImmutableEpoch::new(&mut owner,&stage,2,3).unwrap();
        partial.member(64,1,0,(2*BLOCK) as u64,&PH[..2]).unwrap();
        assert_eq!(partial.commit(&mut other,&mut b),Err(EINVAL));
        assert_eq!(other.writes,0);
        let mut snap=ImmutableEpoch::new(&mut owner,&stage,2,3).unwrap();
        snap.member(64,1,0,(2*BLOCK) as u64,&PH[..2]).unwrap();
        snap.member(64,1,(3*BLOCK) as u64,(BLOCK-17) as u64,&PH[2..]).unwrap();
        snap.commit(&mut other,&mut b).unwrap();
        assert_eq!(other.stable,d.stable);assert_eq!(other.trace,d.trace);
        stage[511]^=1;let writes=other.writes;
        assert_eq!(owner.checkpoint_cached(&mut other,&stage,&mut b,false),Err(EUCLEAN));
        assert_eq!(other.writes,writes);
        stage[511]^=1;
        owner.checkpoint_cached(&mut other,&stage,&mut b,false).unwrap();
        live.checkpoint_cached(&mut d,&c,&mut scratch,false).unwrap();
        assert_eq!(other.stable,d.stable);assert_eq!(other.trace,d.trace);
    }
    #[test]
    fn ordinary_append_and_home_cuts() {
        let (mut d, mut live, mut cache, mut scratch) = init();
        stage(&mut live, &mut cache);
        d.capture = true;
        live.commit_draft(&mut d, &mut scratch, &cache).unwrap();
        assert_eq!(d.flushes, 2);
        exact(&d, false);
        let mut r = Box::new(State::new());
        let mut work = vec![0; RECOVER_BYTES];
        let mut new = 0;
        let a = d.cuts.len();
        for disk in d.cuts.drain(..) {
            new += usize::from(replay(disk, &mut work, &mut scratch, &mut r, None));
        }
        assert!(new > 0 && new < a);
        let active = d.stable.clone();
        d.reset_trace(true);
        live.checkpoint_cached(&mut d, &cache, &mut scratch, false)
            .unwrap();
        assert_eq!(d.flushes, 2);
        exact(&d, true);
        let b = d.cuts.len();
        for disk in d.cuts.drain(..) {
            replay(disk, &mut work, &mut scratch, &mut r, Some(true));
        }
        let mut rr = Sim::cold(active);
        r.open_mode(&mut rr, D, false, true, &mut scratch).unwrap();
        mapping(&r).unwrap();
        rr.capture = true;
        r.recover_all(&mut rr, &mut work, &mut scratch).unwrap();
        let c = rr.cuts.len();
        for disk in rr.cuts.drain(..) {
            replay(disk, &mut work, &mut scratch, &mut r, Some(true));
        }
        println!("append cuts {a}, complete unacked {new}; HOME cuts {b}; recovery recuts {c}");
    }
    #[test]
    fn warm_active_and_clean_guards() {
        let (mut d, mut s, mut c, mut b) = init();
        stage(&mut s, &mut c);
        d.fail_ff = Some(2);
        assert_eq!(s.commit_draft(&mut d, &mut b, &c), Err(EIO));
        exact(&d, false);
        let mut r = Box::new(State::new());
        let mut work = vec![0; RECOVER_BYTES];
        r.open_mode(&mut d, D, false, true, &mut b).unwrap();
        assert_eq!(r.count(), 2);
        mapping(&r).unwrap();
        d.reset_trace(false);
        d.fail_ff = Some(1);
        assert_eq!(r.recover_all(&mut d, &mut work, &mut b), Err(EIO));
        assert_eq!(d.trace, vec![('F', 0)]);
        exact(&d, false);
        d.reset_trace(false);
        r.recover_all(&mut d, &mut work, &mut b).unwrap();
        assert_eq!(d.trace[0], ('F', 0));
        exact(&d, true);
        // Start fresh active, fail last clean selector flush after HOME stable.
        let (mut d, mut s, mut c, mut b) = init();
        stage(&mut s, &mut c);
        s.commit_draft(&mut d, &mut b, &c).unwrap();
        d.reset_trace(false);
        d.fail_ff = Some(2);
        assert_eq!(s.checkpoint_cached(&mut d, &c, &mut b, false), Err(EIO));
        exact(&d, true);
        r.open_mode(&mut d, D, false, true, &mut b).unwrap();
        assert_eq!(r.count(), 0);
        let durable_active = d.stable.clone();
        d.reset_trace(false);
        d.fail_ff = Some(1);
        assert_eq!(r.recover_all(&mut d, &mut work, &mut b), Err(EIO));
        assert_eq!(d.trace, vec![('F', 0)]);
        // Counterexample without stabilization: normal old durable ACTIVE still
        // references the descriptor overwritten by early reuse of visible CLEAN.
        let mut unguarded = durable_active;
        unguarded.insert(D.block(2).unwrap(), Box::new([0xab; BLOCK]));
        let mut cold = Sim::cold(unguarded);
        assert_eq!(r.open_mode(&mut cold, D, false, true, &mut b), Err(EUCLEAN));
        r.open_mode(&mut d, D, false, true, &mut b).unwrap();
        d.reset_trace(false);
        r.recover_all(&mut d, &mut work, &mut b).unwrap();
        assert_eq!(d.trace, vec![('F', 0)]);
        stage(&mut r, &mut c);
        r.commit_draft(&mut d, &mut b, &c).unwrap();
        exact(&d, true);
    }
    #[test]
    fn selected_corruption_and_wrong_mapping_fail_before_home() {
        let (mut d, mut s, mut c, mut b) = init();
        stage(&mut s, &mut c);
        s.commit_draft(&mut d, &mut b, &c).unwrap();
        let stable = d.stable.clone();
        for p in [D.block(2).unwrap(), D.data(1).unwrap()] {
            let mut raw = stable.clone();
            raw.get_mut(&p).unwrap()[199] ^= 1;
            let mut bad = Sim::cold(raw);
            let mut r = Box::new(State::new());
            assert_eq!(r.open_mode(&mut bad, D, false, true, &mut b), Err(EUCLEAN));
            assert_eq!(bad.writes, 0);
        }
        let (mut d, mut s, mut c, mut b) = init();
        s.begin_draft(1, 1).unwrap();
        s.add_member(64, 1, 0, BLOCK as u64, &[PH[1]], &post(0), &mut c)
            .unwrap();
        s.commit_draft(&mut d, &mut b, &c).unwrap();
        let mut r = Box::new(State::new());
        let mut cold = Sim::cold(d.stable);
        r.open_mode(&mut cold, D, false, true, &mut b).unwrap();
        assert_eq!(mapping(&r), Err(EUCLEAN));
        assert_eq!(cold.writes, 0);
    }
    #[test]
    fn preflight_shape_alias_and_generation() {
        let (mut d, mut s, mut c, mut b) = init();
        assert_eq!(s.begin_draft(129, 4096), Err(EINVAL));
        assert_eq!(s.begin_draft(128, 4097), Err(EINVAL));
        s.begin_draft(2, 2).unwrap();
        s.add_member(64, 1, 0, BLOCK as u64, &[PH[0]], &post(0), &mut c)
            .unwrap();
        s.add_member(
            64,
            1,
            BLOCK as u64,
            BLOCK as u64,
            &[PH[0]],
            &post(1),
            &mut c,
        )
        .unwrap();
        assert_eq!(s.commit_draft(&mut d, &mut b, &c), Err(EUCLEAN));
        assert!(d.trace.is_empty());
        s.begin_draft(2, 2).unwrap();
        s.add_member(64, 1, 0, BLOCK as u64, &[PH[0]], &post(0), &mut c)
            .unwrap();
        assert_eq!(
            s.add_member(64, 1, 0, BLOCK as u64, &[PH[1]], &post(1), &mut c),
            Err(EUCLEAN)
        );
        assert_eq!(
            s.add_member(
                65,
                1,
                BLOCK as u64,
                BLOCK as u64,
                &[PH[1]],
                &post(1),
                &mut c
            ),
            Err(EUCLEAN)
        );
        assert!(d.trace.is_empty());
        s.begin_draft(2, 3).unwrap();
        assert_eq!(
            s.add_member(64, 1, 0, BLOCK as u64, &[D.base], &post(0), &mut c),
            Err(EUCLEAN)
        );
        assert!(d.trace.is_empty());
        stage(&mut s, &mut c);
        s.commit_draft(&mut d, &mut b, &c).unwrap();
        assert_eq!(s.begin_draft(1, 1), Err(EOPNOTSUPP));
        let mut exhausted = Sim::new();
        let clean = Selector::clean(u64::MAX - 1);
        clean.encode(&D, &mut b).unwrap();
        exhausted
            .stable
            .insert(D.block(clean.slot().unwrap()).unwrap(), Box::new(b));
        s.open_mode(&mut exhausted, D, false, true, &mut b).unwrap();
        assert_eq!(s.begin_draft(1, 1), Err(OVERFLOW));
        assert!(exhausted.trace.is_empty());
    }
    #[test]
    fn max_4096_pages_exact_cost_and_overlay() {
        let (mut d, mut s, mut c, mut b) = init();
        s.begin_draft(ARENA_MEMBERS, ARENA_PAGES).unwrap();
        let home = 40 * 1024 * 1024u64;
        let mut plan = [0; MAX];
        let mut data = vec![0; WORK];
        for i in 0..ARENA_MEMBERS {
            for j in 0..MAX {
                plan[j] = home + ((i * MAX + j) * BLOCK) as u64;
                data[j * BLOCK..(j + 1) * BLOCK].fill(((i + j) % 251 + 1) as u8);
            }
            s.add_member(64, 1, (i * WORK) as u64, WORK as u64, &plan, &data, &mut c)
                .unwrap();
        }
        s.commit_draft(&mut d, &mut b, &c).unwrap();
        assert_eq!(
            (s.stat(1), s.stat(2), s.stat(4), d.flushes, d.writes),
            (128, 4114, 18, 2, 4115)
        );
        assert_eq!(d.block(home), [0; BLOCK]);
        let mut out = [0; BLOCK];
        s.read_visible(&mut d, &c, home, &mut out).unwrap();
        assert_eq!(out, [1; BLOCK]);
        let end = home + ((ARENA_PAGES - 1) * BLOCK) as u64;
        s.read_visible(&mut d, &c, end, &mut out).unwrap();
        assert_eq!(out, [159; BLOCK]);
        s.checkpoint_cached(&mut d, &c, &mut b, false).unwrap();
        assert_eq!((d.writes, d.flushes, s.count()), (8212, 4, 0));
        for i in 0..ARENA_MEMBERS {
            for j in 0..MAX {
                assert_eq!(
                    d.block(home + ((i * MAX + j) * BLOCK) as u64),
                    [((i + j) % 251 + 1) as u8; BLOCK]
                );
            }
        }
        println!("actual core MAX 4096 pages, 128 members, 18 header pages, {} write blocks/{} stable edges; State {} bytes",d.writes,d.flushes,core::mem::size_of::<State>());
        assert!(core::mem::size_of::<State>() <= 256 * 1024);
    }
}
