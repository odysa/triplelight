//! Exact verification when a full SPO index does not fit its cache share.
//! External comparisons partition an order by SPO block boundaries, using
//! one bounded sort per partition. The scratch checksum detects damaged
//! work files. With few enough predicates, only SPO and OSP need an external
//! comparison. The remaining orders match their predicate runs directly.
//! Equality always requires an exact comparison of every sorted row.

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
    os::unix::fs::{FileExt, OpenOptionsExt},
    path::Path,
};

type Key = [TermId; 3];

fn bad(reason: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, reason)
}

// 4,194,304 triples per run: at most 48 MiB compact or 96 MiB full width.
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
    let runs = checked?.into_iter().flatten().next();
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
        // SPO == OSP connects both families. Filtering a fixed predicate
        // preserves (S,O) order in SPO and SOP, and (O,S) in OSP and OPS.
        let mut buffer = plan.compare(osp, Perm::Osp)?;
        runs.compare::<1, 2>(spo, pso, &mut buffer)?;
        runs.compare::<2, 1>(osp, pos, &mut buffer)?;
        if let Some(sop) = find(Perm::Sop) {
            runs.compare::<2, 1>(sop, pso, &mut buffer)?;
        }
        if let Some(ops) = find(Perm::Ops) {
            runs.compare::<1, 2>(ops, pos, &mut buffer)?;
        }
        return Ok(());
    }
    for &(perm, index) in orders {
        plan.compare(index, perm)?;
    }
    Ok(())
}

struct Plan<'a> {
    file: &'a File,
    spo: &'a DiskIndex,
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
            spo,
            blocks,
            bounds,
            compact: compact_id(used).is_some(),
        })
    }

    // Return the completed sort buffer for the subsequent predicate scans.
    fn compare(&self, index: &DiskIndex, perm: Perm) -> io::Result<Vec<u8>> {
        if self.compact {
            self.check::<12>(index, perm)
        } else {
            self.check::<24>(index, perm)
        }
    }

    fn check<const W: usize>(&self, index: &DiskIndex, perm: Perm) -> io::Result<Vec<u8>> {
        let partitions = self.partition::<W>(index, perm)?;
        self.compare_rows::<W>(partitions)
    }

    fn partition<const W: usize>(
        &self,
        index: &DiskIndex,
        perm: Perm,
    ) -> io::Result<Vec<Partition>> {
        if index.len() != self.spo.len() {
            return Err(disagree());
        }
        let bytes = self
            .spo
            .len()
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
        index.visit_uncached(0..index.block_count(), |rows| {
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
                part.pending.extend_from_slice(&encode::<W>(key)?);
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

    fn compare_rows<const W: usize>(&self, partitions: Vec<Partition>) -> io::Result<Vec<u8>> {
        let mut buffer = Vec::new();
        let mut offset = 0u64;
        for (number, part) in partitions.into_iter().enumerate() {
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
            offset = part.end;
            let (keys, extra) = buffer.as_chunks_mut::<W>();
            if !extra.is_empty() {
                return Err(bad("truncated scratch row"));
            }
            if !keys.is_sorted() {
                sort_run(keys);
            }
            let mut sorted = keys.iter();
            let start = number * self.blocks;
            self.spo.visit_uncached(
                start
                    ..start
                        .saturating_add(self.blocks)
                        .min(self.spo.block_count()),
                |rows| {
                    for &key in rows {
                        if sorted.next() != Some(&encode::<W>(key)?) {
                            return Err(disagree());
                        }
                    }
                    Ok(())
                },
            )?;
            if sorted.next().is_some() {
                return Err(disagree());
            }
        }
        if self.file.metadata()?.len() != offset {
            return Err(bad("unexpected verification scratch length"));
        }
        Ok(buffer)
    }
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

fn encode<const W: usize>(row: Key) -> io::Result<[u8; W]> {
    const { assert!(W == 12 || W == 24) };
    let mut bytes = [0; W];
    for (dest, id) in bytes.chunks_exact_mut(W / 3).zip(row) {
        if W == 12 {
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
                // Predicate cursors use exact full-width IDs regardless of
                // the narrower external representation supported by the base.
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
                if wide {
                    plan.check::<24>(&other, perm).unwrap();
                } else {
                    plan.check::<12>(&other, perm).unwrap();
                }
                assert_eq!(
                    file.metadata().unwrap().len(),
                    spo.len() * if wide { 24 } else { 12 }
                );
            }
            // Swap just one object for an absent term within the same range.
            // Counts and strict ordering remain valid after this change.
            rows[1][2].0 += 1;
            let other = index(&base.join("other"), &rows, Perm::Pos);
            let result = if wide {
                plan.check::<24>(&other, Perm::Pos)
            } else {
                plan.check::<12>(&other, Perm::Pos)
            };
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
        plan.check::<12>(&empty, Perm::Pos).unwrap();
        let orders = [Perm::Pso, Perm::Pos, Perm::Osp].map(|p| (p, &empty));
        verify(&file, &empty, &orders).unwrap();

        let keys = rows();
        let spo = index(&base.join("spo"), &keys, Perm::Spo);
        assert_eq!(
            plan.check::<12>(&spo, Perm::Spo).unwrap_err().kind(),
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
                plan.check::<12>(&other, Perm::Pso).unwrap_err().kind(),
                ErrorKind::InvalidData
            );
        }
        // A high unsupported bit in a non-leading field cannot alias a compact key.
        let mut wrong = keys;
        wrong[1][2].0 |= 1 << 63;
        let other = index(&base.join("wrong"), &wrong, Perm::Pso);
        assert_eq!(
            plan.check::<12>(&other, Perm::Pso).unwrap_err().kind(),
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
            let parts = plan.partition::<12>(&pos, Perm::Pos).unwrap();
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
            assert_eq!(plan.compare_rows::<12>(parts).unwrap_err().kind(), expected);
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
