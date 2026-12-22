//! One buffer, one held interval, fixed price allowance. Search touches directory entries only.
use super::{DiskIndex, invalid, width};
use std::{io, ops::Range};

#[derive(Default)]
pub(super) struct Work {
    pub trials: usize,
    pub jumps: usize,
    pub probes: usize,
    pub refused: bool,
}

pub(super) struct Problem<'a> {
    index: &'a DiskIndex,
    first: usize,
    a: usize,
    b: usize,
    stop: usize,
    pub cap: usize,
}

#[derive(Clone, Copy, PartialOrd, Ord, PartialEq, Eq)]
pub(super) struct Plan {
    pub peak: usize,
    pub descriptors: usize,
    pub calls: usize,
    pub table: usize,
    pub temporary: usize,
    pub cuts: [usize; 3],
}

impl<'a> Problem<'a> {
    pub(super) fn checked(
        index: &'a DiskIndex,
        limit: usize,
        demand: Range<usize>,
        keep: Range<usize>,
    ) -> io::Result<Self> {
        if !(6171..=262144).contains(&limit)
            || demand.is_empty()
            || keep.is_empty()
            || demand.end > index.blocks.len()
            || keep.end > index.blocks.len()
        {
            return Err(invalid());
        }
        let cap = limit.min(width(index, demand.clone()));
        let (first, stop) = (demand.start, demand.end);
        let (a, b) = (keep.start.clamp(first, stop), keep.end.clamp(first, stop));
        Ok(Self {
            index,
            first,
            stop,
            a,
            b,
            cap,
        })
    }

    pub(super) fn jump(
        &self,
        first: usize,
        mut stop: usize,
        temporary: usize,
        table: usize,
        work: &mut Work,
    ) -> Option<usize> {
        work.jumps += 1;
        let mut allowed = temporary;
        if first < self.b {
            let left = width(self.index, first..self.a);
            if left <= temporary {
                allowed += width(self.index, first.max(self.a)..self.b);
            }
            if table == 0 {
                stop = stop.min(if first < self.a { self.a } else { self.b });
            } else if table == 32 && first < self.a {
                stop = stop.min(self.b);
            }
        }
        allowed = self.cap.min(allowed);
        // The end-rank predicate is monotone. Return the last legal
        // complete frame at this physical and temporary allowance.
        let mut end = first;
        while end < stop {
            let candidate = end + (stop - end).div_ceil(2);
            work.probes += 1;
            if width(self.index, first..candidate) <= allowed {
                end = candidate;
            } else {
                stop = candidate - 1;
            }
        }
        (end > first).then_some(end)
    }

    fn count(
        &self,
        span: Range<usize>,
        temporary: usize,
        table: usize,
        bound: usize,
        work: &mut Work,
    ) -> Option<(usize, usize)> {
        let mut at = span.start;
        let mut jumps = 0;
        let mut largest = 0;
        while at < span.end {
            let next = self.jump(at, span.end, temporary, table, work)?;
            largest = largest.max(width(self.index, at..next));
            at = next;
            jumps += 1;
            if jumps > bound {
                return None;
            }
        }
        Some((jumps, largest))
    }

    fn price(
        &self,
        temporary: usize,
        table: usize,
        budget: Option<usize>,
        max_descriptors: usize,
        work: &mut Work,
    ) -> Option<Plan> {
        work.trials += 1;
        let (i, a, b, j) = (self.first, self.a, self.b, self.stop);
        let mut n = |s| {
            self.count(s, temporary, table, budget.unwrap_or(usize::MAX), work)
                .map(|p| p.0)
        };
        let full = n(i..j)?;
        let limit = budget.unwrap_or(full);
        let (left, middle, right) = (n(i..a)?, n(a..b)?, n(b..j)?);
        let scalar = left + middle + right;
        let (descriptors, calls, cuts) = if scalar <= limit {
            (0, scalar, [a, b, j])
        } else {
            let start = left + n(a..j)?;
            let end = n(i..b)? + right;
            if start.min(end) <= limit {
                if start <= end {
                    (2, start, [a, j, j])
                } else {
                    (2, end, [b, j, j])
                }
            } else {
                let count = if full + 2 - left - right == 1 { 3 } else { 4 };
                (count, full, [j; 3])
            }
        };
        (descriptors <= max_descriptors).then_some(Plan {
            peak: temporary + table,
            descriptors,
            calls,
            table,
            temporary,
            cuts,
        })
    }

    pub(super) fn opening(
        &self,
        fixed: bool,
        extra: bool,
        work: &mut Work,
        check: &mut impl FnMut() -> io::Result<()>,
    ) -> io::Result<Plan> {
        check()?;
        let base = self
            .price(self.cap, 48, None, 4, work)
            .ok_or_else(invalid)?;
        let limit = base.calls + usize::from(extra);
        let descriptor_bound = if fixed { base.descriptors } else { 4 };
        let missing = width(self.index, self.first..self.a) + width(self.index, self.b..self.stop);
        let low = missing.div_ceil(limit);
        let mut best = None;
        for table in [0, 32, 48] {
            if table / 16 > descriptor_bound {
                continue;
            }
            check()?;
            let (mut lo, mut hi) = (low, self.cap);
            let Some(mut candidate) = self.price(hi, table, Some(limit), descriptor_bound, work)
            else {
                continue;
            };
            while lo < hi {
                check()?;
                let mid = lo + (hi - lo) / 2;
                if let Some(plan) = self.price(mid, table, Some(limit), descriptor_bound, work) {
                    candidate = plan;
                    hi = mid;
                } else {
                    lo = mid + 1;
                }
            }
            if best.is_none_or(|previous| candidate < previous) {
                best = Some(candidate);
            }
        }
        best.ok_or_else(invalid)
    }

    fn replay_price(&self, temporary: usize, work: &mut Work) -> Option<(usize, usize, usize)> {
        work.trials += 1;
        let (mut calls, mut largest, mut lower) = (0, 0, 0);
        for span in [self.first..self.a, self.b..self.stop] {
            if span.is_empty() {
                continue;
            }
            let n = width(self.index, span.clone());
            let (count, size) = if n <= temporary {
                (1, n)
            } else {
                self.count(span, temporary, 48, usize::MAX, work)?
            };
            calls += count;
            largest = largest.max(size);
            lower = lower.max(n.div_ceil(count));
        }
        Some((calls, largest, lower))
    }

    pub(super) fn replay(
        &self,
        shrink: bool,
        work: &mut Work,
        check: &mut impl FnMut() -> io::Result<()>,
    ) -> io::Result<(usize, usize)> {
        check()?;
        let (calls, mut hi, mut lo) = self.replay_price(self.cap, work).ok_or_else(invalid)?;
        if !shrink {
            while lo < hi {
                check()?;
                let mid = lo + (hi - lo) / 2;
                if self.replay_price(mid, work).is_some_and(|p| p.0 == calls) {
                    hi = mid;
                } else {
                    lo = mid + 1;
                }
            }
        }
        Ok((hi, calls))
    }
}
