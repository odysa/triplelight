//! Choose POS representations at a specified price for uncached reads.
//! Each candidate is self-contained and the directory is fixed size. The
//! sum of the per-frame minima is therefore optimal for the additive model.
mod calls;
pub(super) mod guard;
pub(super) use calls::assign;

use super::{
    BLOCK_ROWS, DiskIndex, Format, HEADER, IndexVersion, invalid, read_exact_at_traced, shared,
};
use crate::{block_codec, model::TermId};
use std::{borrow::Cow, fs::File, io};

const ROWS: usize = BLOCK_ROWS as usize;
const FRAME_HEADER: usize = block_codec::header_len(3);
const TRAILER: usize = 17;
const INLINE: u8 = 0;
const WHOLE: u8 = 1;
const SLICE: u8 = 2;
const MERGED: u8 = 3;
const FIRST: u8 = 4;
const LAST: u8 = 5;
const PREFIX: u8 = 254;
const SUFFIX: u8 = 255;
const PER_K: u32 = 1000;

/// Only the two endpoint frames need consideration for a single borrowed
/// prefix/suffix. An intervening frame would need a second split point.
#[derive(Default)]
pub(super) struct Edges {
    first_hits: u16,
    last_hits: u16,
    last_block: u32,
    captured: Option<block_codec::slice::Endpoint>,
}

impl Edges {
    /// The head can leave the two-frame window before the tail arrives.
    /// Retain its descriptor at the first row of the logical POS block.
    pub(super) fn capture(&mut self, window: &block_codec::slice::Window, rank: u64, emit: bool) {
        self.captured = window.endpoint((rank % BLOCK_ROWS) as usize, true, emit);
    }

    pub(super) fn observe(&mut self, first: u64, rank: u64) {
        let block = (rank / BLOCK_ROWS) as u32;
        self.first_hits += u16::from(first / BLOCK_ROWS == u64::from(block));
        if self.last_block != block {
            self.last_hits = 0;
            self.last_block = block;
        }
        self.last_hits += 1;
    }

    pub(super) fn complete(
        &mut self,
        osp: &DiskIndex<3>,
        first: u64,
        last: u64,
        window: Option<&block_codec::slice::Window>,
        emit: bool,
    ) -> Option<[Donor; 2]> {
        if first / BLOCK_ROWS == last / BLOCK_ROWS {
            return None;
        }
        let head = self.captured.take();
        let tail = window.and_then(|w| w.endpoint((last % BLOCK_ROWS) as usize, false, emit));
        Some(self.pair(osp, first, last, [head, tail]))
    }

    #[cfg(test)]
    pub(super) fn donors(&self, osp: &DiskIndex<3>, first: u64, last: u64) -> Option<[Donor; 2]> {
        (first / BLOCK_ROWS != last / BLOCK_ROWS).then(|| self.pair(osp, first, last, [None, None]))
    }

    fn pair(
        &self,
        osp: &DiskIndex<3>,
        first: u64,
        last: u64,
        [head, tail]: [Option<block_codec::slice::Endpoint>; 2],
    ) -> [Donor; 2] {
        [
            Donor::new(osp, first, self.first_hits, PREFIX, head),
            Donor::new(osp, last, self.last_hits, SUFFIX, tail),
        ]
    }
}

pub(super) struct Donor {
    descriptor: [u8; shared::REFERENCE],
    hits: usize,
    side: u8,
    endpoint: Option<block_codec::slice::Endpoint>,
}

fn length(bytes: &[u8], at: usize) -> usize {
    u16::from_le_bytes(bytes[at..at + 2].try_into().unwrap()) as usize
}

impl Donor {
    fn new(
        osp: &DiskIndex<3>,
        rank: u64,
        hits: u16,
        side: u8,
        endpoint: Option<block_codec::slice::Endpoint>,
    ) -> Self {
        Self {
            descriptor: osp.reference(rank, 1),
            hits: usize::from(hits),
            side,
            endpoint,
        }
    }

    fn packed_cost(&self, objects: usize, subjects: usize) -> Option<(u8, usize, usize)> {
        let (size, bytes) = self
            .endpoint
            .as_ref()?
            .measure(self.hits, objects, subjects);
        let tag = if self.side == PREFIX { FIRST } else { LAST };
        (size <= shared::MAX_BYTES).then_some((tag, size, bytes))
    }

