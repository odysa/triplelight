//! Encode a constant-predicate POS frame using one or two packed OSP
//! subject intervals. The directory supplies P and any constant O. Only
//! selected source bytes are read and checksummed on a POS cache miss.
mod endpoint;
pub(crate) use endpoint::{Endpoint, endpoint};
use super::adaptive::RESTART;
use super::{Format, ROTATED, TAG_BITS, adaptive, crc32c, header_len, invalid, take, unpack};
use crate::model::TermId;
use std::{io, ops::Range};

const ROWS: usize = 256;
const HEADER: usize = header_len(3);
const PIECE: usize = 24;
const MARKER: u8 = 253;
const MERGED: u8 = 252;
type Key = [TermId; 3];

fn width(flag: u8) -> Option<usize> {
    match flag {
        0..=64 | 128..=192 => Some(usize::from(flag & !ROTATED)),
        65..=127 => Some(usize::from(flag - 65)),
        _ => None, // Local dictionaries are not row-addressable.
    }
}

fn gaps(flag: u8) -> bool {
    (65..=127).contains(&flag)
}

struct Lane {
    flag: u8,
    start: usize,
    packed: usize,
    end: usize,
}

impl Lane {
    // Both frames have passed full codec validation. The leading lane
    // lacks a dictionary, so its length determines the middle lane.
    fn middle(bytes: &[u8], count: usize) -> Option<Self> {
        let bounds = |start: usize, flag: u8| {
            let bits = width(flag)?;
            let packed = if gaps(flag) {
                start + 1 + RESTART * usize::from(*bytes.get(start)?)
            } else {
                start
            };
            let end = packed + (count * bits).div_ceil(8);
            (end <= bytes.len()).then_some(Self {
                flag,
                start,
                packed,
                end,
            })
        };
        let first = bounds(HEADER, bytes[24])?;
        bounds(first.end, bytes[25])
    }
}

#[derive(Default)]
struct Frame {
    offset: u64,
    bytes: Vec<u8>,
    subjects: Vec<[TermId; 2]>,
}

struct Part<'a> {
    range: Range<usize>,
    base: u64,
    flag: u8,
    offset: u64,
    source: &'a [u8],
    restarts: &'a [[u8; RESTART]],
}

impl Frame {
    /// Identify the byte span, base, bit alignment and absolute restarts
    /// needed to reconstruct this interval in isolation. The first gap is
    /// discarded at read time and replaced by its saved absolute ID.
    fn part(&self, range: Range<usize>) -> Option<Part<'_>> {
        let lane = Lane::middle(&self.bytes, self.subjects.len())?;
        let bits = width(lane.flag)?;
        let start = lane.packed + range.start * bits / 8;
        let end = lane.packed + (range.end * bits).div_ceil(8);
        let source = self.bytes.get(start..end)?;
        let offset = self.offset.checked_add(start as u64)?;
        let (base, restarts) = if gaps(lane.flag) {
            let entries = self.bytes[lane.start + 1..lane.packed]
                .as_chunks::<RESTART>()
                .0;
            let lo = entries.partition_point(|r| usize::from(r[0]) <= range.start);
            let hi = entries.partition_point(|r| usize::from(r[0]) < range.end);
            (self.subjects[range.start][0].0, &entries[lo..hi])
        } else {
            (
                u64::from_le_bytes(self.bytes[8..16].try_into().unwrap()),
                &[][..],
            )
        };
        Some(Part {
            range,
            base,
            flag: lane.flag,
            offset,
            source,
            restarts,
        })
    }
}

impl Part<'_> {
    fn describe(&self, dst: &mut [u8], resets: &mut Vec<u8>) {
        dst[..8].copy_from_slice(&self.offset.to_le_bytes());
        dst[8..16].copy_from_slice(&self.base.to_le_bytes());
        dst[16..20].copy_from_slice(&crc32c(self.source).to_le_bytes());
        dst[20] = (self.range.len() - 1) as u8;
        dst[21] = self.flag;
        dst[22] = self.range.start as u8;
        dst[23] = self.restarts.len() as u8;
        for reset in self.restarts {
            resets.push((usize::from(reset[0]) - self.range.start) as u8);
            resets.extend_from_slice(&reset[1..]);
        }
    }
}

/// The in-progress OSP frame and its predecessor suffice for every
/// eligible interval. No per-predicate rank arrays and no source rereads.
#[derive(Default)]
pub(crate) struct Window {
    previous: Frame,
    current: Frame,
}

