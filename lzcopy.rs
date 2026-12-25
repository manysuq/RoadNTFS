// SPDX-License-Identifier: GPL-2.0-only
//! Checked overlapping LZ history copy for WOF codecs. Every byte copied
//! comes from already initialized history; double the completed prefix for
//! an overlap rather than walking one byte at a time.
use super::{Res, EIO, OVERFLOW};

#[inline]
pub(crate) fn copy_match(
    output: &mut [u8],
    pos: usize,
    length: usize,
    offset: usize,
    limit: usize,
) -> Res<usize> {
    let end = pos.checked_add(length).ok_or(OVERFLOW)?;
    let source = pos.checked_sub(offset).ok_or(EIO)?;
    if offset == 0 || length == 0 || end > limit {
        return Err(EIO);
    }
    let (history, remaining) = output.get_mut(..end).ok_or(EIO)?.split_at_mut(pos);
    if offset == 1 {
        let b = *history.get(source).ok_or(EIO)?;
        remaining.fill(b);
        return Ok(end);
    }
    let initial = length.min(offset);
    let from = history
        .get(source..source.checked_add(initial).ok_or(OVERFLOW)?)
        .ok_or(EIO)?;
    remaining
        .get_mut(..initial)
        .ok_or(EIO)?
        .copy_from_slice(from);
    let mut produced = initial;
    while produced < length {
        let count = produced.min(length.checked_sub(produced).ok_or(EIO)?);
        let (completed, tail) = remaining.split_at_mut(produced);
        tail.get_mut(..count)
            .ok_or(EIO)?
            .copy_from_slice(completed.get(..count).ok_or(EIO)?);
        produced = produced.checked_add(count).ok_or(OVERFLOW)?;
    }
    Ok(end)
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn overlapping_copy_matches_scalar_oracle() {
        for pos in 1..96usize {
            for offset in 1..=pos {
                for length in [1, 2, 3, 7, 16, 31, 63, 128, 255, 257, 511] {
                    let mut a = vec![0u8; pos + length + 5];
                    for (i, p) in a[..pos].iter_mut().enumerate() {
                        *p = (i * 37 % 251) as u8;
                    }
                    let mut b = a.clone();
                    for i in pos..pos + length {
                        b[i] = b[i - offset];
                    }
                    assert_eq!(
                        copy_match(&mut a, pos, length, offset, pos + length),
                        Ok(pos + length)
                    );
                    assert_eq!(a, b);
                }
            }
        }
        let mut a = [0u8; 16];
        for (p, l, o, limit) in [
            (0, 1, 1, 16),
            (2, 1, 0, 16),
            (3, 0, 1, 16),
            (2, 15, 2, 17),
            (2, 3, 2, 4),
            (usize::MAX, 1, 1, usize::MAX),
        ] {
            assert!(copy_match(&mut a, p, l, o, limit).is_err())
        }
    }
}
