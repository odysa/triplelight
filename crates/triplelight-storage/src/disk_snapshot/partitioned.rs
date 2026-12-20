//! Exact verification when a full SPO index does not fit its cache share.
//! With few enough predicates, verify the P-leading orders one predicate
//! at a time and match the other orders against those runs. Only oversized
//! runs need external sorting. With too many predicates, partition each
//! order by SPO block boundaries instead. Every match is an exact comparison.

mod predicate_runs;

use crate::{
    base_format::compact_id,
    disk_index::{BLOCK_ROWS, DiskIndex},
    fixed_sort::sort_run,
    model::{Perm, TermId},
};
use rayon::prelude::*;
use sha2::{Digest, Sha256};
use std::{
    collections::hash_map::RandomState,
    fs::{self, File, OpenOptions},
    hash::BuildHasher,
    io,
    ops::Range,
    os::unix::fs::{FileExt, OpenOptionsExt},
    path::Path,
};

type Key = [TermId; 3];

fn bad(reason: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, reason)
}

// 4,194,304 triples or 6,291,456 pairs per run: 48 MiB compact or 96 MiB wide.
// Drop partition buffers before sorting. The two phases never overlap.
const PARTITION_BLOCKS: usize = 16_384;
const WRITE_BUFFERS: usize = 64 << 20;

/// Create a private inode and unlink it immediately. Neither a later error
/// nor a process interruption leaves scratch names to clean up. Never adopt
/// an existing file or traverse a caller's directory to remove files.
pub(super) fn private_file(parent: &Path, base: &Path) -> io::Result<File> {
    let parent = fs::canonicalize(parent)?;
    if parent.starts_with(fs::canonicalize(base)?) {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "verification scratch must be outside the snapshot",
        ));
    }
    let name = RandomState::new().hash_one(std::process::id());
    let path = parent.join(format!(".triplelight-verify-{name:016x}"));
    let file = OpenOptions::new()
        .read(true)
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(&path)?;
    fs::remove_file(path)?;
    Ok(file)
}

pub(super) fn verify(
    file: &File,
    spo: &DiskIndex,
    orders: &[(Perm, &DiskIndex)],
) -> io::Result<()> {
    let (plan, checked) = rayon::join(
        || Plan::reference(file, spo, PARTITION_BLOCKS),
        || {
            orders
                .par_iter()
                .map(|(perm, index)| {
                    if *perm == Perm::Pso {
                        predicate_runs::Runs::read(index)
                    } else {
                        index.visit_uncached(0..index.block_count(), |_| Ok(()))?;
                        Ok(None)
                    }
                })
                .collect::<io::Result<Vec<_>>>()
        },
    );
    let plan = plan?;
    // PSO was checked concurrently with SPO. Its directory can now be
    // admitted against the endpoint width established by the SPO pass.
    let runs = checked?
        .into_iter()
        .flatten()
        .next()
        .filter(|runs| runs.fits(plan.compact));
    if orders.iter().any(|(_, index)| index.len() != spo.len()) {
        return Err(bad("permutation row counts differ"));
    }
    let find = |wanted| {
        orders
            .iter()
            .find(|(p, _)| *p == wanted)
            .map(|(_, index)| *index)
    };
    if let (Some(runs), Some(pso), Some(pos), Some(osp)) =
        (runs, find(Perm::Pso), find(Perm::Pos), find(Perm::Osp))
    {
        // PSO == POS connects the two families. Filtering a fixed predicate
        // preserves (S,O) order in SPO and SOP, and (O,S) in OSP and OPS.
        let optional = [find(Perm::Sop), find(Perm::Ops)];
        return if plan.compact {
            plan.check_runs::<8>(&runs, pso, pos, osp, optional)
        } else {
            plan.check_runs::<16>(&runs, pso, pos, osp, optional)
        };
    }
    for &(perm, index) in orders {
        plan.compare(index, perm)?;
    }
    Ok(())
}

struct Plan<'a> {
    file: &'a File,
    reference: &'a DiskIndex,
    range: Range<u64>,
    blocks: usize,
    bounds: Vec<Key>,
    compact: bool,
}