impl Window {
    pub(crate) fn advance(&mut self, offset: u64, bytes: &[u8], rows: &[Key]) {
        std::mem::swap(&mut self.previous, &mut self.current);
        let frame = &mut self.current;
        frame.offset = offset;
        frame.bytes.clear();
        frame.bytes.extend_from_slice(bytes);
        frame.subjects.clear();
        frame.subjects.extend(rows.iter().map(|&[_, s, p]| [s, p]));
    }

    pub(crate) fn interval(&self, skip: usize, span: usize) -> Interval<'_> {
        Interval {
            window: self,
            skip,
            span,
        }
    }
}

pub(crate) struct Interval<'a> {
    window: &'a Window,
    skip: usize,
    span: usize,
}

impl Interval<'_> {
    fn parts(&self) -> Option<(&Frame, Part<'_>, Option<Part<'_>>)> {
        let two = self.skip + self.span > ROWS;
        let first = if two {
            &self.window.previous
        } else {
            &self.window.current
        };
        let head = first.part(self.skip..(self.skip + self.span).min(ROWS))?;
        let tail = if two {
            Some(self.window.current.part(0..self.span - head.range.len())?)
        } else {
            None
        };
        Some((first, head, tail))
    }

    /// Exact stored bytes, source bytes, nonempty requests and cost of a
    /// possible merged request. No mask, checksums or payloads are emitted.
    pub(crate) fn measure(
        self,
        rows: usize,
        object: usize,
    ) -> Option<(usize, usize, usize, Option<usize>)> {
        let (_, head, tail) = self.parts()?;
        let mask = if rows == self.span {
            0
        } else {
            self.span.div_ceil(8)
        };
        let mut stored = HEADER + RESTART * head.restarts.len() + mask + object;
        let mut source = head.source.len();
        let mut calls = usize::from(source > 0);
        let mut merged = None;
        if let Some(next) = tail {
            stored += PIECE + RESTART * next.restarts.len();
            source += next.source.len();
            calls += usize::from(!next.source.is_empty());
            if calls == 2 {
                let length = usize::try_from(next.offset.checked_sub(head.offset)?).ok()?
                    + next.source.len();
                if source <= length && length <= 2 * (HEADER + 24 * ROWS) {
                    merged = Some(length);
                }
            }
        }
        Some((stored, source, calls, merged))
    }

    pub(crate) fn encode(self, local: &[u8], rows: &[Key]) -> Option<(Vec<u8>, usize)> {
        let object = Lane::middle(local, rows.len())?;
        let (first, head, tail) = self.parts()?;
        let mut data = vec![0; HEADER + usize::from(tail.is_some()) * PIECE];
        data[24..HEADER].copy_from_slice(&[MARKER, object.flag, 1 + u8::from(tail.is_some())]);
        let mut resets = Vec::new();
        let mut source = head.source.len();
        head.describe(&mut data[..PIECE], &mut resets);
        let mut last = 0..0;
        if let Some(next) = tail {
            next.describe(&mut data[HEADER..], &mut resets);
            source += next.source.len();
            last = next.range;
        }
        data.extend_from_slice(&resets);
        if self.span != rows.len() {
            let mut selected = [0_u8; 2 * ROWS / 8];
            let interval = first.subjects[head.range]
                .iter()
                .chain(&self.window.current.subjects[last]);
            for (i, &[_, p]) in interval.enumerate() {
                if p == rows[0][0] {
                    selected[i / 8] |= 1 << (i % 8);
                }
            }
            data.extend_from_slice(&selected[..self.span.div_ceil(8)]);
        }
        if object.flag != 0 {
            data.extend_from_slice(&local[8..16]);
            data.extend_from_slice(&local[object.start..object.end]);
        }
        Some((data, source))
    }
}

pub(crate) fn encoded(bytes: &[u8]) -> bool {
    bytes.get(24) == Some(&MARKER)
}

fn decode_lane<const N: usize>(
    codec: Format,
    body: &mut &[u8],
    flag: u8,
    base: u64,
    rows: &mut [[TermId; N]],
    col: usize,
) -> io::Result<()> {
    let bits = width(flag).ok_or_else(|| invalid("invalid sliced lane"))?;
    if gaps(flag) {
        if codec != Format::Adaptive {
            return Err(invalid("gap in V5 slice"));
        }
        return adaptive::decode_lane(body, rows, col, base, flag);
    }
    unpack(body, rows, col, base, bits as u8, false)?;
    if flag & ROTATED != 0 {
        for row in rows {
            row[col].0 = row[col].0.rotate_right(TAG_BITS);
        }
    }
    Ok(())
}

