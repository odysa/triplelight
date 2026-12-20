//! Optional RDFIDX06 lanes. Every block keeps the RDFIDX05 header and may
//! mix its original lanes with two new kinds. Each decision includes every
//! byte of side information and padding. Ties preserve the old encoding.

use super::{ROTATED, TAG_BITS, bit_width, header_len, invalid, pack, take, unpack};
use crate::model::TermId;
use std::io;

const GAP: u8 = 65; // 65..=127 encode widths 0..=62
pub(crate) const DICTIONARY: u8 = 193;
const MAX_SYMBOLS: usize = 128;
pub(super) const RESTART: usize = 9; // row ordinal and absolute ID
const ROWS: usize = 256;

/// Writer-only controls for independent ablations. Readers always follow
/// the on-disk version and accept all its encodings.
#[derive(Clone, Copy, PartialEq, Eq)]
pub(crate) enum Policy {
    Gap,
    Dictionary,
    All,
}

fn packed_len(count: usize, width: u8) -> usize {
    (count * usize::from(width)).div_ceil(8)
}

/// V5 cost model. If all tags agree, rotation only shifts the span left.
fn baseline(values: &[u64], first: bool) -> io::Result<(u64, u8)> {
    if first {
        // Accumulate the order check alongside the width reduction. A
        // wrapped difference is discarded before it can reach a frame.
        let mut max = 0;
        let mut backwards = false;
        for &[a, b] in values.array_windows() {
            max |= b.wrapping_sub(a);
            backwards |= b < a;
        }
        if backwards {
            return Err(invalid("unsorted first column"));
        }
        return Ok((values[0], bit_width(max)));
    }
    let (lo, hi) = values
        .iter()
        .fold((u64::MAX, 0), |(l, h), &v| (l.min(v), h.max(v)));
    let width = bit_width(hi - lo);
    if (lo ^ hi) >> (64 - TAG_BITS) != 0 {
        let (min, max) = values.iter().fold((u64::MAX, 0), |(l, h), &v| {
            let x = v.rotate_left(TAG_BITS);
            (l.min(x), h.max(x))
        });
        let rotated = bit_width(max - min);
        if rotated < width {
            return Ok((min, rotated | ROTATED));
        }
    }
    Ok((lo, width))
}

/// Independent counters break serial increments on long runs of equal
/// gaps. At most 255 differences contribute to any sum, including the
/// short tail. A backwards step always needs an absolute restart.
fn gap_plan(values: &[u64], mut best: usize) -> Option<(u8, usize)> {
    let mut hist = [[0_u8; 65]; 4];
    let mut prev = values[0];
    let (chunks, tail) = values[1..].as_chunks::<4>();
    let mut count = |buckets: &mut [u8; 65], v: u64| {
        let d = v.checked_sub(prev).unwrap_or(u64::MAX);
        buckets[usize::from(bit_width(d))] += 1;
        prev = v;
    };
    for chunk in chunks {
        for (buckets, &v) in hist.iter_mut().zip(chunk) {
            count(buckets, v);
        }
    }
    for &v in tail {
        count(&mut hist[0], v);
    }
    let mut chosen = None;
    let mut restarts = values.len() - 1;
    for width in 0..63 {
        let frequency = hist.iter().map(|h| h[width]).sum::<u8>();
        let fixed = 1 + packed_len(values.len(), width as u8);
        if fixed >= best {
            break;
        }
        restarts -= usize::from(frequency);
        let cost = fixed + RESTART * restarts;
        if cost < best {
            best = cost;
            chosen = Some((width as u8, cost));
        }
        if restarts == 0 {
            break;
        }
    }
    chosen
}

