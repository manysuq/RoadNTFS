//! Strict double-bank selector proof on generic unordered/torn synthetic
//! storage. No kernel module, physical device, metadata or real NTFS writes.
#![cfg(test)]
const B: usize = 4096;
const MAX: usize = 32;
const CRC_AT: usize = B - 4;
const MAGIC: &[u8; 8] = b"RNTFBK02";
const DESC_MAGIC: &[u8; 8] = b"RNTFBD02";
type Block = [u8; B];
type Payload = Vec<Block>;
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Err {
    Unsupported,
    Invalid,
    Corrupt,
    Overflow,
    Io,
    Latched,
}
type Res<T> = Result<T, Err>;
const fn crc_table() -> [u32; 256] {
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
const TAB: [u32; 256] = crc_table();
fn crc(data: &[u8]) -> u32 {
    let mut c = !0;
    for &b in data {
        c = (c >> 8) ^ TAB[(c as u8 ^ b) as usize];
    }
    !c
}
fn add(a: u64, b: u64) -> Res<u64> {
    a.checked_add(b).ok_or(Err::Overflow)
}
fn no_overlap(a: u64, an: u64, b: u64, bn: u64) -> Res<bool> {
    Ok(add(a, an)? <= b || add(b, bn)? <= a)
}
fn put(b: &mut [u8], at: usize, x: u64) {
    b[at..at + 8].copy_from_slice(&x.to_le_bytes());
}
fn get(b: &[u8], at: usize) -> u64 {
    u64::from_le_bytes(b[at..at + 8].try_into().unwrap())
}
fn put32(b: &mut [u8], at: usize, x: u32) {
    b[at..at + 4].copy_from_slice(&x.to_le_bytes());
}
fn get32(b: &[u8], at: usize) -> u32 {
    u32::from_le_bytes(b[at..at + 4].try_into().unwrap())
}
fn seal(b: &mut Block) {
    let c = crc(&b[..CRC_AT]);
    put32(b, CRC_AT, c);
}
fn sealed(b: &Block) -> bool {
    crc(&b[..CRC_AT]) == get32(b, CRC_AT)
}
#[derive(Clone, Debug)]
struct Layout {
    volume: u64,
    anchor: u64,
    owner: u64,
    seq: u64,
    logical: u64,
    vol_bytes: u64,
    base: u64,
    targets: Vec<u64>,
}
impl Layout {
    fn new(base: u64, targets: Vec<u64>, vol_bytes: u64) -> Res<Self> {
        if base < 16 * B as u64
            || !base.is_multiple_of(B as u64)
            || targets.is_empty()
            || targets.len() > MAX
        {
            return Err(Err::Invalid);
        }
        let bytes = (2 * (2 + targets.len()) * B) as u64;
        if add(base, bytes)? > vol_bytes {
            return Err(Err::Invalid);
        }
        for (i, &t) in targets.iter().enumerate() {
            if t < 16 * B as u64
                || !t.is_multiple_of(B as u64)
                || add(t, B as u64)? > vol_bytes
                || targets[..i].contains(&t)
                || !no_overlap(t, B as u64, base, bytes)?
            {
                return Err(Err::Invalid);
            }
        }
        Ok(Self {
            volume: 0x1234,
            anchor: 80,
            owner: 36,
            seq: 1,
            logical: 0,
            vol_bytes,
            base,
            targets,
        })
    }
    fn len(&self) -> usize {
        self.targets.len() * B
    }
    fn descriptor(&self, slot: usize) -> Res<u64> {
        if slot > 1 {
            return Err(Err::Invalid);
        }
        add(self.base, (2 * B + slot * (self.len() + B)) as u64)
    }
    fn bank(&self, slot: usize) -> Res<u64> {
        add(self.descriptor(slot)?, B as u64)
    }
    fn range(&self, owner: u64, seq: u64, off: u64, len: usize) -> Res<usize> {
        if owner != self.owner || seq != self.seq || len == 0 || off < self.logical {
            return Err(Err::Unsupported);
        }
        let end = add(off, len as u64)?;
        if end > add(self.logical, self.len() as u64)? {
            return Err(Err::Unsupported);
        }
        Ok((off - self.logical) as usize)
    }
}
#[derive(Clone, Debug, Eq, PartialEq)]
enum Kind {
    Clean,
    Data(Vec<u32>),
}
#[derive(Clone, Debug, Eq, PartialEq)]
struct Witness {
    gen: u64,
    slot: usize,
    kind: Kind,
}
impl Witness {
    fn clean(gen: u64, slot: usize) -> Self {
        Self {
            gen,
            slot,
            kind: Kind::Clean,
        }
    }
    fn data(gen: u64, slot: usize, p: &[Block]) -> Self {
        Self {
            gen,
            slot,
            kind: Kind::Data(p.iter().map(|b| crc(b)).collect()),
        }
    }
    fn encode_descriptor(&self, l: &Layout) -> Res<Block> {
        if self.gen == 0 || self.slot > 1 || (self.gen - 1) % 2 != self.slot as u64 {
            return Err(Err::Invalid);
        }
        if matches!(&self.kind,Kind::Data(v) if v.len()!=l.targets.len()) {
            return Err(Err::Invalid);
        }
        let mut b = [0; B];
        b[..8].copy_from_slice(DESC_MAGIC);
        put32(&mut b, 8, 2);
        for (at, v) in [
            (16, l.volume),
            (24, l.anchor),
            (32, l.owner),
            (40, l.seq),
            (48, self.gen),
            (56, self.slot as u64),
            (64, l.logical),
            (72, l.len() as u64),
            (80, l.targets.len() as u64),
            (88, u64::from(matches!(&self.kind, Kind::Data(_)))),
            (96, l.vol_bytes),
            (104, l.base),
            (112, l.bank(self.slot)?),
        ] {
            put(&mut b, at, v);
        }
        for (i, &target) in l.targets.iter().enumerate() {
            put(&mut b, 128 + i * 16, target);
            if let Kind::Data(cs) = &self.kind {
                put32(&mut b, 136 + i * 16, cs[i]);
            }
        }
        seal(&mut b);
        Ok(b)
    }
    fn decode_descriptor(b: &Block, l: &Layout, slot: usize) -> Res<Option<Self>> {
        // Only a failed seal can mean incomplete terminal publication.
        // Never reinterpret a valid seal with wrong format/owner/plan.
        if !sealed(b) {
            return Ok(None);
        }
        if b[..8] != DESC_MAGIC[..] || get32(b, 8) != 2 || b[12..16].iter().any(|&v| v != 0) {
            return Err(Err::Corrupt);
        }
        let gen = get(b, 48);
        let tag = get(b, 88);
        let n = l.targets.len();
        if gen == 0 || slot > 1 || (gen - 1) % 2 != slot as u64 || tag > 1 {
            return Err(Err::Corrupt);
        }
        for (at, v) in [
            (16, l.volume),
            (24, l.anchor),
            (32, l.owner),
            (40, l.seq),
            (56, slot as u64),
            (64, l.logical),
            (72, l.len() as u64),
            (80, n as u64),
            (96, l.vol_bytes),
            (104, l.base),
            (112, l.bank(slot)?),
        ] {
            if get(b, at) != v {
                return Err(Err::Corrupt);
            }
        }
        if b[120..128]
            .iter()
            .chain(b[128 + n * 16..CRC_AT].iter())
            .any(|&x| x != 0)
        {
            return Err(Err::Corrupt);
        }
        let mut checks = Vec::new();
        for (i, &t) in l.targets.iter().enumerate() {
            let at = 128 + i * 16;
            if get(b, at) != t || get32(b, at + 12) != 0 {
                return Err(Err::Corrupt);
            }
            let c = get32(b, at + 8);
            if tag == 0 && c != 0 {
                return Err(Err::Corrupt);
            }
            checks.push(c);
        }
        Ok(Some(Self {
            gen,
            slot,
            kind: if tag == 0 {
                Kind::Clean
            } else {
                Kind::Data(checks)
            },
        }))
    }
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Selection {
    gen: u64,
    slot: usize,
    active: bool,
    check: u32,
}
impl Witness {
    fn encode(&self, l: &Layout) -> Res<Block> {
        let rich = self.encode_descriptor(l)?;
        let active = matches!(self.kind, Kind::Data(_));
        let check = if active { get32(&rich, CRC_AT) } else { 0 };
        let mut b = [0; B];
        b[..8].copy_from_slice(MAGIC);
        put32(&mut b, 8, 2);
        for (at, v) in [
            (16, l.volume),
            (24, l.anchor),
            (32, self.gen),
            (40, self.slot as u64),
            (48, l.vol_bytes),
            (56, l.base),
            (64, l.descriptor(self.slot)?),
            (72, l.bank(self.slot)?),
            (80, u64::from(active)),
        ] {
            put(&mut b, at, v);
        }
        put32(&mut b, 88, check);
        seal(&mut b);
        Ok(b)
    }
}
impl Selection {
    fn decode(b: &Block, l: &Layout, slot: usize) -> Res<Option<Self>> {
        if !sealed(b) {
            return Ok(None);
        }
        if b[..8] != MAGIC[..] || get32(b, 8) != 2 || b[12..16].iter().any(|&x| x != 0) {
            return Err(Err::Corrupt);
        }
        let gen = get(b, 32);
        if gen == 0 || slot > 1 || (gen - 1) % 2 != slot as u64 {
            return Err(Err::Corrupt);
        }
        for (at, v) in [
            (16, l.volume),
            (24, l.anchor),
            (40, slot as u64),
            (48, l.vol_bytes),
            (56, l.base),
            (64, l.descriptor(slot)?),
            (72, l.bank(slot)?),
        ] {
            if get(b, at) != v {
                return Err(Err::Corrupt);
            }
        }
        let active = match get(b, 80) {
            0 => false,
            1 => true,
            _ => return Err(Err::Corrupt),
        };
        let check = get32(b, 88);
        if (!active && check != 0) || b[92..CRC_AT].iter().any(|&x| x != 0) {
            return Err(Err::Corrupt);
        }
        Ok(Some(Self {
            gen,
            slot,
            active,
            check,
        }))
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
struct Media {
    w: [Block; 2],
    desc: [Block; 2],
    bank: [Payload; 2],
    home: Payload,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Event {
    Descriptor(usize),
    Bank(usize, usize),
    BankFlush,
    Witness(usize),
    WitnessFlush,
    Guard,
    Home(usize),
    HomeFlush,
}
#[derive(Clone, Copy, Debug)]
enum PubCut {
    Before,
    Volatile,
    TearFirst,
    TearLast,
    FullError,
    FlushErrorOld,
    FlushErrorNew,
    Ack,
}
#[derive(Clone, Copy, Debug)]
enum Guard {
    FailBefore,
    FailAfter,
    Ack,
}
#[derive(Clone, Debug)]
enum WriteCut {
    BankPartial(Vec<u8>, u8),
    BankStableError,
    Pub(PubCut),
}
#[derive(Clone, Debug)]
enum DrainCut {
    Partial(Vec<u8>),
    HomeStableError,
    Pub(PubCut),
}
#[derive(Clone, Debug)]
struct Sim {
    v: Media,
    d: Media,
    events: Vec<Event>,
    witness_eio: Option<usize>,
    bank_eio: Option<usize>,
}
impl Sim {
    fn new(l: &Layout, home: Payload) -> Self {
        assert_eq!(l.targets.len(), home.len());
        let d = Media {
            w: [[0; B]; 2],
            desc: [[0; B]; 2],
            bank: [vec![[0; B]; home.len()], vec![[0; B]; home.len()]],
            home,
        };
        Self {
            v: d.clone(),
            d,
            events: vec![],
            witness_eio: None,
            bank_eio: None,
        }
    }
    fn crash(mut self) -> Self {
        self.v = self.d.clone();
        self.events.clear();
        self.witness_eio = None;
        self.bank_eio = None;
        self
    }
    fn select(&self, l: &Layout) -> Res<Witness> {
        if self.witness_eio.is_some() {
            return Err(Err::Io);
        }
        select(&self.v, l, self.bank_eio)
    }
    fn guard(&mut self, g: Guard) -> Res<()> {
        self.events.push(Event::Guard);
        match g {
            Guard::FailBefore => Err(Err::Io),
            Guard::FailAfter => {
                self.d = self.v.clone();
                Err(Err::Io)
            }
            Guard::Ack => {
                self.d = self.v.clone();
                Ok(())
            }
        }
    }
    fn write_bank(&mut self, slot: usize, data: &[Block], cut: &[u8]) {
        self.events.push(Event::Bank(slot, data.len() * B));
        self.v.bank[slot] = data.to_vec();
        for (i, (&mode, new)) in cut.iter().zip(data).enumerate() {
            persist(&mut self.d.bank[slot][i], new, mode);
        }
    }
    fn write_descriptor(&mut self, slot: usize, descriptor: &Block, mode: u8) {
        self.events.push(Event::Descriptor(slot));
        self.v.desc[slot] = *descriptor;
        persist(&mut self.d.desc[slot], descriptor, mode);
    }
    fn stable_bank(&mut self, slot: usize, descriptor: &Block, data: &[Block]) {
        self.write_descriptor(slot, descriptor, 1);
        self.write_bank(slot, data, &vec![1; data.len()]);
        self.events.push(Event::BankFlush);
        self.d.desc[slot] = self.v.desc[slot];
        self.d.bank[slot] = self.v.bank[slot].clone();
    }
    fn publish(&mut self, l: &Layout, w: &Witness, cut: PubCut) -> Res<()> {
        let b = w.encode(l)?;
        let slot = w.slot;
        self.events.push(Event::Witness(slot));
        match cut {
            PubCut::Before => Err(Err::Io),
            PubCut::Volatile => {
                self.v.w[slot] = b;
                Err(Err::Io)
            }
            PubCut::TearFirst => {
                persist(&mut self.d.w[slot], &b, 2);
                self.v.w[slot] = self.d.w[slot];
                Err(Err::Io)
            }
            PubCut::TearLast => {
                persist(&mut self.d.w[slot], &b, 3);
                self.v.w[slot] = self.d.w[slot];
                Err(Err::Io)
            }
            PubCut::FullError => {
                self.v.w[slot] = b;
                self.d.w[slot] = b;
                Err(Err::Io)
            }
            PubCut::FlushErrorOld => {
                self.v.w[slot] = b;
                self.events.push(Event::WitnessFlush);
                Err(Err::Io)
            }
            PubCut::FlushErrorNew => {
                self.v.w[slot] = b;
                self.d.w[slot] = b;
                self.events.push(Event::WitnessFlush);
                Err(Err::Io)
            }
            PubCut::Ack => {
                self.v.w[slot] = b;
                self.d.w[slot] = b;
                self.events.push(Event::WitnessFlush);
                Ok(())
            }
        }
    }
    fn home_partial(&mut self, p: &[Block], modes: &[u8]) {
        self.v.home = p.to_vec();
        self.events.push(Event::Home(p.len() * B));
        for (i, (&mode, new)) in modes.iter().zip(p).enumerate() {
            persist(&mut self.d.home[i], new, mode);
        }
    }
    fn home_stable(&mut self, p: &[Block]) {
        self.home_partial(p, &vec![1; p.len()]);
        self.events.push(Event::HomeFlush);
        self.d.home = self.v.home.clone();
    }
}
fn persist(old: &mut Block, new: &Block, mode: u8) {
    match mode {
        0 => (),
        1 => *old = *new,
        2 => old[..B / 2].copy_from_slice(&new[..B / 2]),
        3 => old[B / 2..].copy_from_slice(&new[B / 2..]),
        _ => panic!("bad mode"),
    }
}
fn select(m: &Media, l: &Layout, bank_eio: Option<usize>) -> Res<Witness> {
    let a = Selection::decode(&m.w[0], l, 0)?;
    let b = Selection::decode(&m.w[1], l, 1)?;
    let selected = match (a, b) {
        (Some(a), Some(b)) => {
            let (old, new) = if a.gen < b.gen { (a, b) } else { (b, a) };
            if old.gen.checked_add(1) != Some(new.gen) {
                return Err(Err::Corrupt);
            }
            new
        }
        (Some(a), None) | (None, Some(a)) => a,
        (None, None) => return Err(Err::Corrupt),
    };
    if selected.gen < 2 {
        return Err(Err::Corrupt);
    }
    let w = if !selected.active {
        Witness::clean(selected.gen, selected.slot)
    } else {
        let d = &m.desc[selected.slot];
        if get32(d, CRC_AT) != selected.check {
            return Err(Err::Corrupt);
        }
        let w = Witness::decode_descriptor(d, l, selected.slot)?.ok_or(Err::Corrupt)?;
        if w.gen != selected.gen || w.slot != selected.slot || !matches!(w.kind, Kind::Data(_)) {
            return Err(Err::Corrupt);
        }
        w
    };
    // IMPORTANT: only selected witness data is checked. An older valid
    // witness may legally name an inactive, partially overwritten bank.
    if let Kind::Data(cs) = &w.kind {
        if bank_eio == Some(w.slot) {
            return Err(Err::Io);
        }
        let bank = &m.bank[w.slot];
        if bank.len() != cs.len() || bank.iter().zip(cs).any(|(b, c)| crc(b) != *c) {
            return Err(Err::Corrupt);
        }
    }
    Ok(w)
}
// Restricted explicit init/resume; no ordinary mount on an incomplete pair.
fn init(d: &mut Sim, l: &Layout, first: PubCut, second: PubCut, g: Guard) -> Res<()> {
    let w = Witness::clean(1, 0);
    let b = w.encode(l)?;
    if d.v.w[1].iter().any(|&x| x != 0) {
        return Err(Err::Invalid);
    }
    if d.v.w[0].iter().all(|&x| x == 0) {
        d.publish(l, &w, first)?;
    } else if d.v.w[0] != b {
        return Err(Err::Corrupt);
    }
    d.guard(g)?;
    d.publish(l, &Witness::clean(2, 1), second)
}
#[derive(Debug)]
struct Session {
    w: Witness,
    failed: bool,
}
impl Session {
    fn open(d: &mut Sim, l: &Layout, g: Guard) -> Res<Self> {
        let w = d.select(l)?;
        // Required even if witness says CLEAN; never reuse an old bank
        // using a live-cache-only selected selector after ambiguous I/O.
        d.guard(g)?;
        Ok(Self { w, failed: false })
    }
    fn check(&self, d: &Sim, l: &Layout) -> Res<()> {
        if self.failed {
            return Err(Err::Latched);
        }
        if d.select(l)? != self.w {
            return Err(Err::Corrupt);
        }
        Ok(())
    }
    fn visible(&self, d: &Sim, l: &Layout) -> Res<Payload> {
        self.check(d, l)?;
        Ok(if matches!(self.w.kind, Kind::Clean) {
            d.v.home.clone()
        } else {
            d.v.bank[self.w.slot].clone()
        })
    }
    fn read(
        &self,
        d: &Sim,
        l: &Layout,
        owner: u64,
        seq: u64,
        off: u64,
        len: usize,
    ) -> Res<Vec<u8>> {
        let at = l.range(owner, seq, off, len)?;
        let p = self.visible(d, l)?.concat();
        Ok(p[at..at + len].to_vec())
    }
    #[allow(clippy::too_many_arguments)] // explicit original owner, seq, range and cut
    fn write(
        &mut self,
        d: &mut Sim,
        l: &Layout,
        owner: u64,
        seq: u64,
        off: u64,
        bytes: &[u8],
        cut: WriteCut,
    ) -> Res<()> {
        let at = l.range(owner, seq, off, bytes.len())?;
        let gen = add(self.w.gen, 1)?;
        let slot = 1 - self.w.slot;
        // Exact full postimages (including both partial edges) derived
        // from the latest visible selected bank or clean HOME under lock.
        let mut data = self.visible(d, l)?.concat();
        data[at..at + bytes.len()].copy_from_slice(bytes);
        let p: Payload = data
            .chunks_exact(B)
            .map(|x| x.try_into().unwrap())
            .collect();
        let next = Witness::data(gen, slot, &p);
        next.encode(l)?; // prove witness/sequence/plan before ANY write
        let descriptor = next.encode_descriptor(l)?;
        match cut {
            WriteCut::BankPartial(modes, dm) => {
                d.write_descriptor(slot, &descriptor, dm);
                d.write_bank(slot, &p, &modes);
                self.failed = true;
                Err(Err::Io)
            }
            WriteCut::BankStableError => {
                d.stable_bank(slot, &descriptor, &p);
                self.failed = true;
                Err(Err::Io)
            }
            WriteCut::Pub(o) => {
                d.stable_bank(slot, &descriptor, &p);
                match d.publish(l, &next, o) {
                    Ok(()) => {
                        self.w = next;
                        Ok(())
                    }
                    Err(e) => {
                        self.failed = true;
                        Err(e)
                    }
                }
            }
        }
    }
    fn drain(&mut self, d: &mut Sim, l: &Layout, cut: DrainCut) -> Res<()> {
        self.check(d, l)?;
        if matches!(self.w.kind, Kind::Clean) {
            return Ok(());
        }
        let next = Witness::clean(add(self.w.gen, 1)?, 1 - self.w.slot);
        next.encode(l)?;
        let p = self.visible(d, l)?;
        match cut {
            DrainCut::Partial(modes) => {
                d.home_partial(&p, &modes);
                self.failed = true;
                Err(Err::Io)
            }
            DrainCut::HomeStableError => {
                d.home_stable(&p);
                self.failed = true;
                Err(Err::Io)
            }
            DrainCut::Pub(o) => {
                d.home_stable(&p);
                match d.publish(l, &next, o) {
                    Ok(()) => {
                        self.w = next;
                        Ok(())
                    }
                    Err(e) => {
                        self.failed = true;
                        Err(e)
                    }
                }
            }
        }
    }
}
mod tests {
    use super::*;
    fn layout(n: usize, fragmented: bool) -> Layout {
        Layout::new(
            1024 * 1024,
            (0..n)
                .map(|i| 8 * 1024 * 1024 + (i * B * if fragmented { 2 } else { 1 }) as u64)
                .collect(),
            64 * 1024 * 1024,
        )
        .unwrap()
    }
    fn payload(n: usize, seed: u64) -> Payload {
        (0..n)
            .map(|i| {
                let mut b = [0; B];
                let mut x = (seed + 1) << 32 | i as u64;
                for (j, z) in b.iter_mut().enumerate() {
                    x ^= x << 13;
                    x ^= x >> 7;
                    x ^= x << 17;
                    *z = (x ^ j as u64) as u8;
                }
                b
            })
            .collect()
    }
    fn formatted(l: &Layout, home: Payload) -> Sim {
        let mut d = Sim::new(l, home);
        init(&mut d, l, PubCut::Ack, PubCut::Ack, Guard::Ack).unwrap();
        d.crash()
    }
    fn cold(mut d: Sim, l: &Layout) -> Payload {
        d = d.crash();
        let s = Session::open(&mut d, l, Guard::Ack).unwrap();
        s.visible(&d, l).unwrap()
    }
    fn full(s: &mut Session, d: &mut Sim, l: &Layout, p: &Payload, cut: WriteCut) -> Res<()> {
        s.write(d, l, l.owner, l.seq, l.logical, &p.concat(), cut)
    }
    const PUBS: [PubCut; 8] = [
        PubCut::Before,
        PubCut::Volatile,
        PubCut::TearFirst,
        PubCut::TearLast,
        PubCut::FullError,
        PubCut::FlushErrorOld,
        PubCut::FlushErrorNew,
        PubCut::Ack,
    ];
    #[test]
    fn exact_repeated_bank_reuse_generic_all_cuts() {
        let l = layout(3, true);
        let mut old = payload(3, 1);
        let mut base = formatted(&l, old.clone());
        let mut cuts = 0;
        for generation in 0..10 {
            let new = payload(3, 20 + generation);
            // Arbitrary torn DATA before its durability edge; stale bank
            // witness often remains valid and points to this incomplete bank.
            for m in 0..256 {
                let modes = (0..3).map(|i| ((m >> (2 * i)) & 3) as u8).collect();
                let mut d = base.clone();
                let mut s = Session::open(&mut d, &l, Guard::Ack).unwrap();
                assert_eq!(
                    full(
                        &mut s,
                        &mut d,
                        &l,
                        &new,
                        WriteCut::BankPartial(modes, ((m >> 6) & 3) as u8)
                    ),
                    Err(Err::Io)
                );
                assert_eq!(s.visible(&d, &l), Err(Err::Latched));
                assert_eq!(cold(d, &l), old);
                cuts += 1;
            }
            let mut d = base.clone();
            let mut s = Session::open(&mut d, &l, Guard::Ack).unwrap();
            assert_eq!(
                full(&mut s, &mut d, &l, &new, WriteCut::BankStableError),
                Err(Err::Io)
            );
            assert_eq!(cold(d, &l), old);
            cuts += 1;
            for cut in PUBS {
                let mut d = base.clone();
                let mut s = Session::open(&mut d, &l, Guard::Ack).unwrap();
                d.events.clear();
                let inactive = 1 - s.w.slot;
                let r = full(&mut s, &mut d, &l, &new, WriteCut::Pub(cut));
                if matches!(cut, PubCut::Ack) {
                    assert_eq!(r, Ok(()));
                    assert_eq!(s.visible(&d, &l).unwrap(), new);
                } else {
                    assert_eq!(r, Err(Err::Io));
                    assert_eq!(s.visible(&d, &l), Err(Err::Latched));
                }
                assert_eq!(
                    &d.events[..3],
                    &[
                        Event::Descriptor(inactive),
                        Event::Bank(inactive, 3 * B),
                        Event::BankFlush
                    ][..]
                ); // on success s.w moved; adjust below
                let got = cold(d.clone(), &l);
                assert!(got == old || got == new);
                if matches!(cut, PubCut::FullError | PubCut::FlushErrorNew | PubCut::Ack) {
                    assert_eq!(got, new);
                }
                if matches!(
                    cut,
                    PubCut::Before | PubCut::Volatile | PubCut::FlushErrorOld
                ) {
                    assert_eq!(got, old);
                }
                let mut warm = d.clone();
                assert!(matches!(
                    Session::open(&mut warm, &l, Guard::FailBefore),
                    Err(Err::Io)
                ));
                let mut warm = d;
                let s = Session::open(&mut warm, &l, Guard::Ack).unwrap();
                let visible = s.visible(&warm, &l).unwrap();
                assert_eq!(cold(warm, &l), visible);
                cuts += 1;
            }
            let mut s = Session::open(&mut base, &l, Guard::Ack).unwrap();
            full(&mut s, &mut base, &l, &new, WriteCut::Pub(PubCut::Ack)).unwrap();
            base = base.crash();
            old = new;
        }
        assert_eq!(cuts, 2650);
        println!("ordinary bank and witness cuts={cuts}");
    }
    #[test]
    fn exact_selected_v_stale_corruption_read_eio_and_forged_marker() {
        let l = layout(32, true);
        let old = payload(MAX, 1);
        let new = payload(MAX, 2);
        let mut d = formatted(&l, old);
        let mut s = Session::open(&mut d, &l, Guard::Ack).unwrap();
        full(&mut s, &mut d, &l, &new, WriteCut::Pub(PubCut::Ack)).unwrap();
        let newer = payload(MAX, 3);
        full(&mut s, &mut d, &l, &newer, WriteCut::Pub(PubCut::Ack)).unwrap();
        let active = s.w.slot;
        let stale = 1 - active;
        let mut t = d.clone();
        t.d.bank[stale][0][7] ^= 1;
        assert_eq!(cold(t, &l), newer);
        for i in 0..MAX {
            let mut t = d.clone();
            t.d.bank[active][i][7] ^= 1;
            assert!(sealed(&t.d.w[active]));
            let mut t = t.crash();
            assert!(matches!(
                Session::open(&mut t, &l, Guard::Ack),
                Err(Err::Corrupt)
            ));
            assert!(t.events.is_empty());
        }
        let mut t = d.clone();
        t.witness_eio = Some(stale);
        t.events.clear();
        assert!(matches!(
            Session::open(&mut t, &l, Guard::Ack),
            Err(Err::Io)
        ));
        assert!(t.events.is_empty());
        let mut t = d.clone();
        t.bank_eio = Some(active);
        t.events.clear();
        assert!(matches!(
            Session::open(&mut t, &l, Guard::Ack),
            Err(Err::Io)
        ));
        assert!(t.events.is_empty());
        let mut t = d.clone();
        t.bank_eio = Some(stale);
        assert!(Session::open(&mut t, &l, Guard::Ack).is_ok());
        for at in [16, 24, 32, 40, 48, 56, 64, 72, 80, 88, 128] {
            let mut t = d.clone();
            t.d.w[active][at] ^= 1;
            seal(&mut t.d.w[active]);
            let mut t = t.crash();
            assert!(matches!(
                Session::open(&mut t, &l, Guard::Ack),
                Err(Err::Corrupt)
            ));
            assert!(t.events.is_empty());
        }
        // A selected rich descriptor has its own seal, bound by a
        // separate still-valid selector. Corruption is not terminal ambiguity.
        for at in [16, 48, 128, 136, CRC_AT] {
            for reseal in [false, true] {
                if at == CRC_AT && reseal {
                    continue;
                }
                let mut t = d.clone();
                t.d.desc[active][at] ^= 1;
                if reseal {
                    seal(&mut t.d.desc[active]);
                }
                assert!(sealed(&t.d.w[active]));
                let mut t = t.crash();
                assert!(matches!(
                    Session::open(&mut t, &l, Guard::Ack),
                    Err(Err::Corrupt)
                ));
                assert!(t.events.is_empty());
            }
        }
        let mut t = d.clone();
        t.d.desc[stale][128] ^= 1;
        assert_eq!(cold(t, &l), newer);
        // Explicit limitation retained from strict WAL: if latest witness
        // itself suffers undetectable-as-torn corruption after ACK,
        // older valid bank may be selected. No arbitrary witness-loss claim.
        let mut t = d.clone();
        t.d.w[active][CRC_AT] ^= 1;
        assert_eq!(cold(t, &l), new);
    }
    #[test]
    fn same_range_partial_rmw_and_disjoint_refusal_no_io() {
        let l = layout(32, true);
        let old = payload(MAX, 1);
        let mut d = formatted(&l, old.clone());
        let mut s = Session::open(&mut d, &l, Guard::Ack).unwrap();
        let full_new = payload(MAX, 7);
        full(&mut s, &mut d, &l, &full_new, WriteCut::Pub(PubCut::Ack)).unwrap();
        let mut expected = full_new.concat();
        let bytes = vec![0xA7; B + 17];
        let off = B - 7;
        expected[off..off + bytes.len()].copy_from_slice(&bytes);
        s.write(
            &mut d,
            &l,
            l.owner,
            l.seq,
            off as u64,
            &bytes,
            WriteCut::Pub(PubCut::Ack),
        )
        .unwrap();
        assert_eq!(
            s.read(&d, &l, l.owner, l.seq, 0, l.len()).unwrap(),
            expected
        );
        assert_eq!(cold(d.clone(), &l).concat(), expected);
        d.events.clear();
        for (owner, seq, off, len) in [
            (l.owner + 1, l.seq, 0, 1),
            (l.owner, l.seq + 1, 0, 1),
            (l.owner, l.seq, l.len() as u64, 1),
            (l.owner, l.seq, (l.len() - 1) as u64, 2),
        ] {
            assert_eq!(
                s.write(
                    &mut d,
                    &l,
                    owner,
                    seq,
                    off,
                    &vec![1; len],
                    WriteCut::Pub(PubCut::Ack)
                ),
                Err(Err::Unsupported)
            );
        }
        assert!(d.events.is_empty());
        assert_eq!(s.visible(&d, &l).unwrap().concat(), expected);
    }
    #[test]
    fn warm_ambiguous_selector_must_stabilize_before_bank_reuse() {
        let l = layout(3, true);
        let old = payload(3, 1);
        let n1 = payload(3, 2);
        let n2 = payload(3, 3);
        let mut base = formatted(&l, old);
        let mut s = Session::open(&mut base, &l, Guard::Ack).unwrap();
        full(&mut s, &mut base, &l, &n1, WriteCut::Pub(PubCut::Ack)).unwrap();
        assert_eq!(
            full(&mut s, &mut base, &l, &n2, WriteCut::Pub(PubCut::Volatile)),
            Err(Err::Io)
        );
        assert_eq!(cold(base.clone(), &l), n1);
        // Counterfactual unguarded warm reuse: current cache says n2,
        // durable old selector says n1; overwriting n1 bank tears old ACK.
        let warm = base.select(&l).unwrap();
        let mut bad = base.clone();
        bad.write_bank(1 - warm.slot, &payload(3, 4), &[1, 2, 0]);
        let mut bad = bad.crash();
        assert!(matches!(
            Session::open(&mut bad, &l, Guard::Ack),
            Err(Err::Corrupt)
        ));
        // Guard either refuses without reuse or makes selected bank stable.
        let mut after = base.clone();
        assert!(matches!(
            Session::open(&mut after, &l, Guard::FailAfter),
            Err(Err::Io)
        ));
        assert_eq!(after.v, after.d);
        let mut fail = base.clone();
        assert!(matches!(
            Session::open(&mut fail, &l, Guard::FailBefore),
            Err(Err::Io)
        ));
        let mut s = Session::open(&mut base, &l, Guard::Ack).unwrap();
        assert_eq!(s.visible(&base, &l).unwrap(), n2);
        assert_eq!(
            full(
                &mut s,
                &mut base,
                &l,
                &payload(3, 4),
                WriteCut::BankPartial(vec![1, 2, 0], 2)
            ),
            Err(Err::Io)
        );
        assert_eq!(cold(base, &l), n2);
    }
    #[test]
    fn final_home_recovery_recuts_clean_handoff_and_reuse() {
        let l = layout(3, true);
        let old = payload(3, 1);
        let new = payload(3, 2);
        let mut base = formatted(&l, old);
        let mut s = Session::open(&mut base, &l, Guard::Ack).unwrap();
        full(&mut s, &mut base, &l, &new, WriteCut::Pub(PubCut::Ack)).unwrap();
        let mut cuts = 0;
        for m in 0..64 {
            let modes = (0..3).map(|i| ((m >> (2 * i)) & 3) as u8).collect();
            let mut t = base.clone();
            let mut s = Session::open(&mut t, &l, Guard::Ack).unwrap();
            assert_eq!(s.drain(&mut t, &l, DrainCut::Partial(modes)), Err(Err::Io));
            let mut t = t.crash();
            let mut r = Session::open(&mut t, &l, Guard::Ack).unwrap();
            assert_eq!(r.visible(&t, &l).unwrap(), new);
            r.drain(&mut t, &l, DrainCut::Pub(PubCut::Ack)).unwrap();
            assert_eq!(t.d.home, new);
            assert!(matches!(select(&t.d, &l, None).unwrap().kind, Kind::Clean));
            cuts += 1;
        }
        for cut in PUBS {
            let mut t = base.clone();
            let mut s = Session::open(&mut t, &l, Guard::Ack).unwrap();
            let _ = s.drain(&mut t, &l, DrainCut::Pub(cut));
            let mut t = t.crash();
            let mut r = Session::open(&mut t, &l, Guard::Ack).unwrap();
            assert_eq!(r.visible(&t, &l).unwrap(), new);
            r.drain(&mut t, &l, DrainCut::Pub(PubCut::Ack)).unwrap();
            assert_eq!(t.d.home, new);
            cuts += 1;
        }
        let mut t = base.clone();
        let mut s = Session::open(&mut t, &l, Guard::Ack).unwrap();
        assert_eq!(s.drain(&mut t, &l, DrainCut::HomeStableError), Err(Err::Io));
        assert_eq!(cold(t, &l), new);
        cuts += 1;
        assert_eq!(cuts, 73);
        let mut s = Session::open(&mut base, &l, Guard::Ack).unwrap();
        s.drain(&mut base, &l, DrainCut::Pub(PubCut::Ack)).unwrap();
        let native = payload(3, 9);
        base.home_stable(&native);
        let mut s = Session::open(&mut base, &l, Guard::Ack).unwrap();
        assert_eq!(s.visible(&base, &l).unwrap(), native);
        full(&mut s, &mut base, &l, &new, WriteCut::Pub(PubCut::Ack)).unwrap();
        assert_eq!(cold(base, &l), new);
    }
    #[test]
    fn layout_init_overflow_and_exact_generation() {
        assert_eq!(crc(b"123456789"), 0xe3069283);
        assert!(matches!(
            Layout::new(1024 * 1024, vec![1024 * 1024], 64 * 1024 * 1024),
            Err(Err::Invalid)
        ));
        let l = layout(3, false);
        for first in [PubCut::Before, PubCut::Volatile, PubCut::FullError] {
            let mut d = Sim::new(&l, payload(3, 1));
            assert_eq!(
                init(&mut d, &l, first, PubCut::Ack, Guard::Ack),
                Err(Err::Io)
            );
            assert!(matches!(
                Session::open(&mut d, &l, Guard::Ack),
                Err(Err::Corrupt)
            ));
            init(&mut d, &l, PubCut::Ack, PubCut::Ack, Guard::Ack).unwrap();
            assert!(Session::open(&mut d, &l, Guard::Ack).is_ok());
            assert_eq!(
                init(&mut d, &l, PubCut::Ack, PubCut::Ack, Guard::Ack),
                Err(Err::Invalid)
            );
        }
        let mut d = formatted(&l, payload(3, 1));
        d.v.w = [
            Witness::clean(u64::MAX, 0).encode(&l).unwrap(),
            Witness::clean(u64::MAX - 1, 1).encode(&l).unwrap(),
        ];
        d.d = d.v.clone();
        let mut s = Session::open(&mut d, &l, Guard::Ack).unwrap();
        d.events.clear();
        assert_eq!(
            full(
                &mut s,
                &mut d,
                &l,
                &payload(3, 2),
                WriteCut::Pub(PubCut::Ack)
            ),
            Err(Err::Overflow)
        );
        assert!(d.events.is_empty());
        d.v.w[1] = Witness::clean(2, 1).encode(&l).unwrap();
        assert!(matches!(
            Session::open(&mut d, &l, Guard::Ack),
            Err(Err::Corrupt)
        ));
    }
    #[test]
    fn full_size_cost_with_final_native_drain() {
        let l = layout(32, true);
        let mut d = formatted(&l, payload(MAX, 1));
        let mut s = Session::open(&mut d, &l, Guard::Ack).unwrap();
        d.events.clear();
        for i in 0..16 {
            full(
                &mut s,
                &mut d,
                &l,
                &payload(MAX, 20 + i),
                WriteCut::Pub(PubCut::Ack),
            )
            .unwrap();
        }
        s.drain(&mut d, &l, DrainCut::Pub(PubCut::Ack)).unwrap();
        let mut bytes = 0;
        let mut ff = 0;
        for &e in &d.events {
            match e {
                Event::Bank(_, len) | Event::Home(len) => bytes += len,
                Event::Descriptor(_) | Event::Witness(_) => bytes += B,
                Event::BankFlush | Event::WitnessFlush | Event::HomeFlush => ff += 1,
                Event::Guard => panic!("unexpected guard"),
            }
        }
        assert_eq!(bytes / 512, 4616);
        assert_eq!(ff, 34);
        assert!(matches!(select(&d.d, &l, None).unwrap().kind, Kind::Clean));
        println!(
            "16 x 128KiB + final HOME/clean: {} sectors, {} durable edges",
            bytes / 512,
            ff
        );
    }
}