fn decode_piece<const N: usize>(
    codec: Format,
    piece: &[u8],
    rest: &mut &[u8],
    rows: &mut [[TermId; N]],
    read: &mut impl FnMut(u64, &mut [u8]) -> io::Result<()>,
) -> io::Result<()> {
    let offset = u64::from_le_bytes(piece[..8].try_into().unwrap());
    let base = u64::from_le_bytes(piece[8..16].try_into().unwrap());
    let crc = u32::from_le_bytes(piece[16..20].try_into().unwrap());
    let flag = piece[21];
    let bits = width(flag).ok_or_else(|| invalid("unsupported sliced subject lane"))?;
    let skip = usize::from(piece[22]);
    let resets = usize::from(piece[23]);
    if skip + rows.len() > ROWS || resets >= rows.len() || !gaps(flag) && resets != 0 {
        return Err(invalid("invalid subject slice bounds"));
    }
    let entries = take(rest, resets * RESTART)?;
    let mut raw = [0u8; ROWS * 8 + 1];
    let phase = (skip * bits) % 8;
    let total = rows.len() * bits;
    let size = (phase + total).div_ceil(8);
    if size != 0 {
        read(offset, &mut raw[..size])?;
    }
    if crc32c(&raw[..size]) != crc {
        return Err(invalid("sliced OSP checksum mismatch"));
    }
    // Remove neighboring ordinals and put the slice in the ordinary
    // packed-lane representation. The scratch buffer has one extra byte.
    let bytes = total.div_ceil(8);
    if phase != 0 {
        for i in 0..bytes {
            raw[i] = (u16::from_le_bytes([raw[i], raw[i + 1]]) >> phase) as u8;
        }
    }
    if !total.is_multiple_of(8) {
        raw[bytes - 1] &= (1 << (total % 8)) - 1;
    }
    if gaps(flag) {
        if codec != Format::Adaptive {
            return Err(invalid("gap in V5 slice"));
        }
        raw[..bits / 8].fill(0);
        raw[bits / 8] &= u8::MAX << (bits % 8);
        return adaptive::decode_gaps(&mut &raw[..bytes], rows, N - 1, base, bits as u8, entries);
    }
    decode_lane(codec, &mut &raw[..bytes], flag, base, rows, N - 1)
}

// The subject is the last column of both a POS row and a temporary
// one-column buffer used for filtering interrupted spans.
fn decode_subjects<const N: usize>(
    codec: Format,
    first: &[u8],
    second: Option<&[u8]>,
    rest: &mut &[u8],
    rows: &mut [[TermId; N]],
    read: &mut impl FnMut(u64, &mut [u8]) -> io::Result<()>,
) -> io::Result<()> {
    let count = usize::from(first[20]) + 1;
    let (left, right) = rows.split_at_mut(count);
    decode_piece(codec, first, rest, left, read)?;
    if let Some(next) = second {
        decode_piece(codec, next, rest, right, read)?;
    }
    Ok(())
}

fn packed_range(piece: &[u8]) -> Option<Range<u64>> {
    let skip = usize::from(piece[22]);
    let count = usize::from(piece[20]) + 1;
    let bits = width(piece[21])?;
    let size = ((skip * bits) % 8 + count * bits).div_ceil(8);
    let offset = u64::from_le_bytes(piece[..8].try_into().unwrap());
    let end = offset.checked_add(size as u64)?;
    (size > 0).then_some(offset..end)
}

// Reading a small intervening gap may cost less than a second
// positional read. Only the two individual ranges are consumed.
fn combined(first: &[u8], second: &[u8], limit: u16) -> Option<Range<u64>> {
    let left = packed_range(first)?;
    let right = packed_range(second)?;
    let gap = right.start.checked_sub(left.end)?;
    let max_bytes = (2 * (HEADER + 24 * ROWS)) as u64;
    (gap <= u64::from(limit) && right.end - left.start <= max_bytes)
        .then_some(left.start..right.end)
}

/// Exact requests of a newly encoded slice. A caller may alternatively
/// persist the combined interval when both pieces require source bytes.
pub(crate) fn requests(data: &[u8]) -> (usize, usize, Option<usize>) {
    let first = packed_range(data);
    let next = (data[26] == 2).then_some(&data[HEADER..]);
    let second = next.and_then(packed_range);
    let mut size = 0;
    let mut calls = 0;
    for range in [first, second].into_iter().flatten() {
        size += (range.end - range.start) as usize;
        calls += 1;
    }
    let merged = next
        .and_then(|piece| combined(data, piece, u16::MAX))
        .map(|range| (range.end - range.start) as usize);
    (size, calls, merged)
}