/// One stack-resident table, at most a quarter full. Symbols are deterministic
/// first-occurrence ordinals, independent of slot order and hash collisions.
fn symbolize(values: &[u64], symbols: &mut [u64], codes: &mut [u64]) -> Option<usize> {
    // Store one-based ordinals. The existing symbol array resolves
    // collisions without a second 4 KiB table of keys.
    let mut entries = [0_u8; 512];
    let mut n = 0;
    for (&value, code) in values.iter().zip(codes) {
        let mut slot = (value.wrapping_mul(0x9e37_79b9_7f4a_7c15) >> 55) as usize;
        while entries[slot] != 0 && symbols[usize::from(entries[slot] - 1)] != value {
            slot = (slot + 1) & 511;
        }
        if entries[slot] == 0 {
            *symbols.get_mut(n)? = value;
            n += 1;
            entries[slot] = n as u8;
        }
        *code = u64::from(entries[slot] - 1);
    }
    Some(n)
}

fn offsets(values: &mut [u64], base: u64, flag: u8) {
    if flag & ROTATED != 0 {
        for v in values {
            *v = v.rotate_left(TAG_BITS) - base;
        }
    } else {
        for v in values {
            *v -= base;
        }
    }
}

fn dictionary<const EMIT: bool>(
    values: &[u64],
    base: u64,
    flag: u8,
    best: usize,
    out: &mut Vec<u8>,
) -> Option<usize> {
    let mut symbols = [0; MAX_SYMBOLS];
    let mut codes = [0; ROWS];
    let n = symbolize(values, &mut symbols, &mut codes)?;
    let width = flag & !ROTATED;
    let bits = bit_width((n - 1) as u64);
    let size = 2 + packed_len(n, width) + packed_len(values.len(), bits);
    if size >= best {
        return None;
    }
    if EMIT {
        out.extend_from_slice(&[n as u8, flag]);
        offsets(&mut symbols[..n], base, flag);
        pack(&symbols[..n], width as usize, out);
        pack(&codes[..values.len()], bits as usize, out);
    }
    Some(size)
}

fn deltas(values: &mut [u64]) {
    for i in (1..values.len()).rev() {
        values[i] -= values[i - 1];
    }
    values[0] = 0;
}

fn emit_gaps(values: &mut [u64], width: u8, size: usize, out: &mut Vec<u8>) {
    if size == 1 + packed_len(values.len(), width) {
        out.push(0);
        deltas(values);
        pack(values, usize::from(width), out);
        return;
    }
    let count_at = out.len();
    out.push(0);
    let mut prev = values[0];
    for (i, v) in values.iter_mut().enumerate() {
        let delta = v.checked_sub(prev).unwrap_or(u64::MAX);
        prev = *v;
        if delta >= 1 << width {
            out[count_at] += 1;
            out.push(i as u8);
            out.extend_from_slice(&v.to_le_bytes());
            *v = 0;
        } else {
            *v = delta;
        }
    }
    if width > 0 {
        pack(values, usize::from(width), out);
    }
}

// A deterministic prefix sample rejects expensive candidates before
// constructing either table. Downward steps require a 72-bit restart.
// Count occupied hash buckets to screen high-cardinality lanes cheaply.
fn candidates(values: &[u64], width: u8, sorted: bool) -> (bool, bool) {
    if sorted {
        return (width > 1, false);
    }
    if values.len() < 64 {
        return (true, true);
    }
    let mut backwards = 0_usize;
    let mut seen = 0_u64;
    for &[a, b] in values[..49].array_windows() {
        backwards += usize::from(b < a);
        seen |= 1_u64 << (b.wrapping_mul(0x9e37_79b9_7f4a_7c15) >> 58);
    }
    (
        backwards * 72 < usize::from(width.min(9)) * 48,
        seen.count_ones() < 32,
    )
}

impl Policy {
    pub(crate) fn encode<const N: usize>(self, rows: &[[TermId; N]]) -> io::Result<Vec<u8>> {
        if rows.is_empty() || rows.len() > ROWS || N != 3 {
            return Err(invalid("invalid adaptive block dimensions"));
        }
        let mut out = Vec::with_capacity(header_len(N) + rows.len() * N * 8);
        out.resize(header_len(N), 0);
        let mut buffer = [0; ROWS];
        for col in 0..N {
            // Equal endpoints are common on a leading column. Check
            // the entire lane before skipping its copy and cost model.
            let start = rows[0][col].0;
            if start == rows[rows.len() - 1][col].0
                && rows.iter().fold(0, |acc, row| acc | (row[col].0 ^ start)) == 0
            {
                out[col * 8..col * 8 + 8].copy_from_slice(&start.to_le_bytes());
                continue;
            }
            let values = &mut buffer[..rows.len()];
            for (v, row) in values.iter_mut().zip(rows) {
                *v = row[col].0;
            }
            let sorted = rows[0][..col] == rows[rows.len() - 1][..col];
            let (base, flag, _) = self.lane::<true>(values, col == 0, sorted, &mut out)?;
            out[col * 8..col * 8 + 8].copy_from_slice(&base.to_le_bytes());
            out[N * 8 + col] = flag;
        }
        Ok(out)
    }

