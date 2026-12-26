//! RDFIDX17 preserves full logical IDs at the block boundary. Separate
//! substreams keep an inline integer or timestamp from inflating every IRI
//! in the same column to sixty bits. Within a tag, an exact common stride
//! (for example, midnight timestamps) is worth storing only if its eight
//! bytes pay for themselves. No palette, per-store numbers or float math.
//!
//! The existing lane base holds a 16-bit tag mask. The body starts with one
//! packed ordinal per row into its sorted set bits, then one stream per
//! present tag: minimum, width (bit 7 indicates a following u64 stride),
//! optional stride, and bit-packed quotients, in original row order.

use super::{Packing, bit_width, invalid, pack, take, unpack};
use crate::model::{TermId, id_tag};
use std::io;

pub(super) const FLAG: u8 = 194;
const TAGS: usize = 16;
const ROWS: usize = 256;
const STRIDE: u8 = 128;

// The decoded lane and its tag cursor both die before the packed
// sink can repack a frame. Check their combined working set.
const _: () = assert!(size_of::<[[TermId; 1]; ROWS]>() + size_of::<[usize; TAGS]>() <= 4 << 10);

#[derive(Clone, Copy, Default)]
struct Group {
    first: u64,
    min: u64,
    max: u64,
    scale: u64,
    len: usize,
    at: usize,
    code: u64,
    width: u8,
}

fn tag(value: u64) -> usize {
    id_tag::of(TermId(value)) as usize
}

fn bytes(n: usize, width: u8) -> usize {
    (n * usize::from(width)).div_ceil(8)
}

impl Group {
    fn observe(&mut self, value: u64) {
        if self.len == 0 {
            self.first = value;
            self.min = value;
            self.max = value;
        } else {
            self.min = self.min.min(value);
            self.max = self.max.max(value);
            if self.scale != 1 {
                let mut d = value.abs_diff(self.first);
                while d != 0 {
                    (self.scale, d) = (d, self.scale % d);
                }
            }
        }
        self.len += 1;
    }

    /// Assign a contiguous slice and choose the cheapest exact scale.
    fn plan(&mut self, code: usize, cursor: &mut usize) -> usize {
        self.code = code as u64;
        self.at = *cursor;
        *cursor += self.len;
        let span = self.max - self.min;
        let full = bit_width(span);
        if self.scale > 1 {
            let width = bit_width(span / self.scale);
            let scaled = 8 + bytes(self.len, width);
            if scaled < bytes(self.len, full) {
                self.width = width;
                return 9 + scaled;
            }
        }
        self.width = full;
        self.scale = 1;
        9 + bytes(self.len, full)
    }

    fn place(&mut self, value: u64, quotients: &mut [u64]) -> u64 {
        quotients[self.at] = (value - self.min) / self.scale;
        self.at += 1;
        self.code
    }

    fn emit(&self, quotients: &[u64], out: &mut Vec<u8>) {
        if self.len == 0 {
            return;
        }
        out.extend_from_slice(&self.min.to_le_bytes());
        if self.scale > 1 {
            out.push(self.width | STRIDE);
            out.extend_from_slice(&self.scale.to_le_bytes());
        } else {
            out.push(self.width);
        }
        if self.width > 0 {
            pack(
                &quotients[self.at - self.len..self.at],
                self.width.into(),
                out,
                Packing::Fast,
            );
        }
    }
}

/// Leave the incumbent intact unless the full body is strictly smaller.
pub(super) fn encode(values: &[u64], limit: usize, begin: usize, out: &mut Vec<u8>) -> Option<u64> {
    let mut groups = [Group::default(); TAGS];
    let mut mask = 0_u16;
    for &value in values {
        let t = tag(value);
        mask |= 1 << t;
        groups[t].observe(value);
    }
    let bits = bit_width(u64::from(mask.count_ones() - 1));
    let mut size = bytes(values.len(), bits);
    let mut n = 0;
    for (code, g) in groups.iter_mut().filter(|g| g.len != 0).enumerate() {
        size += g.plan(code, &mut n);
        if size >= limit {
            return None;
        }
    }
    let mut symbols = [0; ROWS];
    let mut quotients = [0; ROWS];
    for (slot, &value) in symbols.iter_mut().zip(values) {
        *slot = groups[tag(value)].place(value, &mut quotients);
    }
    out.truncate(begin);
    if bits > 0 {
        pack(&symbols[..n], bits.into(), out, Packing::Fast);
    }
    for group in groups {
        group.emit(&quotients, out);
    }
    debug_assert_eq!(out.len() - begin, size);
    Some(u64::from(mask))
}

fn word(body: &mut &[u8]) -> io::Result<u64> {
    Ok(u64::from_le_bytes(take(body, 8)?.try_into().unwrap()))
}

