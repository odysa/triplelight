//! A physical directory record can represent several logical heads.
//! Consecutive equal-length pieces are recovered arithmetically.
use super::super::packed::Image;
use super::{directory::Directory, SpanIndex, Spans};
use crate::contract::Work;
use std::{io, ops::Range};

struct Pieces {
    first: usize,
    count: usize,
    start: usize,
    width: usize,
}

impl Pieces {
    fn at(&self, id: usize) -> Range<usize> {
        let start = self.start + (id - self.first) * self.width;
        start..start + self.width
    }

    fn after(&self, rank: usize) -> usize {
        if self.start > rank {
            0
        } else {
            1 + (rank - self.start) / self.width
        }
    }
}

impl Spans {
    fn candidate(&self, method: SpanIndex) -> Option<Self> {
        if self.directory.is_some() || self.implicit() {
            return None;
        }
        let mut starts = Vec::new();
        let mut lengths = Vec::new();
        let mut boundaries = Vec::new();
        let mut prior = None;
        let mut w = Work::default();
        for i in 0..self.starts.len() {
            let r = self.raw(i, &mut w);
            if prior == Some((r.start, r.len())) {
                *lengths.last_mut().unwrap() += r.len() as u64;
            } else {
                starts.push(r.start as u64);
                lengths.push(r.len() as u64);
                boundaries.push(i as u64);
            }
            prior = Some((r.end, r.len()));
        }
        if starts.len() == self.starts.len() {
            return None;
        }
        boundaries.push(self.starts.len() as u64);
        let directory = Directory::build(&boundaries, method);
        let mut grouped = Self::build(&starts, &lengths);
        grouped.directory = Some(directory);
        Some(grouped)
    }

    pub fn fold(self, method: SpanIndex) -> Self {
        let Some(grouped) = self.candidate(method) else {
            return self;
        };
        if grouped.bytes() < self.bytes() {
            grouped
        } else {
            self
        }
    }

    pub fn index(&self) -> Option<(SpanIndex, usize)> {
        self.directory
            .as_ref()
            .map(|d| (d.method(), self.starts.len()))
    }

    pub fn code(&self) -> u8 {
        match self.index() {
            None => b'0',
            Some((SpanIndex::Search, _)) => b'1',
            Some((SpanIndex::Rank, _)) => b'2',
        }
    }

    pub fn read_directory(&mut self, code: u8, input: &mut Image<'_>) -> io::Result<()> {
        self.directory = Directory::read(code, input)?;
        Ok(())
    }

    fn pieces(&self, d: &Directory, m: usize, w: &mut Work) -> Pieces {
        let r = self.raw(m, w);
        let ids = d.ids(m, w);
        Pieces {
            first: ids.start,
            count: ids.len(),
            start: r.start,
            width: r.len() / ids.len(),
        }
    }

    pub fn span(&self, id: usize, w: &mut Work) -> Range<usize> {
        if let Some(d) = &self.directory {
            let m = d.find(id, w);
            self.pieces(d, m, w).at(id)
        } else {
            self.raw(id, w)
        }
    }

    /// The visitor's second argument certifies a unique result when
    /// known. Within an active group exactly one piece covers the point.
    pub fn covering(
        &self,
        rank: usize,
        w: &mut Work,
        mut emit: impl FnMut(usize, bool, &mut Work) -> bool,
    ) -> bool {
        if let Some(d) = &self.directory {
            self.locate(rank, w, |group, alone, w| {
                let p = self.pieces(d, group, w);
                emit(p.first + (rank - p.start) / p.width, alone, w)
            })
        } else {
            self.locate(rank, w, emit)
        }
    }

