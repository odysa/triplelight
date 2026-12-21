//! Last-pair reachability, monotone transition prices and fallback
//! guarantees. No allocations or budget mutations in this planner.
use super::super::super::super::{minimum_reader, reader_fixed, reader_window, ring_shape};
use super::super::{Layout, TermId};
use crate::limits::SpillGrowth;

pub(super) struct LastPair {
    layout: Layout,
    net: u128,
    fixed: u128,
    opening: u128,
}

/// First true point of a monotone predicate, or the right endpoint.
fn first(mut lo: u128, mut hi: u128, predicate: impl Fn(u128) -> bool) -> u128 {
    while lo < hi {
        let mid = lo + (hi - lo) / 2;
        if predicate(mid) {
            hi = mid;
        } else {
            lo = mid + 1;
        }
    }
    lo
}

impl LastPair {
    pub(super) fn new(
        total: u128,
        width: usize,
        (count, packed): (u64, Option<u64>),
    ) -> Option<Self> {
        let payload = match packed {
            Some(bytes) => bytes as u128,
            None => (count as u128 * width as u128).checked_mul(size_of::<TermId>() as u128)?,
        };
        let (_, headers) = ring_shape(usize::try_from(count).ok()?)?;
        let table = headers.checked_add(payload)?;
        let reader = minimum_reader(width);
        if table.max(reader) > isize::MAX as u128 {
            return None;
        }
        let layout = Layout::new(width);
        let net = total.checked_sub(table)?;
        Some(Self {
            opening: net.checked_sub(reader)?.min(isize::MAX as u128) / layout.slot(),
            layout,
            net,
            fixed: reader_fixed(width),
        })
    }

    /// Increasing capacity by one reduces the buffer by at most
    /// ceil(slot/8) bytes. Full-result room is monotone increasing,
    /// while the two movement bounds are monotone decreasing.
    fn ceilings(&self, c: u128) -> (u128, u128) {
        debug_assert!(c <= self.opening);
        let free = self.net - self.layout.slot() * c;
        let room = self.net - self.fixed - reader_window(free as u64) as u128;
        self.layout.ceilings(c, room.min(isize::MAX as u128))
    }

    pub(super) fn reach(&self, c: u128) -> u128 {
        if c > self.opening {
            return 0;
        }
        let (full, movement) = self.ceilings(c);
        c.max(full.min(movement))
    }

    /// Maximize max(c, min(full, movement)). Only the upper endpoint
    /// and the two neighbors of the crossing are candidates for the
    /// value. Among ties find the least costly replacement.
    fn best(&self, lo: u128, hi: u128, goal: u128) -> u128 {
        let crossing = first(lo, hi, |c| {
            let (full, movement) = self.ceilings(c);
            full >= movement
        });
        let mut best = hi.max(self.reach(crossing));
        if crossing > lo {
            best = best.max(self.reach(crossing - 1));
        }
        best = best.min(goal);
        let early = first(lo, hi, |c| self.ceilings(c).0 >= best);
        if self.reach(early) >= best { early } else { hi }
    }

    /// Unused ID slots can pay for a replacement while the full
    /// resident reservation stays in force. The old header allocations
    /// and every occupied ID array remain live throughout the move.
    fn overlap_base(&self, policy: SpillGrowth, m: u128, x: u128) -> u128 {
        let p = self.layout.slot();
        let h = self.layout.headers();
        if matches!(policy.repack(), Some((_, true))) {
            h * x + (p - h) * m
        } else {
            p * x
        }
    }

    /// Header request, joint reservation and resident charge on commit.
    /// Both resident charges are at most isize::MAX. Their sum bounds
    /// the joint reservation and therefore fits u64.
    pub(super) fn charges(
        &self,
        policy: SpillGrowth,
        rows: usize,
        slots: usize,
        c: u128,
    ) -> (u64, u64, u64) {
        let before = self.layout.slot() * slots as u128;
        let headers = self.layout.headers() * c;
        let after = self.layout.slot() * c;
        let overlap = self.overlap_base(policy, rows as u128, slots as u128) + headers;
        debug_assert!(before.max(after) <= isize::MAX as u128);
        (
            headers as u64,
            before.max(overlap).max(after) as u64,
            after as u64,
        )
    }

    /// For fixed capacities x and y the resident charges are
    /// unchanged. Only h(x+y)+d*r varies with the r retained rows.
    /// Intersect both overlap limits and every destination capacity.
    pub(super) fn retained(&self, total: u128, slots: usize, path: [Option<u128>; 2]) -> usize {
        let mut x = slots as u128;
        let mut keep = x;
        let h = self.layout.headers();
        let d = self.layout.slot() - h;
        for y in path.into_iter().flatten() {
            keep = keep.min(y);
            if let Some(capacity) = (total - h * (x + y)).checked_div(d) {
                keep = keep.min(capacity)
            }
            x = y;
        }
        keep as usize
    }

    /// Below the requested score a successful capacity needs both
    /// full room and enough room to grow. These tests give a single
    /// interval, since the first bound increases and the second falls.
    fn movable(&self, lo: u128, hi: u128, target: u128) -> Option<(u128, u128)> {
        if hi < lo {
            return None;
        }
        debug_assert!(hi < target && hi <= self.opening);
        let left = first(lo, hi, |c| self.ceilings(c).0 >= target);
        if self.reach(left) < target {
            return None;
        }
        let right = first(left, hi + 1, |c| self.ceilings(c).1 < target) - 1;
        Some((left, right))
    }

