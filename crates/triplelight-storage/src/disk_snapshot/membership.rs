//! Accelerate repeated full-key probes of the immutable SPO order during verification.
//! The directory borrows its budget from unused SPO block slots and lives for just one pass.
use crate::disk_index::{BLOCK_ROWS, DiskIndex};
use crate::model::TermId;
use std::io;
use std::sync::{Arc, MutexGuard};

pub(super) struct Membership<'a> {
    index: &'a DiskIndex,
    runs: Option<SubjectRuns<'a>>,
}

impl<'a> Membership<'a> {
    pub(super) fn new(index: &'a DiskIndex) -> io::Result<Self> {
        Ok(Self {
            index,
            runs: SubjectRuns::build(index, index.spare_cache_bytes())?,
        })
    }

    pub(super) fn contains(&self, key: &[TermId; 3]) -> io::Result<bool> {
        match &self.runs {
            Some(runs) => Ok(runs.contains(key)),
            None => self.index.contains(key),
        }
    }
}

type Block = Arc<Vec<[TermId; 3]>>;

/// Exact SPO membership for the verification pass. Pin the cached blocks and
/// index their subject runs only when both fit in this index's cache share.
/// A hole has equal consecutive offsets. No triples are copied or summarized.
struct SubjectRuns<'a> {
    first: u64,
    starts: Vec<u32>,
    blocks: Vec<Block>,
    _pin: MutexGuard<'a, ()>,
}

impl<'a> SubjectRuns<'a> {
    fn build(index: &'a DiskIndex, spare: u64) -> io::Result<Option<Self>> {
        if spare == 0 || index.is_empty() || index.len() > u64::from(u32::MAX) {
            return Ok(None);
        }
        let Some(pin) = index.try_pin_cache() else {
            return Ok(None);
        };
        let first = index.get(0)?[0].0;
        let width = index.get(index.len() - 1)?[0].0 - first;
        // At most one offset per row, plus a sentinel for the final run.
        if width >= index.len() {
            return Ok(None);
        }
        let bytes = (width + 2) * size_of::<u32>() as u64
            + index.block_count() as u64 * size_of::<Block>() as u64;
        if bytes > spare {
            return Ok(None);
        }
        let Ok(offsets) = usize::try_from(width + 2) else {
            return Ok(None);
        };
        let mut starts = Vec::new();
        let mut blocks = Vec::new();
        if starts.try_reserve_exact(offsets).is_err()
            || blocks.try_reserve_exact(index.block_count()).is_err()
        {
            return Ok(None);
        }
        for i in 0..index.block_count() {
            let rows = index.block(i as u64)?;
            for (j, row) in rows.iter().enumerate() {
                let subject = (row[0].0 - first) as usize;
                if subject >= starts.len() {
                    starts.resize(subject + 1, (i * BLOCK_ROWS as usize + j) as u32);
                }
            }
            blocks.push(rows);
        }
        starts.push(index.len() as u32);
        Ok(Some(Self {
            first,
            starts,
            blocks,
            _pin: pin,
        }))
    }

