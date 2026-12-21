//! Ordered runs on a single temporary file. Each reader gets its own
//! bounded positional cursor, regardless of the number of runs in flight.
use super::bad;
use std::{
    cmp::Reverse,
    collections::BinaryHeap,
    fs::File,
    io::{self, Read},
    ops::Range,
    os::unix::fs::FileExt,
};

/// Minimum number of nondecreasing streams of whole runs, allowing equal
/// boundary keys. Sort ties by end so point runs precede intervals starting
/// at the same key. Whenever the earliest tail cannot be reused, all tails
/// and the incoming run are pairwise incompatible, a matching lower bound.
pub(super) fn chains<T, K: Ord + ?Sized>(
    runs: &[T],
    keys: impl Fn(&T) -> (&K, &K),
) -> Vec<Vec<&T>> {
    let mut order: Vec<_> = runs.iter().collect();
    order.sort_unstable_by(|a, b| keys(a).cmp(&keys(b)));
    let mut tails = BinaryHeap::new();
    let mut streams: Vec<Vec<&T>> = Vec::new();
    for run in order {
        let (first, last) = keys(run);
        let stream = if tails.peek().is_some_and(|&Reverse((end, _))| end <= first) {
            tails.pop().unwrap().0.1
        } else {
            streams.push(Vec::new());
            streams.len() - 1
        };
        streams[stream].push(run);
        tails.push(Reverse((last, stream)));
    }
    streams
}

pub(super) struct Extent<'a> {
    file: &'a File,
    range: Range<u64>,
}

impl<'a> Extent<'a> {
    pub(super) fn new(file: &'a File, range: Range<u64>) -> Self {
        Self { file, range }
    }
}

impl Read for Extent<'_> {
    fn read(&mut self, dst: &mut [u8]) -> io::Result<usize> {
        let left = self
            .range
            .end
            .checked_sub(self.range.start)
            .ok_or_else(|| bad("inverted run extent"))?;
        let n = left.min(dst.len() as u64) as usize;
        self.file.read_exact_at(&mut dst[..n], self.range.start)?;
        self.range.start += n as u64;
        Ok(n)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn minimum_chain_count_matches_exhaustive_incompatibility_cliques() {
        // Includes equal-key and empty-interior runs, nested ranges,
        // arbitrary permutations, duplicate records and touching endpoints.
        let intervals = [(0, 0), (0, 1), (0, 2), (1, 1), (1, 2), (2, 2)];
        assert!(chains::<(i32, i32), i32>(&[], |p| (&p.0, &p.1)).is_empty());
        for mut code in 0..intervals.len().pow(5) {
            let spans = std::array::from_fn::<_, 5, _>(|_| {
                let item = intervals[code % intervals.len()];
                code /= intervals.len();
                item
            });
            let streams = chains(&spans, |s| (&s.0, &s.1));
            assert_eq!(streams.iter().map(Vec::len).sum::<usize>(), spans.len());
            for s in &streams {
                assert!(s.array_windows().all(|[a, b]| a.1 <= b.0));
            }
            let incompatible =
                |i: usize, j: usize| spans[i].1 > spans[j].0 && spans[j].1 > spans[i].0;
            let lower_bound = (1..32usize)
                .filter(|mask| {
                    let selected = |i| mask & (1usize << i) != 0;
                    (0..5)
                        .all(|i| !selected(i) || (0..i).all(|j| !selected(j) || incompatible(i, j)))
                })
                .map(usize::count_ones)
                .max()
                .unwrap();
            assert_eq!(streams.len(), lower_bound as usize, "{spans:?}");
        }
    }
}
