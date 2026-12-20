//! Build a POS projection of an immutable OSP stream. Within a predicate,
//! OSP is already in (object, subject) order. PSO supplies exact bucket
//! boundaries. Scatter to one partial block per predicate and flush full
//! blocks immediately. The directory maps physical order back to POS.
//!
//! If every row of a logical POS block is a contiguous OSP interval, the
//! block can instead name that interval. A reference checksums both source
//! frames, including any unprojected rows. No references to references.
use super::{BLOCK_ROWS, DiskIndex, HEADER, invalid, read_exact_at_traced};
use crate::{block_codec, model::TermId};
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::{
    fs::{File, OpenOptions},
    io::{self, BufWriter, Write},
    ops::Range,
    path::Path,
};

pub(super) const MAGIC: &[u8; 8] = b"RDFPOS01";
pub(super) const REFERENCE: usize = 22;
const ROWS: usize = BLOCK_ROWS as usize;
const MAX_BYTES: usize = 27 + ROWS * 24;
type Key = [TermId; 3];

/// The first physical frame starts at a byte offset. Store each frame's
/// encoded length and CRC, plus the index in the first and the row count
/// in the last (both fit in one byte when counting the last from one).
fn reference(source: &DiskIndex, start: u64, n: usize) -> [u8; REFERENCE] {
    let block = (start / BLOCK_ROWS) as usize;
    let skip = (start % BLOCK_ROWS) as usize;
    let mut data = [0; REFERENCE];
    data[..8].copy_from_slice(&source.blocks[block].offset.to_le_bytes());
    data[8] = skip as u8;
    let more = usize::from(skip + n > ROWS);
    data[9] = ((source.rows - (block + more) as u64 * BLOCK_ROWS).min(BLOCK_ROWS) - 1) as u8;
    for i in 0..=more {
        let meta = source.blocks[block + i];
        let at = 10 + i * 6;
        data[at..at + 2].copy_from_slice(&(meta.length as u16).to_le_bytes());
        data[at + 2..at + 6].copy_from_slice(&meta.checksum.to_le_bytes());
    }
    data
}

pub(super) fn project<const N: usize>(
    source: &File,
    bytes: &[u8],
    n: usize,
    out: &mut Vec<[TermId; N]>,
) -> io::Result<()> {
    let offset = u64::from_le_bytes(bytes[..8].try_into().unwrap());
    let skip = bytes[8] as usize;
    let last = bytes[9] as usize + 1;
    let total = n + skip;
    let more = usize::from(total > ROWS);
    let len = |at| u16::from_le_bytes(bytes[at..at + 2].try_into().unwrap()) as usize;
    let sizes = [len(10), len(16)];
    if N != 3
        || offset < HEADER
        || total > ROWS * more + last
        || (more == 0 && bytes[16..].iter().any(|&b| b != 0))
        || sizes[..=more]
            .iter()
            .any(|size| !(27..=MAX_BYTES).contains(size))
    {
        return Err(invalid("invalid OSP reference"));
    }
    let mut buf = [0; 2 * MAX_BYTES];
    read_exact_at_traced(source, &mut buf[..sizes[0] + sizes[1]], offset, Some(4))?;
    let mut temp = Vec::with_capacity(ROWS);
    out.clear();
    out.reserve(n);
    for i in 0..=more {
        let at = 12 + 6 * i;
        let crc = u32::from_le_bytes(bytes[at..at + 4].try_into().unwrap());
        let begin = i * sizes[0];
        let frame = &buf[begin..begin + sizes[i]];
        if block_codec::crc32c(frame) != crc {
            return Err(invalid("shared OSP checksum mismatch"));
        }
        block_codec::decode_into::<3>(frame, if i == more { last } else { ROWS }, true, &mut temp)?;
        let from = if i == 0 { skip } else { 0 };
        for &[o, s, p] in temp[from..].iter().take(n - out.len()) {
            let mut row = [TermId(0); N];
            row[..3].copy_from_slice(&[p, o, s]);
            out.push(row);
        }
    }
    Ok(())
}