    pub(super) fn later(
        &self,
        d: &Directory,
        window: Range<usize>,
        w: &mut Work,
        mut emit: impl FnMut(usize, Range<usize>, &mut Work),
    ) {
        // Only the last group starting before or at the left bound
        // can still have a later logical start, by catalog order.
        let stop = super::super::partition(0..self.starts.len(), |i| {
            self.starts.get(i, w) <= window.start as u64
        });
        for m in stop.saturating_sub(1)..self.starts.len() {
            let p = self.pieces(d, m, w);
            if p.start >= window.end {
                break;
            }
            for k in p.after(window.start)..p.count {
                let id = p.first + k;
                let r = p.at(id);
                if r.start >= window.end {
                    return;
                }
                emit(id, r.start..r.end.min(window.end), w);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn oracle(logical: &[Range<usize>], n: usize, grouped: &Spans) {
        let mut w = Work::default();
        grouped.validate(n, logical.len()).unwrap();
        for (i, r) in logical.iter().enumerate() {
            assert_eq!(grouped.span(i, &mut w), *r);
            for q in &logical[..i] {
                if !grouped.crossing() && q.end > r.start {
                    assert!(q.end >= r.end);
                }
                if grouped.partitioned() {
                    assert!(q.end <= r.start);
                }
            }
        }
        for rank in 0..n {
            let want: Vec<_> = logical
                .iter()
                .enumerate()
                .filter_map(|(i, r)| r.contains(&rank).then_some(i))
                .collect();
            let mut found = vec![];
            grouped.covering(rank, &mut w, |i, alone, _| {
                if alone {
                    assert_eq!(want.len(), 1);
                }
                found.push(i);
                true
            });
            found.sort_unstable();
            assert_eq!(found, want);
            let mut visits = 0;
            assert!(!grouped.covering(rank, &mut w, |_, _, _| {
                visits += 1;
                false
            }));
            assert_eq!(visits, 1);
            for end in rank..=n {
                let expected: Vec<_> = logical
                    .iter()
                    .enumerate()
                    .filter_map(|(i, r)| {
                        let a = rank.max(r.start);
                        let b = end.min(r.end);
                        (a < b).then_some((i, a, b))
                    })
                    .collect();
                let mut got = vec![];
                grouped.intersecting(rank..end, &mut w, |i, r, _| got.push((i, r.start, r.end)));
                got.sort_unstable();
                assert_eq!(got, expected);
            }
        }
    }

    #[test]
    fn enumerate_ordered_span_catalogs_including_new_crossings() {
        let n = 5;
        let all: Vec<_> = (0..n)
            .flat_map(|start| (start + 1..=n).rev().map(move |end| start..end))
            .collect();
        let (mut candidates, mut changes) = (0, 0);
        for mask in 0..1usize << all.len() {
            let logical: Vec<_> = all
                .iter()
                .enumerate()
                .filter_map(|(i, r)| (mask >> i & 1 == 1).then_some(r.clone()))
                .collect();
            if (0..n).any(|v| !logical.iter().any(|r| r.contains(&v))) {
                continue;
            }
            let starts: Vec<_> = logical.iter().map(|r| r.start as u64).collect();
            let lengths: Vec<_> = logical.iter().map(|r| r.len() as u64).collect();
            let flat = Spans::build(&starts, &lengths);
            for method in [SpanIndex::Search, SpanIndex::Rank] {
                if let Some(folded) = flat.candidate(method) {
                    candidates += 1;
                    changes += usize::from(!flat.crossing() && folded.crossing());
                    oracle(&logical, n, &folded);
                }
            }
        }
        assert_eq!((candidates, changes), (2 * 11_839, 2 * 488));
    }

    #[test]
    fn reject_nonintegral_repeated_or_disordered_group_pieces() {
        for (starts, lengths, bounds, n) in [
            ([0, 3], [3, 3], [0, 2, 3], 6), // fractional first span
            ([0, 2], [2, 3], [0, 2, 5], 5), // mergeable boundary
            ([0, 0], [4, 4], [0, 4, 5], 4), // invalid logical start order
            ([0, 2], [4, 2], [0, 2, 3], 4), // duplicate logical span
        ] {
            let mut db = Spans::build(&starts, &lengths);
            db.directory = Some(Directory::build(&bounds, SpanIndex::Rank));
            assert!(db.validate(n, bounds[2] as usize).is_err());
        }
    }
}
