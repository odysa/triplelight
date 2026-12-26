//! Physical format of a POS block projected from one or two OSP frames.
//! The encoder and decoder depend only on the immutable directory and
//! the block codec. They never re-enter the index's cached read path.
mod seam;
pub(super) use seam::{Run, Seam};

use super::{BLOCK_ROWS, BlockMeta, DiskIndex, HEADER, invalid, read_exact_at_traced};
use crate::{block_codec, model::TermId};
use std::{fs::File, io, path::Path};

pub(super) const MAGIC: &[u8; 8] = b"RDFPOS01";
pub(super) const ADAPTIVE: &[u8; 8] = b"RDFPOS02";
pub(super) const STRATIFIED: &[u8; 8] = b"RDFPOS03";
pub(super) const LAGGED: &[u8; 8] = b"RDFPOS04";
pub(super) const REFERENCE: usize = 22;
const ROWS: usize = BLOCK_ROWS as usize;
const MAX_BYTES: usize = 27 + ROWS * 24;
impl DiskIndex<3> {
    pub(super) fn projection_source(path: &Path) -> io::Result<Option<Self>> {
        let idx = Self::open(path)?;
        Ok(
            (idx.legacy_sha256.is_none() && idx.codec.is_some() && idx.osp.is_none())
                .then_some(idx),
        )
    }

    /// The first physical frame starts at a byte offset. Store each frame's
    /// encoded length and CRC, plus the index in the first and the row count
    /// in the last (both fit in one byte when counting the last from one).
    pub(super) fn reference(&self, start: u64, n: usize) -> [u8; REFERENCE] {
        let block = (start / BLOCK_ROWS) as usize;
        let skip = (start % BLOCK_ROWS) as usize;
        let more = usize::from(skip + n > ROWS);
        let last = (self.rows - (block + more) as u64 * BLOCK_ROWS).min(BLOCK_ROWS);
        reference(skip, last as usize, &self.blocks[block..=block + more])
    }
}

/// The streaming builder retains only the one or two contributing entries.
pub(super) fn reference(skip: usize, last: usize, blocks: &[BlockMeta]) -> [u8; REFERENCE] {
    debug_assert!((1..=2).contains(&blocks.len()) && skip < ROWS && (1..=ROWS).contains(&last));
    let mut data = [0; REFERENCE];
    data[..8].copy_from_slice(&blocks[0].offset.to_le_bytes());
    data[8] = skip as u8;
    data[9] = (last - 1) as u8;
    for (i, meta) in blocks.iter().enumerate() {
        let at = 10 + i * 6;
        data[at..at + 2].copy_from_slice(&(meta.length as u16).to_le_bytes());
        data[at + 2..at + 6].copy_from_slice(&meta.checksum.to_le_bytes());
    }
    data
}

/// The caller verifies the enclosing POS frame first. Authenticate the
/// complete OSP interval before exposing either compressed frame. The
/// visitor receives its full row count and the selected local row range,
/// in logical POS order. Consumers validate decoded order and POS bounds.
pub(super) fn visit_projection(
    source: &File,
    bytes: &[u8],
    n: usize,
    visit: impl FnMut(&[u8], usize, std::ops::Range<usize>) -> io::Result<()>,
) -> io::Result<()> {
    visit_interval(source, None, bytes, n, visit)
}