    fn lane<const EMIT: bool>(
        self,
        values: &mut [u64],
        first: bool,
        sorted: bool,
        out: &mut Vec<u8>,
    ) -> io::Result<(u64, u8, usize)> {
        let (base, flag) = baseline(values, first)?;
        let width = flag & !ROTATED;
        if width == 0 {
            return Ok((base, flag, 0));
        }
        let size = packed_len(values.len(), width);
        let (try_gap, try_dict) = candidates(values, width, sorted);
        let gap = if try_gap && self != Self::Dictionary {
            gap_plan(values, size)
        } else {
            None
        };
        // With a constant preceding key, sorted IDs favor gaps. Probe
        // dictionaries only on non-leading columns spanning several keys.
        if try_dict
            && self != Self::Gap
            && width > 1
            && let Some(cost) =
                dictionary::<EMIT>(values, base, flag, gap.map_or(size, |(_, cost)| cost), out)
        {
            return Ok((base, DICTIONARY, cost));
        }
        if let Some((bits, cost)) = gap {
            let first = values[0];
            if EMIT {
                emit_gaps(values, bits, cost, out);
            }
            return Ok((first, GAP + bits, cost));
        }
        if EMIT {
            if first {
                deltas(values);
            } else {
                offsets(values, base, flag);
            }
            pack(values, usize::from(width), out);
        }
        Ok((base, flag, size))
    }
}

/// Exact byte count of a sorted, constant-predicate POS frame and the
/// optional object portion of a subject-slice descriptor. Reuse the same
/// lane decisions as the writer without transforming or packing values.
pub(crate) fn projected_size(
    rows: &[[TermId; 3]],
    policy: Option<Policy>,
) -> io::Result<(usize, Option<usize>)> {
    let (flag, object, subject) = projected_lanes(rows, policy)?;
    let copied = match flag {
        0 => Some(0),
        DICTIONARY => None,
        _ => Some(8 + object),
    };
    Ok((header_len(3) + object + subject, copied))
}

/// Object flag and exact lengths of both trailing lanes, excluding bases.
pub(crate) fn projected_lanes(
    rows: &[[TermId; 3]],
    policy: Option<Policy>,
) -> io::Result<(u8, usize, usize)> {
    let first = rows[0];
    let last = rows[rows.len() - 1];
    debug_assert_eq!(first[0], last[0]);
    let mut scratch = [0; ROWS];
    let mut shape = |col: usize| {
        let sorted = col == 1 || first[1] == last[1];
        if sorted && first[col] == last[col] {
            return Ok((0, 0));
        }
        let values = &mut scratch[..rows.len()];
        for (v, row) in values.iter_mut().zip(rows) {
            *v = row[col].0;
        }
        if let Some(policy) = policy {
            let (_, flag, bytes) = policy.lane::<false>(values, false, sorted, &mut Vec::new())?;
            Ok::<_, io::Error>((flag, bytes))
        } else {
            let (_, flag) = baseline(values, false)?;
            Ok((flag, packed_len(values.len(), flag & !ROTATED)))
        }
    };
    let (flag, object) = shape(1)?;
    let (_, subject) = shape(2)?;
    Ok((flag, object, subject))
}

