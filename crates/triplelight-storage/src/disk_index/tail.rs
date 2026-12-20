//! Two-key prefix traversal on a retained disk permutation. A cursor pins
//! one decoded block while the callback runs, even for nested index reads.

use super::{Cursor, LINEAR_STEP, find_row_from, row_lt};
use crate::Probe;
use crate::model::TermId;
use std::io;

impl Probe for Cursor<'_, 3> {
    fn count(&mut self, prefix: &[TermId]) -> io::Result<u64> {
        Cursor::count(self, prefix)
    }
    fn seek(&mut self, prefix: &[TermId], target: TermId) -> io::Result<Option<TermId>> {
        self.seek_value(prefix, target)
    }

    /// Locate the prefix once per block. The cursor pins the decoded block,
    /// so a callback can freely reenter the index through another cursor.
    fn visit(&mut self, prefix: &[TermId; 2], emit: &mut dyn FnMut(TermId)) -> io::Result<()> {
        self.walk_tail(prefix, None, |id| {
            emit(id);
            true
        })
        .map(|_| ())
    }

    /// Use the next unmatched candidate as the lower bound in the block
    /// directory. Merge inside each decoded block without copying its rows.
    fn intersect_tail(
        &mut self,
        prefix: &[TermId; 2],
        mut keys: &[TermId],
        emit: &mut dyn FnMut(TermId),
    ) -> io::Result<bool> {
        while let Some(&key) = keys.first() {
            let low = [prefix[0], prefix[1], key];
            let more = self.read_from(&low, |rows, mut at| {
                while let Some(row) = rows.get(at) {
                    if row[..2] != *prefix {
                        return (false, at);
                    }
                    let y = row[2];
                    if keys[0] < y {
                        keys = &keys[keys.partition_point(|&x| x < y)..];
                        if keys.is_empty() {
                            return (false, at);
                        }
                    }
                    if keys[0] == y {
                        emit(y);
                        keys = &keys[1..];
                        if keys.is_empty() {
                            return (false, at + 1);
                        }
                        at += 1;
                    } else if keys.len() >= LINEAR_STEP {
                        let target = [prefix[0], prefix[1], keys[0]];
                        if row_lt(rows.last().unwrap(), &target) {
                            return (true, rows.len());
                        }
                        at = find_row_from(rows, at + 1, |r| row_lt(r, &target));
                    } else {
                        at += 1;
                    }
                }
                (true, at)
            })?;
            if more != Some(true) {
                break;
            }
        }
        Ok(true)
    }

    fn collect_tail(
        &mut self,
        prefix: &[TermId; 2],
        limit: usize,
        out: &mut Vec<TermId>,
    ) -> io::Result<bool> {
        out.clear();
        let fits = self.walk_tail(prefix, Some(limit), |id| {
            if out.len() == limit {
                return false;
            }
            out.push(id);
            true
        })?;
        if !fits {
            out.clear();
        }
        Ok(fits)
    }
}