    fn encode_endpoint(self, rows: &[Key], version: IndexVersion) -> io::Result<Vec<u8>> {
        let local = version.encode(rows)?;
        let residual = version.encode(self.residual(rows))?;
        let part = self
            .endpoint
            .ok_or_else(|| invalid("missing POS endpoint"))?;
        part.encode(rows.len(), self.hits, &local, &residual)
    }

    fn source_bytes(&self) -> usize {
        length(&self.descriptor, 10)
    }

    fn residual<'a>(&self, rows: &'a [Key]) -> &'a [Key] {
        if self.side == PREFIX {
            &rows[self.hits..]
        } else {
            &rows[..rows.len() - self.hits]
        }
    }

    fn encode(&self, rows: &[Key], version: IndexVersion) -> io::Result<Vec<u8>> {
        let mut data = version.encode(self.residual(rows))?;
        // The predicate is constant and its ordinary width is always zero.
        // Its base remains the predicate used to filter the donor.
        debug_assert_eq!(data[24], 0);
        data[24] = self.side;
        data.extend_from_slice(&self.descriptor[..16]);
        data.push(self.hits as u8);
        Ok(data)
    }
}

type Key = [TermId; 3];

/// The alternatives for one complete POS frame at the instant the last
/// contributing OSP block is still available.
pub(super) struct Frame<'a> {
    rows: &'a [Key],
    version: IndexVersion,
    whole: Option<&'a [u8]>,
    donors: Option<[Donor; 2]>,
    slice: Option<block_codec::slice::Interval<'a>>,
}

impl<'a> Frame<'a> {
    pub(super) fn new(
        rows: &'a [Key],
        version: IndexVersion,
        whole: Option<&'a [u8]>,
        donors: Option<[Donor; 2]>,
        slice: Option<block_codec::slice::Interval<'a>>,
    ) -> Self {
        Self {
            rows,
            version,
            whole,
            donors,
            slice,
        }
    }