pub(super) fn decode<const N: usize>(
    body: &mut &[u8],
    rows: &mut [[TermId; N]],
    lane: usize,
    mut mask: u64,
) -> io::Result<()> {
    if mask == 0 || mask >= 1 << TAGS {
        return Err(invalid("invalid tag mask"));
    }
    let count = mask.count_ones() as usize;
    let bits = bit_width((count - 1) as u64);
    unpack(body, rows, lane, 0, bits, false, Packing::Fast)?;
    let mut next = [0; TAGS];
    for row in rows.iter() {
        let slot = row[lane].0 as usize;
        if slot >= count {
            return Err(invalid("invalid tag ordinal"));
        }
        next[slot] += 1;
    }
    let mut scratch = [[TermId(0)]; ROWS];
    let mut at = 0;
    // Replace lengths with stream offsets as each group is decoded.
    for cursor in &mut next[..count] {
        let len = *cursor;
        let min = word(body)?;
        let flag = take(body, 1)?[0];
        let width = flag & !STRIDE;
        let t = mask.trailing_zeros() as usize;
        mask &= mask - 1;
        if len == 0 || tag(min) != t || width > 60 {
            return Err(invalid("invalid tag stream"));
        }
        let scaled = flag & STRIDE != 0;
        let values = &mut scratch[at..at + len];
        if scaled {
            let scale = word(body)?;
            if scale < 2 || width == 0 {
                return Err(invalid("invalid tag stride"));
            }
            unpack(body, values, 0, 0, width, false, Packing::Fast)?;
            for [v] in values.iter_mut() {
                v.0 =
                    v.0.checked_mul(scale)
                        .and_then(|x| min.checked_add(x))
                        .ok_or_else(|| invalid("tag stride overflow"))?;
            }
        } else {
            unpack(body, values, 0, min, width, false, Packing::Fast)?;
        }
        let mut present = false;
        for [v] in values {
            if tag(v.0) != t {
                return Err(invalid("value outside tag"));
            }
            present |= v.0 == min;
        }
        if !present {
            return Err(invalid("tag minimum absent from stream"));
        }
        *cursor = at;
        at += len;
    }
    for row in rows {
        let ordinal = &mut next[row[lane].0 as usize];
        row[lane] = scratch[*ordinal][0];
        *ordinal += 1;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::block_codec::{Format, Policy};

    #[test]
    fn a_declared_minimum_must_be_observed() {
        for stride in [false, true] {
            let mut lane = 1u64.to_le_bytes().to_vec();
            lane.push(if stride { STRIDE | 2 } else { 2 });
            if stride {
                lane.extend_from_slice(&2u64.to_le_bytes());
            }
            lane.push(0b00_11_10_01);
            let mut dest = [[TermId(0)]; 3];
            assert!(decode(&mut lane.as_slice(), &mut dest, 0, 1).is_err());
            *lane.last_mut().unwrap() = 0b00_11_00_01;
            decode(&mut lane.as_slice(), &mut dest, 0, 1).unwrap();
            assert_eq!(dest[1], [TermId(1)]);
        }
    }

    fn mixed() -> Vec<[TermId; 3]> {
        (0..256_u64)
            .map(|i| {
                let v = match i % 3 {
                    0 => (1 << 60) + i + 1,
                    1 => (6 << 60) + (1 << 59) + i % 31,
                    _ => (10 << 60) + 86_400_000_000 * (i + 1),
                };
                [TermId(i + 1), TermId(1), TermId(v)]
            })
            .collect()
    }

    #[test]
    fn alternating_iris_integers_and_midnights_need_no_wide_lane() {
        let rows = mixed();
        let bytes = Policy::encode_stratified(&rows).unwrap();
        assert_eq!(bytes[26], FLAG);
        assert!(bytes.len() * 2 < Policy::All.encode(&rows).unwrap().len());
        let mut out = Vec::new();
        Format::Stratified
            .decode_into(&bytes, rows.len(), &mut out)
            .unwrap();
        assert_eq!(rows, out);
        assert!(
            Format::Adaptive
                .decode_into(&bytes, rows.len(), &mut out)
                .is_err()
        );
        assert!(out.is_empty());
        for n in 0..bytes.len() {
            assert!(
                Format::Stratified
                    .decode_into(&bytes[..n], rows.len(), &mut out)
                    .is_err()
            );
            assert!(out.is_empty());
        }
    }

    #[test]
    fn reject_bad_mask_unused_selector_wrong_tag_and_overflow() {
        let values: Vec<_> = mixed().iter().map(|r| r[2].0).collect();
        let mut body = Vec::new();
        let tags = encode(&values, usize::MAX, 0, &mut body).unwrap();
        let mut out = [[TermId(0)]; ROWS];
        for mask in [0, tags | 1 << 16, tags | 1 << 14, tags - 1] {
            assert!(decode(&mut body.as_slice(), &mut out, 0, mask).is_err());
        }
        body[0] |= 3;
        assert!(decode(&mut body.as_slice(), &mut out, 0, tags).is_err());

        let values: Vec<_> = (1..=256_u64).map(|i| (7 << 60) + i * 1_000_000).collect();
        let mut body = Vec::new();
        let mask = encode(&values, usize::MAX, 0, &mut body).unwrap();
        assert_eq!(body[8], STRIDE | 8);
        for scale in [0_u64, 1, 1 << 60, u64::MAX] {
            body[9..17].copy_from_slice(&scale.to_le_bytes());
            assert!(decode(&mut body.as_slice(), &mut out, 0, mask).is_err());
        }
    }
}