/// Decode only PSO boundary blocks to recover each predicate's range.
/// For bounded ingestion, decline the plan before creating the destination
/// if partial block storage for the distinct predicates would be too large.
fn buckets(pso: &DiskIndex, limit: usize) -> io::Result<Option<HashMap<TermId, Range<u64>>>> {
    let mut next = 0;
    let mut ranges = HashMap::<TermId, Range<u64>>::new();
    let mut head = None;
    let mut buffer = Vec::new();
    for (id, &[last, ..]) in pso.last_keys.iter().enumerate() {
        if head == Some(last) {
            next = (next + BLOCK_ROWS).min(pso.rows);
            continue;
        }
        pso.read_block_into(id as u64, &mut buffer)?;
        for &[p, ..] in &buffer {
            if head != Some(p) {
                if ranges.len() >= limit {
                    return Ok(None);
                }
                if let Some(prev) = head {
                    ranges.get_mut(&prev).unwrap().end = next;
                }
                ranges.insert(p, next..pso.rows);
                head = Some(p);
            }
            next += 1;
        }
    }
    Ok(Some(ranges))
}

struct Partial {
    rows: Box<[Key; ROWS]>,
    first: u64,
    filled: usize,
    contiguous: bool,
}

impl Partial {
    fn empty() -> Self {
        Self {
            rows: Box::new([[TermId(0); 3]; ROWS]),
            first: 0,
            filled: 0,
            contiguous: true,
        }
    }
    fn push(&mut self, dest: usize, rank: u64, row: Key) {
        if self.filled == 0 {
            self.first = rank
        }
        self.contiguous &= dest == self.filled && self.first + self.filled as u64 == rank;
        self.rows[dest] = row;
        self.filled += 1;
    }
}