impl<'a> Plan<'a> {
    fn reference(file: &'a File, spo: &'a DiskIndex, blocks: usize) -> io::Result<Self> {
        let mut used = 0u64;
        let mut bounds = Vec::new();
        bounds
            .try_reserve_exact(spo.block_count().div_ceil(blocks))
            .map_err(io::Error::other)?;
        for start in (0..spo.block_count()).step_by(blocks) {
            let mut last = None;
            spo.visit_uncached(
                start..start.saturating_add(blocks).min(spo.block_count()),
                |rows| {
                    for row in rows {
                        used |= row[0].0 | row[1].0 | row[2].0;
                    }
                    last = rows.last().copied();
                    Ok(())
                },
            )?;
            bounds.push(last.ok_or_else(|| bad("missing reference rows"))?);
        }
        // OR covers every set bit in every ID. An ID outside this layout
        // in any other permutation cannot have a match in compact SPO.
        Ok(Self {
            file,
            reference: spo,
            range: 0..spo.len(),
            blocks,
            bounds,
            compact: compact_id(used).is_some(),
        })
    }

    /// The transposition and cursor comparisons share one checked pair
    /// representation, even when a candidate order contains an oversized ID.
    fn check_runs<const W: usize>(
        &self,
        runs: &predicate_runs::Runs,
        pso: &DiskIndex,
        pos: &DiskIndex,
        osp: &DiskIndex,
        [sop, ops]: [Option<&DiskIndex>; 2],
    ) -> io::Result<()> {
        let mut buffer = self.transpose::<W>(runs, pso, pos)?;
        runs.compare::<W, 1>(self.reference, pso, &mut buffer)?;
        runs.compare::<W, 2>(osp, pos, &mut buffer)?;
        if let Some(sop) = sop {
            runs.compare::<W, 2>(sop, pso, &mut buffer)?;
        }
        if let Some(ops) = ops {
            runs.compare::<W, 1>(ops, pos, &mut buffer)?;
        }
        Ok(())
    }

    /// Check the exact predicate from the PSO directory on both sides before
    /// comparing (S,O). Only the two varying IDs need to be stored and sorted.
    /// Larger runs reuse the external path with PSO as their reference.
    fn transpose<const W: usize>(
        &self,
        runs: &predicate_runs::Runs,
        pso: &DiskIndex,
        pos: &DiskIndex,
    ) -> io::Result<Vec<u8>> {
        let mut buffer = Vec::new();
        let blocks = self.blocks + self.blocks / 2;
        let capacity = blocks as u64 * BLOCK_ROWS;
        for (predicate, range) in runs.ranges() {
            let pair = |[p, s, o]: Key| {
                if p != predicate {
                    return Err(disagree());
                }
                encode::<W, 2>([s, o])
            };
            let len = range.end - range.start;
            if len <= capacity {
                buffer.clear();
                buffer
                    .try_reserve_exact(len as usize * W)
                    .map_err(io::Error::other)?;
                visit(pos, range.clone(), |rows| {
                    for &[p, o, s] in rows {
                        buffer.extend_from_slice(&pair([p, s, o])?);
                    }
                    Ok(())
                })?;
                compare_sorted(pso, range, &mut buffer, pair)?;
            } else {
                // Every PSO block passed phase 2. Only the final key of
                // each partition is needed to route the transposed rows.
                drop(buffer);
                let mut bounds = Vec::new();
                bounds
                    .try_reserve_exact(len.div_ceil(capacity) as usize)
                    .map_err(io::Error::other)?;
                let mut rows = Vec::new();
                let mut end = range.start;
                while end < range.end {
                    end = end.saturating_add(capacity).min(range.end);
                    pso.read_block_into((end - 1) / BLOCK_ROWS, &mut rows)?;
                    let at = ((end - 1) % BLOCK_ROWS) as usize;
                    bounds.push(*rows.get(at).ok_or_else(disagree)?);
                }
                let span = Plan {
                    file: self.file,
                    reference: pso,
                    range,
                    blocks,
                    bounds,
                    compact: self.compact,
                };
                // Relative to the PSO reference, POS swaps the last two fields.
                buffer = span.check(pos, Perm::Sop, pair)?;
            }
        }
        Ok(buffer)
    }

