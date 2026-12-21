//! Optional query-resident PS owner map for a tiled sweep. Within
//! each P, the i-th source symbol s_i is strictly increasing. Therefore
//! its slack s_i-i is monotone over a universe of size S-g+1.
use super::{Sweep, Work};
use std::{mem::size_of, sync::OnceLock};

struct Run {
    first: usize,
    end: usize,
    next: usize,
    bytes: usize,
    low: usize,
    high: std::ops::Range<usize>,
}

pub(super) struct Owners {
    runs: Vec<Run>,
    values: Vec<u8>,
    ends: Vec<u32>,
}

fn shape(s: usize, g: usize, compact: bool) -> (usize, usize) {
    if !compact {
        return (4, 0);
    }
    if g == s {
        return (0, 0);
    }
    let gap = (s - g) as u64;
    [1usize, 2, 4]
        .into_iter()
        .map(|b| (b, (gap >> (b * 8)) as usize))
        .min_by_key(|&(b, h)| b * g + 4 * h)
        .unwrap()
}

impl Owners {
    pub(super) fn configured(index: &Sweep<'_>, capacity: usize, w: &mut Work) -> Option<Self> {
        static MODE: OnceLock<Option<bool>> = OnceLock::new();
        let mode = *MODE.get_or_init(|| match std::env::var("TL_SUCCINCT_OWNERS").as_deref() {
            Ok("rows") => Some(false),
            Ok("gaps") => Some(true),
            _ => None,
        });
        mode.and_then(|compact| Self::prepare(index, capacity, compact, w))
    }

    fn prepare(index: &Sweep<'_>, capacity: usize, compact: bool, w: &mut Work) -> Option<Self> {
        let m = index.index.subjects.len();
        let s = index.index.domain[0].len();
        let predicates = index.index.domain[1].len();
        if predicates > 256 || usize::BITS < 64 {
            return None;
        }
        let allowance = (4 * index.budget).checked_sub(size_of::<Run>() * predicates)?;
        if 2 * m > allowance {
            return None;
        }
        let mut runs = Vec::with_capacity(predicates);
        let mut low = 0;
        let mut high = 0;
        for p in 0..predicates {
            let rows = index.index.p_rows(p, w);
            let (bytes, marks) = shape(s, rows.len(), compact);
            runs.push(Run {
                first: rows.start,
                end: rows.end,
                next: 0,
                bytes,
                low,
                high: high..high + marks,
            });
            low += bytes * rows.len();
            high += marks;
        }
        w.buffered += predicates as u64;
        if low + 4 * high + (8 * capacity).max(m) > allowance {
            return None;
        }
        let labels = index.index.predicates.labels8(m, w);
        let mut values = vec![0u8; low];
        let mut ends = vec![0u32; high];
        w.buffered += high as u64;
        w.sorted += m as u64;
        let mut subject = 0;
        index.index.subjects.runs(0..m, w, |span, w| {
            for &label in &labels[span] {
                let run = &mut runs[label as usize];
                let rank = run.next;
                run.next += 1;
                if run.bytes == 0 {
                    continue;
                }
                let delta = subject - rank;
                let start = run.low + rank * run.bytes;
                values[start..start + run.bytes].copy_from_slice(&delta.to_le_bytes()[..run.bytes]);
                let bucket = delta >> (8 * run.bytes);
                if bucket < run.high.len() {
                    ends[run.high.start + bucket] += 1;
                }
                w.buffered += 1;
            }
            subject += 1;
            true
        });
        for run in &runs {
            debug_assert_eq!(run.next, run.end - run.first);
            let mut total = 0;
            for item in &mut ends[run.high.clone()] {
                total += *item;
                *item = total;
            }
        }
        Some(Self { runs, values, ends })
    }

    /// Only increasing PS ordinals enter one cursor. The P number
    /// and high-bucket pointer both advance monotonically within it.
    pub(super) fn walk(&self, mut p: usize) -> impl FnMut(usize) -> (usize, usize) + '_ {
        let mut bucket = 0;
        move |group| {
            while group >= self.runs[p].end {
                p += 1;
                bucket = 0;
            }
            let run = &self.runs[p];
            let rank = group - run.first;
            if run.bytes == 0 {
                return (p, rank);
            }
            let marks = &self.ends[run.high.clone()];
            while bucket < marks.len() && marks[bucket] as usize <= rank {
                bucket += 1;
            }
            let start = run.low + rank * run.bytes;
            let bytes = &self.values[start..start + run.bytes];
            let low = match run.bytes {
                1 => bytes[0] as usize,
                2 => u16::from_le_bytes(bytes.try_into().unwrap()) as usize,
                4 => u32::from_le_bytes(bytes.try_into().unwrap()) as usize,
                _ => unreachable!(),
            };
            (p, rank + (bucket << (8 * run.bytes)) + low)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::super::super::{Relation, SLOTS};
    use super::*;

    #[test]
    fn select_bytes_by_full_incremental_cost() {
        assert_eq!(shape(131073, 131073, true), (0, 0));
        assert_eq!(shape(131073, 4097, true), (1, 496));
        assert_eq!(shape(131073, 100, true), (2, 1));
        assert_eq!(shape(131073, 1, true), (4, 0));
        assert_eq!(shape(131073, 131073, false), (4, 0));
    }

    #[test]
    fn slack_after_rank_handles_holes_empty_buckets_and_all_widths() {
        let mut source = vec![];
        let mut expected = [vec![], vec![], vec![], vec![]];
        for s in 0..131073usize {
            for (p, stride) in [1, 32, 1311, 150000].into_iter().enumerate() {
                if s % stride == 0 {
                    source.push([s as u64, p as u64, 0]);
                    expected[p].push(s);
                }
            }
        }
        let index = Relation::construct(&source, 0);
        let sweep = index.sweep(SLOTS).unwrap();
        for compact in [false, true] {
            let owners = Owners::prepare(&sweep, 256, compact, &mut Work::default()).unwrap();
            for stride in [1, 3, 97, 2111] {
                for first in 0..4 {
                    let mut cursor = owners.walk(first);
                    let mut group = owners.runs[first].first;
                    for (p, list) in expected.iter().enumerate().skip(first) {
                        for (i, &s) in list.iter().enumerate().step_by(stride) {
                            assert_eq!(cursor(group + i), (p, s));
                        }
                        group += list.len();
                    }
                }
            }
        }
        let capped = index.sweep(8).unwrap();
        assert!(Owners::prepare(&capped, 4, true, &mut Work::default()).is_none());
    }
}
