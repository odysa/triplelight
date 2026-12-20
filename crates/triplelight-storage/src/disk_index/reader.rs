//! Raw block reads below the index cache and cursors. Individual misses and
//! uncached verification runs share all decoding and integrity checks.

use super::{
    BLOCK_ROWS, DiskIndex, READ_INDEX, SupportedWidth, Width, decode_row, invalid,
    read_exact_at_traced, row_bytes, timed_read,
};
use crate::{block_codec, model::TermId};
use sha2::{Digest, Sha256};
use std::io;

thread_local! {
    /// Per-thread scratch buffer for raw on-disk block bytes, avoiding a heap allocation on every cache miss.
    static READ_BUF: std::cell::RefCell<Vec<u8>> = const { std::cell::RefCell::new(Vec::new()) };
}

impl<const N: usize> DiskIndex<N>
where
    Width<N>: SupportedWidth<N>,
{
    /// Reads, checksums, decodes and validates one block from the file (no caching).
    pub(super) fn read_block(&self, id: u64) -> io::Result<Vec<[TermId; N]>> {
        let mut rows = Vec::new();
        self.read_block_into(id, &mut rows)?;
        Ok(rows)
    }
    /// Reads, checksums, decodes and validates one block directly into `out`, reusing its allocation (no caching).
    pub(crate) fn read_block_into(&self, id: u64, out: &mut Vec<[TermId; N]>) -> io::Result<()> {
        timed_read(READ_INDEX, || self.read_block_into_untimed(id, out))
    }
    fn read_block_into_untimed(&self, id: u64, out: &mut Vec<[TermId; N]>) -> io::Result<()> {
        let start = id
            .checked_mul(BLOCK_ROWS)
            .ok_or_else(|| invalid("block overflow"))?;
        if start >= self.rows {
            out.clear();
            return Err(invalid("block out of range"));
        }
        let n = (self.rows - start).min(BLOCK_ROWS) as usize;
        let idx = id as usize;
        let meta = self.blocks.get(idx).ok_or_else(|| {
            out.clear();
            invalid("missing block directory entry")
        })?;
        READ_BUF
            .with(|buf| {
                let mut buf = buf.borrow_mut();
                let block_len = meta.length as usize;
                if buf.len() < block_len {
                    buf.resize(block_len, 0);
                }
                let bytes = &mut buf[..block_len];
                read_exact_at_traced(&self.file, bytes, meta.offset, self.trace_slot)?;
                self.decode_checked(idx, n, bytes, out)
            })
            .inspect_err(|_| out.clear())
    }
    fn verify_bytes(&self, idx: usize, bytes: &[u8]) -> io::Result<()> {
        let checksum_ok = match &self.legacy_sha256 {
            None => block_codec::crc32c(bytes) == self.blocks[idx].checksum,
            Some(hashes) => Sha256::digest(bytes).as_slice() == hashes[idx],
        };
        if !checksum_ok {
            return Err(invalid("index block checksum mismatch"));
        }
        Ok(())
    }
    /// A single integrity check for both individual and coalesced block reads.
    fn decode_checked(
        &self,
        idx: usize,
        n: usize,
        bytes: &[u8],
        out: &mut Vec<[TermId; N]>,
    ) -> io::Result<()> {
        self.verify_bytes(idx, bytes)?;
        if let Some(codec) = self.codec {
            if let Some(source) = &self.osp
                && matches!(
                    bytes.len(),
                    super::shared::REFERENCE | super::shared::FILTER_REFERENCE
                )
            {
                super::shared::project(source, bytes, n, codec, out)?;
            } else if let Some(source) = &self.osp
                && self.partial_pos && super::balance::has_donor(bytes)
            {
                super::balance::project(source, bytes, n, codec, out)?;
            } else {
                codec.decode_into(bytes, n, out)?;
            }
        } else {
            out.clear();
            out.reserve(n);
            out.extend(
                bytes
                    .chunks_exact(row_bytes(N) as usize)
                    .map(decode_row::<N>),
            );
        }
        if out.last() != Some(&self.last_keys[idx])
            || (idx > 0 && out[0] <= self.last_keys[idx - 1])
        {
            out.clear();
            return Err(invalid("invalid index block ordering"));
        }
        let mut prev: Option<[TermId; N]> = None;
        for &row in out.iter() {
            if row.iter().any(|id| id.0 == 0) || prev.is_some_and(|p| p >= row) {
                out.clear();
                return Err(invalid("invalid index block ordering"));
            }
            prev = Some(row);
        }
        Ok(())
    }
    /// Re-read and validate a range of whole blocks without consulting or
    /// populating the query cache, reusing the decoded block allocation.
    pub(crate) fn visit_uncached(
        &self,
        blocks: std::ops::Range<usize>,
        mut visit: impl FnMut(&[[TermId; N]]) -> io::Result<()>,
    ) -> io::Result<()> {
        let mut rows = Vec::new();
        self.visit_frames(blocks, |i, n, bytes| {
            timed_read(READ_INDEX, || self.decode_checked(i, n, bytes, &mut rows))?;
            visit(&rows)
        })
    }

    fn visit_frames(
        &self,
        blocks: std::ops::Range<usize>,
        mut visit: impl FnMut(usize, usize, &[u8]) -> io::Result<()>,
    ) -> io::Result<()> {
        if blocks.start > blocks.end || blocks.end > self.block_count() {
            return Err(invalid("block out of range"));
        }
        // Projected blocks need not be adjacent in logical order. Group
        // adjacent blocks in one bounded positional read without changing
        // checksum, row-count, ordering or callback boundaries.
        const READ_BYTES: usize = 256 << 10;
        let mut buf = Vec::with_capacity(READ_BYTES);
        let mut start = blocks.start;
        while start < blocks.end {
            let first = self.blocks[start];
            let mut size = first.length as usize;
            let mut end = start + 1;
            while end < blocks.end {
                let next = size + self.blocks[end].length as usize;
                if next > READ_BYTES || self.blocks[end].offset != first.offset + size as u64 {
                    break;
                }
                size = next;
                end += 1;
            }
            if buf.len() < size {
                buf.resize(size, 0)
            }
            timed_read(READ_INDEX, || {
                read_exact_at_traced(&self.file, &mut buf[..size], first.offset, self.trace_slot)
            })?;
            let mut offset = 0;
            for i in start..end {
                let next = offset + self.blocks[i].length as usize;
                let n = (self.rows - i as u64 * BLOCK_ROWS).min(BLOCK_ROWS) as usize;
                visit(i, n, &buf[offset..next])?;
                offset = next;
            }
            start = end;
        }
        Ok(())
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Projection {
    Decoded,
    Plain,
    Osp,
    Gap,
    All,
}

impl Projection {
    pub(super) fn configured(direct: bool) -> Self {
        if !direct {
            return Self::Decoded;
        }
        match std::env::var("TL_PACKED_SOURCE").as_deref() {
            Ok("osp") => Self::Osp,
            Ok("gap") => Self::Gap,
            Ok("all") => Self::All,
            _ => Self::Plain,
        }
    }
}

/// Packed frames have passed CRC verification. The sink checks the
/// offsets and both fences through `tail_words` before publication.
/// A projected column is validated against the logical order here.
pub(super) enum TailFrame<'a> {
    Packed {
        bytes: &'a [u8],
        prev: Option<[TermId; 3]>,
        last: [TermId; 3],
    },
    Rows(&'a [[TermId; 3]]),
    Column(&'a [[TermId; 1]]),
}

impl TailFrame<'_> {
    pub(super) fn words(self, mut add: impl FnMut(u64, u64) -> io::Result<()>) -> io::Result<()> {
        match self {
            Self::Packed { bytes, prev, last } => {
                block_codec::tail_words(bytes, prev, last, &mut add)?;
            }
            Self::Rows(rows) => {
                for row in rows {
                    let x = row[2].0;
                    add(x >> 6, 1 << (x & 63))?;
                }
            }
            Self::Column(ids) => {
                let mut word = ids[0][0].0 >> 6;
                let mut mask = 0;
                for [TermId(x)] in ids {
                    let next = x >> 6;
                    if word != next {
                        add(word, mask)?;
                        word = next;
                        mask = 0;
                    }
                    mask |= 1 << (x & 63);
                }
                add(word, mask)?;
            }
        }
        Ok(())
    }
}

fn validate_tail(
    ids: &[[TermId; 1]],
    prev: Option<[TermId; 3]>,
    last: [TermId; 3],
) -> io::Result<()> {
    if ids.len() != BLOCK_ROWS as usize
        || ids[0][0].0 == 0
        || ids[ids.len() - 1][0] != last[2]
        || prev.is_some_and(|key| key >= [last[0], last[1], ids[0][0]])
        || ids.windows(2).any(|pair| pair[0] >= pair[1])
    {
        return Err(invalid("invalid projected tail order"));
    }
    Ok(())
}

impl DiskIndex<3> {
    /// Project one checked frame at a time. Return the number of
    /// directly consumed FOR, OSP and gap frames, respectively.
    pub(super) fn fold_tail(
        &self,
        prefix: [TermId; 2],
        range: std::ops::Range<u64>,
        direct: Projection,
        check: &dyn Fn(),
        mut accept: impl FnMut(TailFrame<'_>) -> io::Result<()>,
    ) -> io::Result<[usize; 3]> {
        let mut decoded = Vec::new();
        let mut frames = [0; 3];
        let mut column = [[TermId(0)]; BLOCK_ROWS as usize];
        let mut cursor = match (direct, &self.osp, self.codec) {
            (Projection::Osp | Projection::All, Some(file), Some(codec)) => {
                Some(super::shared::Subjects::new(file, codec, prefix)?)
            }
            _ => None,
        };
        let blocks = (range.start / BLOCK_ROWS) as usize..range.end.div_ceil(BLOCK_ROWS) as usize;
        let first = blocks.start;
        self.visit_frames(blocks, |i, n, bytes| {
            if i == first || i.is_multiple_of(16) {
                check()
            }
            let base = i as u64 * BLOCK_ROWS;
            let lo = range.start.saturating_sub(base) as usize;
            let hi = (range.end - base).min(n as u64) as usize;
            timed_read(READ_INDEX, || {
                if direct != Projection::Decoded
                    && lo == 0
                    && hi == BLOCK_ROWS as usize
                    && self.legacy_sha256.is_none()
                {
                    let last = self.last_keys[i];
                    if last[..2] != prefix {
                        return Err(invalid("unexpected tail prefix"));
                    }
                    let prev = i.checked_sub(1).map(|j| self.last_keys[j]);
                    if block_codec::plain_tail(bytes) {
                        self.verify_bytes(i, bytes)?;
                        frames[0] += 1;
                        return accept(TailFrame::Packed { bytes, prev, last });
                    }
                    if bytes.len() == super::shared::REFERENCE
                        && let Some(cursor) = &mut cursor
                    {
                        self.verify_bytes(i, bytes)?;
                        if let Some(ids) = cursor.project(bytes)? {
                            validate_tail(ids, prev, last)?;
                            frames[1] += 1;
                            return accept(TailFrame::Column(ids));
                        }
                    }
                    if matches!(direct, Projection::Gap | Projection::All)
                        && matches!(bytes.get(26), Some(65..=127))
                        && let Some(codec) = self.codec
                    {
                        self.verify_bytes(i, bytes)?;
                        if codec.ordered_column(bytes, prefix, false, &mut column)? {
                            validate_tail(&column, prev, last)?;
                            frames[2] += 1;
                            return accept(TailFrame::Column(&column));
                        }
                    }
                }
                self.decode_checked(i, n, bytes, &mut decoded)?;
                let slice = &decoded[lo..hi];
                if slice.iter().any(|row| row[..2] != prefix) {
                    return Err(invalid("unexpected tail prefix"));
                }
                accept(TailFrame::Rows(slice))
            })
        })?;
        Ok(frames)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::disk_index::{IndexVersion, write_index_format, write_index_v2};
    use std::io::ErrorKind;

    #[test]
    fn coalesced_reads_validate_each_block_and_short_tail_in_every_version() {
        let dir = std::env::temp_dir().join(format!("rdf-batched-scan-{}", std::process::id()));
        std::fs::create_dir(&dir).unwrap();
        let path = dir.join("index");
        let rows: Vec<_> = (1..=37_011u64)
            .map(|i| {
                [
                    TermId(i),
                    TermId(i.wrapping_mul(0x9e37_79b9_7f4a_7c15)),
                    TermId(!i),
                ]
            })
            .collect();
        for version in [
            None,
            Some(IndexVersion::V3),
            Some(IndexVersion::V4),
            Some(IndexVersion::V5),
            Some(IndexVersion::V6(block_codec::Policy::All)),
        ] {
            let mut bytes = Vec::new();
            match version {
                Some(v) => write_index_format(
                    &mut bytes,
                    rows.len() as u64,
                    rows.iter().copied().map(Ok),
                    v,
                )
                .unwrap(),
                None => write_index_v2(&mut bytes, rows.iter().copied()).unwrap(),
            }
            assert!(bytes.len() > 256 << 10);
            std::fs::write(&path, &bytes).unwrap();
            let index = DiskIndex::<3>::open(&path).unwrap();
            let end = index.block_count();
            let mut next = BLOCK_ROWS as usize;
            index
                .visit_uncached(1..end, |block| {
                    assert_eq!(block, &rows[next..next + block.len()]);
                    next += block.len();
                    Ok(())
                })
                .unwrap();
            assert_eq!(next, rows.len());
            assert!(
                index
                    .cache
                    .iter()
                    .all(|shard| shard.read().unwrap().entries.is_empty())
            );
            assert!(index.visit_uncached(end..end + 1, |_| Ok(())).is_err());
            let err = index
                .visit_uncached(0..end, |_| Err(io::ErrorKind::Interrupted.into()))
                .unwrap_err();
            assert_eq!(err.kind(), ErrorKind::Interrupted);

            let middle = end / 2;
            let at = index.blocks[middle].offset as usize;
            bytes[at] ^= 1;
            std::fs::write(&path, &bytes).unwrap();
            let mut seen = 0;
            let err = index
                .visit_uncached(0..end, |_| {
                    seen += 1;
                    Ok(())
                })
                .unwrap_err();
            assert_eq!(err.kind(), ErrorKind::InvalidData);
            assert_eq!(seen, middle);
            bytes[at] ^= 1;
            let last = index.blocks.last().unwrap();
            let tail = (last.offset + u64::from(last.length) - 1) as usize;
            std::fs::write(&path, &bytes[..tail]).unwrap();
            assert_eq!(
                index.visit_uncached(0..end, |_| Ok(())).unwrap_err().kind(),
                ErrorKind::UnexpectedEof
            );
        }
        std::fs::remove_file(path).unwrap();
        std::fs::remove_dir(dir).unwrap();
    }
}
