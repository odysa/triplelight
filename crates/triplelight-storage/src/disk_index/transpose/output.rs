//! Emit whole encoded POS frames. The physical reader already accepts
//! any frame order through a logical block ID in each directory entry.
//! Hold runs only for predicates with two or more complete blocks.
use super::{BLOCK_ROWS, HashMap, Key, Range, TermId, invalid};
use crate::block_codec;
use std::{
    collections::BTreeMap,
    io::{self, Write},
};

const ENTRY: usize = 36;

pub(super) fn group_bytes() -> io::Result<usize> {
    let Some(raw) = std::env::var_os("TL_POS_GROUP_KIB") else {
        return Ok(0);
    };
    raw.to_str()
        .and_then(|s| s.parse::<usize>().ok())
        .filter(|&k| k <= 16384)
        .map(|k| k * 1024)
        .ok_or_else(|| invalid("TL_POS_GROUP_KIB must be 0 to 16384"))
}

/// A run is a sequence of complete directory entry plus frame records.
/// Count the entries against the allowance as well as their payloads.
/// No additional payload file, frame offsets, or decompression needed.
pub(super) struct Output<W> {
    writer: W,
    directory: Vec<u8>,
    runs: BTreeMap<TermId, Vec<u8>>,
    limit: usize,
}

impl<W: Write> Output<W> {
    pub(super) fn new(
        writer: W,
        blocks: usize,
        ranges: &HashMap<TermId, Range<u64>>,
        budget: usize,
        target: usize,
    ) -> Self {
        let mut runs = BTreeMap::new();
        let spare = budget.saturating_sub(ranges.len().saturating_mul(16 << 10));
        if target > 0 && spare > 0 {
            for (&key, range) in ranges {
                if range.end / BLOCK_ROWS >= range.start.div_ceil(BLOCK_ROWS) + 2 {
                    runs.insert(key, Vec::new());
                }
            }
        }
        let limit = target.min(spare.checked_div(runs.len()).unwrap_or(0));
        if limit < 256 {
            runs.clear()
        }
        Self {
            writer,
            directory: Vec::with_capacity(blocks * ENTRY),
            runs,
            limit,
        }
    }

    pub(super) fn push(&mut self, id: u32, rows: &[Key], bytes: &[u8]) -> io::Result<()> {
        let last = rows.last().ok_or_else(|| invalid("empty POS frame"))?;
        let mut entry = [0; ENTRY];
        for (cell, term) in entry[..24].as_chunks_mut::<8>().0.iter_mut().zip(last) {
            cell.copy_from_slice(&term.0.to_le_bytes());
        }
        entry[24..28].copy_from_slice(&block_codec::crc32c(bytes).to_le_bytes());
        entry[28..32].copy_from_slice(&(bytes.len() as u32).to_le_bytes());
        entry[32..].copy_from_slice(&id.to_le_bytes());
        if rows[0][0] == last[0]
            && let Some(run) = self.runs.get_mut(&last[0])
        {
            let used = ENTRY + bytes.len();
            if run.len() + used > self.limit {
                Self::flush(&mut self.writer, &mut self.directory, run)?;
            }
            if used <= self.limit {
                if run.capacity() == 0 {
                    run.try_reserve_exact(self.limit)
                        .map_err(io::Error::other)?;
                }
                run.extend_from_slice(&entry);
                run.extend_from_slice(bytes);
                return Ok(());
            }
        }
        self.writer.write_all(bytes)?;
        self.directory.extend_from_slice(&entry);
        Ok(())
    }

    fn flush(writer: &mut W, directory: &mut Vec<u8>, run: &mut Vec<u8>) -> io::Result<()> {
        let mut records = run.as_slice();
        while !records.is_empty() {
            let (entry, rest) = records.split_at(ENTRY);
            let n = u32::from_le_bytes(entry[28..32].try_into().unwrap()) as usize;
            let (bytes, next) = rest.split_at(n);
            writer.write_all(bytes)?;
            directory.extend_from_slice(entry);
            records = next;
        }
        run.clear();
        Ok(())
    }

    pub(super) fn finish(mut self) -> io::Result<Vec<u8>> {
        // Deterministic order for tails, independent of hash seeding.
        for run in self.runs.values_mut() {
            Self::flush(&mut self.writer, &mut self.directory, run)?;
        }
        Ok(self.directory)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn interleave(target: usize, budget: usize, bytes: usize) -> Vec<u32> {
        let mut ranges = HashMap::default();
        ranges.insert(TermId(1), 0..4 * BLOCK_ROWS);
        ranges.insert(TermId(2), 4 * BLOCK_ROWS..8 * BLOCK_ROWS);
        let mut sink = Vec::new();
        let mut out = Output::new(&mut sink, 8, &ranges, budget, target);
        for id in [0, 4, 1, 5, 2, 6, 3, 7] {
            let p = TermId(1 + u64::from(id / 4));
            out.push(id, &[[p, TermId(1), TermId(1)]], &vec![id as u8; bytes])
                .unwrap();
        }
        let entries = out.finish().unwrap();
        let order: Vec<_> = entries
            .as_chunks::<ENTRY>()
            .0
            .iter()
            .map(|d| u32::from_le_bytes(d[32..].try_into().unwrap()))
            .collect();
        assert_eq!(order.len(), 8);
        for (&id, block) in order.iter().zip(sink.chunks_exact(bytes)) {
            assert_eq!(block, vec![id as u8; bytes]);
        }
        order
    }

    #[test]
    fn bounded_groups_preserve_frame_pairing_and_fall_back_to_streaming() {
        let plain = [0, 4, 1, 5, 2, 6, 3, 7];
        assert_eq!(interleave(0, 1 << 20, 90), plain);
        assert_eq!(interleave(1024, 32 << 10, 90), plain);
        assert_eq!(interleave(256, 1 << 20, 300), plain);
        assert_eq!(interleave(256, 1 << 20, 90), [0, 1, 4, 5, 2, 3, 6, 7]);
        assert_eq!(interleave(1024, 1 << 20, 90), [0, 1, 2, 3, 4, 5, 6, 7]);
    }
}
