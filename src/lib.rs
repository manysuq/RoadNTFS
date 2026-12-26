//! Strict immutable COW overlay root, pure independent reference.
//! Only private synthetic RAM blocks; no device/driver access.
#![allow(dead_code)]
use std::collections::{BTreeMap, BTreeSet};
const B: usize = 4096;
const POOL: u16 = 272;
const MAX_LIVE: usize = 224;
const MAX_UPDATE: usize = 32;
const MAX_META: usize = 4;
const CRC_AT: usize = B - 4;
const HEAD: usize = 128;
const ITEM: usize = 48;
const PER_PAGE: usize = (CRC_AT - HEAD) / ITEM;
const NONE: u16 = u16::MAX;
const VOLUME: u64 = 0x1234;
const ANCHOR: u64 = 80;
type Block = [u8; B];
type Result<T> = std::result::Result<T, Error>;
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Error {
    Invalid,
    Corrupt,
    Io,
    Latched,
    Overflow,
    NeedDrain,
}
const fn table() -> [u32; 256] {
    let mut t = [0; 256];
    let mut i = 0;
    while i < 256 {
        let mut c = i as u32;
        let mut j = 0;
        while j < 8 {
            c = (c >> 1) ^ if c & 1 != 0 { 0x82f63b78 } else { 0 };
            j += 1;
        }
        t[i] = c;
        i += 1;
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
fn put16(b: &mut Block, p: usize, v: u16) {
    b[p..p + 2].copy_from_slice(&v.to_le_bytes());
}
fn put32(b: &mut Block, p: usize, v: u32) {
    b[p..p + 4].copy_from_slice(&v.to_le_bytes());
}
fn put64(b: &mut Block, p: usize, v: u64) {
    b[p..p + 8].copy_from_slice(&v.to_le_bytes());
}
fn get16(b: &Block, p: usize) -> u16 {
    u16::from_le_bytes(b[p..p + 2].try_into().unwrap())
}
fn get32(b: &Block, p: usize) -> u32 {
    u32::from_le_bytes(b[p..p + 4].try_into().unwrap())
}
fn get64(b: &Block, p: usize) -> u64 {
    u64::from_le_bytes(b[p..p + 8].try_into().unwrap())
}
fn seal(b: &mut Block) -> u32 {
    let c = crc(&b[..CRC_AT]);
    put32(b, CRC_AT, c);
    c
}
fn sealed(b: &Block) -> bool {
    crc(&b[..CRC_AT]) == get32(b, CRC_AT)
}
fn zeros(b: &Block, a: usize, z: usize) -> Result<()> {
    if b[a..z].iter().any(|&v| v != 0) {
        Err(Error::Corrupt)
    } else {
        Ok(())
    }
}
fn next(g: u64) -> Result<u64> {
    g.checked_add(1).ok_or(Error::Overflow)
}
#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd)]
struct Key {
    owner: u64,
    seq: u16,
    logical: u64,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Native {
    home: u64,
    len: u16,
}
#[derive(Clone, Debug)]
struct Authority {
    map: BTreeMap<Key, Native>,
}
impl Authority {
    fn synthetic(n: usize) -> Self {
        let map = (0..n)
            .map(|i| {
                let owner = 36 + (i % 3) as u64;
                let key = Key {
                    owner,
                    seq: 1,
                    logical: ((i / 3) * B) as u64,
                };
                let t = Native {
                    home: (2048 + 2 * i) as u64 * B as u64,
                    len: if i % 17 == 0 {
                        (B - 17) as u16
                    } else {
                        B as u16
                    },
                };
                (key, t)
            })
            .collect();
        Self { map }
    }
    fn exact(&self, key: Key, home: u64, len: u16) -> Result<()> {
        if key.owner < 16
            || key.seq == 0
            || !key.logical.is_multiple_of(B as u64)
            || len == 0
            || len as usize > B
            || !home.is_multiple_of(B as u64)
            || self.map.get(&key) != Some(&Native { home, len })
        {
            return Err(Error::Corrupt);
        }
        Ok(())
    }
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Entry {
    key: Key,
    home: u64,
    len: u16,
    pool: u16,
    check: u32,
}
impl Entry {
    fn encode(&self, b: &mut Block, p: usize) {
        put64(b, p, self.key.owner);
        put16(b, p + 8, self.key.seq);
        put16(b, p + 10, self.len);
        put16(b, p + 12, self.pool);
        put64(b, p + 16, self.key.logical);
        put64(b, p + 24, self.home);
        put32(b, p + 32, self.check);
    }
    fn decode(b: &Block, p: usize, a: &Authority) -> Result<Self> {
        zeros(b, p + 14, p + 16)?;
        zeros(b, p + 36, p + ITEM)?;
        let e = Self {
            key: Key {
                owner: get64(b, p),
                seq: get16(b, p + 8),
                logical: get64(b, p + 16),
            },
            home: get64(b, p + 24),
            len: get16(b, p + 10),
            pool: get16(b, p + 12),
            check: get32(b, p + 32),
        };
        a.exact(e.key, e.home, e.len)?;
        if e.pool >= POOL {
            return Err(Error::Corrupt);
        }
        Ok(e)
    }
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Selector {
    gen: u64,
    slot: u16,
    root: u16,
    check: u32,
    count: u16,
}
impl Selector {
    fn clean(gen: u64, slot: u16) -> Self {
        Self {
            gen,
            slot,
            root: NONE,
            check: 0,
            count: 0,
        }
    }
    fn valid(&self) -> Result<()> {
        if self.gen == 0
            || self.slot > 1
            || (self.gen - 1) % 2 != self.slot as u64
            || self.count as usize > MAX_LIVE
            || (self.count == 0 && (self.root != NONE || self.check != 0))
            || (self.count != 0 && self.root >= POOL)
        {
            return Err(Error::Corrupt);
        }
        Ok(())
    }
    fn encode(&self) -> Result<Block> {
        self.valid()?;
        let mut b = [0; B];
        b[..8].copy_from_slice(b"COWRT002");
        put64(&mut b, 8, self.gen);
        put16(&mut b, 16, self.slot);
        put16(&mut b, 18, self.root);
        put32(&mut b, 20, self.check);
        put16(&mut b, 24, self.count);
        put64(&mut b, 32, VOLUME);
        put64(&mut b, 40, ANCHOR);
        put16(&mut b, 48, POOL);
        seal(&mut b);
        Ok(b)
    }
    fn decode(b: &Block, slot: u16) -> Result<Option<Self>> {
        if !sealed(b) {
            return Ok(None);
        }
        if &b[..8] != b"COWRT002"
            || get64(b, 32) != VOLUME
            || get64(b, 40) != ANCHOR
            || get16(b, 48) != POOL
        {
            return Err(Error::Corrupt);
        }
        zeros(b, 26, 32)?;
        zeros(b, 50, CRC_AT)?;
        let s = Self {
            gen: get64(b, 8),
            slot: get16(b, 16),
            root: get16(b, 18),
            check: get32(b, 20),
            count: get16(b, 24),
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
    p: BTreeMap<u16, Block>,
    home: BTreeMap<u64, Block>,
}
#[derive(Clone, Debug, Eq, PartialEq)]
struct State {
    s: Selector,
    map: BTreeMap<u64, Entry>,
    pages: Vec<u16>,
}
impl State {
    fn empty(s: Selector) -> Self {
        Self {
            s,
            map: BTreeMap::new(),
            pages: vec![],
        }
    }
    fn reach(&self) -> Result<BTreeSet<u16>> {
        let mut seen = BTreeSet::new();
        for &p in &self.pages {
            if p >= POOL || !seen.insert(p) {
                return Err(Error::Corrupt);
            }
        }
        for e in self.map.values() {
            if e.pool >= POOL || !seen.insert(e.pool) {
                return Err(Error::Corrupt);
            }
        }
        Ok(seen)
    }
    fn load(
        m: &Media,
        a: &Authority,
        bad_pool: Option<u16>,
        bad_witness: Option<u16>,
    ) -> Result<Self> {
        // An I/O error is not an ordinary torn witness.
        if bad_witness.is_some() {
            return Err(Error::Io);
        }
        let x = Selector::decode(&m.w[0], 0)?;
        let y = Selector::decode(&m.w[1], 1)?;
        let s = match (x, y) {
            (Some(x), Some(y)) => {
                let (old, new) = if x.gen < y.gen { (x, y) } else { (y, x) };
                if next(old.gen)? != new.gen {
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
        let mut state = Self::empty(s);
        if s.count == 0 {
            return Ok(state);
        }
        let mut page = s.root;
        let mut expect = s.check;
        let pages = (s.count as usize).div_ceil(PER_PAGE);
        if pages == 0 || pages > MAX_META {
            return Err(Error::Corrupt);
        }
        let mut previous = None;
        for i in 0..pages {
            if page >= POOL || state.pages.contains(&page) {
                return Err(Error::Corrupt);
            }
            if bad_pool == Some(page) {
                return Err(Error::Io);
            }
            let b = m.p.get(&page).ok_or(Error::Corrupt)?;
            if !sealed(b)
                || get32(b, CRC_AT) != expect
                || &b[..8] != b"COWMAP02"
                || get64(b, 8) != s.gen
                || get32(b, 16) as usize != i
                || get32(b, 20) as usize != pages
                || get32(b, 24) != s.count as u32
                || get16(b, 32) != page
                || get64(b, 40) != VOLUME
                || get64(b, 48) != ANCHOR
            {
                return Err(Error::Corrupt);
            }
            let n = (s.count as usize - i * PER_PAGE).min(PER_PAGE);
            if get32(b, 28) as usize != n {
                return Err(Error::Corrupt);
            }
            zeros(b, 56, HEAD)?;
            zeros(b, HEAD + n * ITEM, CRC_AT)?;
            state.pages.push(page);
            for j in 0..n {
                let e = Entry::decode(b, HEAD + j * ITEM, a)?;
                if previous.is_some_and(|p| e.home <= p) || state.map.insert(e.home, e).is_some() {
                    return Err(Error::Corrupt);
                }
                previous = Some(e.home);
            }
            page = get16(b, 34);
            expect = get32(b, 36);
        }
        if page != NONE || expect != 0 || state.map.len() != s.count as usize {
            return Err(Error::Corrupt);
        }
        state.reach()?;
        for e in state.map.values() {
            if bad_pool == Some(e.pool) {
                return Err(Error::Io);
            }
            if crc(m.p.get(&e.pool).ok_or(Error::Corrupt)?) != e.check {
                return Err(Error::Corrupt);
            }
        }
        Ok(state)
    }
}
#[derive(Clone)]
struct Update {
    key: Key,
    home: u64,
    len: u16,
    data: Block,
}
#[derive(Clone)]
struct Draft {
    state: State,
    writes: Vec<(u16, Block)>,
}
fn build(old: &State, a: &Authority, updates: &[Update]) -> Result<Draft> {
    if updates.is_empty() || updates.len() > MAX_UPDATE {
        return Err(Error::Invalid);
    }
    let gen = next(old.s.gen)?;
    next(gen)?; // reserve final clean before any I/O
    let slot = 1 - old.s.slot;
    let mut homes = BTreeSet::new();
    let mut map = old.map.clone();
    for u in updates {
        a.exact(u.key, u.home, u.len)?;
        if !homes.insert(u.home) {
            return Err(Error::Invalid);
        }
        if let Some(e) = map.get(&u.home) {
            if (e.key, e.len) != (u.key, u.len) {
                return Err(Error::Corrupt);
            }
        } else {
            map.insert(
                u.home,
                Entry {
                    key: u.key,
                    home: u.home,
                    len: u.len,
                    pool: NONE,
                    check: 0,
                },
            );
        }
    }
    if map.len() > MAX_LIVE {
        return Err(Error::NeedDrain);
    }
    let nmeta = map.len().div_ceil(PER_PAGE);
    let occupied = old.reach()?;
    // Old selected reachable closure remains immutable until new witness FF.
    let free: Vec<_> = (0..POOL)
        .filter(|x| !occupied.contains(x))
        .take(updates.len() + nmeta)
        .collect();
    if nmeta > MAX_META || free.len() != updates.len() + nmeta {
        return Err(Error::NeedDrain);
    }
    let mut writes = Vec::new();
    for (i, u) in updates.iter().enumerate() {
        let p = free[i];
        let e = Entry {
            key: u.key,
            home: u.home,
            len: u.len,
            pool: p,
            check: crc(&u.data),
        };
        map.insert(e.home, e);
        writes.push((p, u.data));
    }
    let pages = free[updates.len()..].to_vec();
    let entries: Vec<_> = map.values().copied().collect();
    let mut link = NONE;
    let mut fingerprint = 0;
    // Rich map pages are immutable independently encoded and fingerprinted.
    for i in (0..nmeta).rev() {
        let mut b = [0; B];
        b[..8].copy_from_slice(b"COWMAP02");
        put64(&mut b, 8, gen);
        put32(&mut b, 16, i as u32);
        put32(&mut b, 20, nmeta as u32);
        put32(&mut b, 24, entries.len() as u32);
        let rows = &entries[i * PER_PAGE..entries.len().min((i + 1) * PER_PAGE)];
        put32(&mut b, 28, rows.len() as u32);
        put16(&mut b, 32, pages[i]);
        put16(&mut b, 34, link);
        put32(&mut b, 36, fingerprint);
        put64(&mut b, 40, VOLUME);
        put64(&mut b, 48, ANCHOR);
        for (j, e) in rows.iter().enumerate() {
            e.encode(&mut b, HEAD + j * ITEM);
        }
        fingerprint = seal(&mut b);
        link = pages[i];
        writes.push((link, b));
    }
    let state = State {
        s: Selector {
            gen,
            slot,
            root: link,
            check: fingerprint,
            count: entries.len() as u16,
        },
        map,
        pages,
    };
    state.s.encode()?;
    state.reach()?;
    if writes.iter().any(|(p, _)| occupied.contains(p)) {
        return Err(Error::Corrupt);
    }
    Ok(Draft { state, writes })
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
#[derive(Clone, Copy, Debug)]
enum Guard {
    FailBefore,
    FailAfter,
    Ack,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Event {
    Pool,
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
        _ => panic!("invalid cut mode"),
    }
}
impl Sim {
    fn new(a: &Authority) -> Self {
        let home = a.map.values().map(|t| (t.home, [0; B])).collect();
        let disk = Media {
            w: [
                Selector::clean(1, 0).encode().unwrap(),
                Selector::clean(2, 1).encode().unwrap(),
            ],
            p: BTreeMap::new(),
            home,
        };
        Self {
            live: disk.clone(),
            disk,
            events: vec![],
        }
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
    fn pool(&mut self, w: &[(u16, Block)], modes: &[u8]) {
        assert_eq!(w.len(), modes.len());
        for ((p, b), &mode) in w.iter().zip(modes) {
            self.events.push(Event::Pool);
            self.live.p.insert(*p, *b);
            persist(self.disk.p.entry(*p).or_insert([0; B]), b, mode);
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
    fn flush(&mut self) {
        self.events.push(Event::Flush);
        self.disk = self.live.clone();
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
    failed: bool,
}
impl Session {
    fn open(d: &mut Sim, a: &Authority, g: Guard) -> Result<Self> {
        let state = State::load(&d.live, a, None, None)?;
        // Always stabilize selected witness/root before deriving allocation or HOME,
        // even where selected witness is CLEAN and no private data is pending.
        d.guard(g)?;
        Ok(Self {
            state,
            failed: false,
        })
    }
    fn visible(&self, d: &Sim, home: u64) -> Result<Block> {
        if self.failed {
            return Err(Error::Latched);
        }
        if let Some(e) = self.state.map.get(&home) {
            let b = *d.live.p.get(&e.pool).ok_or(Error::Corrupt)?;
            if crc(&b) != e.check {
                return Err(Error::Corrupt);
            }
            Ok(b)
        } else {
            d.live.home.get(&home).copied().ok_or(Error::Invalid)
        }
    }
    fn partial(
        &self,
        d: &Sim,
        a: &Authority,
        key: Key,
        offset: usize,
        bytes: &[u8],
    ) -> Result<Update> {
        let t = *a.map.get(&key).ok_or(Error::Invalid)?;
        let end = offset.checked_add(bytes.len()).ok_or(Error::Overflow)?;
        if bytes.is_empty() || end > t.len as usize {
            return Err(Error::Invalid);
        }
        let mut data = self.visible(d, t.home)?;
        data[offset..end].copy_from_slice(bytes);
        Ok(Update {
            key,
            home: t.home,
            len: t.len,
            data,
        })
    }
    fn append(&mut self, d: &mut Sim, a: &Authority, updates: &[Update], cut: Cut) -> Result<()> {
        if self.failed {
            return Err(Error::Latched);
        }
        let draft = build(&self.state, a, updates)?;
        let r = match cut {
            Cut::Partial(ref modes) => {
                d.pool(&draft.writes, modes);
                Err(Error::Io)
            }
            Cut::StableError => {
                d.pool(&draft.writes, &vec![1; draft.writes.len()]);
                d.flush();
                Err(Error::Io)
            }
            Cut::Publish(c) => {
                d.pool(&draft.writes, &vec![1; draft.writes.len()]);
                d.flush();
                d.publish(draft.state.s, c)
            }
        };
        if r.is_ok() {
            self.state = draft.state;
        } else {
            self.failed = true;
        }
        r
    }
    fn drain(&mut self, d: &mut Sim, cut: Cut) -> Result<()> {
        if self.failed {
            return Err(Error::Latched);
        }
        if self.state.map.is_empty() {
            return Ok(());
        }
        let s = Selector::clean(next(self.state.s.gen)?, 1 - self.state.s.slot);
        s.encode()?;
        let w = self
            .state
            .map
            .keys()
            .map(|&h| Ok((h, self.visible(d, h)?)))
            .collect::<Result<Vec<_>>>()?;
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
            Cut::Publish(c) => {
                d.home(&w, &vec![1; w.len()]);
                d.flush();
                d.publish(s, c)
            }
        };
        if r.is_ok() {
            self.state = State::empty(s);
        } else {
            self.failed = true;
        }
        r
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    fn pattern(seed: u64) -> Block {
        let mut b = [0; B];
        let mut x = seed + 1;
        for v in &mut b {
            x = x.wrapping_mul(6364136223846793005).wrapping_add(1);
            *v = (x >> 32) as u8;
        }
        b
    }
    fn updates(a: &Authority, start: usize, n: usize, step: u64) -> Vec<Update> {
        a.map
            .iter()
            .skip(start)
            .take(n)
            .enumerate()
            .map(|(i, (&key, t))| Update {
                key,
                home: t.home,
                len: t.len,
                data: pattern(step * 257 + i as u64),
            })
            .collect()
    }
    fn visible_all(s: &Session, d: &Sim, a: &Authority) -> BTreeMap<u64, Block> {
        a.map
            .values()
            .map(|t| (t.home, s.visible(d, t.home).unwrap()))
            .collect()
    }
    fn cold(mut d: Sim, a: &Authority) -> BTreeMap<u64, Block> {
        d = d.crash();
        let mut s = Session::open(&mut d, a, Guard::Ack).unwrap();
        let result = visible_all(&s, &d, a);
        s.drain(&mut d, Cut::Publish(Pub::Ack)).unwrap();
        assert_eq!(d.disk.home, result);
        assert!(State::load(&d.disk, a, None, None).unwrap().map.is_empty());
        result
    }
    fn expect(mut m: BTreeMap<u64, Block>, u: &[Update]) -> BTreeMap<u64, Block> {
        for x in u {
            m.insert(x.home, x.data);
        }
        m
    }
    fn ack(s: &mut Session, d: &mut Sim, a: &Authority, u: &[Update]) {
        s.append(d, a, u, Cut::Publish(Pub::Ack)).unwrap()
    }
    #[test]
    fn arbitrary_payload_and_selector_cuts_reuse() {
        let a = Authority::synthetic(9);
        let mut base = Sim::new(&a);
        let mut s = Session::open(&mut base, &a, Guard::Ack).unwrap();
        ack(&mut s, &mut base, &a, &updates(&a, 0, 3, 7));
        let mut count = 0;
        for step in 1..=10 {
            let u = updates(&a, step % 3, 2, step as u64 + 10);
            let old = cold(base.clone(), &a);
            let want = expect(old.clone(), &u);
            // Two DATA + one independent rich map page: 4^3 arbitrary persistence.
            for mask in 0..64 {
                let mut d = base.clone();
                let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
                let draft = build(&s.state, &a, &u).unwrap();
                assert_eq!(draft.writes.len(), 3);
                let modes = (0..3).map(|i| ((mask >> (2 * i)) & 3) as u8).collect();
                assert_eq!(
                    s.append(&mut d, &a, &u, Cut::Partial(modes)),
                    Err(Error::Io)
                );
                assert_eq!(cold(d, &a), old);
                count += 1;
            }
            let mut d = base.clone();
            let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
            assert_eq!(s.append(&mut d, &a, &u, Cut::StableError), Err(Error::Io));
            assert_eq!(cold(d, &a), old);
            count += 1;
            for p in PUBS {
                let mut d = base.clone();
                let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
                let r = s.append(&mut d, &a, &u, Cut::Publish(p));
                assert_eq!(r.is_ok(), matches!(p, Pub::Ack));
                let after = cold(d.clone(), &a);
                assert_eq!(
                    after,
                    if matches!(p, Pub::FullError | Pub::FlushNew | Pub::Ack) {
                        want.clone()
                    } else {
                        old.clone()
                    }
                );
                let mut denied = d.clone();
                assert!(matches!(
                    Session::open(&mut denied, &a, Guard::FailBefore),
                    Err(Error::Io)
                ));
                let warm = Session::open(&mut d, &a, Guard::Ack).unwrap();
                assert_eq!(cold(d.clone(), &a), visible_all(&warm, &d, &a));
                count += 1;
            }
            let mut s = Session::open(&mut base, &a, Guard::Ack).unwrap();
            ack(&mut s, &mut base, &a, &u);
            base = base.crash();
        }
        assert_eq!(count, 730);
        println!("ordinary immutable-root data/map/selector cuts={count}");
    }
    #[test]
    fn warm_guard_prevents_reuse_of_durable_root_and_clean() {
        let a = Authority::synthetic(3);
        let u = updates(&a, 0, 1, 1);
        let v = updates(&a, 0, 1, 2);
        let z = updates(&a, 0, 1, 3);
        let mut d = Sim::new(&a);
        let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
        ack(&mut s, &mut d, &a, &u);
        assert_eq!(
            s.append(&mut d, &a, &v, Cut::Publish(Pub::Volatile)),
            Err(Error::Io)
        );
        let visible = State::load(&d.live, &a, None, None).unwrap();
        let old = State::load(&d.disk, &a, None, None).unwrap();
        let draft = build(&visible, &a, &z).unwrap();
        assert!(draft
            .writes
            .iter()
            .any(|(p, _)| old.reach().unwrap().contains(p)));
        let mut bad = d.clone();
        bad.pool(&draft.writes, &[1, 1]);
        assert!(matches!(
            State::load(&bad.disk, &a, None, None),
            Err(Error::Corrupt)
        ));
        let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
        let expected = visible_all(&s, &d, &a);
        assert_eq!(s.append(&mut d, &a, &z, Cut::StableError), Err(Error::Io));
        assert_eq!(cold(d.clone(), &a), expected);
        // Separate clean-tail ambiguity: selected active uses first
        // free slots 0/1, while cache-visible clean makes both reusable.
        let mut d = Sim::new(&a);
        let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
        ack(&mut s, &mut d, &a, &u);
        let expected = visible_all(&s, &d, &a);
        assert_eq!(s.drain(&mut d, Cut::Publish(Pub::Volatile)), Err(Error::Io));
        let clean = State::load(&d.live, &a, None, None).unwrap();
        assert!(clean.map.is_empty());
        let draft = build(&clean, &a, &z).unwrap();
        let mut bad = d.clone();
        bad.pool(&draft.writes, &[1, 1]);
        assert!(matches!(
            State::load(&bad.disk, &a, None, None),
            Err(Error::Corrupt)
        ));
        let mut denied = d.clone();
        let before = denied.disk.clone();
        assert!(matches!(
            Session::open(&mut denied, &a, Guard::FailBefore),
            Err(Error::Io)
        ));
        assert_eq!(denied.disk, before);
        let mut acknowledged_unknown = d.clone();
        acknowledged_unknown.events.clear();
        assert!(matches!(
            Session::open(&mut acknowledged_unknown, &a, Guard::FailAfter),
            Err(Error::Io)
        ));
        assert_eq!(acknowledged_unknown.events, vec![Event::Guard]);
        assert_eq!(cold(acknowledged_unknown, &a), expected);
        let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
        assert!(s.state.map.is_empty());
        ack(&mut s, &mut d, &a, &z);
        assert_eq!(cold(d, &a), expect(expected, &z));
    }
    #[test]
    fn capacity_bound_no_fit_and_immutable_shared_pages() {
        let a = Authority::synthetic(300);
        let mut d = Sim::new(&a);
        let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
        for i in 0..7 {
            ack(&mut s, &mut d, &a, &updates(&a, i * 32, 32, 1 + i as u64));
        }
        assert_eq!(s.state.map.len(), 224);
        assert_eq!(s.state.pages.len(), 3);
        assert_eq!(s.state.reach().unwrap().len(), 227);
        let old = s.state.clone();
        let all_old = visible_all(&s, &d, &a);
        let u = updates(&a, 0, 32, 20);
        let draft = build(&old, &a, &u).unwrap();
        assert_eq!(draft.writes.len(), 35);
        assert!(draft
            .writes
            .iter()
            .all(|(p, _)| !old.reach().unwrap().contains(p)));
        for e in old
            .map
            .values()
            .filter(|e| !u.iter().any(|x| x.home == e.home))
        {
            assert_eq!(draft.state.map.get(&e.home), Some(e));
        }
        ack(&mut s, &mut d, &a, &u);
        assert_eq!(cold(d.clone(), &a), expect(all_old, &u));
        let before = d.disk.clone();
        d.events.clear();
        let extra = updates(&a, 224, 1, 30);
        assert_eq!(
            s.append(&mut d, &a, &extra, Cut::Publish(Pub::Ack)),
            Err(Error::NeedDrain)
        );
        assert_eq!(d.disk, before);
        assert!(d.events.is_empty());
        let mut t = d.clone();
        let mut recut = Session::open(&mut t, &a, Guard::Ack).unwrap();
        let want = visible_all(&recut, &t, &a);
        assert_eq!(
            recut.drain(
                &mut t,
                Cut::Partial((0..224).map(|i| (i % 4) as u8).collect())
            ),
            Err(Error::Io)
        );
        assert_eq!(cold(t, &a), want);
        s.drain(&mut d, Cut::Publish(Pub::Ack)).unwrap();
        assert!(s.state.map.is_empty());
        ack(&mut s, &mut d, &a, &extra);
        assert_eq!(s.state.map.len(), 1);
        println!("actual bound: old 227 + draft35 =262 of272 pool, no-fit no I/O");
    }
    #[test]
    fn selected_chain_corruption_stale_ignored_and_eio() {
        let a = Authority::synthetic(103);
        let mut d = Sim::new(&a);
        let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
        for i in 0..3 {
            ack(&mut s, &mut d, &a, &updates(&a, i * 32, 32, 1 + i as u64));
        }
        let stale = s.state.clone();
        ack(&mut s, &mut d, &a, &updates(&a, 0, 1, 20));
        let active = s.state.clone();
        assert_eq!(active.pages.len(), 2);
        let wanted = visible_all(&s, &d, &a);
        for p in active
            .pages
            .iter()
            .copied()
            .chain(active.map.values().map(|e| e.pool))
        {
            let mut t = d.clone();
            t.disk.p.get_mut(&p).unwrap()[199] ^= 1;
            assert!(matches!(
                State::load(&t.disk, &a, None, None),
                Err(Error::Corrupt)
            ));
            assert!(matches!(
                State::load(&d.disk, &a, Some(p), None),
                Err(Error::Io)
            ));
        }
        for p in &active.pages {
            let mut t = d.clone();
            let b = t.disk.p.get_mut(p).unwrap();
            b[199] ^= 1;
            seal(b);
            assert!(matches!(
                State::load(&t.disk, &a, None, None),
                Err(Error::Corrupt)
            ));
        }
        let p = *stale
            .pages
            .iter()
            .find(|p| !active.reach().unwrap().contains(p))
            .unwrap();
        let mut t = d.clone();
        t.disk.p.get_mut(&p).unwrap()[199] ^= 1;
        assert_eq!(cold(t, &a), wanted);
        let mut t = d.clone();
        let state = State::load(&t.disk, &a, Some(p), None).unwrap();
        assert_eq!(state, active);
        assert!(matches!(
            State::load(&t.disk, &a, None, Some(1 - active.s.slot)),
            Err(Error::Io)
        ));
        // Valid resealed full chain with alias: create duplicate DATA pool index,
        // recompute rich checksum and matching selector; still reject reach alias.
        let idx = active.pages[0];
        let b = t.disk.p.get_mut(&idx).unwrap();
        let q = get16(b, HEAD + 12);
        put16(b, HEAD + ITEM + 12, q);
        let c = seal(b);
        let mut x = active.s;
        x.check = c;
        t.disk.w[x.slot as usize] = x.encode().unwrap();
        assert!(matches!(
            State::load(&t.disk, &a, None, None),
            Err(Error::Corrupt)
        ));
    }
    #[test]
    fn partial_rmw_multiowner_and_drain_recuts_native_handoff() {
        let a = Authority::synthetic(6);
        let mut d = Sim::new(&a);
        let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
        ack(&mut s, &mut d, &a, &updates(&a, 0, 3, 1));
        let first = *a.map.keys().next().unwrap();
        let second = *a.map.keys().find(|k| k.owner != first.owner).unwrap();
        assert_ne!(first.owner, second.owner);
        let u = s.partial(&d, &a, first, 17, &[0x5e; 29]).unwrap();
        let v = s.partial(&d, &a, second, 3, &[0xa7; 39]).unwrap();
        assert_ne!(u.home, v.home);
        let old = visible_all(&s, &d, &a);
        ack(&mut s, &mut d, &a, &[u.clone(), v.clone()]);
        let want = expect(old, &[u, v]);
        assert_eq!(cold(d.clone(), &a), want);
        let mut cuts = 0;
        for mask in 0..64 {
            let mut t = d.clone();
            let mut s = Session::open(&mut t, &a, Guard::Ack).unwrap();
            assert_eq!(
                s.drain(
                    &mut t,
                    Cut::Partial((0..3).map(|i| ((mask >> (2 * i)) & 3) as u8).collect())
                ),
                Err(Error::Io)
            );
            assert_eq!(cold(t, &a), want);
            cuts += 1;
        }
        for p in PUBS {
            let mut t = d.clone();
            let mut s = Session::open(&mut t, &a, Guard::Ack).unwrap();
            let r = s.drain(&mut t, Cut::Publish(p));
            assert_eq!(r.is_ok(), matches!(p, Pub::Ack));
            assert_eq!(cold(t, &a), want);
            cuts += 1;
        }
        let mut t = d.clone();
        let mut s = Session::open(&mut t, &a, Guard::Ack).unwrap();
        assert_eq!(s.drain(&mut t, Cut::StableError), Err(Error::Io));
        assert_eq!(cold(t, &a), want);
        cuts += 1;
        assert_eq!(cuts, 73);
        let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
        s.drain(&mut d, Cut::Publish(Pub::Ack)).unwrap();
        let home = *d.disk.home.keys().next().unwrap();
        let b = pattern(77);
        d.disk.home.insert(home, b);
        d.live.home.insert(home, b);
        let mut want = want;
        want.insert(home, b);
        assert_eq!(cold(d, &a), want);
        println!("HOME/clean recuts={cuts}");
    }
    #[test]
    fn generation_and_malformed_pre_io() {
        let a = Authority::synthetic(33);
        let mut d = Sim::new(&a);
        let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
        d.events.clear();
        let before = d.disk.clone();
        let mut u = updates(&a, 0, 2, 1);
        u[1].home = u[0].home;
        assert_eq!(
            s.append(&mut d, &a, &u, Cut::Publish(Pub::Ack)),
            Err(Error::Corrupt)
        );
        let u = updates(&a, 0, 33, 1);
        assert_eq!(
            s.append(&mut d, &a, &u, Cut::Publish(Pub::Ack)),
            Err(Error::Invalid)
        );
        assert_eq!(d.disk, before);
        assert!(d.events.is_empty());
        s.state.s = Selector::clean(u64::MAX - 1, 1);
        assert_eq!(
            s.append(&mut d, &a, &updates(&a, 0, 1, 1), Cut::Publish(Pub::Ack)),
            Err(Error::Overflow)
        );
        assert!(d.events.is_empty());
    }
    #[test]
    fn exact_combinatorial_allocation_budget() {
        let mut count = 0;
        let mut max = 0;
        for live in 0..=MAX_LIVE {
            for n in 1..=MAX_UPDATE {
                for added in 0..=n {
                    if n - added > live || live + added > MAX_LIVE {
                        continue;
                    }
                    let occupied = live + live.div_ceil(PER_PAGE);
                    let draft = n + (live + added).div_ceil(PER_PAGE);
                    assert!(occupied + draft <= POOL as usize);
                    max = max.max(occupied + draft);
                    count += 1;
                }
            }
        }
        assert_eq!(max, 262);
        println!("budget {count} feasible live/update/new-count tuples; peak {max}/272");
    }
    #[test]
    fn cost_including_final_native_drain() {
        let a = Authority::synthetic(300);
        for (n, groups, sectors, ff) in [(32, 16, 4616, 34), (8, 18, 1512, 38), (1, 128, 3088, 258)]
        {
            let mut d = Sim::new(&a);
            let mut s = Session::open(&mut d, &a, Guard::Ack).unwrap();
            d.events.clear();
            for i in 0..groups {
                ack(&mut s, &mut d, &a, &updates(&a, 0, n, i as u64));
            }
            s.drain(&mut d, Cut::Publish(Pub::Ack)).unwrap();
            let writes = d
                .events
                .iter()
                .filter(|e| matches!(e, Event::Pool | Event::Home | Event::Selector))
                .count()
                * 8;
            let flush = d.events.iter().filter(|e| **e == Event::Flush).count();
            assert_eq!(writes, sectors);
            assert_eq!(flush, ff);
            println!("hot {groups}x{n} blocks including drain: {writes} sectors, {flush} FF");
        }
    }
}