    pub(super) fn unpriced(self) -> io::Result<Cow<'a, [u8]>> {
        match self.whole {
            Some(data) => Ok(Cow::Borrowed(data)),
            None => Ok(Cow::Owned(self.version.encode(self.rows)?)),
        }
    }

    /// In ties prefer fewer source bytes, preserving a materialized frame
    /// at the break-even price. The largest payload plus two donors is
    /// less than 19 KiB, even at u32::MAX reads.
    pub(super) fn choose(self, rate: u32) -> io::Result<Cow<'a, [u8]>> {
        let Self {
            rows,
            version,
            whole,
            donors,
            slice,
        } = self;
        let price = |stored: usize, source: usize| {
            (
                u64::from(PER_K) * stored as u64 + u64::from(rate) * (stored + source) as u64,
                source,
            )
        };
        let full = whole.map(|data| (price(data.len(), length(data, 10) + length(data, 16)), data));
        // This bound often eliminates encoding all three local alternatives.
        if let Some((score, data)) = full
            && score < price(FRAME_HEADER, 0)
        {
            return Ok(Cow::Borrowed(data));
        }
        let mut best: Cow<[u8]> = Cow::Owned(version.encode(rows)?);
        let mut goal = price(best.len(), 0);
        let sliced = slice.and_then(|span| span.encode(&best, rows));
        if let Some((score, data)) = full
            && score < goal
        {
            best = Cow::Borrowed(data);
            goal = score;
        }
        for donor in donors.into_iter().flatten() {
            let source = donor.source_bytes();
            if price(FRAME_HEADER + TRAILER, source) >= goal {
                continue;
            }
            let data = donor.encode(rows, version)?;
            let score = price(data.len(), source);
            if score < goal {
                goal = score;
                best = Cow::Owned(data);
            }
        }
        if let Some((data, source)) = sliced
            && price(data.len(), source) < goal
        {
            best = Cow::Owned(data);
        }
        Ok(best)
    }

    /// Include options pruned by the scalar model. The price of a donor
    /// call is unknown until we have seen every frame's marginal gains.
    pub(super) fn alternatives(self) -> io::Result<Vec<Vec<u8>>> {
        let Self {
            rows,
            version,
            whole,
            donors,
            slice,
        } = self;
        let mut frames = vec![version.encode(rows)?];
        if let Some(reference) = whole {
            frames.push(reference.to_vec());
        }
        for donor in donors.into_iter().flatten() {
            frames.push(donor.encode(rows, version)?);
        }
        if let Some((bytes, _)) = slice.and_then(|range| range.encode(&frames[0], rows))
            && bytes.len() <= shared::MAX_BYTES
        {
            frames.push(bytes);
        }
        Ok(frames)
    }

    /// Keep the cheapest action at each allowance. A lower-call action
    /// remains feasible at all larger allowances.
    pub(super) fn profile(self, id: u32, rate: u32) -> io::Result<[u8; 36]> {
        let mut best = [(u64::MAX, usize::MAX, INLINE); 3];
        for data in self.alternatives()? {
            let stored = data.len();
            let mut offer = |kind, source, calls: usize| {
                let price =
                    u64::from(PER_K) * stored as u64 + u64::from(rate) * (stored + source) as u64;
                for previous in &mut best[calls..] {
                    if (price, source) < (previous.0, previous.1) {
                        *previous = (price, source, kind);
                    }
                }
            };
            if stored < FRAME_HEADER {
                offer(WHOLE, length(&data, 10) + length(&data, 16), 1);
            } else if has_donor(&data) {
                offer(data[24], length(&data, stored - 7), 1);
            } else if block_codec::slice::encoded(&data) {
                let (bytes, requests, combined) = block_codec::slice::requests(&data);
                offer(SLICE, bytes, requests);
                if let Some(merged) = combined {
                    offer(MERGED, merged, 1);
                }
            } else {
                offer(INLINE, 0, 0);
            }
        }
        Ok(calls::record(
            id,
            best.map(|(price, _, kind)| (price, kind)),
        ))
    }

    /// Predict exact byte counts without materializing the alternatives.
    /// Ties must agree with the original inline, whole, prefix, suffix,
    /// slice, merged evaluation order, even when evaluating slices first.
    pub(super) fn measured_profile(self, id: u32, rate: u32) -> io::Result<[u8; 36]> {
        if self.whole.is_none() && self.donors.is_none() && self.slice.is_none() {
            return Ok(calls::record(id, [(0, INLINE); 3]));
        }
        if self.rows[0][0] != self.rows[self.rows.len() - 1][0] {
            return self.profile(id, rate);
        }
        let policy = match self.version {
            IndexVersion::V6(policy) => Some(policy),
            _ => None,
        };
        let price = |kind: u8, size: usize, source: usize| {
            let rank = match kind {
                PREFIX => 2,
                SUFFIX => 3,
                SLICE => 4,
                MERGED => 5,
                _ => kind,
            };
            let score = u64::from(PER_K) * size as u64 + u64::from(rate) * (size + source) as u64;
            (score, source, rank, kind)
        };
        let (stored, object) = block_codec::projected_size(self.rows, policy)?;
        let mut best = [price(INLINE, stored, 0); 3];
        if let Some(data) = self.whole {
            let value = price(WHOLE, data.len(), length(data, 10) + length(data, 16));
            best[1] = best[1].min(value);
            best[2] = best[1];
        }
        if let Some((span, object)) = self.slice.zip(object)
            && let Some((size, source, calls, merged)) = span.measure(self.rows.len(), object)
            && size <= shared::MAX_BYTES
        {
            let value = price(SLICE, size, source);
            for slot in &mut best[calls..] {
                *slot = (*slot).min(value);
            }
            if let Some(combined) = merged {
                best[1] = best[1].min(price(MERGED, size, combined));
            }
        }
        for donor in self.donors.into_iter().flatten() {
            let rows = donor.residual(self.rows);
            let source = donor.source_bytes();
            // Multiple distinct tuples require either a positive-width
            // lane or at least one absolute restart at every transition.
            let floor = FRAME_HEADER
                + TRAILER
                + if rows.len() > 1 {
                    rows.len().div_ceil(8)
                } else {
                    0
                };
            if price(donor.side, floor, source) < best[1] {
                let (size, _) = block_codec::projected_size(rows, policy)?;
                let value = price(donor.side, size + TRAILER, source);
                best[1] = best[1].min(value);
                best[2] = best[2].min(value);
            }
        }
        Ok(calls::record(
            id,
            best.map(|(score, _, _, kind)| (score, kind)),
        ))
    }

    /// Deterministic OSP replay encodes only the selected alternative.
    pub(super) fn realize(self, id: u32, record: &[u8; 36]) -> io::Result<Cow<'a, [u8]>> {
        let lost = || invalid("POS replay lost its selected representation");
        let kind = calls::choice(record, id)?;
        let bytes = match kind {
            INLINE => self.version.encode(self.rows)?,
            WHOLE => return self.whole.map(Cow::Borrowed).ok_or_else(lost),
            PREFIX | SUFFIX => self.donors.ok_or_else(lost)?[usize::from(kind == SUFFIX)]
                .encode(self.rows, self.version)?,
            FIRST | LAST => {
                let [first, last] = self.donors.ok_or_else(lost)?;
                let donor = if kind == FIRST { first } else { last };
                donor.encode_endpoint(self.rows, self.version)?
            }
            SLICE | MERGED => {
                let local = self.version.encode(self.rows)?;
                let (mut data, _) = self
                    .slice
                    .and_then(|s| s.encode(&local, self.rows))
                    .ok_or_else(lost)?;
                if kind == MERGED {
                    block_codec::slice::require_merge(&mut data)?;
                }
                data
            }
            _ => return Err(lost()),
        };
        Ok(Cow::Owned(bytes))
    }
}

