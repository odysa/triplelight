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
    /// A single integrity check for both individual and coalesced block reads.
    fn decode_checked(
        &self,
        idx: usize,
        n: usize,
        bytes: &[u8],
        out: &mut Vec<[TermId; N]>,
    ) -> io::Result<()> {
        let checksum_ok = match &self.legacy_sha256 {
            None => block_codec::crc32c(bytes) == self.blocks[idx].checksum,
            Some(hashes) => Sha256::digest(bytes).as_slice() == hashes[idx],
        };
        if !checksum_ok {
            return Err(invalid("index block checksum mismatch"));
        }
        if let Some(codec) = self.codec {
            if let Some(source) = &self.osp
                && matches!(bytes.len(), super::shared::REFERENCE | super::shared::FILTER_REFERENCE)
            {
                super::shared::project(source, bytes, n, codec, out)?;
            } else if let Some(source) = &self.osp
                && matches!(self.pos_kind, Some(super::shared::Projection::Partial | super::shared::Projection::Sliced))
                && super::balance::has_donor(bytes)
            {
                super::balance::project(source, bytes, n, codec, out)?;
            } else if let Some(source) = &self.osp
                && self.pos_kind == Some(super::shared::Projection::Sliced)
                && block_codec::slice::encoded(bytes)
            {
                block_codec::slice::project(codec, bytes, n, self.last_keys[idx], out, self.slice_gap, |offset, buf| {
                    if offset < super::HEADER || offset.checked_add(buf.len() as u64).is_none() {
                        return Err(invalid("bad OSP slice offset"));
                    }
                    read_exact_at_traced(source, buf, offset, Some(4))
                })?;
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
        self.visit_encoded(blocks, |_, _, rows| visit(rows))
    }

    /// Make validated source bytes available beside decoded rows when
    /// transposing. Offsets refer to the beginning of each physical frame.
    pub(super) fn visit_encoded(
        &self,
        blocks: std::ops::Range<usize>,
        mut visit: impl FnMut(u64, &[u8], &[[TermId; N]]) -> io::Result<()>,
    ) -> io::Result<()> {
        if blocks.start > blocks.end || blocks.end > self.block_count() {
            return Err(invalid("block out of range"));
        }
        // Projected blocks need not be adjacent in logical order. Group
        // adjacent blocks in one bounded positional read without changing
        // checksum, row-count, ordering or callback boundaries.
        const READ_BYTES: usize = 256 << 10;
        let mut buf = Vec::with_capacity(READ_BYTES);
        let mut rows = Vec::new();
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
                timed_read(READ_INDEX, || {
                    self.decode_checked(i, n, &buf[offset..next], &mut rows)
                })?;
                visit(self.blocks[i].offset, &buf[offset..next], &rows)?;
                offset = next;
            }
            start = end;
        }
        Ok(())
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