    /// Keep the largest prefix that preserves progress after every
    /// successful installation. The first step of a two-step plan
    /// may already be better than the old slots if step two fails.
    /// Charge both new arrays even if neither would need to grow.
    pub(super) fn priced_retention(
        &self,
        total: u128,
        rows: usize,
        slots: usize,
        goal: u128,
        path: [Option<u128>; 2],
        extra: u16,
        protect_pivot: bool,
    ) -> usize {
        let a = slots as u128;
        let m = rows as u128;
        let h = self.layout.headers();
        let d = self.layout.slot() - h;
        let first = path[0].expect("a feasible replacement");
        let last = path[1].unwrap_or(first);
        let budget = path.into_iter().flatten().sum::<u128>() + extra as u128 / h;
        let target = goal.min(self.reach(last));
        let limit = self.opening.min(2 * a).min(goal);
        debug_assert!(m > 0 && m <= a && self.reach(a) >= a && target > self.reach(a));
        let pivot = path[1].map(|_| {
            let guard = self.reach(if protect_pivot { first } else { a });
            self.movable(m, a - 1, guard).expect("original pivot fits")
        });
        let bands = [
            self.movable(m, limit.min(target - 1), target),
            (target <= limit).then_some((target, limit)),
        ];

        // With r rows protected the cheapest endpoint in a band
        // starting at x is max(x,r). Expand both maxima in the
        // overlapping header charge and intersect all three bounds.
        let overlap = |x: u128, y: u128| {
            let room = total.checked_sub(h * (x + y))?;
            let both = total / (d + 2 * h);
            let larger = (total - h * x.max(y)) / (d + h);
            Some(both.min(larger).min(room.checked_div(d).unwrap_or(a)))
        };
        bands
            .into_iter()
            .flatten()
            .filter_map(|(lo, hi)| {
                let keep = a.min(hi);
                if let Some((p, q)) = pivot {
                    if p + lo > budget {
                        return None;
                    }
                    // max(p,r)+max(lo,r) fits the price cap.
                    let limit = (budget / 2).min(budget - p.max(lo));
                    Some(
                        keep.min(q)
                            .min(limit)
                            .min(overlap(a, p)?)
                            .min(overlap(p, lo)?),
                    )
                } else if lo <= budget {
                    Some(keep.min(budget).min(overlap(a, lo)?))
                } else {
                    None
                }
            })
            .max()
            .filter(|r| *r >= m)
            .expect("the original path remains affordable") as usize
    }

    /// The cost of an edge is monotone in each endpoint. In any
    /// feasible sequence we can go directly from the original size to
    /// the smallest visited size z, then directly to the final size.
    /// Preserve the original attainable answer count at z in case the
    /// second allocation fails.
    pub(super) fn path(
        &self,
        policy: SpillGrowth,
        m: u128,
        a: u128,
        available: u128,
        remaining_pairs: u128,
    ) -> [Option<u128>; 2] {
        let keep = [None, None];
        if m == 0 || m > a {
            return keep;
        }
        #[cfg(test)]
        if policy == SpillGrowth::Shrink {
            return [(m < a).then_some(m), None];
        }
        let (goal, cap, via) = if let Some((via, _)) = policy.repack() {
            // Bound speculation even when the scratch budget is huge.
            // Neither move can exceed twice the *original* capacity.
            let cap = a.saturating_mul(2);
            #[cfg(test)]
            let cap = if policy == SpillGrowth::Uncapped {
                u128::MAX
            } else {
                cap
            };
            (m.saturating_add(remaining_pairs), cap, via)
        } else {
            (u128::MAX, a - 1, false)
        };
        // Any successful reader leaves at least its opening charge
        // unavailable to output. Reaching that bound ends the search.
        let ceiling = self.opening.min(goal);
        let max = ceiling.min(cap);
        let before = self.reach(a);
        if m > max || before >= ceiling {
            return keep;
        }
        let budget = available + self.layout.slot() * a;
        let upper = |x| {
            let free = budget - self.overlap_base(policy, m, x);
            max.min(free / self.layout.headers())
        };
        let hi = upper(a);
        let direct = if m <= hi { self.best(m, hi, goal) } else { a };

        let direct_score = self.reach(direct);
        if via && hi < max && direct_score < ceiling && m <= hi.min(a - 1) {
            // For z < a and a positive original reach, z alone cannot
            // hold that many rows. Thus both movement and full bounds
            // must cover the old reach. At the first sufficient full
            // bound the movement allowance is still maximal.
            let pivot = first(m, hi.min(a - 1), |z| self.ceilings(z).0 >= before);
            let safe = self.reach(pivot) >= before;
            #[cfg(test)]
            let (pivot, safe) = match policy {
                SpillGrowth::Unguarded { .. } => (m, true),
                _ => (pivot, safe),
            };
            if safe {
                let last = self.best(m, upper(pivot), goal);
                if self.reach(last).min(goal) > before.max(direct_score) {
                    return [Some(pivot), Some(last)];
                }
            }
        }
        if direct_score > before {
            return [Some(direct), None];
        }
        if hi == max {
            return keep;
        }
        // No affordable improvement. Ask for the most useful missing
        // transition so that the ledger observes its exact refusal.
        let desired = self.best(m, max, goal);
        [(self.reach(desired) > before).then_some(desired), None]
    }
}