pub(super) fn has_donor(bytes: &[u8]) -> bool {
    matches!(bytes.get(24).copied(), Some(PREFIX | SUFFIX))
}

/// Local fragment followed by [source offset, cut, count-1, size, CRC,
/// projected count]. The cut names the first (prefix) or last (suffix)
/// matching row. All occurrences up to the interior frame boundary belong
/// to this POS frame because transpose scatters in stable OSP order.
pub(super) fn project<const N: usize>(
    source: &File,
    bytes: &[u8],
    n: usize,
    codec: Format,
    out: &mut Vec<[TermId; N]>,
) -> io::Result<()> {
    if N != 3
        || !(2..=ROWS).contains(&n)
        || !(FRAME_HEADER + TRAILER..=shared::MAX_BYTES).contains(&bytes.len())
        || !has_donor(bytes)
    {
        return Err(invalid("invalid partial POS frame"));
    }
    let prefix = bytes[24] == PREFIX;
    let (inline, tail) = bytes.split_at(bytes.len() - TRAILER);
    let offset = u64::from_le_bytes(tail[..8].try_into().unwrap());
    let cut = usize::from(tail[8]);
    let count = usize::from(tail[9]) + 1;
    let size = length(tail, 10);
    let crc = u32::from_le_bytes(tail[12..16].try_into().unwrap());
    let hits = usize::from(tail[16]);
    if !(1..n).contains(&hits)
        || cut >= count
        || prefix && count != ROWS
        || offset < HEADER
        || offset.checked_add(size as u64).is_none()
        || !(FRAME_HEADER..=shared::MAX_BYTES).contains(&size)
    {
        return Err(invalid("invalid partial OSP descriptor"));
    }
    let mut buf = [0; shared::MAX_BYTES];
    buf[..inline.len()].copy_from_slice(inline);
    buf[24] = 0;
    codec.decode_into(&buf[..inline.len()], n - hits, out)?;
    let predicate = out[0][0];
    let frame = &mut buf[..size];
    read_exact_at_traced(source, frame, offset, Some(4))?;
    if block_codec::crc32c(frame) != crc {
        return Err(invalid("partial OSP checksum mismatch"));
    }
    let mut donor = Vec::new();
    codec.decode_into::<3>(frame, count, &mut donor)?;
    if donor[cut][2] != predicate {
        return Err(invalid("partial OSP endpoint mismatch"));
    }
    let selected = if prefix {
        &donor[cut..]
    } else {
        &donor[..=cut]
    };
    out.reserve(hits);
    for &[o, s, p] in selected {
        if p == predicate {
            let mut row = [TermId(0); N];
            row[..3].copy_from_slice(&[p, o, s]);
            out.push(row);
        }
    }
    if out.len() != n {
        return Err(invalid("wrong partial OSP projection cardinality"));
    }
    if prefix {
        out.rotate_right(hits);
    }
    Ok(())
}
