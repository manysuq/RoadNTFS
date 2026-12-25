// SPDX-License-Identifier: GPL-2.0-only
//! Original bounded LZX decoder for independent 32 KiB WOF chunks.
//! Format references: Linux fs/ntfs3/lib/lzx_decompress.c (Eric Biggers,
//! GPL-2.0-or-later) and wimlib/src/lzx_decompress.c (LGPL-2.1-or-later).
//! The WIM variant has no sliding dictionary across chunks.
use super::{u16_at, u32_at, Res, EIO, OVERFLOW};

/// Left-aligned reservoir of unread 16-bit little-endian/MSB-first words.
/// A code lookup can reuse lookahead instead of reloading it. Raw block
/// alignment uses the actual consumed bit position, not the prefetch cursor.
struct Bits<'a> {
    input: &'a [u8],
    at: usize,
    word: u32,
    valid: u32,
}
impl<'a> Bits<'a> {
    fn new(input: &'a [u8]) -> Self {
        Self {
            input,
            at: 0,
            word: 0,
            valid: 0,
        }
    }
    fn ensure(&mut self, n: u32) -> Res<()> {
        if n > 16 {
            return Err(EIO);
        }
        while self.valid < n {
            let w = u16_at(self.input, self.at)?;
            let shift = 16u32.checked_sub(self.valid).ok_or(EIO)?;
            self.word |= u32::from(w).checked_shl(shift).ok_or(EIO)?;
            self.at = self.at.checked_add(2).ok_or(OVERFLOW)?;
            self.valid = self.valid.checked_add(16).ok_or(OVERFLOW)?;
        }
        Ok(())
    }
    fn peek(&self, n: u32) -> Res<u32> {
        if n == 0 {
            return Ok(0);
        }
        if n > 16 || n > self.valid {
            return Err(EIO);
        }
        self.word
            .checked_shr(32u32.checked_sub(n).ok_or(EIO)?)
            .ok_or(EIO)
    }
    fn pop(&mut self, n: u32) -> Res<u32> {
        let v = self.peek(n)?;
        self.word = self.word.checked_shl(n).ok_or(EIO)?;
        self.valid = self.valid.checked_sub(n).ok_or(EIO)?;
        Ok(v)
    }
    fn get(&mut self, n: u32) -> Res<u32> {
        self.ensure(n)?;
        self.pop(n)
    }
    fn raw_align(&mut self) -> Res<()> {
        // Always advance to the NEXT 16-bit boundary, including the case
        // where the actual symbol stream was already exactly aligned.
        let consumed = self
            .at
            .checked_mul(8)
            .and_then(|v| v.checked_sub(self.valid as usize))
            .ok_or(EIO)?;
        self.at = consumed
            .checked_div(16)
            .and_then(|v| v.checked_add(1))
            .and_then(|v| v.checked_mul(2))
            .ok_or(OVERFLOW)?;
        self.word = 0;
        self.valid = 0;
        if self.at > self.input.len() {
            return Err(EIO);
        }
        Ok(())
    }
    fn raw(&mut self, n: usize) -> Res<&'a [u8]> {
        if self.valid != 0 {
            return Err(EIO);
        }
        let end = self.at.checked_add(n).ok_or(OVERFLOW)?;
        let p = self.input.get(self.at..end).ok_or(EIO)?;
        self.at = end;
        Ok(p)
    }
}
struct Book<const N: usize, const F: usize> {
    counts: [u16; 17],
    first: [u32; 17],
    starts: [u16; 17],
    symbols: [u16; N],
    min_bits: u8,
    max_bits: u8,
    fast: [u16; F],
}
impl<const N: usize, const F: usize> Book<N, F> {
    fn empty() -> Self {
        Self {
            counts: [0; 17],
            first: [0; 17],
            starts: [0; 17],
            symbols: [0; N],
            min_bits: 0,
            max_bits: 0,
            fast: [0; F],
        }
    }
    #[inline(never)]
    fn build(&mut self, lens: &[u8], max: usize) -> Res<()> {
        if lens.len() != N || max > 16 {
            return Err(EIO);
        }
        if F == 0 || !F.is_power_of_two() || F > 256 {
            return Err(EIO);
        }
        let prefix_bits = F.trailing_zeros();
        self.fast.fill(0);
        self.counts.fill(0);
        self.first.fill(0);
        self.starts.fill(0);
        for &l in lens {
            if l as usize > max {
                return Err(EIO);
            }
            if l != 0 {
                let c = self.counts.get_mut(l as usize).ok_or(EIO)?;
                *c = c.checked_add(1).ok_or(OVERFLOW)?
            }
        }
        let (mut code, mut total) = (0u32, 0u16);
        for i in 1..=16usize {
            code = code
                .checked_add(u32::from(
                    *self.counts.get(i.checked_sub(1).ok_or(EIO)?).ok_or(EIO)?,
                ))
                .and_then(|v| v.checked_mul(2))
                .ok_or(OVERFLOW)?;
            let c = *self.counts.get(i).ok_or(EIO)?;
            if code.checked_add(u32::from(c)).ok_or(OVERFLOW)?
                > 1u32.checked_shl(i as u32).ok_or(EIO)?
            {
                return Err(EIO);
            }
            *self.first.get_mut(i).ok_or(EIO)? = code;
            *self.starts.get_mut(i).ok_or(EIO)? = total;
            total = total.checked_add(c).ok_or(OVERFLOW)?;
        }
        // LZX allows an entirely empty unused tree but not an incomplete
        // nonempty canonical tree. Any attempt to decode an empty tree fails.
        if total != 0
            && code
                .checked_add(u32::from(*self.counts.last().ok_or(EIO)?))
                .ok_or(OVERFLOW)?
                != 65536
        {
            return Err(EIO);
        }
        self.min_bits = self
            .counts
            .iter()
            .enumerate()
            .find(|&(_, c)| *c != 0)
            .map(|(i, _)| i as u8)
            .unwrap_or(0);
        self.max_bits = self
            .counts
            .iter()
            .enumerate()
            .rfind(|&(_, c)| *c != 0)
            .map(|(i, _)| i as u8)
            .unwrap_or(0);
        let mut next = self.starts;
        for (i, &l) in lens.iter().enumerate() {
            if l == 0 {
                continue;
            }
            let at = next.get_mut(l as usize).ok_or(EIO)?;
            let sym = u16::try_from(i).map_err(|_| OVERFLOW)?;
            *self.symbols.get_mut(*at as usize).ok_or(EIO)? = sym;
            if u32::from(l) <= prefix_bits {
                let base = *self.starts.get(l as usize).ok_or(EIO)?;
                let ordinal = at.checked_sub(base).ok_or(EIO)?;
                let code = self
                    .first
                    .get(l as usize)
                    .ok_or(EIO)?
                    .checked_add(u32::from(ordinal))
                    .ok_or(OVERFLOW)?;
                let tail = prefix_bits.checked_sub(u32::from(l)).ok_or(EIO)?;
                let first = code.checked_shl(tail).ok_or(EIO)? as usize;
                let end = first
                    .checked_add(1usize.checked_shl(tail).ok_or(EIO)?)
                    .ok_or(OVERFLOW)?;
                if sym >= 512 {
                    return Err(EIO);
                }
                self.fast
                    .get_mut(first..end)
                    .ok_or(EIO)?
                    .fill((u16::from(l) << 9) | sym);
            }
            *at = at.checked_add(1).ok_or(OVERFLOW)?;
        }
        Ok(())
    }
    fn symbol(&self, bits: &mut Bits<'_>) -> Res<usize> {
        if self.min_bits == 0 || self.max_bits < self.min_bits {
            return Err(EIO);
        }
        let fast_bits = F.trailing_zeros();
        if bits.ensure(fast_bits).is_ok() {
            let prefix = bits.peek(fast_bits)?;
            let hit = *self.fast.get(prefix as usize).ok_or(EIO)?;
            if hit != 0 {
                bits.pop(u32::from(hit >> 9))?;
                return Ok(usize::from(hit & 511));
            }
        }
        if bits.ensure(u32::from(self.max_bits)).is_ok() {
            let all = bits.peek(u32::from(self.max_bits))?;
            for n in self.min_bits..=self.max_bits {
                let c = all
                    .checked_shr(u32::from(self.max_bits.checked_sub(n).ok_or(EIO)?))
                    .ok_or(EIO)?;
                if let Some(s) = self.lookup(c, n as usize)? {
                    bits.pop(u32::from(n))?;
                    return Ok(s);
                }
            }
            return Err(EIO);
        }
        // No speculative read beyond a finite final word. Consume only
        // enough actual bits to reach the symbol, preserving strict EOF.
        let mut c = bits.get(u32::from(self.min_bits))?;
        for n in self.min_bits..=self.max_bits {
            if let Some(s) = self.lookup(c, n as usize)? {
                return Ok(s);
            }
            if n == self.max_bits {
                break;
            }
            c = (c << 1) | bits.get(1)?;
        }
        Err(EIO)
    }
    fn lookup(&self, c: u32, n: usize) -> Res<Option<usize>> {
        if let Some(rel) = c.checked_sub(*self.first.get(n).ok_or(EIO)?) {
            if rel < u32::from(*self.counts.get(n).ok_or(EIO)?) {
                let at = u32::from(*self.starts.get(n).ok_or(EIO)?)
                    .checked_add(rel)
                    .ok_or(OVERFLOW)?;
                return Ok(Some(usize::from(
                    *self.symbols.get(at as usize).ok_or(EIO)?,
                )));
            }
        }
        Ok(None)
    }
}
#[inline(never)]
fn lengths(bits: &mut Bits<'_>, dest: &mut [u8]) -> Res<()> {
    let mut pre_lens = [0u8; 20];
    for l in &mut pre_lens {
        *l = bits.get(4)? as u8
    }
    let mut pre = Book::<20, 64>::empty();
    pre.build(&pre_lens, 15)?;
    let mut p = 0usize;
    while p < dest.len() {
        let sym = pre.symbol(bits)?;
        let (count, len) = match sym {
            0..=16 => (1, (usize::from(*dest.get(p).ok_or(EIO)?) + 17 - sym) % 17),
            17 => (4 + bits.get(4)? as usize, 0),
            18 => (20 + bits.get(5)? as usize, 0),
            19 => {
                let count = 4 + bits.get(1)? as usize;
                let delta = pre.symbol(bits)?;
                if delta > 16 {
                    return Err(EIO);
                }
                (
                    count,
                    (usize::from(*dest.get(p).ok_or(EIO)?) + 17 - delta) % 17,
                )
            }
            _ => return Err(EIO),
        };
        let end = p.checked_add(count).ok_or(OVERFLOW)?;
        dest.get_mut(p..end).ok_or(EIO)?.fill(len as u8);
        p = end;
    }
    Ok(())
}
fn postprocess(output: &mut [u8]) -> Res<()> {
    let limit = output.len().saturating_sub(10);
    let mut p = 0usize;
    while p < limit {
        if *output.get(p).ok_or(EIO)? != 0xe8 {
            p += 1;
            continue;
        }
        let a = p.checked_add(1).ok_or(OVERFLOW)?;
        let end = a.checked_add(4).ok_or(OVERFLOW)?;
        let abs = u32_at(output, a)? as i32;
        let pos = i32::try_from(p).map_err(|_| OVERFLOW)?;
        let converted = if abs >= 0 && abs < 12000000 {
            Some(abs - pos)
        } else if abs < 0 && abs >= -pos {
            Some(abs + 12000000)
        } else {
            None
        };
        if let Some(v) = converted {
            output
                .get_mut(a..end)
                .ok_or(EIO)?
                .copy_from_slice(&v.to_le_bytes());
        }
        p = end;
    }
    Ok(())
}
/// Heap-owned, integer-only, initialized and exclusively held under the
/// per-inode compression mutex by the C VFS. No pointers or invalid values.
pub(crate) struct Workspace {
    main_lens: [u8; 496],
    len_lens: [u8; 249],
    main: Book<496, 256>,
    length: Book<249, 256>,
    aligned: Book<8, 64>,
}
#[cfg(test)]
impl Workspace {
    fn new() -> Self {
        Self {
            main_lens: [0; 496],
            len_lens: [0; 249],
            main: Book::empty(),
            length: Book::empty(),
            aligned: Book::empty(),
        }
    }
}
#[inline(never)]
pub(crate) fn decode(input: &[u8], output: &mut [u8], work: &mut Workspace) -> Res<()> {
    if input.is_empty() || output.is_empty() || output.len() > 32768 {
        return Err(EIO);
    }
    let mut bits = Bits::new(input);
    let Workspace {
        main_lens,
        len_lens,
        main,
        length,
        aligned,
    } = work;
    main_lens.fill(0);
    len_lens.fill(0);
    let mut recent = [1usize; 3];
    let mut p = 0usize;
    let mut may_e8 = false;
    while p < output.len() {
        let kind = bits.get(3)?;
        let n = if bits.get(1)? != 0 {
            32768
        } else {
            bits.get(16)? as usize
        };
        let end = p.checked_add(n).ok_or(OVERFLOW)?;
        if n == 0 || end > output.len() {
            return Err(EIO);
        }
        if kind == 3 {
            bits.raw_align()?;
            for r in &mut recent {
                *r = u32_at(bits.raw(4)?, 0)? as usize;
                if *r == 0 || *r > 32768 {
                    return Err(EIO);
                }
            }
            output
                .get_mut(p..end)
                .ok_or(EIO)?
                .copy_from_slice(bits.raw(n)?);
            if n & 1 != 0 {
                bits.raw(1)?;
            }
            may_e8 = true;
            p = end;
            continue;
        }
        if kind == 2 {
            let mut lens = [0u8; 8];
            for v in &mut lens {
                *v = bits.get(3)? as u8;
            }
            aligned.build(&lens, 7)?;
        } else if kind != 1 {
            return Err(EIO);
        }
        lengths(&mut bits, main_lens.get_mut(..256).ok_or(EIO)?)?;
        lengths(&mut bits, main_lens.get_mut(256..).ok_or(EIO)?)?;
        lengths(&mut bits, len_lens)?;
        main.build(main_lens, 16)?;
        length.build(len_lens, 16)?;
        while p < end {
            let s = main.symbol(&mut bits)?;
            if s < 256 {
                may_e8 |= s == 0xe8;
                *output.get_mut(p).ok_or(EIO)? = s as u8;
                p += 1;
                continue;
            }
            let header = s.checked_sub(256).ok_or(EIO)?;
            let slot = header / 8;
            let mut len = header % 8;
            if len == 7 {
                len = len.checked_add(length.symbol(&mut bits)?).ok_or(OVERFLOW)?
            }
            len = len.checked_add(2).ok_or(OVERFLOW)?;
            let offset = if slot < 3 {
                let r = *recent.get(slot).ok_or(EIO)?;
                let newest = *recent.first().ok_or(EIO)?;
                *recent.get_mut(slot).ok_or(EIO)? = newest;
                r
            } else {
                if slot >= 30 {
                    return Err(EIO);
                }
                let extra = (slot / 2).checked_sub(1).ok_or(EIO)? as u32;
                let base = (2u32 + (slot & 1) as u32).checked_shl(extra).ok_or(EIO)?;
                let tail = if kind == 2 && extra >= 3 {
                    (bits.get(extra - 3)? << 3) | aligned.symbol(&mut bits)? as u32
                } else {
                    bits.get(extra)?
                };
                let r = base
                    .checked_add(tail)
                    .and_then(|v| v.checked_sub(2))
                    .ok_or(EIO)? as usize;
                let r0 = *recent.first().ok_or(EIO)?;
                let r1 = *recent.get(1).ok_or(EIO)?;
                *recent.get_mut(2).ok_or(EIO)? = r1;
                *recent.get_mut(1).ok_or(EIO)? = r0;
                r
            };
            *recent.first_mut().ok_or(EIO)? = offset;
            p = super::lzcopy::copy_match(output, p, len, offset, end)?;
        }
    }
    // No match can introduce an E8 byte without an earlier literal or raw block.
    if may_e8 {
        postprocess(output)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn internal_raw_odd_even_and_precise_bounds() {
        let mut work = Workspace::new();
        for n in [3usize, 4, 123, 32767, 32768] {
            let word = ((3u32 << 17) | (n as u32)) << 12;
            let mut input = Vec::new();
            input.extend_from_slice(&((word >> 16) as u16).to_le_bytes());
            input.extend_from_slice(&(word as u16).to_le_bytes());
            for _ in 0..3 {
                input.extend_from_slice(&1u32.to_le_bytes());
            }
            let raw = vec![0x42; n];
            input.extend_from_slice(&raw);
            if n & 1 != 0 {
                input.push(0);
            }
            let mut out = vec![0; n];
            assert_eq!(decode(&input, &mut out, &mut work), Ok(()));
            assert_eq!(out, raw);
            for end in [0, 1, 2, 3, 4, 15, input.len() - 1] {
                assert!(decode(&input[..end], &mut out, &mut work).is_err());
            }
            input[4..8].fill(0);
            assert!(decode(&input, &mut out, &mut work).is_err());
        }
    }
    #[test]
    fn canonical_and_mutated_inputs_are_bounded() {
        let mut book = Book::<4, 8>::empty();
        assert!(book.build(&[1, 1, 1, 1], 16).is_err());
        assert!(book.build(&[3, 3, 3, 3], 16).is_err());
        assert_eq!(book.build(&[0, 0, 0, 0], 16), Ok(()));
        assert!(book.symbol(&mut Bits::new(&[0, 0])).is_err());
        assert_eq!(book.build(&[2, 2, 2, 2], 16), Ok(()));
        let input = [0, 0b00011011];
        let mut bits = Bits::new(&input);
        for expected in [0, 1, 2, 3] {
            assert_eq!(book.symbol(&mut bits), Ok(expected));
        }
        let mut work = Workspace::new();
        let mut r = 1u64;
        let mut inbuf = [0u8; 257];
        let mut out = [0u8; 1024];
        for i in 0..10000 {
            for b in &mut inbuf {
                r ^= r << 13;
                r ^= r >> 7;
                r ^= r << 17;
                *b = r as u8;
            }
            let n = (r as usize) % inbuf.len();
            let m = (i % out.len()) + 1;
            let _ = decode(&inbuf[..n], &mut out[..m], &mut work);
        }
    }
}
