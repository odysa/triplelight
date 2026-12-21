//! Can the writer leave an arbitrary POS interval untouched? Bound
//! the depth of mixed-object intervals separately at every page level.
use crate::{contract::Triple, paged::ARITY};
use std::{collections::BTreeSet, ops::Range};

type Bounds = [u64; 2];

fn hull(values: impl Iterator<Item = Bounds>) -> Bounds {
    values.fold([u64::MAX, 0], |[a, b], [c, d]| [a.min(c), b.max(d)])
}

/// An obstruction consists of three aligned blocks meeting at the
/// current object. A candidate must exclude at least one of them.
/// At insertion, it suffices to consider the two nearest active
/// blocks on either side in physical order.
fn level(bounds: &[Bounds], first: usize, width: usize, reject: &mut [usize]) {
    let mut events = vec![];
    for (j, chunk) in bounds[first..].chunks_exact(width).enumerate() {
        let [lo, hi] = hull(chunk.iter().copied());
        if lo == hi {
            continue;
        }
        let at = first + j * width;
        events.push((lo, false, at));
        events.push((hi, true, at));
    }
    // Closed intervals. All arrivals precede departures at equal IDs.
    events.sort_unstable();
    let mut active = BTreeSet::<usize>::new();
    let mut record = |left: usize, right: usize| {
        reject[right + width] = reject[right + width].max(left + 1);
    };
    for (_, ending, at) in events {
        if ending {
            active.remove(&at);
            continue;
        }
        let mut before = active.range(..at).rev().copied();
        let mut after = active.range(at..).copied();
        let left = before.next();
        let right = after.next();
        if let Some(previous) = before.next() {
            record(previous, at)
        }
        if let (Some(low), Some(high)) = (left, right) {
            record(low, high)
        }
        if let Some(next) = after.next() {
            record(at, next)
        }
        active.insert(at);
    }
}

pub(super) struct Coverage {
    earliest: Vec<usize>,
    latest: Vec<usize>,
    parts: Vec<usize>,
}

impl Coverage {
    pub(super) fn new(rows: &[Triple], k: usize, base: u64) -> Self {
        let mut parts = vec![0];
        let bounds: Vec<_> = rows
            .chunks(k)
            .map(|strip| {
                let count = 1 + strip.windows(2).filter(|p| p[0][1] != p[1][1]).count();
                parts.push(parts.last().unwrap() + count);
                hull(strip.iter().map(|row| [row[2]; 2]))
            })
            .collect();
        let n = bounds.len();
        let mut earliest = vec![0; n + 1];
        let mut width = 1;
        while width <= n / 3 {
            let first = (width - (base % width as u64) as usize) % width;
            level(&bounds, first, width, &mut earliest);
            let Some(next) = width.checked_mul(ARITY) else {
                break;
            };
            width = next;
        }
        for j in 1..=n {
            earliest[j] = earliest[j].max(earliest[j - 1]);
        }
        let mut latest = vec![0; n + 1];
        let mut j = 0;
        for (i, end) in latest.iter_mut().enumerate() {
            while j < n && earliest[j + 1] <= i {
                j += 1
            }
            *end = j;
        }
        Self {
            earliest,
            latest,
            parts,
        }
    }

    pub(super) fn direct(&self, band: Range<usize>) -> bool {
        band.start >= self.earliest[band.end]
    }

    pub(super) fn view(&self, range: Range<usize>, backward: bool) -> View<'_> {
        View {
            profile: self,
            range,
            backward,
        }
    }
}

/// Translate the forward and reverse subproblems to *the original*
/// page alignment. A cut cannot create a new aligned page.
pub(super) struct View<'a> {
    profile: &'a Coverage,
    range: Range<usize>,
    backward: bool,
}

impl View<'_> {
    pub(super) fn reach(&self, from: usize) -> usize {
        let a = self.range.start;
        let b = self.range.end;
        if self.backward {
            b - self.profile.earliest[b - from].max(a)
        } else {
            self.profile.latest[a + from].min(b) - a
        }
    }

    /// Earliest legal start and exact count of POS predicate parts.
    pub(super) fn price(&self, lower: usize, end: usize) -> (usize, u128) {
        let a = self.range.start;
        let b = self.range.end;
        let (i, j) = if self.backward {
            let i = b - end;
            (i, self.profile.latest[i].min(b - lower))
        } else {
            let j = a + end;
            (self.profile.earliest[j].max(a + lower), j)
        };
        let pred = if self.backward { b - j } else { i - a };
        (
            pred,
            (self.profile.parts[j] - self.profile.parts[i]) as u128,
        )
    }
}

#[cfg(test)]
mod tests;
