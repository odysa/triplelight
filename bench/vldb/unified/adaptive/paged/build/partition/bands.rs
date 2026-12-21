//! Choose POS cut positions before local OPS transposition. A band of
//! l strips and t predicates can induce at most l*t local matrices.
use crate::contract::Triple;
use std::ops::RangeInclusive;

#[derive(Clone, Copy)]
struct Span {
    first: usize,
    last: usize,
    enter: usize,
    leave: usize,
}

/// Predicates occupy runs in POS order. Each endpoint rank is the
/// number of preceding predicate boundaries in this window.
fn spans(rows: &[Triple], k: usize) -> Vec<Span> {
    let mut rank = 0;
    let mut prior = rows[0];
    let mut descents = 0;
    rows.chunks(k)
        .map(|part| {
            let first = rank + usize::from(prior[1] != part[0][1]);
            let enter = descents + usize::from(prior[2] > part[0][2]);
            for &row in part {
                rank += usize::from(prior[1] != row[1]);
                descents += usize::from(prior[2] > row[2]);
                prior = row;
            }
            Span {
                first,
                last: rank,
                enter,
                leave: descents,
            }
        })
        .collect()
}

struct Costs<'a> {
    runs: &'a [Span],
    backward: bool,
    width: usize,
    elastic: bool,
}

impl Costs<'_> {
    fn weight(&self, i: usize, j: usize) -> u128 {
        let n = self.runs.len();
        let (a, b) = if self.backward {
            (n - j, n - i)
        } else {
            (i, j)
        };
        (b - a) as u128 * (1 + self.runs[b - 1].last - self.runs[a].first) as u128
    }

    /// Larger bands are admissible iff POS already agrees with OPS.
    /// A POS range has this property exactly when its endpoints
    /// belong to the same nondecreasing-object run.
    fn earliest(&self, end: usize) -> usize {
        let n = self.runs.len();
        let cap = end.saturating_sub(self.width);
        if !self.elastic || cap == 0 {
            return cap;
        }
        if self.backward {
            let run = self.runs[n - end].enter;
            cap - self.runs[n - cap..].partition_point(|row| row.leave <= run)
        } else {
            let run = self.runs[end - 1].leave;
            self.runs[..cap].partition_point(|row| row.enter < run)
        }
    }

    fn latest(&self, start: usize) -> usize {
        let n = self.runs.len();
        let cap = n.min(start + self.width);
        if !self.elastic || cap == n {
            return cap;
        }
        if self.backward {
            let run = self.runs[n - 1 - start].leave;
            n - self.runs[..n - cap].partition_point(|row| row.enter < run)
        } else {
            let run = self.runs[start].enter;
            cap + self.runs[cap..].partition_point(|row| row.leave <= run)
        }
    }

    /// The first minimizing predecessor never decreases as the
    /// destination grows. Its feasible interval slides to the right.
    fn update(
        &self,
        old: &[u128],
        new: &mut [u128],
        ends: RangeInclusive<usize>,
        choices: RangeInclusive<usize>,
    ) {
        let (lo, hi) = ends.into_inner();
        let (a, b) = choices.into_inner();
        let mid = lo + (hi - lo) / 2;
        let left = a.max(self.earliest(mid));
        let right = b.min(mid - 1);
        let (value, best) = (left..=right)
            .map(|i| (old[i] + self.weight(i, mid), i))
            .min()
            .unwrap();
        new[mid] = value;
        if lo < mid {
            self.update(old, new, lo..=mid - 1, a..=best);
        }
        if mid < hi {
            self.update(old, new, mid + 1..=hi, best..=b);
        }
    }

    fn row(&self, count: usize) -> Vec<u128> {
        let n = self.runs.len();
        let mut old = vec![0; n + 1];
        let mut new = vec![0; n + 1];
        let mut reachable = 0;
        for step in 1..=count {
            let h = self.latest(reachable);
            let last = (h - 1).min(reachable);
            reachable = h;
            self.update(&old, &mut new, step..=h, step - 1..=last);
            std::mem::swap(&mut old, &mut new);
        }
        old.truncate(reachable + 1);
        old
    }
}

/// Recover one minimum partition in linear space. Meet at the first
/// optimal middle boundary and release both rows before recursing.
fn split(runs: &[Span], width: usize, count: usize, elastic: bool, output: &mut Vec<usize>) {
    let n = runs.len();
    if count == 1 || count == n || (!elastic && count * width == n) {
        output.extend(std::iter::repeat_n(n / count, count));
        return;
    }
    let a = count / 2;
    let b = count - a;
    let mid = {
        let left = Costs {
            runs,
            width,
            elastic,
            backward: false,
        }
        .row(a);
        let right = Costs {
            runs,
            width,
            elastic,
            backward: true,
        }
        .row(b);
        let lo = a.max(n - (right.len() - 1));
        let hi = (left.len() - 1).min(n - b);
        (lo..=hi).min_by_key(|&i| left[i] + right[n - i]).unwrap()
    };
    split(&runs[..mid], width, a, elastic, output);
    split(&runs[mid..], width, b, elastic, output);
}

fn lengths(rows: &[Triple], k: usize, r: usize, elastic: bool) -> Vec<usize> {
    let n = rows.len().div_ceil(k);
    if n <= r {
        return vec![1; n];
    }
    if !elastic && n == r * r {
        return vec![r; r];
    }
    let mut out = Vec::with_capacity(r);
    split(&spans(rows, k), r, r, elastic, &mut out);
    out
}

pub(super) fn transpose(rows: &mut [Triple], k: usize, r: usize, elastic: bool) {
    let mut at = 0;
    for len in lengths(rows, k, r, elastic) {
        let end = (at + len * k).min(rows.len());
        let band = &mut rows[at..end];
        // Single-predicate bands already agree on POS and OPS.
        // A single strip is immediately ordered by SPO for its writer.
        if len > 1
            && band[0][1] != band[band.len() - 1][1]
            && (!elastic || !band.is_sorted_by_key(|r| r[2]))
        {
            debug_assert!(len <= r);
            band.sort_unstable_by_key(|&[s, p, o]| [o, p, s]);
        }
        at = end;
    }
}

#[cfg(test)]
mod tests;
