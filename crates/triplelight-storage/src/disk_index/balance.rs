//! Choose POS representations at a specified price for uncached reads.
//! Each candidate is self-contained and the directory is fixed size. The
//! sum of the per-frame minima is therefore optimal for the additive model.
use super::{
    BLOCK_ROWS, DiskIndex, Format, HEADER, IndexVersion, invalid, read_exact_at_traced, shared,
};
use crate::{block_codec, model::TermId};
use std::{borrow::Cow, fs::File, io};

const ROWS: usize = BLOCK_ROWS as usize;
const FRAME_HEADER: usize = block_codec::header_len(3);
const TRAILER: usize = 17;
const PREFIX: u8 = 254;
const SUFFIX: u8 = 255;
const PER_K: u32 = 1000;

pub(super) fn read_rate(input: Option<&str>) -> io::Result<u32> {
    input.map_or(Ok(PER_K), |s| {
        s.parse::<u32>().map_err(|_| {
            io::Error::new(
                io::ErrorKind::InvalidInput,
                "TL_POS_READS_PER_K must be an unsigned 32-bit integer",
            )
        })
    })
}

/// Only the two endpoint frames need consideration for a single borrowed
/// prefix/suffix. An intervening frame would need a second split point.
#[derive(Default)]
pub(super) struct Edges {
    first_hits: u16,
    last_hits: u16,
    last_block: u32,
}

impl Edges {
    pub(super) fn observe(&mut self, first: u64, rank: u64) {
        let block = (rank / BLOCK_ROWS) as u32;
        self.first_hits += u16::from(first / BLOCK_ROWS == u64::from(block));
        if self.last_block != block {
            self.last_hits = 0;
            self.last_block = block;
        }
        self.last_hits += 1;
    }

    pub(super) fn donors(&self, osp: &DiskIndex<3>, first: u64, last: u64) -> Option<[Donor; 2]> {
        (first / BLOCK_ROWS != last / BLOCK_ROWS).then(|| {
            [
                Donor::new(osp, first, self.first_hits, PREFIX),
                Donor::new(osp, last, self.last_hits, SUFFIX),
            ]
        })
    }
}

pub(super) struct Donor {
    descriptor: [u8; shared::REFERENCE],
    hits: usize,
    side: u8,
}

fn length(bytes: &[u8], at: usize) -> usize {
    u16::from_le_bytes(bytes[at..at + 2].try_into().unwrap()) as usize
}

impl Donor {
    fn new(osp: &DiskIndex<3>, rank: u64, hits: u16, side: u8) -> Self {
        Self {
            descriptor: osp.reference(rank, 1),
            hits: usize::from(hits),
            side,
        }
    }

    fn source_bytes(&self) -> usize {
        length(&self.descriptor, 10)
    }

    fn encode(&self, rows: &[[TermId; 3]], version: IndexVersion) -> io::Result<Vec<u8>> {
        let local = if self.side == PREFIX {
            &rows[self.hits..]
        } else {
            &rows[..rows.len() - self.hits]
        };
        let mut data = version.encode(local)?;
        // The predicate is constant and its ordinary width is always zero.
        // Its base remains the predicate used to filter the donor.
        debug_assert_eq!(data[24], 0);
        data[24] = self.side;
        data.extend_from_slice(&self.descriptor[..16]);
        data.push(self.hits as u8);
        Ok(data)
    }
}

/// In ties prefer fewer source bytes, which in particular preserves a
/// materialized frame at the break-even price. The largest possible
/// payload plus two donors is less than 19 KiB, even at u32::MAX reads.
pub(super) fn choose<'a>(
    rate: u32,
    rows: &[[TermId; 3]],
    version: IndexVersion,
    whole: Option<&'a [u8]>,
    donors: Option<[Donor; 2]>,
    slice: Option<block_codec::slice::Interval<'_>>,
) -> io::Result<Cow<'a, [u8]>> {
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

/// Enumerate each physically legal representation, including choices
/// that the production price bound would prune before encoding.
#[cfg(test)]
pub(super) fn alternatives(
    rows: &[[TermId; 3]],
    version: IndexVersion,
    whole: Option<&[u8]>,
    donors: Option<[Donor; 2]>,
    slice: Option<block_codec::slice::Interval<'_>>,
) -> io::Result<Vec<Vec<u8>>> {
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn price_defaults_and_invalid_values() {
        assert_eq!(read_rate(None).unwrap(), 1_000);
        assert_eq!(read_rate(Some("0")).unwrap(), 0);
        assert_eq!(read_rate(Some("4294967295")).unwrap(), u32::MAX);
        for value in ["", "-1", "1.0", "reads", "4294967296"] {
            assert_eq!(
                read_rate(Some(value)).unwrap_err().kind(),
                io::ErrorKind::InvalidInput
            );
        }
    }
}