// A run supplies only immutable raw bytes. Re-parse the actual descriptor,
// bound the exact interval, and check both CRCs before any callback.
fn visit_interval(
    source: &File,
    loaded: Option<(u64, &[u8])>,
    bytes: &[u8],
    n: usize,
    mut visit: impl FnMut(&[u8], usize, std::ops::Range<usize>) -> io::Result<()>,
) -> io::Result<()> {
    if bytes.len() != REFERENCE || !(1..=ROWS).contains(&n) {
        return Err(invalid("invalid OSP reference"));
    }
    let offset = u64::from_le_bytes(bytes[..8].try_into().unwrap());
    let skip = bytes[8] as usize;
    let last = bytes[9] as usize + 1;
    let total = n + skip;
    let more = usize::from(total > ROWS);
    let len = |at| u16::from_le_bytes(bytes[at..at + 2].try_into().unwrap()) as usize;
    let sizes = [len(10), len(16)];
    if offset < HEADER
        || total > ROWS * more + last
        || (more == 0 && bytes[16..].iter().any(|&b| b != 0))
        || sizes[..=more]
            .iter()
            .any(|size| !(27..=MAX_BYTES).contains(size))
    {
        return Err(invalid("invalid OSP reference"));
    }
    let size = sizes[0] + sizes[1];
    let mut raw;
    let buf = match loaded {
        Some((start, cache)) => offset
            .checked_sub(start)
            .and_then(|at| usize::try_from(at).ok())
            .and_then(|at| cache.get(at..))
            .and_then(|tail| tail.get(..size))
            .ok_or_else(|| invalid("OSP interval outside donor run"))?,
        None => {
            raw = [0; 2 * MAX_BYTES];
            read_exact_at_traced(source, &mut raw[..size], offset, Some(4))?;
            &raw[..size]
        }
    };
    for i in 0..=more {
        let at = 12 + 6 * i;
        let crc = u32::from_le_bytes(bytes[at..at + 4].try_into().unwrap());
        let begin = i * sizes[0];
        let frame = &buf[begin..begin + sizes[i]];
        if block_codec::crc32c(frame) != crc {
            return Err(invalid("shared OSP checksum mismatch"));
        }
    }
    let first = if more == 0 { last } else { ROWS };
    visit(&buf[..sizes[0]], first, skip..total.min(ROWS))?;
    if more != 0 {
        visit(&buf[sizes[0]..sizes[0] + sizes[1]], last, 0..total - ROWS)?;
    }
    Ok(())
}

/// Work represented by one successfully checked borrow descriptor.
/// Each donor is fetched in full before either subrange is delivered.
pub(super) fn donor_work(bytes: &[u8], n: usize) -> (usize, usize) {
    debug_assert_eq!(bytes.len(), REFERENCE);
    let len = |at| u16::from_le_bytes(bytes[at..at + 2].try_into().unwrap()) as usize;
    let first = if n + usize::from(bytes[8]) > ROWS { ROWS } else { 0 };
    (len(10) + len(16), first + usize::from(bytes[9]) + 1)
}

pub(super) fn project<const N: usize>(
    source: &File,
    bytes: &[u8],
    n: usize,
    codec: block_codec::Format,
    out: &mut Vec<[TermId; N]>,
) -> io::Result<()> {
    if N != 3 {
        return Err(invalid("invalid OSP reference"));
    }
    let mut temp = Vec::with_capacity(ROWS);
    out.clear();
    out.reserve(n);
    visit_projection(source, bytes, n, |frame, count, range| {
        codec.decode_into::<3>(frame, count, &mut temp)?;
        for &[o, s, p] in &temp[range] {
            let mut row = [TermId(0); N];
            row[..3].copy_from_slice(&[p, o, s]);
            out.push(row);
        }
        Ok(())
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{fs, io::Write};

    #[test]
    fn authenticate_both_donors_before_exposing_the_first() -> io::Result<()> {
        let path = std::env::temp_dir().join(format!("tl-shared-{}", std::process::id()));
        let mut file = File::options()
            .read(true)
            .write(true)
            .create_new(true)
            .open(&path)?;
        fs::remove_file(&path)?;
        file.write_all(&[0; HEADER as usize])?;
        let mut descriptor = [0; REFERENCE];
        descriptor[..8].copy_from_slice(&HEADER.to_le_bytes());
        descriptor[8] = 254;
        descriptor[9] = 3;
        for i in 0..2 {
            let payload = [i as u8 + 1; 27];
            file.write_all(&payload)?;
            let at = 10 + i * 6;
            descriptor[at..at + 2].copy_from_slice(&27u16.to_le_bytes());
            descriptor[at + 2..at + 6]
                .copy_from_slice(&block_codec::crc32c(&payload).to_le_bytes());
        }
        let mut visits = Vec::new();
        visit_projection(&file, &descriptor, 5, |frame, count, rows| {
            visits.push((frame[0], count, rows));
            Ok(())
        })?;
        assert_eq!(visits, [(1, 256, 254..256), (2, 4, 0..3)]);
        for bad in [0, 7, 257] {
            assert!(visit_projection(&file, &descriptor, bad, |_, _, _| unreachable!()).is_err());
        }
        assert!(visit_projection(&file, &descriptor[..21], 5, |_, _, _| unreachable!()).is_err());
        descriptor[21] ^= 1;
        assert!(visit_projection(&file, &descriptor, 5, |_, _, _| unreachable!()).is_err());
        Ok(())
    }
}