    fn compare(&self, index: &DiskIndex, perm: Perm) -> io::Result<Vec<u8>> {
        if self.compact {
            self.check(index, perm, encode::<12, 3>)
        } else {
            self.check(index, perm, encode::<24, 3>)
        }
    }

    fn check<const W: usize>(
        &self,
        index: &DiskIndex,
        perm: Perm,
        record: impl Fn(Key) -> io::Result<[u8; W]> + Copy,
    ) -> io::Result<Vec<u8>> {
        let partitions = self.partition(index, perm, record)?;
        self.compare_rows(partitions, record)
    }

    fn partition<const W: usize>(
        &self,
        index: &DiskIndex,
        perm: Perm,
        record: impl Fn(Key) -> io::Result<[u8; W]>,
    ) -> io::Result<Vec<Partition>> {
        if index.len() != self.reference.len() {
            return Err(disagree());
        }
        let bytes = (self.range.end - self.range.start)
            .checked_mul(W as u64)
            .ok_or_else(|| bad("scratch size overflow"))?;
        self.file.set_len(0)?;
        let mut parts = Vec::new();
        parts
            .try_reserve_exact(self.bounds.len())
            .map_err(io::Error::other)?;
        let capacity = (WRITE_BUFFERS / self.bounds.len().max(1)).clamp(W, 256 << 10);
        let stride = self.blocks as u64 * BLOCK_ROWS * W as u64;
        let mut start = 0;
        while start < bytes {
            let end = start.saturating_add(stride).min(bytes);
            parts.push(Partition::new(start, end, capacity)?);
            start = end;
        }

        let mut inverse = [0usize; 3];
        for (i, field) in perm.order().into_iter().enumerate() {
            inverse[field] = i;
        }
        let mut slot = 0;
        visit(index, self.range.clone(), |rows| {
            for row in rows {
                let key = inverse.map(|i| row[i]);
                // Adjacent triples often belong to the same range.
                if key > self.bounds[slot] || (slot > 0 && key <= self.bounds[slot - 1]) {
                    slot = self.bounds.partition_point(|upper| *upper < key);
                }
                let part = parts.get_mut(slot).ok_or_else(disagree)?;
                if part.pending.len() + W > capacity {
                    part.flush(self.file)?;
                }
                part.pending.extend_from_slice(&record(key)?);
            }
            Ok(())
        })?;
        for part in &mut parts {
            part.flush(self.file)?;
            if part.written != part.end {
                return Err(disagree());
            }
            part.pending = Vec::new();
        }
        self.file.sync_data()?;
        Ok(parts)
    }

    fn compare_rows<const W: usize>(
        &self,
        partitions: Vec<Partition>,
        record: impl Fn(Key) -> io::Result<[u8; W]> + Copy,
    ) -> io::Result<Vec<u8>> {
        let mut buffer = Vec::new();
        let mut offset = 0u64;
        for part in partitions {
            let len = usize::try_from(part.end - offset)
                .map_err(|_| bad("scratch partition too large"))?;
            if len > buffer.len() {
                buffer
                    .try_reserve_exact(len - buffer.len())
                    .map_err(io::Error::other)?;
            }
            buffer.resize(len, 0);
            self.file.read_exact_at(&mut buffer, offset)?;
            if Sha256::digest(&buffer) != part.hash.finalize() {
                return Err(bad("verification scratch checksum mismatch"));
            }
            let start = self.range.start + offset / W as u64;
            let end = self.range.start + part.end / W as u64;
            compare_sorted(self.reference, start..end, &mut buffer, record)?;
            offset = part.end;
        }
        if self.file.metadata()?.len() != offset {
            return Err(bad("unexpected verification scratch length"));
        }
        Ok(buffer)
    }
}

/// A predicate boundary can cut through either endpoint block. Validate
/// every complete block but expose just the selected rows to the caller.
fn visit(
    index: &DiskIndex,
    range: Range<u64>,
    mut consume: impl FnMut(&[Key]) -> io::Result<()>,
) -> io::Result<()> {
    if range.start > range.end || range.end > index.len() {
        return Err(disagree());
    }
    if range.is_empty() {
        return Ok(());
    }
    let blocks = (range.start / BLOCK_ROWS) as usize..range.end.div_ceil(BLOCK_ROWS) as usize;
    let mut skip = (range.start % BLOCK_ROWS) as usize;
    let mut left = range.end - range.start;
    index.visit_uncached(blocks, |rows| {
        let rows = rows.get(skip..).ok_or_else(disagree)?;
        let count = left.min(rows.len() as u64);
        skip = 0;
        left -= count;
        consume(&rows[..count as usize])
    })?;
    if left != 0 {
        return Err(disagree());
    }
    Ok(())
}

