//! Choose POS cut positions before local OPS transposition. A band of
//! l strips and t predicates can induce at most l*t local matrices.
mod coverage;
use super::Plan;
use crate::contract::Triple;
use coverage::Coverage;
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

#[derive(Clone, Copy)]
enum Rule<'a> {
    Bounded,
    Elastic,
    Overlap(&'a Coverage, usize),
}

impl Rule<'_> {
    fn shift(self, at: usize) -> Self {
        match self {
            Self::Overlap(profile, offset) => Self::Overlap(profile, offset + at),
            _ => self,
        }
    }
}

struct Costs<'a> {
    runs: &'a [Span],
    backward: bool,
    width: usize,
    rule: Rule<'a>,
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
        if !matches!(self.rule, Rule::Elastic) || cap == 0 {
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
        if !matches!(self.rule, Rule::Elastic) || cap == n {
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
            self.update(&old, &mut new, step..=h, step - 1..=last);
            let mut next = h;
            if let Rule::Overlap(profile, at) = self.rule {
                let view = profile.view(at..at + n, self.backward);
                // On a direct suffix the exact fragment price is
                // additive. The excess over direct cost is monotone
                // on the predecessor row, so choose the earliest cut.
                let far = view.reach(reachable);
                for (end, best) in new.iter_mut().enumerate().take(far + 1).skip(step) {
                    let (i, price) = view.price(step - 1, end);
                    let direct = old[i] + price;
                    if end > h || direct < *best {
                        *best = direct
                    }
                }
                next = next.max(far);
            }
            reachable = next;
            std::mem::swap(&mut old, &mut new);
        }
        old.truncate(reachable + 1);
        old
    }
}

/// Recover one minimum partition in linear space. Meet at the first
/// optimal middle boundary and release both rows before recursing.
fn split(runs: &[Span], width: usize, count: usize, rule: Rule<'_>, output: &mut Vec<usize>) {
    let n = runs.len();
    if count == 1 || count == n || (matches!(rule, Rule::Bounded) && count * width == n) {
        output.extend(std::iter::repeat_n(n / count, count));
        return;
    }
    let a = count / 2;
    let b = count - a;
    let mid = {
        let left = Costs {
            runs,
            width,
            rule,
            backward: false,
        }
        .row(a);
        let right = Costs {
            runs,
            width,
            rule,
            backward: true,
        }
        .row(b);
        let lo = a.max(n - (right.len() - 1));
        let hi = (left.len() - 1).min(n - b);
        (lo..=hi).min_by_key(|&i| left[i] + right[n - i]).unwrap()
    };
    split(&runs[..mid], width, a, rule, output);
    split(&runs[mid..], width, b, rule.shift(mid), output);
}

fn lengths(rows: &[Triple], k: usize, r: usize, rule: Rule<'_>) -> Vec<usize> {
    let n = rows.len().div_ceil(k);
    if n <= r {
        return vec![1; n];
    }
    if matches!(rule, Rule::Bounded) && n == r * r {
        return vec![r; r];
    }
    let mut out = Vec::with_capacity(r);
    split(&spans(rows, k), r, r, rule, &mut out);
    out
}

pub(super) fn transpose(rows: &mut [Triple], k: usize, r: usize, plan: Plan, base: u64) {
    let profile = matches!(plan, Plan::Overlap(_)).then(|| Coverage::new(rows, k, base));
    let rule = match (&profile, plan) {
        (Some(p), _) => Rule::Overlap(p, 0),
        (_, Plan::Elastic(_)) => Rule::Elastic,
        _ => Rule::Bounded,
    };
    let mut start = 0;
    for len in lengths(rows, k, r, rule) {
        let end = start + len;
        let limit = (end * k).min(rows.len());
        let band = &mut rows[start * k..limit];
        let direct = match rule {
            Rule::Overlap(p, _) => p.direct(start..end),
            Rule::Elastic => band.is_sorted_by_key(|r| r[2]),
            Rule::Bounded => band[0][1] == band[band.len() - 1][1],
        };
        if len > 1 && !direct {
            debug_assert!(len <= r);
            band.sort_unstable_by_key(|&[s, p, o]| [o, p, s]);
        }
        start = end;
    }
}

#[cfg(test)]
mod tests;
