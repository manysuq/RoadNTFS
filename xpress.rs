// SPDX-License-Identifier: GPL-2.0-only
//! Bounded XPRESS Huffman (MS-XCA 2.2) block decoder, used by WOF's
//! independent 4/8/16 KiB file-provider chunks. Original Rust implementation
//! of canonical-code reconstruction and checked overlapping LZ77 copies.
//! Format references: Microsoft MS-XCA 2.2.4; Linux ntfs3/lib/
//! xpress_decompress.c (Eric Biggers, GPL-2.0-or-later) for WOF block framing.
use super::{u16_at, Res, EIO, OVERFLOW};
const SYMBOLS: usize = 512;
const MAX_BITS: usize = 15;
struct Codebook {
    counts: [u16; 16],
    first: [u32; 16],
    starts: [u16; 16],
    symbols: [u16; SYMBOLS],
}
impl Codebook {
    fn new(raw: &[u8]) -> Res<Self> {
        let lens = raw.get(..256).ok_or(EIO)?;
        let (mut counts, mut first, mut starts) = ([0u16; 16], [0u32; 16], [0u16; 16]);
        for b in lens {
            for len in [b & 15, b >> 4] {
                if len != 0 {
                    let c = counts.get_mut(len as usize).ok_or(EIO)?;
                    *c = c.checked_add(1).ok_or(OVERFLOW)?;
                }
            }
        }
        let mut code = 0u32;
        let mut total = 0u16;
        for len in 1..=MAX_BITS {
            let previous = *counts.get(len.checked_sub(1).ok_or(EIO)?).ok_or(EIO)? as u32;
            code = code
                .checked_add(previous)
                .and_then(|n| n.checked_mul(2))
                .ok_or(OVERFLOW)?;
            let count = *counts.get(len).ok_or(EIO)?;
            if code.checked_add(count as u32).ok_or(OVERFLOW)?
                > 1u32.checked_shl(len as u32).ok_or(OVERFLOW)?
            {
                return Err(EIO);
            }
            *first.get_mut(len).ok_or(EIO)? = code;
            *starts.get_mut(len).ok_or(EIO)? = total;
            total = total.checked_add(count).ok_or(OVERFLOW)?;
        }
        // MS-XCA requires the canonical table to be exactly complete.
        if code
            .checked_add(u32::from(*counts.last().ok_or(EIO)?))
            .ok_or(OVERFLOW)?
            != 1u32 << MAX_BITS
        {
            return Err(EIO);
        }
        let mut symbols = [0u16; SYMBOLS];
        let mut next = starts;
        for sym in 0..SYMBOLS {
            let b = *lens.get(sym / 2).ok_or(EIO)?;
            let len = if sym & 1 == 0 { b & 15 } else { b >> 4 } as usize;
            if len == 0 {
                continue;
            }
            let at = next.get_mut(len).ok_or(EIO)?;
            *symbols.get_mut(*at as usize).ok_or(EIO)? = sym as u16;
            *at = at.checked_add(1).ok_or(OVERFLOW)?;
        }
        Ok(Self {
            counts,
            first,
            starts,
            symbols,
        })
    }
    fn symbol(&self, bits: &mut Bits<'_>) -> Res<u16> {
        bits.ensure(MAX_BITS as u32)?;
        let all = bits.peek(MAX_BITS as u32)?;
        for n in 1..=MAX_BITS {
            let code = all.checked_shr((MAX_BITS - n) as u32).ok_or(EIO)?;
            let first = *self.first.get(n).ok_or(EIO)?;
            let count = u32::from(*self.counts.get(n).ok_or(EIO)?);
            if let Some(rel) = code.checked_sub(first) {
                if rel < count {
                    let idx = u32::from(*self.starts.get(n).ok_or(EIO)?)
                        .checked_add(rel)
                        .ok_or(OVERFLOW)?;
                    let sym = *self.symbols.get(idx as usize).ok_or(EIO)?;
                    bits.pop(n as u32)?;
                    return Ok(sym);
                }
            }
        }
        Err(EIO)
    }
}
/// Left-aligned bit reservoir; input words are little endian, bits consumed
/// most-significant first. Extra-length raw bytes occur after word lookahead.
struct Bits<'a> {
    raw: &'a [u8],
    at: usize,
    word: u32,
    valid: u32,
}
impl<'a> Bits<'a> {
    fn new(raw: &'a [u8]) -> Self {
        Self {
            raw,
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
            let w = u16_at(self.raw, self.at)?;
            self.at = self.at.checked_add(2).ok_or(OVERFLOW)?;
            let shift = 16u32.checked_sub(self.valid).ok_or(EIO)?;
            self.word |= u32::from(w).checked_shl(shift).ok_or(EIO)?;
            self.valid = self.valid.checked_add(16).ok_or(OVERFLOW)?;
        }
        Ok(())
    }
    fn peek(&self, n: u32) -> Res<u32> {
        if n == 0 {
            return Ok(0);
        }
        if n > self.valid || n > 16 {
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
    fn byte(&mut self) -> Res<u8> {
        let b = *self.raw.get(self.at).ok_or(EIO)?;
        self.at = self.at.checked_add(1).ok_or(OVERFLOW)?;
        Ok(b)
    }
    fn raw16(&mut self) -> Res<u16> {
        let w = u16_at(self.raw, self.at)?;
        self.at = self.at.checked_add(2).ok_or(OVERFLOW)?;
        Ok(w)
    }
}
#[inline(never)]
pub(crate) fn decode(raw: &[u8], output: &mut [u8]) -> Res<()> {
    if output.is_empty() || output.len() > 16384 {
        return Err(EIO);
    }
    let book = Codebook::new(raw)?;
    let mut bits = Bits::new(raw.get(256..).ok_or(EIO)?);
    let mut pos = 0usize;
    while pos < output.len() {
        let s = book.symbol(&mut bits)?;
        if s < 256 {
            *output.get_mut(pos).ok_or(EIO)? = s as u8;
            pos = pos.checked_add(1).ok_or(OVERFLOW)?;
            continue;
        }
        let slot = u32::from((s >> 4) & 15);
        let mut length = usize::from(s & 15);
        // Refill before interspersed raw length bytes, as required by the
        // XPRESS word-oriented stream. Offset bits remain in the reservoir.
        bits.ensure(16)?;
        let offset = usize::try_from((1u32.checked_shl(slot).ok_or(EIO)?) | bits.pop(slot)?)
            .map_err(|_| OVERFLOW)?;
        if length == 15 {
            let extra = usize::from(bits.byte()?);
            length = if extra == 255 {
                let full = usize::from(bits.raw16()?);
                if full < 15 {
                    return Err(EIO);
                }
                full
            } else {
                length.checked_add(extra).ok_or(OVERFLOW)?
            };
        }
        length = length.checked_add(3).ok_or(OVERFLOW)?;
        let end = pos.checked_add(length).ok_or(OVERFLOW)?;
        let from = pos.checked_sub(offset).ok_or(EIO)?;
        if offset == 0 || end > output.len() {
            return Err(EIO);
        }
        if offset == 1 {
            let b = *output.get(from).ok_or(EIO)?;
            output.get_mut(pos..end).ok_or(EIO)?.fill(b);
        } else if offset >= length {
            output.copy_within(from..from.checked_add(length).ok_or(OVERFLOW)?, pos);
        } else {
            while pos < end {
                let from = pos.checked_sub(offset).ok_or(EIO)?;
                let b = *output.get(from).ok_or(EIO)?;
                *output.get_mut(pos).ok_or(EIO)? = b;
                pos = pos.checked_add(1).ok_or(OVERFLOW)?;
            }
        }
        pos = end;
    }
    Ok(())
}
#[cfg(test)]
mod tests {
    use super::*;
    use std::{vec, vec::Vec};
    fn rep(byte: u8, size: usize) -> Vec<u8> {
        let mut r = vec![0; 256];
        for sym in [byte as usize, 271] {
            r[sym / 2] |= 1 << (4 * (sym % 2));
        }
        r.extend_from_slice(&0x4000u16.to_le_bytes());
        r.extend_from_slice(&[0, 0, 255]);
        r.extend_from_slice(&((size - 4) as u16).to_le_bytes());
        r
    }
    #[test]
    fn independently_encoded_long_matches_all_xpress_chunk_sizes() {
        for n in [4096, 8192, 16384] {
            let mut out = vec![0; n];
            decode(&rep(b'A', n), &mut out).unwrap();
            assert!(out.iter().all(|b| *b == b'A'));
        }
    }
    #[test]
    fn short_literals_offset_two_and_overlap() {
        // Four canonical symbols A,B,C,distance-2 long-match symbol287.
        let mut r = vec![0; 256];
        for sym in [65usize, 66, 67, 287] {
            r[sym / 2] |= 2 << (4 * (sym % 2));
        }
        r.extend_from_slice(&0x1c00u16.to_le_bytes());
        r.extend_from_slice(&[0, 0, 255]);
        r.extend_from_slice(&4091u16.to_le_bytes());
        let mut out = vec![0; 4096];
        decode(&r, &mut out).unwrap();
        assert!(out
            .iter()
            .enumerate()
            .all(|(i, b)| *b == if i % 2 == 0 { b'A' } else { b'B' }));
    }
    #[test]
    fn strict_truncated_oversubscribed_bad_backref_and_fuzz() {
        let actual = rep(65, 4096);
        let mut out = vec![0; 4096];
        for i in 0..actual.len() {
            assert!(decode(&actual[..i], &mut out).is_err());
        }
        let mut bad = actual.clone();
        bad[0] = 0x11;
        assert!(decode(&bad, &mut out).is_err());
        let mut bad = actual.clone();
        bad[256..258].copy_from_slice(&0x8000u16.to_le_bytes());
        assert!(decode(&bad, &mut out).is_err());
        let mut bad = actual.clone();
        bad[261..263].copy_from_slice(&65535u16.to_le_bytes());
        assert!(decode(&bad, &mut out).is_err());
        let mut rng = 0x9cad34f31u64;
        let mut buffer = vec![0; 1024];
        for i in 0..10000 {
            for b in &mut buffer {
                rng ^= rng << 13;
                rng ^= rng >> 7;
                rng ^= rng << 17;
                *b = rng as u8;
            }
            let _ = decode(&buffer[..i % buffer.len()], &mut out);
        }
    }
}
