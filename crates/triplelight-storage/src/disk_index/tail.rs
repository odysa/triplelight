//! Two-key prefix traversal on a retained disk permutation. A cursor pins
//! one decoded block while the callback runs, even for nested index reads.

use super::{Cursor, Hint, LINEAR_STEP, find_row_from, row_lt};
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

    fn next_in_frame(&mut self, prefix: &[TermId; 2], last: TermId) -> Option<Option<TermId>> {
        self.hint.next_in_frame(prefix, last)
    }

    fn in_frame(&self, prefix: &[TermId; 2], key: TermId) -> Option<bool> {
        self.hint.in_frame(prefix, key)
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

impl Hint<3> {
    pub(super) fn at_fence(&self) -> Option<usize> {
        let (block, rows) = self.rows.as_ref()?;
        (self.offset + 1 == rows.len()).then_some(*block)
    }

    pub(super) fn next_in_frame(
        &mut self,
        prefix: &[TermId; 2],
        last: TermId,
    ) -> Option<Option<TermId>> {
        let (_, rows) = self.rows.as_ref()?;
        let at = self.offset;
        if rows.get(at)? != &[prefix[0], prefix[1], last] {
            return None;
        }
        let row = rows.get(at + 1)?;
        self.offset = at + 1;
        Some((row[..2] == *prefix).then_some(row[2]))
    }

    pub(super) fn in_frame(&self, prefix: &[TermId; 2], key: TermId) -> Option<bool> {
        let (_, rows) = self.rows.as_ref()?;
        let target = [prefix[0], prefix[1], key];
        if target < *rows.first()? || target > *rows.last()? {
            return None;
        }
        Some(rows.binary_search(&target).is_ok())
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
    fn resident_advances_and_membership_respect_frame_fences_and_stale_offsets() {
        let path = std::env::temp_dir().join(format!("rdf-index-resident-{}", std::process::id()));
        let mut rows = Vec::new();
        for key in 1..=4 {
            rows.extend((1..=391).map(|i| [TermId(5), TermId(key), TermId(3 * i)]));
        }
        rows.push([TermId(6), TermId(4), TermId(u64::MAX)]);
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.iter().copied()).unwrap();
        std::fs::write(&path, bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        let mut cursor = index.cursor();
        for key in [3, 1, 4, 2] {
            let prefix = [TermId(5), TermId(key)];
            let mut current = cursor.seek(&prefix, TermId(0)).unwrap().unwrap();
            for i in 1..=391 {
                assert_eq!(current, TermId(3 * i));
                assert_eq!(cursor.in_frame(&prefix, current), Some(true));
                assert_eq!(cursor.next_in_frame(&prefix, TermId(3 * i - 1)), None);
                assert_eq!(
                    cursor.next_in_frame(&[TermId(6), TermId(key)], current),
                    None
                );
                if let Some(found) = cursor.in_frame(&prefix, TermId(3 * i - 1)) {
                    assert!(!found);
                }
                let step = cursor.next_in_frame(&prefix, current);
                if ((key - 1) * 391 + i) % 256 == 0 {
                    assert_eq!(step, None);
                } else if i == 391 {
                    assert_eq!(step, Some(None));
                } else {
                    assert_eq!(step, Some(Some(TermId(3 * (i + 1)))));
                }
                let y =
                    step.unwrap_or_else(|| cursor.seek(&prefix, TermId(current.0 + 1)).unwrap());
                if let Some(value) = y {
                    current = value;
                } else {
                    assert_eq!(i, 391);
                }
            }
        }
        assert_eq!(cursor.count(&[TermId(6)]).unwrap(), 1);
        let prefix = [TermId(6), TermId(4)];
        assert_eq!(
            cursor.seek(&prefix, TermId(0)).unwrap(),
            Some(TermId(u64::MAX))
        );
        assert_eq!(cursor.next_in_frame(&prefix, TermId(u64::MAX)), None);
        assert_eq!(cursor.in_frame(&prefix, TermId(u64::MAX)), Some(true));
        std::fs::remove_file(path).unwrap();
    }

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
