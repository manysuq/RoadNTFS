// SPDX-License-Identifier: GPL-2.0-only
//! Checked native NTFS LZNT1 compression-unit decoder.
use super::{Res, EIO, OVERFLOW};

pub(crate) fn decode(input: &[u8], output: &mut [u8], required: usize) -> Res<()> {
    if required > output.len() || output.len() % 4096 != 0 {
        return Err(EIO);
    }
    output.fill(0);
    let mut ip = 0usize;
    let mut op = 0usize;
    let mut terminated = false;
    while op < output.len() {
        let header = super::u16_at(input, ip)?;
        ip = ip.checked_add(2).ok_or(OVERFLOW)?;
        if header == 0 {
            terminated = true;
            break;
        }
        if header & 0x7000 != 0x3000 {
            return Err(EIO);
        }
        let len = (header as usize & 0xfff).checked_add(1).ok_or(OVERFLOW)?;
        let chunk = super::bytes(input, ip, len)?;
        ip = ip.checked_add(len).ok_or(OVERFLOW)?;
        let block = output
            .get_mut(op..op.checked_add(4096).ok_or(OVERFLOW)?)
            .ok_or(EIO)?;
        let n = if header & 0x8000 == 0 {
            block.get_mut(..len).ok_or(EIO)?.copy_from_slice(chunk);
            len
        } else {
            decode_chunk(chunk, block)?
        };
        op = op.checked_add(n).ok_or(OVERFLOW)?;
        // A short final block is legal for partial initialized units.
        if n < 4096 {
            break;
        }
    }
    // A zero terminator can encode an all-zero remainder. A short *nonzero*
    // chunk may only be the final initialized data; don't silently fill a
    // missing initialized region. Explicit zero terminator permits zero fill.
    if op < required {
        if !terminated {
            return Err(EIO);
        }
    }
    Ok(())
}
fn decode_chunk(input: &[u8], out: &mut [u8]) -> Res<usize> {
    let mut ip = 0usize;
    let mut op = 0usize;
    while ip < input.len() {
        let flags = *input.get(ip).ok_or(EIO)?;
        ip = ip.checked_add(1).ok_or(OVERFLOW)?;
        if ip == input.len() {
            return Err(EIO);
        }
        for bit in 0..8 {
            if ip == input.len() {
                break;
            }
            if flags & (1u8 << bit) == 0 {
                *out.get_mut(op).ok_or(EIO)? = *input.get(ip).ok_or(EIO)?;
                ip = ip.checked_add(1).ok_or(OVERFLOW)?;
                op = op.checked_add(1).ok_or(OVERFLOW)?;
            } else {
                if op == 0 {
                    return Err(EIO);
                }
                let token = super::u16_at(input, ip)? as usize;
                ip = ip.checked_add(2).ok_or(OVERFLOW)?;
                let mut pos = op.checked_sub(1).ok_or(EIO)?;
                let mut mask = 0xfffusize;
                let mut shift = 12u32;
                while pos >= 16 {
                    pos >>= 1;
                    mask >>= 1;
                    shift = shift.checked_sub(1).ok_or(EIO)?;
                }
                let dist = (token >> shift).checked_add(1).ok_or(OVERFLOW)?;
                let length = (token & mask).checked_add(3).ok_or(OVERFLOW)?;
                let end = op.checked_add(length).ok_or(OVERFLOW)?;
                if end > out.len() || dist > op {
                    return Err(EIO);
                }
                while op < end {
                    let source = op.checked_sub(dist).ok_or(EIO)?;
                    let b = *out.get(source).ok_or(EIO)?;
                    *out.get_mut(op).ok_or(EIO)? = b;
                    op = op.checked_add(1).ok_or(OVERFLOW)?;
                }
            }
        }
    }
    Ok(op)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn literal_phrase_overlap_and_bounds() {
        let mut out = [0u8; 4096];
        // literal A, phrase offset 1 length 4095
        assert_eq!(
            decode(&[3, 0xb0, 2, b'A', 0xfc, 0x0f], &mut out, 4096),
            Ok(())
        );
        assert!(out.iter().all(|b| *b == b'A'));
        assert!(decode(&[2, 0xb0, 1, 0, 0], &mut out, 4096).is_err());
        assert!(decode(&[1, 0xb0, 1, 0], &mut out, 4096).is_err());
        assert!(decode(&[0x01, 0x20, 0, 0], &mut out, 4096).is_err());
        assert!(decode(&[0xff, 0x3f, 1], &mut out, 4096).is_err());
    }
    #[test]
    fn deterministic_malformed_streams_no_panic() {
        let mut x = 0x9e3779b9u32;
        let mut input = [0u8; 256];
        let mut out = [0u8; 4096];
        for i in 0..2048 {
            for b in input.iter_mut() {
                x ^= x << 13;
                x ^= x >> 17;
                x ^= x << 5;
                *b = x as u8;
            }
            let n = i % input.len();
            let _ = decode(&input[..n], &mut out, 4096);
        }
    }
}
