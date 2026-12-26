//! Independent strict single-active 16MiB WB arena reference.
//! Model of durability after pagecache capture, not actual kernel I/O.
#![allow(dead_code)]
use std::collections::{BTreeMap, BTreeSet};
const B: usize = 4096;
const MAX_MEMBER: usize = 32;
const MAX_MEMBERS: usize = 128;
const MAX_DATA: usize = 4096;
const HEAD_PAGES: usize = 18;
const ANCHOR_BLOCKS: usize = 2 + HEAD_PAGES + MAX_DATA;
const DATA_BASE: usize = 2 + HEAD_PAGES;
const HEAD: usize = 128;
const MEMBER: usize = 40;
const ITEM: usize = 16;
const CRC_AT: usize = B - 4;
const SERIAL: u64 = 0x45678912;
const ANCHOR: u64 = 80;
type Block = [u8; B];
type Result<T> = std::result::Result<T, Error>;
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Error {
    Invalid,
    Corrupt,
    Io,
    Latched,
    Busy,
    NeedDrain,
    Overflow,
}
const fn table() -> [u32; 256] {
    let mut t = [0; 256];
    let mut k = 0;
    while k < 256 {
        let mut c = k as u32;
        let mut j = 0;
        while j < 8 {
            c = (c >> 1) ^ if c & 1 != 0 { 0x82f63b78 } else { 0 };
            j += 1;
        }
        t[k] = c;
        k += 1;
    }
    t
}
const TAB: [u32; 256] = table();
fn crc(b: &[u8]) -> u32 {
    let mut c = 0xffffffff;
    for &v in b {
        c = (c >> 8) ^ TAB[((c ^ v as u32) & 255) as usize];
    }
    c ^ 0xffffffff
}
fn put16(b: &mut [u8], p: usize, v: u16) {
    b[p..p + 2].copy_from_slice(&v.to_le_bytes());
}
fn put32(b: &mut [u8], p: usize, v: u32) {
    b[p..p + 4].copy_from_slice(&v.to_le_bytes());
}
fn put64(b: &mut [u8], p: usize, v: u64) {
    b[p..p + 8].copy_from_slice(&v.to_le_bytes());
}
fn get16(b: &[u8], p: usize) -> u16 {
    u16::from_le_bytes(b[p..p + 2].try_into().unwrap())
}
fn get32(b: &[u8], p: usize) -> u32 {
    u32::from_le_bytes(b[p..p + 4].try_into().unwrap())
}
fn get64(b: &[u8], p: usize) -> u64 {
    u64::from_le_bytes(b[p..p + 8].try_into().unwrap())
}
fn zeros(b: &[u8], p: usize, z: usize) -> Result<()> {
    if b[p..z].iter().any(|&v| v != 0) {
        Err(Error::Corrupt)
    } else {
        Ok(())
    }
}
fn seal(b: &mut Block) {
    let c = crc(&b[..CRC_AT]);
    put32(b, CRC_AT, c)
}
fn sealed(b: &Block) -> bool {
    crc(&b[..CRC_AT]) == get32(b, CRC_AT)
}
fn add(a: u64, b: u64) -> Result<u64> {
    a.checked_add(b).ok_or(Error::Overflow)
}
fn header_pages(n: usize, data: usize) -> Result<usize> {
    if n == 0 || n > MAX_MEMBERS || data < n || data > MAX_DATA || data > n * MAX_MEMBER {
        return Err(Error::Invalid);
    }
    let h = (HEAD + n * MEMBER + data * ITEM).div_ceil(B);
    if h > HEAD_PAGES {
        return Err(Error::Invalid);
    }
    Ok(h)
}
#[derive(Clone, Debug)]
struct File {
    seq: u16,
    size: u64,
    targets: Vec<u64>,
}
#[derive(Clone, Debug)]
struct Authority {
    files: BTreeMap<u64, File>,
}
impl Authority {
    fn synthetic(n: usize, multi: bool, tail: usize) -> Self {
        let files = if multi { 2 } else { 1 };
        let mut map = BTreeMap::new();
        let each = n / files;
        for i in 0..files {
            let targets = (0..each)
                .map(|p| ((32 * 1024 * 1024) + ((i * each + p) * 2 * B)) as u64)
                .collect();
            map.insert(
                36 + i as u64,
                File {
                    seq: 1,
                    size: (each * B - tail) as u64,
                    targets,
                },
            );
        }
        Self { files: map }
    }
    fn plan(&self, owner: u64, seq: u16, off: u64, len: u64) -> Result<Vec<u64>> {
        let f = self.files.get(&owner).ok_or(Error::Invalid)?;
        if owner < 16
            || owner == ANCHOR
            || seq == 0
            || seq != f.seq
            || len == 0
            || len > MAX_MEMBER as u64 * B as u64
        {
            return Err(Error::Invalid);
        }
        let end = add(off, len)?;
        if end > f.size {
            return Err(Error::Invalid);
        }
        let first = usize::try_from(off / B as u64).map_err(|_| Error::Overflow)?;
        let limit =
            usize::try_from(add(end, B as u64 - 1)? / B as u64).map_err(|_| Error::Overflow)?;
        let targets = f.targets.get(first..limit).ok_or(Error::Invalid)?;
        if targets.is_empty()
            || targets.len() > MAX_MEMBER
            || targets
                .iter()
                .any(|&p| p < (32 * 1024 * 1024) as u64 || !p.is_multiple_of(B as u64))
        {
            return Err(Error::Invalid);
        }
        Ok(targets.to_vec())
    }
}
#[derive(Clone, Debug, Eq, PartialEq)]
struct Member {
    owner: u64,
    seq: u16,
    off: u64,
    len: u64,
    plan: Vec<u64>,
    checks: Vec<u32>,
}
#[derive(Clone, Debug, Eq, PartialEq)]
struct Epoch {
    members: Vec<Member>,
    images: Vec<Block>,
}
impl Epoch {
    fn validate(&self, a: &Authority) -> Result<()> {
        header_pages(self.members.len(), self.images.len())?;
        let mut at = 0;
        let mut targets = BTreeSet::new();
        for m in &self.members {
            if a.plan(m.owner, m.seq, m.off, m.len)? != m.plan || m.plan.len() != m.checks.len() {
                return Err(Error::Corrupt);
            }
            for (p, c) in m.plan.iter().zip(&m.checks) {
                if !targets.insert(*p) || crc(self.images.get(at).ok_or(Error::Corrupt)?) != *c {
                    return Err(Error::Corrupt);
                }
                at += 1;
            }
        }
        if at != self.images.len() {
            return Err(Error::Corrupt);
        }
        Ok(())
    }
    fn header(&self, g: u64, a: &Authority) -> Result<Vec<Block>> {
        self.validate(a)?;
        let n = self.members.len();
        let data = self.images.len();
        let h = header_pages(n, data)?;
        let mut b = vec![0; h * B];
        b[..8].copy_from_slice(b"ARHDR002");
        put64(&mut b, 8, g);
        put64(&mut b, 16, SERIAL);
        put64(&mut b, 24, ANCHOR);
        put32(&mut b, 32, n as u32);
        put32(&mut b, 36, data as u32);
        put32(&mut b, 40, h as u32);
        put32(&mut b, 44, DATA_BASE as u32);
        put32(&mut b, 48, ANCHOR_BLOCKS as u32);
        let mut k = HEAD + n * MEMBER;
        for (i, m) in self.members.iter().enumerate() {
            let p = HEAD + i * MEMBER;
            put64(&mut b, p, m.owner);
            put16(&mut b, p + 8, m.seq);
            put64(&mut b, p + 16, m.off);
            put64(&mut b, p + 24, m.len);
            put32(&mut b, p + 32, m.plan.len() as u32);
            for (&t, &c) in m.plan.iter().zip(&m.checks) {
                put64(&mut b, k, t);
                put32(&mut b, k + 8, c);
                k += ITEM;
            }
        }
        Ok(b.chunks_exact(B).map(|x| x.try_into().unwrap()).collect())
    }
    fn decode(s: Selector, m: &Media, a: &Authority, bad: Option<usize>) -> Result<Self> {
        if !s.active {
            return Err(Error::Corrupt);
        }
        let mut b = Vec::new();
        for i in 0..s.headers as usize {
            if bad == Some(2 + i) {
                return Err(Error::Io);
            }
            b.extend_from_slice(m.arena.get(&(2 + i)).ok_or(Error::Corrupt)?);
        }
        if crc(&b) != s.check
            || &b[..8] != b"ARHDR002"
            || get64(&b, 8) != s.gen
            || get64(&b, 16) != SERIAL
            || get64(&b, 24) != ANCHOR
            || get32(&b, 32) != s.members as u32
            || get32(&b, 36) != s.data as u32
            || get32(&b, 40) != s.headers as u32
            || get32(&b, 44) != DATA_BASE as u32
            || get32(&b, 48) != ANCHOR_BLOCKS as u32
        {
            return Err(Error::Corrupt);
        }
        zeros(&b, 52, HEAD)?;
        let mut members = vec![];
        let mut at = HEAD + s.members as usize * MEMBER;
        let mut total = 0;
        let mut distinct = BTreeSet::new();
        for i in 0..s.members as usize {
            let p = HEAD + i * MEMBER;
            zeros(&b, p + 10, p + 16)?;
            zeros(&b, p + 36, p + 40)?;
            let owner = get64(&b, p);
            let seq = get16(&b, p + 8);
            let off = get64(&b, p + 16);
            let len = get64(&b, p + 24);
            let n = get32(&b, p + 32) as usize;
            let plan = a.plan(owner, seq, off, len).map_err(|_| Error::Corrupt)?;
            if n != plan.len() || total + n > s.data as usize {
                return Err(Error::Corrupt);
            }
            let mut checks = vec![];
            for &t in &plan {
                if get64(&b, at) != t || !distinct.insert(t) {
                    return Err(Error::Corrupt);
                }
                checks.push(get32(&b, at + 8));
                zeros(&b, at + 12, at + 16)?;
                at += ITEM;
                total += 1;
            }
            members.push(Member {
                owner,
                seq,
                off,
                len,
                plan,
                checks,
            });
        }
        if total != s.data as usize {
            return Err(Error::Corrupt);
        }
        zeros(&b, at, b.len())?;
        let mut images = vec![];
        for i in 0..total {
            let p = DATA_BASE + i;
            if bad == Some(p) {
                return Err(Error::Io);
            }
            images.push(*m.arena.get(&p).ok_or(Error::Corrupt)?);
        }
        let e = Self { members, images };
        e.validate(a).map_err(|_| Error::Corrupt)?;
        Ok(e)
    }
    fn home_plan(&self) -> Vec<(u64, Block)> {
        self.members
            .iter()
            .flat_map(|m| m.plan.iter().copied())
            .zip(self.images.iter().copied())
            .collect()
    }
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Selector {
    gen: u64,
    slot: u16,
    active: bool,
    headers: u16,
    members: u16,
    data: u16,
    check: u32,
}
impl Selector {
    fn clean(gen: u64, slot: u16) -> Self {
        Self {
            gen,
            slot,
            active: false,
            headers: 0,
            members: 0,
            data: 0,
            check: 0,
        }
    }
    fn valid(&self) -> Result<()> {
        if self.gen == 0 || self.slot > 1 || (self.gen - 1) % 2 != self.slot as u64 {
            return Err(Error::Corrupt);
        }
        // Single arena alternates active odd and clean even after initial pair.
        if self.gen >= 2 && self.active == self.gen.is_multiple_of(2) {
            return Err(Error::Corrupt);
        }
        if self.active {
            if self.gen < 3
                || header_pages(self.members as usize, self.data as usize)
                    .map_err(|_| Error::Corrupt)?
                    != self.headers as usize
            {
                return Err(Error::Corrupt);
            }
        } else if self.headers != 0 || self.members != 0 || self.data != 0 || self.check != 0 {
            return Err(Error::Corrupt);
        }
        Ok(())
    }
    fn encode(&self) -> Result<Block> {
        self.valid()?;
        let mut b = [0; B];
        b[..8].copy_from_slice(b"ARSEL002");
        put64(&mut b, 8, self.gen);
        put16(&mut b, 16, self.slot);
        put16(&mut b, 18, u16::from(self.active));
        put16(&mut b, 20, self.headers);
        put16(&mut b, 22, self.members);
        put16(&mut b, 24, self.data);
        put32(&mut b, 28, self.check);
        put64(&mut b, 32, SERIAL);
        put64(&mut b, 40, ANCHOR);
        put32(&mut b, 48, ANCHOR_BLOCKS as u32);
        put32(&mut b, 52, DATA_BASE as u32);
        seal(&mut b);
        Ok(b)
    }
    fn decode(b: &Block, slot: u16) -> Result<Option<Self>> {
        if !sealed(b) {
            return Ok(None);
        }
        if &b[..8] != b"ARSEL002"
            || get64(b, 32) != SERIAL
            || get64(b, 40) != ANCHOR
            || get32(b, 48) != ANCHOR_BLOCKS as u32
            || get32(b, 52) != DATA_BASE as u32
        {
            return Err(Error::Corrupt);
        }
        zeros(b, 26, 28)?;
        zeros(b, 56, CRC_AT)?;
        let active = match get16(b, 18) {
            0 => false,
            1 => true,
            _ => return Err(Error::Corrupt),
        };
        let s = Self {
            gen: get64(b, 8),
            slot: get16(b, 16),
            active,
            headers: get16(b, 20),
            members: get16(b, 22),
            data: get16(b, 24),
            check: get32(b, 28),
        };
        s.valid()?;
        if s.slot != slot {
            return Err(Error::Corrupt);
        }
        Ok(Some(s))
    }
}
#[derive(Clone, Debug, Eq, PartialEq)]
struct Media {
    w: [Block; 2],
    arena: BTreeMap<usize, Block>,
    home: BTreeMap<u64, Block>,
}
#[derive(Clone, Debug, Eq, PartialEq)]
struct State {
    s: Selector,
    active: Option<Epoch>,
}
impl State {
    fn load(m: &Media, a: &Authority, bad: Option<usize>, bad_selector: bool) -> Result<Self> {
        if bad_selector {
            return Err(Error::Io);
        }
        let x = Selector::decode(&m.w[0], 0)?;
        let y = Selector::decode(&m.w[1], 1)?;
        let s = match (x, y) {
            (Some(x), Some(y)) => {
                let (old, new) = if x.gen < y.gen { (x, y) } else { (y, x) };
                if add(old.gen, 1)? != new.gen {
                    return Err(Error::Corrupt);
                }
                new
            }
            (Some(x), None) | (None, Some(x)) => x,
            (None, None) => return Err(Error::Corrupt),
        };
        if s.gen < 2 {
            return Err(Error::Corrupt);
        }
        // Only selected ACTIVE rich descriptor and DATA required. Stale
        // active selector may name arena bytes currently overwritten after CLEAN.
        let active = if s.active {
            Some(Epoch::decode(s, m, a, bad)?)
        } else {
            None
        };
        Ok(Self { s, active })
    }
    fn visible(&self, m: &Media, home: u64) -> Result<Block> {
        if let Some(e) = &self.active {
            let mut at = 0;
            for r in &e.members {
                if let Some(i) = r.plan.iter().position(|&p| p == home) {
                    return e.images.get(at + i).copied().ok_or(Error::Corrupt);
                }
                at += r.plan.len();
            }
        }
        m.home.get(&home).copied().ok_or(Error::Invalid)
    }
}
#[derive(Clone)]
struct Write {
    owner: u64,
    seq: u16,
    off: u64,
    bytes: Vec<u8>,
}
fn capture(s: &State, m: &Media, a: &Authority, writes: &[Write]) -> Result<Epoch> {
    if writes.is_empty() || writes.len() > MAX_MEMBERS {
        return Err(Error::Invalid);
    }
    // If active, reserve its clean retirement + new active + new clean;
    // otherwise reserve new active + final clean. No overflow after capture.
    add(s.s.gen, if s.active.is_some() { 3 } else { 2 })?;
    let mut plans = vec![];
    let mut seen = BTreeSet::new();
    let mut total = 0;
    for w in writes {
        let p = a.plan(w.owner, w.seq, w.off, w.bytes.len() as u64)?;
        total += p.len();
        if total > MAX_DATA || p.iter().any(|&x| !seen.insert(x)) {
            return Err(Error::Invalid);
        }
        plans.push(p);
    }
    header_pages(writes.len(), total)?;
    // Only after every original range and alias preflight capture bounded
    // immutable complete postimages, including partial edges and EOF slack.
    let mut images = vec![];
    let mut members = vec![];
    for (w, p) in writes.iter().zip(plans) {
        let mut blocks: Vec<_> = p
            .iter()
            .map(|&home| s.visible(m, home))
            .collect::<Result<_>>()?;
        let start = (w.off % B as u64) as usize;
        for (i, &v) in w.bytes.iter().enumerate() {
            let off = start + i;
            blocks[off / B][off % B] = v;
        }
        let checks = blocks.iter().map(|x| crc(x)).collect();
        images.extend(blocks);
        members.push(Member {
            owner: w.owner,
            seq: w.seq,
            off: w.off,
            len: w.bytes.len() as u64,
            plan: p,
            checks,
        });
    }
    let e = Epoch { members, images };
    e.validate(a)?;
    Ok(e)
}
#[derive(Clone, Copy, Debug)]
enum Pub {
    Before,
    Volatile,
    FirstHalf,
    LastHalf,
    FullError,
    FlushOld,
    FlushNew,
    Ack,
}
const PUBS: [Pub; 8] = [
    Pub::Before,
    Pub::Volatile,
    Pub::FirstHalf,
    Pub::LastHalf,
    Pub::FullError,
    Pub::FlushOld,
    Pub::FlushNew,
    Pub::Ack,
];
enum Cut {
    Partial(Vec<u8>),
    StableError,
    Publish(Pub),
}
#[derive(Clone, Copy)]
enum Guard {
    FailBefore,
    FailAfter,
    Ack,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Event {
    Header,
    Data,
    Home,
    Selector,
    Flush,
    Guard,
}
#[derive(Clone)]
struct Sim {
    disk: Media,
    live: Media,
    events: Vec<Event>,
}
fn persist(old: &mut Block, new: &Block, mode: u8) {
    match mode {
        0 => (),
        1 => *old = *new,
        2 => old[..B / 2].copy_from_slice(&new[..B / 2]),
        3 => old[B / 2..].copy_from_slice(&new[B / 2..]),
        _ => panic!("invalid cut"),
    }
}
impl Sim {
    fn blank(a: &Authority) -> Self {
        let home = a
            .files
            .values()
            .flat_map(|f| f.targets.iter().map(|&p| (p, [0; B])))
            .collect();
        let disk = Media {
            w: [[0; B]; 2],
            arena: BTreeMap::new(),
            home,
        };
        Self {
            live: disk.clone(),
            disk,
            events: vec![],
        }
    }
    fn format(&mut self, first: Pub, second: Pub) -> Result<()> {
        if self.live.w.iter().flatten().any(|&v| v != 0)
            || self.live.arena.values().any(|x| x.iter().any(|&v| v != 0))
        {
            return Err(Error::Invalid);
        }
        self.publish(Selector::clean(1, 0), first)?;
        self.publish(Selector::clean(2, 1), second)
    }
    fn new(a: &Authority) -> Self {
        let mut s = Self::blank(a);
        s.format(Pub::Ack, Pub::Ack).unwrap();
        s.crash()
    }
    fn crash(mut self) -> Self {
        self.live = self.disk.clone();
        self.events.clear();
        self
    }
    fn guard(&mut self, g: Guard) -> Result<()> {
        self.events.push(Event::Guard);
        match g {
            Guard::FailBefore => Err(Error::Io),
            Guard::FailAfter => {
                self.disk = self.live.clone();
                Err(Error::Io)
            }
            Guard::Ack => {
                self.disk = self.live.clone();
                Ok(())
            }
        }
    }
    fn flush(&mut self) {
        self.events.push(Event::Flush);
        self.disk = self.live.clone();
    }
    fn arena(&mut self, w: &[(usize, Block)], modes: &[u8]) {
        assert_eq!(w.len(), modes.len());
        for ((p, b), &mode) in w.iter().zip(modes) {
            assert!(*p >= 2 && *p < ANCHOR_BLOCKS);
            self.events.push(if *p < DATA_BASE {
                Event::Header
            } else {
                Event::Data
            });
            self.live.arena.insert(*p, *b);
            persist(self.disk.arena.entry(*p).or_insert([0; B]), b, mode);
        }
    }
    fn home(&mut self, w: &[(u64, Block)], modes: &[u8]) {
        assert_eq!(w.len(), modes.len());
        for ((p, b), &mode) in w.iter().zip(modes) {
            self.events.push(Event::Home);
            self.live.home.insert(*p, *b);
            persist(self.disk.home.get_mut(p).unwrap(), b, mode);
        }
    }
    fn publish(&mut self, s: Selector, cut: Pub) -> Result<()> {
        let b = s.encode()?;
        let i = s.slot as usize;
        self.events.push(Event::Selector);
        match cut {
            Pub::Before => Err(Error::Io),
            Pub::Volatile => {
                self.live.w[i] = b;
                Err(Error::Io)
            }
            Pub::FirstHalf | Pub::LastHalf => {
                persist(
                    &mut self.disk.w[i],
                    &b,
                    if matches!(cut, Pub::FirstHalf) { 2 } else { 3 },
                );
                self.live.w[i] = self.disk.w[i];
                Err(Error::Io)
            }
            Pub::FullError => {
                self.live.w[i] = b;
                self.disk.w[i] = b;
                Err(Error::Io)
            }
            Pub::FlushOld => {
                self.live.w[i] = b;
                self.events.push(Event::Flush);
                Err(Error::Io)
            }
            Pub::FlushNew => {
                self.live.w[i] = b;
                self.flush();
                Err(Error::Io)
            }
            Pub::Ack => {
                self.live.w[i] = b;
                self.flush();
                Ok(())
            }
        }
    }
}
#[derive(Debug)]
struct Session {
    state: State,
    stage: Option<Epoch>,
    failed: bool,
}
impl Session {
    fn open(d: &mut Sim, a: &Authority, g: Guard) -> Result<Self> {
        let state = State::load(&d.live, a, None, false)?;
        d.guard(g)?;
        Ok(Self {
            state,
            stage: None,
            failed: false,
        })
    }
    fn visible(&self, d: &Sim, p: u64) -> Result<Block> {
        if self.failed {
            return Err(Error::Latched);
        }
        self.state.visible(&d.live, p)
    }
    fn capture(&mut self, d: &Sim, a: &Authority, w: &[Write]) -> Result<()> {
        if self.failed {
            return Err(Error::Latched);
        }
        if self.stage.is_some() {
            return Err(Error::Busy);
        }
        self.stage = Some(capture(&self.state, &d.live, a, w)?);
        Ok(())
    }
    fn draft(&self, a: &Authority) -> Result<(Selector, Vec<(usize, Block)>)> {
        if self.failed {
            return Err(Error::Latched);
        }
        if self.state.active.is_some() {
            return Err(Error::NeedDrain);
        }
        let e = self.stage.as_ref().ok_or(Error::Invalid)?;
        let g = add(self.state.s.gen, 1)?;
        add(g, 1)?;
        let h = e.header(g, a)?;
        let s = Selector {
            gen: g,
            slot: 1 - self.state.s.slot,
            active: true,
            headers: h.len() as u16,
            members: e.members.len() as u16,
            data: e.images.len() as u16,
            check: crc(&h.concat()),
        };
        s.encode()?;
        let w = h
            .into_iter()
            .enumerate()
            .map(|(i, b)| (2 + i, b))
            .chain(
                e.images
                    .iter()
                    .copied()
                    .enumerate()
                    .map(|(i, b)| (DATA_BASE + i, b)),
            )
            .collect();
        Ok((s, w))
    }
    fn commit(&mut self, d: &mut Sim, a: &Authority, cut: Cut) -> Result<()> {
        let (s, w) = self.draft(a)?;
        let r = match cut {
            Cut::Partial(ref modes) => {
                d.arena(&w, modes);
                Err(Error::Io)
            }
            Cut::StableError => {
                d.arena(&w, &vec![1; w.len()]);
                d.flush();
                Err(Error::Io)
            }
            Cut::Publish(p) => {
                d.arena(&w, &vec![1; w.len()]);
                d.flush();
                d.publish(s, p)
            }
        };
        if r.is_ok() {
            self.state = State {
                s,
                active: self.stage.take(),
            };
        } else {
            self.failed = true;
        }
        r
    }
    fn drain(&mut self, d: &mut Sim, a: &Authority, cut: Cut) -> Result<()> {
        if self.failed {
            return Err(Error::Latched);
        }
        let Some(active) = &self.state.active else {
            return Ok(());
        };
        // Every original member map and all DATA CRC BEFORE first HOME.
        active.validate(a)?;
        let w = active.home_plan();
        let s = Selector::clean(add(self.state.s.gen, 1)?, 1 - self.state.s.slot);
        s.encode()?;
        let r = match cut {
            Cut::Partial(ref modes) => {
                d.home(&w, modes);
                Err(Error::Io)
            }
            Cut::StableError => {
                d.home(&w, &vec![1; w.len()]);
                d.flush();
                Err(Error::Io)
            }
            Cut::Publish(p) => {
                d.home(&w, &vec![1; w.len()]);
                d.flush();
                d.publish(s, p)
            }
        };
        if r.is_ok() {
            self.state = State { s, active: None };
        } else {
            self.failed = true;
        }
        r
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    fn pattern(n: usize, seed: u64) -> Vec<u8> {
        let mut x = seed + 1;
        (0..n)
            .map(|_| {
                x = x.wrapping_mul(6364136223846793005).wrapping_add(1);
                (x >> 32) as u8
            })
            .collect()
    }
    fn write(owner: u64, off: usize, len: usize, seed: u64) -> Write {
        Write {
            owner,
            seq: 1,
            off: off as u64,
            bytes: pattern(len, seed),
        }
    }
    fn view(s: &Session, d: &Sim, a: &Authority) -> BTreeMap<u64, Block> {
        a.files
            .values()
            .flat_map(|f| f.targets.iter().map(|&p| (p, s.visible(d, p).unwrap())))
            .collect()
    }
    fn cold(mut d: Sim, a: &Authority) -> BTreeMap<u64, Block> {
        d = d.crash();
        let mut s = Session::open(&mut d, a, Guard::Ack).unwrap();
        let w = view(&s, &d, a);
        s.drain(&mut d, a, Cut::Publish(Pub::Ack)).unwrap();
        assert_eq!(d.disk.home, w);
        assert!(!State::load(&d.disk, a, None, false).unwrap().s.active);
        w
    }
    fn expect(mut m: BTreeMap<u64, Block>, e: &Epoch) -> BTreeMap<u64, Block> {
        for (p, b) in e.home_plan() {
            m.insert(p, b);
        }
        m
    }
    // Independent byte oracle patches only the caller's exact logical
    // intervals into prior physical HOME bytes, including EOF slack.
    fn literal_patch(
        mut m: BTreeMap<u64, Block>,
        a: &Authority,
        w: &[Write],
    ) -> BTreeMap<u64, Block> {
        for x in w {
            let f = &a.files[&x.owner];
            let mut off = x.off as usize;
            let mut consumed = 0;
            while consumed < x.bytes.len() {
                let p = f.targets[off / B];
                let inner = off % B;
                let n = (B - inner).min(x.bytes.len() - consumed);
                m.get_mut(&p).unwrap()[inner..inner + n]
                    .copy_from_slice(&x.bytes[consumed..consumed + n]);
                consumed += n;
                off += n;
            }
        }
        m
    }
    fn ack(s: &mut Session, d: &mut Sim, a: &Authority, w: &[Write]) {
        s.capture(d, a, w).unwrap();
        s.commit(d, a, Cut::Publish(Pub::Ack)).unwrap();
    }
    #[test]
    fn arbitrary_arena_payload_header_selector_cuts_through_reuse() {
        let a = Authority::synthetic(6, false, 0);
        let mut base = Sim::new(&a);
        let mut cuts = 0;
        for i in 0..10 {
            let w = [write(36, B / 2, 2 * B, i + 1)];
            let old = cold(base.clone(), &a);
            let guard = Session::open(&mut base, &a, Guard::Ack).unwrap();
            let want = literal_patch(old.clone(), &a, &w);
            assert_eq!(
                want,
                expect(
                    old.clone(),
                    &capture(&guard.state, &base.live, &a, &w).unwrap()
                )
            );
            for mask in 0..256 {
                let mut d = base.clone();
                let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
                s.capture(&d, &a, &w).unwrap();
                assert_eq!(s.draft(&a).unwrap().1.len(), 4);
                let modes = (0..4).map(|j| ((mask >> (2 * j)) & 3) as u8).collect();
                assert_eq!(s.commit(&mut d, &a, Cut::Partial(modes)), Err(Error::Io));
                assert_eq!(cold(d, &a), old);
                cuts += 1;
            }
            let mut d = base.clone();
            let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
            s.capture(&d, &a, &w).unwrap();
            assert_eq!(s.commit(&mut d, &a, Cut::StableError), Err(Error::Io));
            assert_eq!(cold(d, &a), old);
            cuts += 1;
            for p in PUBS {
                let mut d = base.clone();
                let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
                s.capture(&d, &a, &w).unwrap();
                let r = s.commit(&mut d, &a, Cut::Publish(p));
                assert_eq!(r.is_ok(), matches!(p, Pub::Ack));
                assert_eq!(
                    cold(d.clone(), &a),
                    if matches!(p, Pub::FullError | Pub::FlushNew | Pub::Ack) {
                        want.clone()
                    } else {
                        old.clone()
                    }
                );
                cuts += 1;
                let warm = Session::open(&mut d, &a, Guard::Ack).unwrap();
                assert_eq!(cold(d.clone(), &a), view(&warm, &d, &a));
            }
            let mut s = Session::open(&mut base, &a, Guard::Ack).unwrap();
            ack(&mut s, &mut base, &a, &w);
            s.drain(&mut base, &a, Cut::Publish(Pub::Ack)).unwrap();
            base = base.crash();
        }
        assert_eq!(cuts, 2650);
        println!("ordinary separate header+3 DATA+selector cuts={cuts}");
    }
    #[test]
    fn active_stage_backpressure_old_drain_failure_and_partial() {
        let a = Authority::synthetic(8, true, 17);
        let mut d = Sim::new(&a);
        let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
        ack(
            &mut s,
            &mut d,
            &a,
            &[write(36, 0, 2 * B, 1), write(37, 3 * B, B - 17, 2)],
        );
        let prior = view(&s, &d, &a);
        let mut w = [write(36, B - 7, B + 17, 3), write(37, 3 * B + 7, 19, 4)];
        let before = d.disk.clone();
        d.events.clear();
        s.capture(&d, &a, &w).unwrap();
        let staged = s.stage.clone().unwrap();
        let want = literal_patch(prior.clone(), &a, &w);
        assert_eq!(want, expect(prior.clone(), &staged));
        // Original active EOF partial left its native raw 17-byte slack.
        let tail = *a.files[&37].targets.last().unwrap();
        assert_eq!(&prior[&tail][B - 17..], &[0; 17]);
        assert_eq!(&want[&tail][B - 17..], &[0; 17]);
        w[0].bytes.fill(0x55);
        assert_eq!(s.stage.as_ref(), Some(&staged)); // caller memory not borrowed
        assert_eq!(s.capture(&d, &a, &w), Err(Error::Busy));
        assert_eq!(
            s.commit(&mut d, &a, Cut::Publish(Pub::Ack)),
            Err(Error::NeedDrain)
        );
        assert_eq!(d.disk, before);
        assert!(d.events.is_empty());
        assert_eq!(view(&s, &d, &a), prior);
        let mut bad = d.clone();
        let mut t = Session::open(&mut bad, &a, Guard::Ack).unwrap();
        t.capture(&bad, &a, &w).unwrap();
        bad.events.clear();
        assert_eq!(
            t.drain(&mut bad, &a, Cut::Partial(vec![1, 2, 0])),
            Err(Error::Io)
        );
        assert_eq!(
            t.commit(&mut bad, &a, Cut::Publish(Pub::Ack)),
            Err(Error::Latched)
        );
        assert!(bad.events.iter().all(|e| *e == Event::Home));
        assert_eq!(cold(bad, &a), prior);
        s.drain(&mut d, &a, Cut::Publish(Pub::Ack)).unwrap();
        assert_eq!(s.stage.as_ref(), Some(&staged));
        assert_eq!(view(&s, &d, &a), prior);
        s.commit(&mut d, &a, Cut::Publish(Pub::Ack)).unwrap();
        assert_eq!(cold(d, &a), want);
    }
    #[test]
    fn warm_active_without_guard_silent_old_new_violation_and_clean_reuse() {
        let a = Authority::synthetic(3, false, 0);
        let mut d = Sim::new(&a);
        let old = d.disk.home.clone();
        let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
        s.capture(&d, &a, &[write(36, 0, 3 * B, 1)]).unwrap();
        let new = expect(old.clone(), s.stage.as_ref().unwrap());
        assert_eq!(
            s.commit(&mut d, &a, Cut::Publish(Pub::Volatile)),
            Err(Error::Io)
        );
        let visible = State::load(&d.live, &a, None, false).unwrap();
        assert!(visible.s.active);
        assert!(!State::load(&d.disk, &a, None, false).unwrap().s.active);
        let mut bad = d.clone();
        bad.home(&visible.active.as_ref().unwrap().home_plan(), &[1, 2, 0]);
        let mixed = cold(bad, &a);
        assert_ne!(mixed, old);
        assert_ne!(mixed, new);
        let mut denied = d.clone();
        let disk = denied.disk.clone();
        denied.events.clear();
        assert!(matches!(
            Session::open(&mut denied, &a, Guard::FailBefore),
            Err(Error::Io)
        ));
        assert_eq!(denied.disk, disk);
        assert_eq!(denied.events, vec![Event::Guard]);
        let mut after = d.clone();
        assert!(matches!(
            Session::open(&mut after, &a, Guard::FailAfter),
            Err(Error::Io)
        ));
        assert_eq!(cold(after, &a), new);
        let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
        let mut recut = d.clone();
        let mut r = Session::open(&mut recut, &a, Guard::Ack).unwrap();
        assert_eq!(
            r.drain(&mut recut, &a, Cut::Partial(vec![1, 2, 0])),
            Err(Error::Io)
        );
        assert_eq!(cold(recut, &a), new);
        assert_eq!(
            s.drain(&mut d, &a, Cut::Publish(Pub::Volatile)),
            Err(Error::Io)
        );
        let clean = State::load(&d.live, &a, None, false).unwrap();
        assert!(!clean.s.active);
        assert!(State::load(&d.disk, &a, None, false).unwrap().s.active);
        let mut unguarded = Session {
            state: clean,
            stage: None,
            failed: false,
        };
        unguarded.capture(&d, &a, &[write(36, 0, B, 2)]).unwrap();
        let (_, w) = unguarded.draft(&a).unwrap();
        let mut bad = d.clone();
        bad.arena(&w, &[1, 1]);
        assert!(matches!(
            State::load(&bad.disk, &a, None, false),
            Err(Error::Corrupt)
        ));
        let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
        assert!(!s.state.s.active);
        ack(&mut s, &mut d, &a, &[write(36, 0, B, 2)]);
        assert_eq!(cold(d.clone(), &a), view(&s, &d, &a));
    }
    #[test]
    fn all_home_clean_recuts_and_clean_external_handoff() {
        let a = Authority::synthetic(3, false, 0);
        let mut d = Sim::new(&a);
        let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
        ack(&mut s, &mut d, &a, &[write(36, 0, 3 * B, 11)]);
        let want = view(&s, &d, &a);
        let mut cuts = 0;
        for mask in 0..64 {
            let mut t = d.clone();
            let mut s = Session::open(&mut t, &a, Guard::Ack).unwrap();
            assert_eq!(
                s.drain(
                    &mut t,
                    &a,
                    Cut::Partial((0..3).map(|j| ((mask >> (j * 2)) & 3) as u8).collect())
                ),
                Err(Error::Io)
            );
            assert_eq!(cold(t, &a), want);
            cuts += 1;
        }
        for p in PUBS {
            let mut t = d.clone();
            let mut s = Session::open(&mut t, &a, Guard::Ack).unwrap();
            let r = s.drain(&mut t, &a, Cut::Publish(p));
            assert_eq!(r.is_ok(), matches!(p, Pub::Ack));
            assert_eq!(cold(t, &a), want);
            cuts += 1;
        }
        let mut t = d.clone();
        let mut r = Session::open(&mut t, &a, Guard::Ack).unwrap();
        assert_eq!(r.drain(&mut t, &a, Cut::StableError), Err(Error::Io));
        assert_eq!(cold(t, &a), want);
        cuts += 1;
        assert_eq!(cuts, 73);
        s.drain(&mut d, &a, Cut::Publish(Pub::Ack)).unwrap();
        let p = *d.disk.home.keys().next().unwrap();
        let v = [0x5e; B];
        d.disk.home.insert(p, v);
        d.live.home.insert(p, v);
        let mut want = want;
        want.insert(p, v);
        assert_eq!(cold(d, &a), want);
        println!("native HOME/clean recuts={cuts}");
    }
    #[test]
    fn independent_selected_header_data_corruption_eio_and_stale_ignore() {
        let a = Authority::synthetic(70, false, 0);
        let mut d = Sim::new(&a);
        let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
        ack(
            &mut s,
            &mut d,
            &a,
            &[write(36, 0, 32 * B, 1), write(36, 32 * B, 32 * B, 2)],
        );
        let active = s.state.s;
        for p in std::iter::once(2).chain(DATA_BASE..DATA_BASE + 64) {
            let mut t = d.clone();
            t.disk.arena.get_mut(&p).unwrap()[199] ^= 1;
            assert!(sealed(&t.disk.w[active.slot as usize]));
            assert!(matches!(
                State::load(&t.disk, &a, None, false),
                Err(Error::Corrupt)
            ));
            assert!(matches!(
                State::load(&d.disk, &a, Some(p), false),
                Err(Error::Io)
            ));
        }
        // Correctly resealed selector referring to a bit-corrupt descriptor is
        // still invalid native mapping; no semantic bypass via own checksum.
        let mut t = d.clone();
        let h = t.disk.arena.get_mut(&2).unwrap();
        h[HEAD + MEMBER * 2] ^= 1;
        let mut x = active;
        x.check = crc(h);
        t.disk.w[x.slot as usize] = x.encode().unwrap();
        assert!(matches!(
            State::load(&t.disk, &a, None, false),
            Err(Error::Corrupt)
        ));
        assert!(matches!(
            State::load(&d.disk, &a, None, true),
            Err(Error::Io)
        ));
        let want = view(&s, &d, &a);
        s.drain(&mut d, &a, Cut::Publish(Pub::Ack)).unwrap();
        d.disk.arena.get_mut(&2).unwrap()[199] ^= 1;
        d.disk.arena.get_mut(&DATA_BASE).unwrap()[199] ^= 1;
        assert_eq!(cold(d.clone(), &a), want);
        assert!(State::load(&d.disk, &a, Some(2), false).is_ok());
    }
    #[test]
    fn malformed_owner_alias_overlap_bounds_and_generation_pre_io() {
        let a = Authority::synthetic(64, false, 17);
        let mut d = Sim::new(&a);
        let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
        d.events.clear();
        let before = d.disk.clone();
        for w in [
            write(99, 0, B, 1),
            write(36, 0, 33 * B, 1),
            write(36, 64 * B - 17, 1, 1),
        ] {
            assert_eq!(s.capture(&d, &a, &[w]), Err(Error::Invalid));
        }
        assert_eq!(
            s.capture(&d, &a, &[write(36, 1, B, 1), write(36, B, 1, 2)]),
            Err(Error::Invalid)
        );
        assert!(s.stage.is_none());
        let mut alias = a.clone();
        alias.files.get_mut(&36).unwrap().targets[1] = alias.files[&36].targets[0];
        assert_eq!(
            s.capture(&d, &alias, &[write(36, 0, 2 * B, 1)]),
            Err(Error::Invalid)
        );
        assert_eq!(d.disk, before);
        assert!(d.events.is_empty());
        s.state.s = Selector::clean(u64::MAX - 1, 1);
        assert_eq!(
            s.capture(&d, &a, &[write(36, 0, B, 1)]),
            Err(Error::Overflow)
        );
        let mut blank = Sim::blank(&a);
        assert_eq!(blank.format(Pub::Ack, Pub::Before), Err(Error::Io));
        assert!(matches!(
            State::load(&blank.disk, &a, None, false),
            Err(Error::Corrupt)
        ));
        assert_eq!(blank.format(Pub::Ack, Pub::Ack), Err(Error::Invalid));
    }
    #[test]
    fn actual_max_4096_pages_128_members_exact_capacity_and_cost() {
        let a = Authority::synthetic(MAX_DATA, false, 0);
        let mut d = Sim::new(&a);
        let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
        d.events.clear();
        let w: Vec<_> = (0..MAX_MEMBERS)
            .map(|i| write(36, i * MAX_MEMBER * B, MAX_MEMBER * B, 100 + i as u64))
            .collect();
        s.capture(&d, &a, &w).unwrap();
        let e = s.stage.as_ref().unwrap();
        assert_eq!(e.members.len(), 128);
        assert_eq!(e.images.len(), 4096);
        let want = literal_patch(d.disk.home.clone(), &a, &w);
        assert_eq!(want, expect(d.disk.home.clone(), e));
        let (sel, blocks) = s.draft(&a).unwrap();
        assert_eq!(sel.headers, 18);
        assert_eq!(blocks.len(), 4114);
        assert_eq!(
            blocks
                .iter()
                .map(|(p, _)| p)
                .copied()
                .collect::<BTreeSet<_>>()
                .len(),
            4114
        );
        s.commit(&mut d, &a, Cut::Publish(Pub::Ack)).unwrap();
        assert_eq!(State::load(&d.disk, &a, None, false).unwrap(), s.state);
        assert_eq!(
            s.state.active.as_ref().unwrap().images.len() * B,
            16 * 1024 * 1024
        );
        // Required last descriptor page and last payload block independently checked.
        for p in [2 + HEAD_PAGES - 1, DATA_BASE + MAX_DATA - 1] {
            assert!(matches!(
                State::load(&d.disk, &a, Some(p), false),
                Err(Error::Io)
            ));
        }
        let mut bad = d.clone();
        bad.disk.arena.get_mut(&(2 + HEAD_PAGES - 1)).unwrap()[3] ^= 1;
        assert!(matches!(
            State::load(&bad.disk, &a, None, false),
            Err(Error::Corrupt)
        ));
        s.drain(&mut d, &a, Cut::Publish(Pub::Ack)).unwrap();
        assert_eq!(d.disk.home, want);
        let writes = d
            .events
            .iter()
            .filter(|e| {
                matches!(
                    e,
                    Event::Header | Event::Data | Event::Home | Event::Selector
                )
            })
            .count();
        let flush = d.events.iter().filter(|e| **e == Event::Flush).count();
        assert_eq!(writes, 8212);
        assert_eq!(flush, 4);
        println!(
            "full 16MiB exact: 4116 anchor blocks, {writes} written blocks={} sectors, {flush} FF",
            writes * 8
        );
    }
}