pub(crate) fn transpose_pos(
    dir: &Path,
    share: bool,
    budget: usize,
) -> io::Result<Option<[u8; 32]>> {
    let pso = DiskIndex::open(dir.join("pso"))?;
    if pso.block_count() > u32::MAX as usize {
        return Ok(None);
    }
    // At most two unfinished blocks per predicate (including a block
    // straddling several predicates) plus routing and table overhead.
    let Some(mut ranges) = buckets(&pso, budget / (16 << 10))? else {
        return Ok(None);
    };
    drop(pso);
    let osp = DiskIndex::open(dir.join("osp"))?;
    if osp.legacy_sha256.is_some() || !osp.rotated {
        return Ok(None);
    }
    let path = dir.join("pos");
    let mut out = BufWriter::with_capacity(
        256 * 1024,
        OpenOptions::new()
            .create_new(true)
            .write(true)
            .open(&path)?,
    );
    let mut header = [0; HEADER as usize];
    header[..8].copy_from_slice(MAGIC);
    header[8..16].copy_from_slice(&osp.rows.to_le_bytes());
    header[16..].copy_from_slice(&BLOCK_ROWS.to_le_bytes());
    out.write_all(&header)?;
    let mut directory = Vec::with_capacity(osp.block_count() * 36);
    let mut partial = HashMap::<u32, Partial>::new();
    let mut rank = 0;
    osp.visit_uncached(0..osp.block_count(), |rows| {
        for &[o, s, p] in rows {
            let pos = ranges
                .get_mut(&p)
                .and_then(Iterator::next)
                .ok_or_else(|| invalid("unexpected OSP predicate"))?;
            let id = (pos / BLOCK_ROWS) as u32;
            let n = (osp.rows - u64::from(id) * BLOCK_ROWS).min(BLOCK_ROWS) as usize;
            let b = partial.entry(id).or_insert_with(Partial::empty);
            b.push((pos % BLOCK_ROWS) as usize, rank, [p, o, s]);
            rank += 1;
            if b.filled == n {
                let rows = &b.rows[..n];
                let local;
                let borrowed;
                let bytes: &[u8] = if b.contiguous && share {
                    borrowed = reference(&osp, b.first, n);
                    &borrowed
                } else {
                    local = block_codec::encode(rows, true)?;
                    &local
                };
                out.write_all(bytes)?;
                for term in rows[n - 1] {
                    directory.extend_from_slice(&term.0.to_le_bytes())
                }
                directory.extend_from_slice(&block_codec::crc32c(bytes).to_le_bytes());
                directory.extend_from_slice(&(bytes.len() as u32).to_le_bytes());
                directory.extend_from_slice(&id.to_le_bytes());
                partial.remove(&id);
            }
        }
        Ok(())
    })?;
    if !partial.is_empty()
        || ranges.values().any(|r| !r.is_empty())
        || directory.len() != osp.block_count() * 36
    {
        return Err(invalid("incomplete POS projection"));
    }
    drop(osp);
    out.write_all(&directory)?;
    let footer = Sha256::new()
        .chain_update(header)
        .chain_update(&directory)
        .finalize();
    out.write_all(&footer)?;
    out.flush()?;
    out.get_ref().sync_all()?;
    drop(directory);
    Ok(Some(DiskIndex::<3>::open(path)?.identity()))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::disk_index::write_index;
    use std::fs;
    use std::os::unix::fs::FileExt;

    fn prepare(dir: &Path, keys: &[[u64; 3]]) -> Vec<Key> {
        let mut pos = Vec::new();
        for (name, order) in [("pso", [0, 2, 1]), ("osp", [1, 2, 0]), ("pos", [0, 1, 2])] {
            pos = keys
                .iter()
                .map(|row| order.map(|i: usize| TermId(row[i])))
                .collect();
            pos.sort_unstable();
            pos.dedup();
            if name != "pos" {
                write_index(File::create(dir.join(name)).unwrap(), pos.iter().copied()).unwrap();
            }
        }
        pos
    }

    #[test]
    fn residual_and_borrowed_frames_follow_logical_pos_order() {
        let dir = std::env::temp_dir().join(format!("tl-transpose-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        for len in [0u64, 1, 17, 255, 256, 257, 512, 1023, 73_129] {
            let keys: Vec<_> = (0..len)
                .map(|i| {
                    let p = if i % 2017 < 1031 { 3 } else { 1 + i * 59 % 47 };
                    [p, (i / 13) + 1, (i.wrapping_mul(17u64) % 197) + 1]
                })
                .collect();
            let rows = prepare(&dir, &keys);
            for share in [false, true] {
                let identity = transpose_pos(&dir, share, 4 << 20).unwrap().unwrap();
                let pos = DiskIndex::<3>::open(dir.join("pos")).unwrap();
                assert_eq!(pos.identity(), identity);
                pos.validate().unwrap();
                let mut actual = Vec::new();
                pos.visit_uncached(0..pos.block_count(), |block| {
                    actual.extend_from_slice(block);
                    Ok(())
                })
                .unwrap();
                assert_eq!(actual, rows);
                for (i, row) in rows.iter().enumerate().step_by(37) {
                    assert_eq!(pos.range(row).unwrap(), i as u64..(i + 1) as u64);
                    assert_eq!(pos.seek_value(&row[..2], row[2]).unwrap(), Some(row[2]));
                }
                fs::remove_file(dir.join("pos")).unwrap();
            }
        }
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn no_shortcuts_after_damage_or_bucket_refusal() {
        let dir = std::env::temp_dir().join(format!("tl-damaged-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let keys: Vec<_> = (1..=1000).map(|s| [2, 1, s]).collect();
        prepare(&dir, &keys);
        assert!(transpose_pos(&dir, true, 1).unwrap().is_none());
        assert!(!dir.join("pos").exists());
        transpose_pos(&dir, true, 1 << 20).unwrap().unwrap();
        let index = DiskIndex::<3>::open(dir.join("pos")).unwrap();
        assert!(index.blocks.iter().all(|m| m.length as usize == REFERENCE));
        index.validate().unwrap();
        let f = OpenOptions::new()
            .write(true)
            .read(true)
            .open(dir.join("osp"))
            .unwrap();
        let mut b = [0];
        f.read_exact_at(&mut b, HEADER + 30).unwrap();
        f.write_all_at(&[b[0] ^ 1], HEADER + 30).unwrap();
        assert!(index.validate().is_err());
        fs::remove_file(dir.join("osp")).unwrap();
        assert!(DiskIndex::<3>::open(dir.join("pos")).is_err());
        fs::remove_dir_all(dir).unwrap();
    }
}
