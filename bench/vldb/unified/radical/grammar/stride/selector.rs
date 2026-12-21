//! Select one shared periodic order and, optionally, one middle segment
//! per posting. Each active candidate started at a gap equal to its step.
//! The active steps form a strict divisibility chain.
use super::{Order, Pair};
use std::cmp::Reverse;
use std::ops::Range;

struct Run {
    step: usize,
    owners: Range<usize>,
    matches: usize,
}

impl Run {
    fn price(self, posting: &[Pair], record: &mut impl FnMut(usize, usize, Range<usize>)) {
        let a = self.owners.start;
        let b = self.owners.end;
        let lost_left = a != 0 && posting[a].1 - posting[a - 1].1 == 1;
        let lost_right = b != posting.len() && posting[b].1 - posting[b - 1].1 == 1;
        let loss = usize::from(lost_left) + usize::from(lost_right);
        if self.matches > loss {
            record(self.step, self.matches - loss, self.owners);
        }
    }
}

fn offers(posting: &[Pair], split: bool, mut record: impl FnMut(usize, usize, Range<usize>)) {
    if posting.len() < 2 {
        return;
    }
    if !split {
        let gaps = || posting.windows(2).map(|p| p[1].1 - p[0].1);
        let d = gaps().min().unwrap();
        if d > 1 && gaps().all(|x| x % d == 0) {
            record(d, gaps().filter(|&x| x == d).count(), 0..posting.len());
        }
        return;
    }
    let mut active: Vec<Run> = Vec::new();
    for (i, ends) in posting.windows(2).enumerate() {
        let d = ends[1].1 - ends[0].1;
        while active.last().is_some_and(|last| d % last.step != 0) {
            active.pop().unwrap().price(posting, &mut record);
        }
        if d == 1 {
            continue;
        }
        if let Some(last) = active.last_mut() {
            if last.step == d {
                last.matches += 1;
                last.owners.end = i + 2;
                continue;
            }
            debug_assert!(last.step < d && d % last.step == 0);
        }
        active.push(Run {
            step: d,
            owners: i..i + 2,
            matches: 1,
        });
    }
    for run in active {
        run.price(posting, &mut record);
    }
}

/// The first pass adds only the best offer for each step and posting.
pub(super) fn choose(pairs: &[Pair], s: usize, force: Option<usize>, split: bool) -> Order {
    let mut votes = vec![0usize; s];
    let mut current = vec![0usize; s];
    let mut touched = Vec::new();
    for group in pairs.chunk_by(|a, b| a.0 == b.0) {
        offers(group, split, |d, score, _| {
            if current[d] == 0 {
                touched.push(d);
            }
            current[d] = current[d].max(score);
        });
        for d in touched.drain(..) {
            votes[d] += std::mem::take(&mut current[d]);
        }
    }
    let step = (2..s)
        .filter(|&d| votes[d] != 0 && force.is_none_or(|only| d == only))
        .max_by_key(|&d| (votes[d], Reverse(d)));
    step.and_then(|d| Order::from_stride(s, d, split))
        .unwrap_or_default()
}

/// The second pass reconstructs one maximizing segment for the selected
/// order. Restricting a discovered range to first and last equal gaps
/// never loses savings because the two omitted boundary gaps were >1.
pub(super) fn segment(posting: &[Pair], layout: Order) -> Range<usize> {
    let mut answer = posting.len()..posting.len();
    if let Some(d) = layout.step() {
        let mut best = 0;
        offers(posting, layout.split(), |stride, score, range| {
            if stride == d && score > best {
                best = score;
                answer = range;
            }
        });
    }
    answer
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ordinary(rows: &[Pair]) -> usize {
        usize::from(!rows.is_empty()) + rows.windows(2).filter(|p| p[0].1 + 1 != p[1].1).count()
    }

    // All legal cuts, with direct counting of records in each piece.
    fn best(rows: &[Pair], step: usize) -> usize {
        let mut optimum = ordinary(rows);
        for a in 0..rows.len() {
            for b in a + 1..=rows.len() {
                let middle = &rows[a..b];
                if middle.iter().all(|(_, s)| s % step == rows[a].1 % step) {
                    let n = 1 + middle
                        .windows(2)
                        .filter(|p| p[1].1 - p[0].1 != step)
                        .count();
                    optimum = optimum.min(ordinary(&rows[..a]) + n + ordinary(&rows[b..]));
                }
            }
        }
        optimum
    }

    #[test]
    fn all_splice_offers_match_every_cut_of_every_thirteen_rank_subset() {
        let n = 13;
        for mask in 0..1usize << n {
            let rows = (0..n)
                .filter(|i| mask >> i & 1 == 1)
                .map(|i| ([0; 2], i))
                .collect::<Vec<_>>();
            let mut votes = vec![0; n];
            offers(&rows, true, |d, v, _| votes[d] = votes[d].max(v));
            for (d, &vote) in votes.iter().enumerate().skip(2) {
                assert_eq!(
                    ordinary(&rows) - vote,
                    best(&rows, d),
                    "posting {mask} step {d}"
                );
            }
        }
    }

    #[test]
    fn one_shared_stride_optimizes_pairs_of_postings_jointly() {
        let n = 7;
        let prices = (0..1usize << n)
            .map(|mask| {
                let rows = (0..n)
                    .filter(|i| mask >> i & 1 == 1)
                    .map(|i| ([0; 2], i))
                    .collect::<Vec<_>>();
                (0..n)
                    .map(|d| {
                        if d < 2 {
                            ordinary(&rows)
                        } else {
                            best(&rows, d)
                        }
                    })
                    .collect::<Vec<_>>()
            })
            .collect::<Vec<_>>();
        for (a, aa) in prices.iter().enumerate() {
            for (b, bb) in prices.iter().enumerate() {
                let mut rows = vec![];
                for s in 0..n {
                    rows.push([s as u64, 0, 1]);
                    for (label, mask) in [(1, a), (2, b)] {
                        if mask >> s & 1 == 1 {
                            rows.extend([[s as u64, label, 1]; 2]);
                        }
                    }
                }
                let (_, layout, rules) = super::super::build(&rows, None, true);
                let tokens = rules.map(|(_, labels)| labels.len()).sum::<usize>();
                let expected = (1..n).map(|d| (1 + aa[d] + bb[d], d)).min().unwrap();
                assert_eq!((tokens, layout.step().unwrap_or(1)), expected);
            }
        }
    }
}
