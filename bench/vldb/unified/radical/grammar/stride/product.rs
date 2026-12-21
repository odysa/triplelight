//! Exact two-arm COUNT. Each open interval contributes a fixed degree
//! to all rows or to one residue. The tree stores the two periodic
//! degrees and their product, summed independently over residue ranges.
use super::Series;
use crate::contract::Work;

type Pair = [u64; 2];
type Sums = [u128; 3];

fn moments([x, y]: Pair) -> Sums {
    [x as u128, y as u128, u128::from(x) * u128::from(y)]
}

struct Event {
    position: usize,
    open: bool,
    residue: Option<usize>,
    width: Pair,
}

impl Event {
    fn update(&self, current: &mut Pair) {
        for (value, delta) in current.iter_mut().zip(self.width) {
            if self.open {
                *value += delta;
            } else {
                *value -= delta;
            }
        }
    }
}

struct Period {
    d: usize,
    keys: Vec<usize>,
    active: Vec<Pair>,
    tree: Vec<Sums>,
}

impl Period {
    fn new(d: usize, mut keys: Vec<usize>, w: &mut Work) -> Self {
        w.sorted += keys.len() as u64;
        keys.sort_unstable();
        keys.dedup();
        let active = vec![[0; 2]; keys.len()];
        let tree = vec![[0; 3]; keys.len() + 1];
        w.buffered += (active.len() + tree.len()) as u64;
        Self {
            d,
            keys,
            active,
            tree,
        }
    }

    fn change(&mut self, slot: usize, event: &Event) {
        let id = self.keys.binary_search(&slot).unwrap();
        let before = moments(self.active[id]);
        event.update(&mut self.active[id]);
        let after = moments(self.active[id]);
        let mut i = id + 1;
        while i < self.tree.len() {
            for j in 0..3 {
                self.tree[i][j] = self.tree[i][j] - before[j] + after[j];
            }
            i += i.isolate_lowest_one();
        }
    }

    fn prefix(&self, end: usize) -> Sums {
        let mut i = self.keys.partition_point(|&r| r < end);
        let mut sums = [0; 3];
        while i != 0 {
            for (v, delta) in sums.iter_mut().zip(self.tree[i]) {
                *v += delta;
            }
            i &= i - 1;
        }
        sums
    }

    fn sum(&self, begin: usize, len: usize, base: Pair) -> u128 {
        let cycles = (len / self.d) as u128;
        let start = begin % self.d;
        let end = start + len % self.d;
        let total = self.prefix(self.d);
        let first = self.prefix(start);
        let last = self.prefix(end % self.d);
        let mut folded = [0; 3];
        for j in 0..3 {
            let tail = if end >= self.d {
                total[j] - first[j] + last[j]
            } else {
                last[j] - first[j]
            };
            folded[j] = cycles * total[j] + tail;
        }
        let [x, y, xy] = moments(base);
        xy * len as u128 + x * folded[1] + y * folded[0] + folded[2]
    }
}

/// For a valid relation every summand represents actual ordered witness
/// pairs, and the answer is at most the square of the u64 triple count.
pub(crate) fn count(
    period: usize,
    heads: usize,
    mut read: impl FnMut(usize, &mut Work) -> (Series, Pair),
    w: &mut Work,
) -> u128 {
    let mut changes = Vec::new();
    let mut keys = Vec::new();
    for i in 0..heads {
        let (span, width) = read(i, w);
        if width == [0, 0] {
            continue;
        }
        let residue = (span.step != 1).then_some(span.start % period);
        keys.extend(residue);
        changes.push(Event {
            position: span.start,
            open: true,
            residue,
            width,
        });
        changes.push(Event {
            position: span.end,
            open: false,
            residue,
            width,
        });
    }
    w.buffered += (changes.len() + keys.len()) as u64;
    w.sorted += changes.len() as u64;
    // At a shared boundary retire the preceding hull first.
    changes.sort_unstable_by_key(|e| (e.position, e.open));
    let mut buckets = Period::new(period, keys, w);
    let mut base = [0; 2];
    let mut at = 0;
    let mut answer = 0;
    for e in changes {
        if at < e.position {
            answer += buckets.sum(at, e.position - at, base);
            at = e.position;
        }
        if let Some(r) = e.residue {
            buckets.change(r, &e);
        } else {
            e.update(&mut base);
        }
    }
    answer
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn every_pair_of_intervals_and_residue_runs_including_ragged_periods() {
        for n in 3..=13 {
            for d in 2..n {
                let mut all = Vec::new();
                for start in 0..n {
                    for step in [1, d] {
                        for final_rank in (start..n).step_by(step) {
                            all.push(Series {
                                start,
                                end: final_rank + 1,
                                step,
                            });
                        }
                    }
                }
                for &a in &all {
                    for &b in &all {
                        let oracle = (0..n)
                            .map(|r| {
                                let x = u128::from(a.contains(&r));
                                let y = u128::from(b.contains(&r));
                                (3 * x + 5 * y) * (7 * x + 11 * y)
                            })
                            .sum::<u128>();
                        let arms = [(a, [3, 7]), (b, [5, 11])];
                        let mut w = Work::default();
                        assert_eq!(count(d, 2, |i, _| arms[i], &mut w), oracle);
                    }
                }
            }
        }
    }
}