pub(crate) fn require_merge(data: &mut [u8]) -> io::Result<()> {
    if requests(data).2.is_none() {
        return Err(invalid("POS replay lost its combined read"));
    }
    data[24] = MERGED;
    Ok(())
}

pub(crate) fn merged(data: &[u8]) -> bool {
    data.get(24) == Some(&MERGED)
}

pub(crate) fn project<const N: usize>(
    codec: Format,
    data: &[u8],
    n: usize,
    last: [TermId; N],
    out: &mut Vec<[TermId; N]>,
    max_gap: u16,
    mut read: impl FnMut(u64, &mut [u8]) -> io::Result<()>,
) -> io::Result<()> {
    if endpoint(data) {
        return endpoint::project(codec, data, n, last, out, &mut read);
    }
    if N != 3
        || !(1..=ROWS).contains(&n)
        || data.len() < HEADER
        || !(encoded(data) || merged(data))
        || !matches!(data[26], 1 | 2)
    {
        return Err(invalid("invalid sliced POS frame"));
    }
    let mut body = &data[HEADER..];
    let count = usize::from(data[20]) + 1;
    let second = if data[26] == 2 {
        let next = take(&mut body, PIECE)?;
        if usize::from(data[22]) + count != ROWS || next[22] != 0 {
            return Err(invalid("nonadjacent subject slices"));
        }
        Some(next)
    } else {
        None
    };
    let total = count + second.map_or(0, |piece| usize::from(piece[20]) + 1);
    if total < n {
        return Err(invalid("short subject selection"));
    }
    let max_gap = if merged(data) { u16::MAX } else { max_gap };
    let joined = if max_gap != 0
        && let Some(range) = second.and_then(|next| combined(data, next, max_gap))
    {
        let mut bytes = vec![0; (range.end - range.start) as usize];
        read(range.start, &mut bytes)?;
        Some((range.start, bytes))
    } else if merged(data) {
        return Err(invalid("invalid mandatory combined read"));
    } else {
        None
    };
    let mut fetch = |offset: u64, output: &mut [u8]| {
        if let Some((start, bytes)) = &joined {
            let source = offset
                .checked_sub(*start)
                .and_then(|at| bytes.get(at as usize..))
                .and_then(|part| part.get(..output.len()))
                .ok_or_else(|| invalid("slice outside combined read"))?;
            output.copy_from_slice(source);
            Ok(())
        } else {
            read(offset, output)
        }
    };
    out.clear();
    out.resize(n, last);
    if total == n {
        // A contiguous selection can decode straight into the output lane.
        decode_subjects(codec, &data[..PIECE], second, &mut body, out, &mut fetch)?;
    } else {
        let mut subjects = [[TermId(0)]; 2 * ROWS];
        let values = &mut subjects[..total];
        decode_subjects(codec, &data[..PIECE], second, &mut body, values, &mut fetch)?;
        let mask = take(&mut body, total.div_ceil(8))?;
        if !total.is_multiple_of(8) && mask[total / 8] >> (total % 8) != 0
            || mask[0] & 1 == 0
            || mask[(total - 1) / 8] & (1 << ((total - 1) % 8)) == 0
        {
            return Err(invalid("invalid sliced predicate selection"));
        }
        // Advancing the output iterator exactly once per set bit checks
        // selection cardinality without a separate pass over the mask.
        let mut source = values.iter();
        let mut output = out.iter_mut();
        for &bits in mask {
            for shift in 0..8 {
                let Some(&[subject]) = source.next() else {
                    break;
                };
                if bits & (1 << shift) != 0 {
                    let row = output
                        .next()
                        .ok_or_else(|| invalid("too many sliced subjects"))?;
                    row[2] = subject;
                }
            }
        }
        if output.next().is_some() {
            return Err(invalid("too few sliced subjects"));
        }
    }
    if data[25] != 0 {
        let base = u64::from_le_bytes(take(&mut body, 8)?.try_into().unwrap());
        decode_lane(codec, &mut body, data[25], base, out, 1)?;
    }
    if !body.is_empty() {
        return Err(invalid("invalid sliced POS payload"));
    }
    Ok(())
}

#[cfg(test)]
mod tests;