fn compare_sorted<const W: usize>(
    index: &DiskIndex,
    range: Range<u64>,
    buffer: &mut [u8],
    record: impl Fn(Key) -> io::Result<[u8; W]>,
) -> io::Result<()> {
    let (keys, extra) = buffer.as_chunks_mut::<W>();
    if !extra.is_empty() {
        return Err(bad("truncated scratch row"));
    }
    if !keys.is_sorted() {
        sort_run(keys);
    }
    let mut sorted = keys.iter();
    visit(index, range, |rows| {
        for &key in rows {
            if sorted.next() != Some(&record(key)?) {
                return Err(disagree());
            }
        }
        Ok(())
    })?;
    if sorted.next().is_some() {
        return Err(disagree());
    }
    Ok(())
}

struct Partition {
    written: u64,
    end: u64,
    pending: Vec<u8>,
    hash: Sha256,
}
impl Partition {
    fn new(start: u64, end: u64, capacity: usize) -> io::Result<Self> {
        let mut pending = Vec::new();
        pending
            .try_reserve_exact(capacity.min((end - start) as usize))
            .map_err(io::Error::other)?;
        Ok(Self {
            written: start,
            end,
            pending,
            hash: Sha256::new(),
        })
    }

    fn flush(&mut self, file: &File) -> io::Result<()> {
        let len = self.pending.len() as u64;
        if len > self.end - self.written {
            return Err(disagree());
        }
        file.write_all_at(&self.pending, self.written)?;
        self.hash.update(&self.pending);
        self.written += len;
        self.pending.clear();
        Ok(())
    }
}

fn disagree() -> io::Error {
    bad("permutation contents disagree")
}

