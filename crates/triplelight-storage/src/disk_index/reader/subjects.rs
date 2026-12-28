//! Prune the interior gaps of one sorted PSO merge morsel using only the
//! resident directory. The decision itself reads no payload.
use super::super::{BLOCK_ROWS, DiskIndex, TermId, push_slice};
use crate::model::TripleBatch;
use triplelight_core::storage::SubjectScan;

// A 512-byte mask admits spans through 4,096 logical blocks.
const MASK_WORDS: usize = 64;

fn pair(row: &[TermId; 3]) -> [TermId; 2] {
    [row[0], row[1]]
}

impl DiskIndex<3> {
    pub(crate) fn scan_subject_candidates(
        &self,
        predicate: TermId,
        subjects: &mut dyn Iterator<Item = TermId>,
    ) -> Option<SubjectScan<'_>> {
        let lo = subjects.next()?;
        if predicate.0 == 0 || lo.0 == 0 {
            return None;
        }
        let first = self.last_keys.partition_point(|r| pair(r) < [predicate, lo]);
        let fences = &self.last_keys[first..];
        let mut mask = [0u64; MASK_WORDS];
        let mut at = 0;
        let mut hits = 0;
        let mut hi = TermId(0);
        for subject in std::iter::once(lo).chain(subjects) {
            if subject < hi {
                return None;
            }
            if subject == hi {
                continue;
            }
            hi = subject;
            let key = [predicate, subject];
            // Projected fences bound both ends inclusively. An equal fence
            // proves this block has a hit but the next one may continue the
            // same subject with more objects. A greater fence can also own
            // the next candidate, so leave the cursor there.
            while let Some(row) = fences.get(at) {
                if at == MASK_WORDS * 64 {
                    return None;
                }
                let upper = pair(row);
                if upper >= key {
                    mask[at / 64] |= 1 << (at % 64);
                    if upper > key {
                        break;
                    }
                    hits += 1;
                }
                at += 1;
            }
        }
        let considered = (at + 1).min(fences.len());
        let selected: usize = mask[..considered.div_ceil(64)]
            .iter()
            .map(|w| w.count_ones() as usize)
            .sum();
        // Only charge blocks in the positioned merge span.
        if considered < 4 || selected * 2 > considered {
            return None;
        }

        let mut live = (0..considered).filter(move |&i| mask[i / 64] & (1 << (i % 64)) != 0);
        let mut remaining = selected;
        let batches = std::iter::from_fn(move || {
            while remaining != 0 {
                let count = remaining.min(4096 / BLOCK_ROWS as usize);
                let mut batch = TripleBatch::default();
                for col in &mut batch.cols {
                    col.reserve(count * BLOCK_ROWS as usize);
                }
                for i in live.by_ref().take(count) {
                    let rows = match self.block((first + i) as u64) {
                        Ok(rows) => rows,
                        Err(error) => {
                            remaining = 0;
                            return Some(Err(error));
                        }
                    };
                    // Only endpoint blocks can cross the span's bounds.
                    // Exclude adjacent predicates before the subject merge.
                    let start = if i == 0 {
                        rows.partition_point(|r| pair(r) < [predicate, lo])
                    } else {
                        0
                    };
                    let end = if i + 1 == considered {
                        rows.partition_point(|r| pair(r) <= [predicate, hi])
                    } else {
                        rows.len()
                    };
                    push_slice(&mut batch.cols, &rows[start..end]);
                }
                remaining -= count;
                if !batch.is_empty() {
                    return Some(Ok(batch));
                }
            }
            None
        });
        Some(SubjectScan {
            considered: considered as u64,
            selected: selected as u64,
            fence_hits: hits,
            batches: Box::new(batches),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::disk_index::write_index;
    use std::fs;

    #[test]
    fn skips_bad_gap_but_terminates_on_a_late_selected_error() {
        let path = std::env::temp_dir().join(format!("rdf-subject-scan-{}", std::process::id()));
        let rows = (0..96 * BLOCK_ROWS as usize).map(|i| [7, i as u64 + 1, 2].map(TermId));
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows).unwrap();
        fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        let offsets = [37, 84].map(|i| index.blocks[i].offset as usize);
        drop(index);

        for (at, skipped) in offsets.into_iter().zip([true, false]) {
            let mut damaged = bytes.clone();
            damaged[at] ^= 1;
            fs::write(&path, damaged).unwrap();
            let index = DiskIndex::<3>::open(&path).unwrap();
            // The first subject in every fourth block, across two mask words.
            let mut keys = (0..96).step_by(4).map(|i| TermId(i * BLOCK_ROWS + 1));
            let mut scan = index.scan_subject_candidates(TermId(7), &mut keys).unwrap();
            assert_eq!(
                (scan.considered, scan.selected, scan.fence_hits),
                (93, 24, 0)
            );
            assert_eq!(scan.batches.next().unwrap().unwrap().len(), 4096);
            let second = scan.batches.next().unwrap();
            if skipped {
                let last = TermId(92 * BLOCK_ROWS + 1);
                assert_eq!(second.unwrap().cols[1].last(), Some(&last));
                assert!(index.block(37).is_err());
            } else {
                assert_eq!(second.unwrap_err().kind(), std::io::ErrorKind::InvalidData);
            }
            assert!(scan.batches.next().is_none());
        }
        fs::remove_file(path).unwrap();
    }

    #[test]
    fn continuation_after_a_full_batch_can_clip_to_empty() {
        let path = std::env::temp_dir().join(format!("rdf-clip-{}", std::process::id()));
        let rows = (0..34 * BLOCK_ROWS as usize).map(|i| [7, i as u64 + 1, 2].map(TermId));
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows).unwrap();
        fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        let [gap, continuation] = [31, 33].map(|i| index.blocks[i].offset as usize);
        drop(index);

        // The last candidate is exactly the fence of block 32. Block 33
        // might continue it. Its range is empty only after decoding.
        for damage in [None, Some(gap), Some(continuation)] {
            let mut image = bytes.clone();
            if let Some(at) = damage {
                image[at] ^= 1;
            }
            fs::write(&path, image).unwrap();
            let index = DiskIndex::<3>::open(&path).unwrap();
            let mut keys = (0..15)
                .map(|i| TermId(2 * BLOCK_ROWS * i + 1))
                .chain([TermId(33 * BLOCK_ROWS)]);
            let mut scan = index.scan_subject_candidates(TermId(7), &mut keys).unwrap();
            assert_eq!(
                (scan.considered, scan.selected, scan.fence_hits),
                (34, 17, 1)
            );
            let first = scan.batches.next().unwrap().unwrap();
            assert_eq!(first.len(), 4096);
            assert_eq!(first.cols[1].last(), Some(&TermId(33 * BLOCK_ROWS)));
            if damage == Some(continuation) {
                let error = scan.batches.next().unwrap().unwrap_err();
                assert_eq!(error.kind(), std::io::ErrorKind::InvalidData);
            }
            for _ in 0..2 {
                assert!(scan.batches.next().is_none());
            }
        }
        fs::remove_file(path).unwrap();
    }
}