pub(super) fn decode_lane<const N: usize>(
    body: &mut &[u8],
    rows: &mut [[TermId; N]],
    col: usize,
    base: u64,
    flag: u8,
) -> io::Result<()> {
    match flag {
        GAP..=127 => {
            let n = usize::from(take(body, 1)?[0]);
            let restarts = take(body, n * RESTART)?;
            decode_gaps(body, rows, col, base, flag - GAP, restarts)
        }
        DICTIONARY if col != 0 => read_dictionary(body, rows, col, base),
        _ => Err(invalid("invalid adaptive column flag")),
    }
}

/// A regular lane stores absolute restarts before its packed gaps. A
/// projected subject slice stores the same records in its POS descriptor
/// while its packed gaps reside in OSP. Decode from both slices in place.
pub(super) fn decode_gaps<const N: usize>(
    body: &mut &[u8],
    rows: &mut [[TermId; N]],
    col: usize,
    base: u64,
    width: u8,
    restarts: &[u8],
) -> io::Result<()> {
    if restarts.is_empty() {
        unpack(body, rows, col, base, width, true)?;
        if rows[0][col].0 != base {
            return Err(invalid("invalid first gap"));
        }
        return Ok(());
    }
    unpack(body, rows, col, 0, width, false)?;
    if rows[0][col].0 != 0 {
        return Err(invalid("invalid first gap"));
    }
    let mut cursor = 0;
    let mut prev = base;
    for restart in restarts.as_chunks::<RESTART>().0 {
        let pos = usize::from(restart[0]);
        if pos <= cursor || pos >= rows.len() || rows[pos][col].0 != 0 {
            return Err(invalid("invalid gap restart"));
        }
        prefix_sum(&mut rows[cursor..pos], col, prev)?;
        prev = u64::from_le_bytes(restart[1..].try_into().unwrap());
        cursor = pos;
    }
    prefix_sum(&mut rows[cursor..], col, prev)
}

fn prefix_sum<const N: usize>(
    rows: &mut [[TermId; N]],
    col: usize,
    mut prev: u64,
) -> io::Result<()> {
    for row in rows {
        prev = prev
            .checked_add(row[col].0)
            .ok_or_else(|| invalid("gap overflow"))?;
        row[col] = TermId(prev);
    }
    Ok(())
}

fn read_dictionary<const N: usize>(
    body: &mut &[u8],
    rows: &mut [[TermId; N]],
    col: usize,
    base: u64,
) -> io::Result<()> {
    let header = take(body, 2)?;
    let count = usize::from(header[0]);
    let width = header[1] & !ROTATED;
    if !(2..=MAX_SYMBOLS).contains(&count) || count >= rows.len() || !(1..=64).contains(&width) {
        return Err(invalid("invalid column dictionary"));
    }
    let mut symbols = [[TermId(0)]; MAX_SYMBOLS];
    let dict = &mut symbols[..count];
    unpack(body, dict, 0, base, width, false)?;
    if header[1] & ROTATED != 0 {
        for [id] in &mut *dict {
            id.0 = id.0.rotate_right(TAG_BITS);
        }
    }
    // Resolve each ordinal directly into its destination. At most seven
    // bits starting anywhere in a byte fit in a two-byte window. One
    // sentinel byte keeps the final load inside the temporary buffer.
    const MAX_BITS: usize = (MAX_SYMBOLS - 1).ilog2() as usize + 1;
    let mut bytes = [0u8; (ROWS * MAX_BITS).div_ceil(8) + 1];
    let bits = bit_width((count - 1) as u64);
    let len = packed_len(rows.len(), bits);
    bytes[..len].copy_from_slice(take(body, len)?);
    let used = rows.len() * usize::from(bits) % 8;
    if used != 0 && bytes[len - 1] >> used != 0 {
        return Err(invalid("nonzero dictionary ordinal padding"));
    }
    let mask = (1_u16 << bits) - 1;
    for (i, row) in rows.iter_mut().enumerate() {
        let bit = i * usize::from(bits);
        let at = bit / 8;
        let word = u16::from_le_bytes([bytes[at], bytes[at + 1]]);
        let ordinal = (word >> (bit % 8)) & mask;
        row[col] = dict
            .get(usize::from(ordinal))
            .ok_or_else(|| invalid("invalid column ordinal"))?[0];
    }
    Ok(())
}

#[cfg(test)]
mod tests;