impl Cursor<'_, 3> {
    fn walk_tail(
        &mut self,
        prefix: &[TermId; 2],
        mut limit: Option<usize>,
        mut emit: impl FnMut(TermId) -> bool,
    ) -> io::Result<bool> {
        let mut low = [prefix[0], prefix[1], TermId(0)];
        loop {
            let Some(start) = self.read_from(&low, |_, at| (at, at))? else {
                return Ok(true);
            };
            let (_, rows) = self.hint.rows.as_ref().expect("a cursor retains its block");
            if let Some(cap) = limit.take()
                && rows.last().unwrap()[..2] == *prefix
                && self.exceeds(prefix, start, cap)
            {
                return Ok(false);
            }
            for row in &rows[start..] {
                if row[..2] != *prefix {
                    return Ok(true);
                }
                if !emit(row[2]) {
                    return Ok(false);
                }
                self.hint.offset += 1;
            }
            let Some(next) = rows.last().unwrap()[2].0.checked_add(1) else {
                return Ok(true);
            };
            low[2] = TermId(next);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::disk_index::{DiskIndex, write_index};

    #[test]
    fn cursor_intersects_sparse_and_dense_candidates_across_blocks() {
        let path = std::env::temp_dir().join(format!("rdf-index-intersect-{}", std::process::id()));
        let mut rows = Vec::new();
        for (key, degree) in [(1, 255), (2, 12_000), (4, 3), (5, 1)] {
            rows.extend((1..=degree).map(|n| [TermId(1), TermId(key), TermId(3 * n)]));
        }
        rows.push([TermId(1), TermId(5), TermId(u64::MAX)]);
        rows.push([TermId(2), TermId(2), TermId(9)]);
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.iter().copied()).unwrap();
        std::fs::write(&path, bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        let mut outer = index.cursor();
        let mut inner = index.cursor();
        for s in [2, 0, 4, 2, 1, 3, 5, 6] {
            let prefix = [TermId(1), TermId(s)];
            for (step, len) in [
                (1, 0),
                (1, 16),
                (1, 4096),
                (3, 4096),
                (11, 3200),
                (1093, 32),
                (13001, 3),
            ] {
                let mut keys: Vec<_> = (0..len).map(|x| TermId(step * x)).collect();
                if len != 0 {
                    keys.push(TermId(u64::MAX));
                }
                let want: Vec<_> = rows
                    .iter()
                    .filter(|r| r[..2] == prefix && keys.binary_search(&r[2]).is_ok())
                    .map(|r| r[2])
                    .collect();
                let mut got = Vec::new();
                outer
                    .intersect_tail(&prefix, &keys, &mut |id| {
                        assert_eq!(inner.seek_value(&prefix, id).unwrap(), Some(id));
                        got.push(id);
                    })
                    .unwrap();
                assert_eq!(got, want, "{s} {step} {len}");
                assert_eq!(
                    outer.seek_value(&prefix, TermId(0)).unwrap(),
                    rows.iter().find(|r| r[..2] == prefix).map(|r| r[2])
                );
            }
        }
        std::fs::remove_file(path).unwrap();
    }
    #[test]
    fn cursor_visits_complete_prefixes_across_blocks_and_nested_reads() {
        let path = std::env::temp_dir().join(format!("rdf-index-visit-{}", std::process::id()));
        let mut rows = vec![[TermId(1), TermId(1), TermId(1)]];
        rows.extend((1..=1023).map(|n| [TermId(1), TermId(2), TermId(n)]));
        rows.push([TermId(1), TermId(3), TermId(u64::MAX)]);
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.clone().into_iter()).unwrap();
        std::fs::write(&path, bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        let mut outer = index.cursor();
        let mut inner = index.cursor();
        for s in [2, 3, 1, 0, 4, 2, 2] {
            let prefix = [TermId(1), TermId(s)];
            let mut got = Vec::new();
            outer
                .visit(&prefix, &mut |id| {
                    assert_eq!(inner.count(&[prefix[0], prefix[1], id]).unwrap(), 1);
                    got.push(id);
                })
                .unwrap();
            assert_eq!(
                got,
                rows.iter()
                    .filter(|r| r[..2] == prefix)
                    .map(|r| r[2])
                    .collect::<Vec<_>>()
            );
        }
        let mut values = vec![TermId(99)];
        for s in [2, 1, 2, 0, 3, 4] {
            let prefix = [TermId(1), TermId(s)];
            let expected: Vec<_> = rows
                .iter()
                .filter(|r| r[..2] == prefix)
                .map(|r| r[2])
                .collect();
            for limit in [0, 1, 8, 255, 256, 300, 512, 1022, 1023, 1024, usize::MAX] {
                let fits = outer.collect_tail(&prefix, limit, &mut values).unwrap();
                assert_eq!(fits, expected.len() <= limit);
                assert_eq!(values.as_slice(), if fits { &expected[..] } else { &[] });
            }
        }
        std::fs::remove_file(path).unwrap();
    }
}