fn encode<const W: usize, const N: usize>(row: [TermId; N]) -> io::Result<[u8; W]> {
    const { assert!(W == 4 * N || W == 8 * N) };
    let mut bytes = [0; W];
    for (dest, id) in bytes.chunks_exact_mut(W / N).zip(row) {
        if W == 4 * N {
            dest.copy_from_slice(&compact_id(id.0).ok_or_else(disagree)?.to_be_bytes());
        } else {
            dest.copy_from_slice(&id.0.to_be_bytes());
        }
    }
    Ok(bytes)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::disk_index::write_index;
    use std::io::ErrorKind;

    fn index(path: &Path, rows: &[Key], perm: Perm) -> DiskIndex {
        let mut keys = rows
            .iter()
            .map(|row| perm.order().map(|i| row[i]))
            .collect::<Vec<_>>();
        keys.sort_unstable();
        let mut bytes = Vec::new();
        write_index(&mut bytes, keys.into_iter()).unwrap();
        fs::write(path, bytes).unwrap();
        DiskIndex::open(path).unwrap()
    }

    fn rows() -> Vec<Key> {
        // Each subject crosses partition boundaries. The final block is short.
        (0..BLOCK_ROWS * 8 + 17)
            .map(|i| {
                [
                    TermId((1 << 60) | (1 << 28) | (i / 1100)),
                    TermId((1 << 60) | (i % 17)),
                    TermId((3 << 60) | (i * 2)),
                ]
            })
            .collect()
    }

    #[test]
    fn predicate_transposition_spills_only_oversize_runs_across_partial_blocks() {
        let root = std::env::temp_dir().join(format!("rdf-transpose-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let base = root.join("base");
        fs::create_dir(&base).unwrap();
        let file = private_file(&root, &base).unwrap();
        // At a budget of two triple blocks, exactly three pair blocks fit.
        // The two long groups both start and end inside a physical block.
        let mut rows = Vec::new();
        for (p, n) in [5, 768, 17, 769, 48u64].into_iter().enumerate() {
            for s in 0..n {
                rows.push([
                    TermId(s + 1),
                    TermId(2 * p as u64 + 1),
                    TermId(1 + (s * 31 + 17) % n),
                ]);
            }
        }
        for wide in [false, true] {
            if wide {
                rows[9][2] = TermId(u64::MAX);
            }
            let spo = index(&base.join("spo"), &rows, Perm::Spo);
            let pso = index(&base.join("pso"), &rows, Perm::Pso);
            let pos = index(&base.join("pos"), &rows, Perm::Pos);
            let runs = predicate_runs::Runs::read(&pso).unwrap().unwrap();
            for blocks in [1, 2, 3] {
                file.set_len(0).unwrap();
                let plan = Plan::reference(&file, &spo, blocks).unwrap();
                let compare = |candidate: &DiskIndex| {
                    if wide {
                        plan.transpose::<16>(&runs, &pso, candidate)
                    } else {
                        plan.transpose::<8>(&runs, &pso, candidate)
                    }
                };
                compare(&pos).unwrap();
                let spilled = if blocks <= 2 { 769 } else { 0 };
                assert_eq!(
                    file.metadata().unwrap().len(),
                    spilled * if wide { 16 } else { 8 }
                );
                // Relabel the 769-row run without changing any pairs,
                // boundaries or sort order. Exercise both spill and RAM.
                let mut shifted = rows.clone();
                for row in &mut shifted {
                    if row[1] == rows[810][1] {
                        row[1].0 -= 1;
                    }
                }
                let invalid = index(&base.join("shifted"), &shifted, Perm::Pos);
                assert_eq!(
                    compare(&invalid).unwrap_err().kind(),
                    ErrorKind::InvalidData
                );
                for i in [0, 10, 810] {
                    let mut changed = rows.clone();
                    changed[i][2].0 += 1234;
                    let invalid = index(&base.join("changed"), &changed, Perm::Pos);
                    assert_eq!(
                        compare(&invalid).unwrap_err().kind(),
                        ErrorKind::InvalidData
                    );
                }
            }
        }
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn compact_cursors_reject_projected_ids_with_hidden_high_bits() {
        let root = std::env::temp_dir().join(format!("rdf-cursor-width-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let rows: Vec<Key> = (1..=BLOCK_ROWS + 1)
            .map(|s| [TermId(s), TermId(2 + s % 2), TermId(3)])
            .collect();
        let mut wrong = rows.clone();
        wrong[0][2].0 |= 1 << 40;
        let spo = index(&root.join("spo"), &rows, Perm::Spo);
        let pso = index(&root.join("pso"), &rows, Perm::Pso);
        let bad_spo = index(&root.join("bad_spo"), &wrong, Perm::Spo);
        let bad_pso = index(&root.join("bad_pso"), &wrong, Perm::Pso);
        let runs = predicate_runs::Runs::read(&pso).unwrap().unwrap();
        let mut buffer = Vec::new();
        runs.compare::<8, 1>(&spo, &pso, &mut buffer).unwrap();
        assert_eq!(buffer.len(), 2 * BLOCK_ROWS as usize * 8);
        for (input, reference) in [(&bad_spo, &pso), (&spo, &bad_pso)] {
            let err = runs
                .compare::<8, 1>(input, reference, &mut buffer)
                .unwrap_err();
            assert_eq!(err.kind(), ErrorKind::InvalidData);
        }
        runs.compare::<16, 1>(&bad_spo, &bad_pso, &mut buffer)
            .unwrap();
        assert_eq!(buffer.len(), 2 * BLOCK_ROWS as usize * 16);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn exact_projection_checks_single_dense_and_sparse_predicates() {
        let root = std::env::temp_dir().join(format!("rdf-projected-runs-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        for predicates in [[3, 3], [u64::MAX - 1, u64::MAX], [3, 5]] {
            let mut rows: Vec<Key> = (0..BLOCK_ROWS * 2 + 1)
                .map(|i| {
                    [
                        TermId(i + 1),
                        TermId(predicates[(i % 2) as usize]),
                        TermId(7),
                    ]
                })
                .collect();
            let pso = index(&root.join("pso"), &rows, Perm::Pso);
            let runs = predicate_runs::Runs::read(&pso).unwrap().unwrap();
            let good = index(&root.join("good"), &rows, Perm::Spo);
            let mut buffer = Vec::new();
            runs.compare::<16, 1>(&good, &pso, &mut buffer).unwrap();
            assert_eq!(buffer.is_empty(), predicates[0] == predicates[1]);
            for p in [1, 4, 7] {
                rows[0][1] = TermId(p);
                let wrong = index(&root.join("wrong"), &rows, Perm::Spo);
                let err = runs
                    .compare::<16, 1>(&wrong, &pso, &mut buffer)
                    .unwrap_err();
                assert_eq!(err.kind(), ErrorKind::InvalidData);
            }
        }
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn filtered_predicates_connect_four_and_six_orders_or_fall_back_exactly() {
        let root = std::env::temp_dir().join(format!("rdf-verify-runs-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let base = root.join("base");
        fs::create_dir(&base).unwrap();
        let file = private_file(&root, &base).unwrap();
        let mut rows = rows();
        // 17 predicates in 9 blocks exceeds the cursor limit. Reducing to
        // three gives non-aligned run boundaries spanning several blocks.
        for grouped in [false, true] {
            if grouped {
                for (i, row) in rows.iter_mut().enumerate() {
                    row[1] = TermId((1 << 60) | (i % 3) as u64);
                }
                // An oversized endpoint in SPO selects full-width pairs
                // for both the transposition and the cursor comparisons.
                rows[0][2] = TermId(u64::MAX);
            }
            let indexes = Perm::ALL.map(|perm| index(&base.join(format!("{perm:?}")), &rows, perm));
            let [spo, _, pso, _, osp, _] = &indexes;
            assert_eq!(predicate_runs::Runs::read(pso).unwrap().is_some(), grouped);
            let all: Vec<_> = Perm::ALL.into_iter().zip(&indexes).skip(1).collect();
            let required: Vec<_> = all
                .iter()
                .copied()
                .filter(|(p, _)| !matches!(p, Perm::Sop | Perm::Ops))
                .collect();
            verify(&file, spo, &required).unwrap();
            verify(&file, spo, &all).unwrap();

            if grouped {
                // Shift every POS predicate by the same amount. The exact
                // (O,S) sequence and all run boundaries stay unchanged.
                let mut shifted = rows.clone();
                for row in &mut shifted {
                    row[1].0 += 10;
                }
                let pos = index(&base.join("shifted"), &shifted, Perm::Pos);
                let orders = [(Perm::Pso, pso), (Perm::Osp, osp), (Perm::Pos, &pos)];
                assert_eq!(
                    verify(&file, spo, &orders).unwrap_err().kind(),
                    ErrorKind::InvalidData
                );
            }

            // Each altered file has valid checksums, row count and order.
            // The predicate boundary also changes in the grouped case.
            let mut changed = rows.clone();
            if grouped {
                changed[1][1] = changed[0][1];
            } else {
                changed[1][2].0 += 1;
            }
            for perm in Perm::ALL {
                let wrong = index(&base.join("wrong"), &changed, perm);
                let reference = if perm == Perm::Spo { &wrong } else { spo };
                let other = all
                    .iter()
                    .map(|&(p, good)| (p, if p == perm { &wrong } else { good }))
                    .collect::<Vec<_>>();
                assert_eq!(
                    verify(&file, reference, &other).unwrap_err().kind(),
                    ErrorKind::InvalidData,
                    "{perm:?}"
                );
            }
        }
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn all_permutations_match_across_partitions_in_both_widths() {
        let root = std::env::temp_dir().join(format!("rdf-part-check-{}", std::process::id()));
        let base = root.join("base");
        fs::create_dir_all(&base).unwrap();
        let file = private_file(&root, &base).unwrap();
        for wide in [false, true] {
            let mut rows = rows();
            if wide {
                rows[0][2] = TermId(u64::MAX);
            }
            let spo = index(&base.join("spo"), &rows, Perm::Spo);
            let plan = Plan::reference(&file, &spo, 2).unwrap();
            assert_eq!(plan.compact, !wide);
            for perm in Perm::ALL {
                let other = index(&base.join("other"), &rows, perm);
                plan.compare(&other, perm).unwrap();
                assert_eq!(
                    file.metadata().unwrap().len(),
                    spo.len() * if wide { 24 } else { 12 }
                );
            }
            // Swap just one object for an absent term within the same range.
            // Counts and strict ordering remain valid after this change.
            rows[1][2].0 += 1;
            let other = index(&base.join("other"), &rows, Perm::Pos);
            let result = plan.compare(&other, Perm::Pos);
            assert_eq!(result.unwrap_err().kind(), ErrorKind::InvalidData);
        }
        fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn empty_and_extreme_keys_have_checked_partition_bounds() {
        let root = std::env::temp_dir().join(format!("rdf-part-limits-{}", std::process::id()));
        let base = root.join("base");
        fs::create_dir_all(&base).unwrap();
        let file = private_file(&root, &base).unwrap();
        let empty = index(&base.join("empty"), &[], Perm::Spo);
        let plan = Plan::reference(&file, &empty, 1).unwrap();
        plan.compare(&empty, Perm::Pos).unwrap();
        let orders = [Perm::Pso, Perm::Pos, Perm::Osp].map(|p| (p, &empty));
        verify(&file, &empty, &orders).unwrap();

        let keys = rows();
        let spo = index(&base.join("spo"), &keys, Perm::Spo);
        assert_eq!(
            plan.compare(&spo, Perm::Spo).unwrap_err().kind(),
            ErrorKind::InvalidData
        );
        let plan = Plan::reference(&file, &spo, 1).unwrap();
        for key in [
            [TermId(u64::MAX); 3],
            [TermId(1); 3],
            [TermId(1 << 63), TermId(1), TermId(1)],
        ] {
            let mut wrong = keys.clone();
            *wrong.last_mut().unwrap() = key;
            let other = index(&base.join("wrong"), &wrong, Perm::Pso);
            assert_eq!(
                plan.compare(&other, Perm::Pso).unwrap_err().kind(),
                ErrorKind::InvalidData
            );
        }
        // A high unsupported bit in a non-leading field cannot alias a compact key.
        let mut wrong = keys;
        wrong[1][2].0 |= 1 << 63;
        let other = index(&base.join("wrong"), &wrong, Perm::Pso);
        assert_eq!(
            plan.compare(&other, Perm::Pso).unwrap_err().kind(),
            ErrorKind::InvalidData
        );
        fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn scratch_faults_fail_without_touching_existing_files() {
        let root = std::env::temp_dir().join(format!("rdf-part-fault-{}", std::process::id()));
        let base = root.join("base");
        fs::create_dir_all(&base).unwrap();
        let marker = root.join(".triplelight-verify-marker");
        fs::write(&marker, b"existing").unwrap();
        std::os::unix::fs::symlink(&base, root.join("alias")).unwrap();
        assert_eq!(
            private_file(&root.join("alias"), &base).unwrap_err().kind(),
            ErrorKind::InvalidInput
        );
        let file = private_file(&root, &base).unwrap();
        let rows = rows();
        let spo = index(&base.join("spo"), &rows, Perm::Spo);
        let pos = index(&base.join("pos"), &rows, Perm::Pos);
        let plan = Plan::reference(&file, &spo, 1).unwrap();
        for fault in ["short", "changed", "extra"] {
            let parts = plan.partition(&pos, Perm::Pos, encode::<12, 3>).unwrap();
            let end = file.metadata().unwrap().len();
            let expected = match fault {
                "short" => {
                    file.set_len(end - 1).unwrap();
                    ErrorKind::UnexpectedEof
                }
                "changed" => {
                    file.write_all_at(&[0xff], 0).unwrap();
                    ErrorKind::InvalidData
                }
                _ => {
                    file.set_len(end + 1).unwrap();
                    ErrorKind::InvalidData
                }
            };
            assert_eq!(
                plan.compare_rows(parts, encode::<12, 3>)
                    .unwrap_err()
                    .kind(),
                expected
            );
        }
        // Simulate a failed write. The storage error must reach the caller.
        let readonly = File::open(&marker).unwrap();
        let mut part = Partition::new(0, 12, 12).unwrap();
        part.pending.extend_from_slice(&[0; 12]);
        assert!(part.flush(&readonly).is_err());
        assert_eq!(fs::read(marker).unwrap(), b"existing");
        assert_eq!(fs::read_dir(&root).unwrap().count(), 3);
        fs::remove_dir_all(root).unwrap();
    }
}