    fn contains(&self, key: &[TermId; 3]) -> bool {
        let Some(id) = key[0].0.checked_sub(self.first) else {
            return false;
        };
        if id >= (self.starts.len() - 1) as u64 {
            return false;
        }
        let (mut lo, mut hi) = (
            self.starts[id as usize] as usize,
            self.starts[id as usize + 1] as usize,
        );
        while lo < hi {
            let mid = lo + (hi - lo) / 2;
            let row = &self.blocks[mid / BLOCK_ROWS as usize][mid % BLOCK_ROWS as usize];
            match row[1].cmp(&key[1]).then(row[2].cmp(&key[2])) {
                std::cmp::Ordering::Equal => return true,
                std::cmp::Ordering::Less => lo = mid + 1,
                std::cmp::Ordering::Greater => hi = mid,
            }
        }
        false
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::disk_index::write_index;

    #[test]
    fn subject_membership_matches_rows_across_blocks_gaps_and_budget_fallback() {
        let path = std::env::temp_dir().join(format!("rdf-membership-{}", std::process::id()));
        let first = u64::MAX - 5;
        let mut rows = vec![[TermId(first), TermId(2), TermId(1)]];
        // One subject spans many blocks and the interval includes absent subjects.
        for i in 1..=BLOCK_ROWS * 16 {
            rows.push([TermId(first + 2), TermId(1 + i / 300), TermId(i)]);
        }
        rows.push([TermId(u64::MAX), TermId(2), TermId(1)]);
        let make_index = |rows: &[[TermId; 3]]| {
            let mut bytes = vec![];
            write_index(&mut bytes, rows.iter().copied()).unwrap();
            std::fs::write(&path, bytes).unwrap();
            DiskIndex::<3>::open(&path).unwrap()
        };
        let index = make_index(&rows);
        // Six possible subjects, the sentinel, and one handle per block.
        let bytes = (7 * size_of::<u32>() + index.block_count() * size_of::<Block>()) as u64;
        for (budget, dense) in [(bytes, true), (bytes - 1, false), (0, false)] {
            let lookup = Membership {
                index: &index,
                runs: SubjectRuns::build(&index, budget).unwrap(),
            };
            assert_eq!(lookup.runs.is_some(), dense);
            for row in &rows {
                assert!(lookup.contains(row).unwrap());
                let wrong = [row[0], row[1], TermId(row[2].0 + 1)];
                assert_eq!(
                    lookup.contains(&wrong).unwrap(),
                    rows.binary_search(&wrong).is_ok()
                );
            }
            for id in [
                0,
                first - 1,
                first,
                first + 1,
                first + 2,
                first + 3,
                first + 4,
                u64::MAX,
            ] {
                let key = [TermId(id), TermId(2), TermId(1)];
                assert_eq!(
                    lookup.contains(&key).unwrap(),
                    rows.binary_search(&key).is_ok()
                );
            }
        }
        drop(index);
        // A very wide interval cannot be used as an allocation size.
        rows[0][0] = TermId(1);
        let sparse = make_index(&rows);
        let lookup = Membership::new(&sparse).unwrap();
        assert!(lookup.runs.is_none());
        assert!(lookup.contains(rows.last().unwrap()).unwrap());
        drop(lookup);
        drop(sparse);
        let empty = make_index(&[]);
        assert!(!Membership::new(&empty).unwrap().contains(&rows[0]).unwrap());
        std::fs::remove_file(path).unwrap();
    }

    #[test]
    fn concurrent_verification_shares_one_spo_budget() {
        let path = std::env::temp_dir().join(format!("rdf-membership-pin-{}", std::process::id()));
        let row = [TermId(1), TermId(2), TermId(3)];
        let mut bytes = vec![];
        write_index(&mut bytes, std::iter::once(row)).unwrap();
        std::fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();

        let first = Membership::new(&index).unwrap();
        assert!(first.runs.is_some());
        let cached = index.block(0).unwrap();
        std::thread::scope(|scope| {
            scope.spawn(|| {
                index.validate().unwrap();
                assert!(Arc::ptr_eq(&cached, &index.block(0).unwrap()));
                let second = Membership::new(&index).unwrap();
                assert!(second.runs.is_none());
                assert!(second.contains(&row).unwrap());
                std::fs::write(&path, []).unwrap();
                assert_eq!(
                    index.validate().unwrap_err().kind(),
                    io::ErrorKind::UnexpectedEof
                );
            });
        });
        std::fs::write(&path, bytes).unwrap();
        drop(first);
        assert!(Membership::new(&index).unwrap().runs.is_some());
        std::fs::remove_file(path).unwrap();
    }

    #[test]
    fn a_failed_block_read_cannot_publish_a_partial_directory() {
        let path =
            std::env::temp_dir().join(format!("rdf-membership-short-{}", std::process::id()));
        let rows =
            (0..3 * BLOCK_ROWS as usize).map(|i| [TermId(i as u64 + 1), TermId(1), TermId(2)]);
        let mut bytes = vec![];
        write_index(&mut bytes, rows).unwrap();
        std::fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        // Let both bounds be read from the cache, then fail in the interior.
        index.block(0).unwrap();
        index.block(2).unwrap();
        std::fs::write(&path, []).unwrap();
        let result = SubjectRuns::build(&index, u64::MAX);
        assert!(matches!(result, Err(e) if e.kind() == io::ErrorKind::UnexpectedEof));
        std::fs::write(&path, bytes).unwrap();
        assert!(Membership::new(&index).unwrap().runs.is_some());
        std::fs::remove_file(path).unwrap();
    }
}
