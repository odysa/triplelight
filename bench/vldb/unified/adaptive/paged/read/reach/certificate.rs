//! Exact Boolean propagation with incomplete edge information.
//! Publish only guaranteed arrivals. A child can stay closed when
//! its upper bound is already covered in both directions.
use super::{Archive, Entry, Frontier, Layer, Proofs, Span, Traffic, Work};
use crate::paged::{
    guard,
    screen::{Extent, Screen},
};
use std::io::{self, Read, Seek};

#[derive(Clone, Copy, PartialEq, Eq)]
pub(crate) enum Propagation {
    Bounds,
    Reject,
    Occupied,
    Cardinality,
    Shared,
    Siblings,
}

#[derive(Default)]
pub(crate) struct Claims {
    pub(crate) examined: u64,
    pub(crate) reconsidered: u64,
    pub(crate) empty: u64,
    pub(crate) certain: u64,
    pub(crate) covered: u64,
    pub(crate) subtrees: u64,
    pub(crate) rows: u64,
    pub(crate) regions: u64,
    pub(crate) intervals: u64,
    pub(crate) inputs: u64,
    pub(crate) counters: u64,
    pub(crate) checked: u64,
    pub(crate) labels: u64,
    pub(crate) implied: u64,
    pub(crate) surplus: u64,
    pub(crate) peak: usize,
    pub(crate) counted: u64,
    pub(crate) digest: u64,
    pub(crate) arrivals: u64,
}

#[derive(Clone, Copy)]
struct Child {
    entry: Entry,
    span: Span,
    mask: Screen,
}

/// The same source product applies to every target in a region.
/// With a pure predicate and d missing points, more than d active
/// sources for one lane force that lane at every target in the region.
#[derive(Default)]
struct Facts {
    possible: u64,
    occupied: u64,
    frequent: u64,
}

struct Transfer<'a> {
    front: &'a Frontier,
    out: &'a mut Frontier,
    bill: &'a mut Claims,
    work: &'a mut Work,
}

impl Transfer<'_> {
    fn facts(&mut self, x: Extent, each: bool, missing: Option<u128>) -> Facts {
        let mut counts = [0u64; 64];
        let mut whole = u64::MAX;
        let mut one = 0;
        let mut possible = 0;
        let count = missing.filter(|&k| k < self.front.len() as u128);
        for [lo, hi] in x.intervals() {
            self.bill.intervals += 1;
            let mut contiguous = 0u128;
            let mut all = u64::MAX;
            for (_, &active) in self.front.range(lo..=hi) {
                self.bill.inputs += 1;
                self.work.read_bytes += 16;
                possible |= active;
                all &= active;
                contiguous += 1;
                if count.is_some() {
                    let mut lanes = active;
                    while lanes != 0 {
                        counts[lanes.trailing_zeros() as usize] += 1;
                        self.bill.counters += 1;
                        self.work.read_bytes += 8;
                        lanes &= lanes - 1;
                    }
                }
            }
            if contiguous != u128::from(hi - lo) + 1 {
                all = 0;
            }
            whole &= all;
            one |= all;
        }
        let mut frequent = 0;
        if let Some(d) = count {
            self.bill.counted += 1;
            for (lane, n) in counts.into_iter().enumerate() {
                if u128::from(n) > d {
                    frequent |= 1u64 << lane;
                }
            }
            self.work.read_bytes += 64 * 8;
        }
        Facts {
            possible,
            occupied: if each { one } else { whole },
            frequent,
        }
    }

    fn publish(&mut self, id: u64, forced: u64, extra: u64) {
        self.bill.labels += 1;
        self.bill.implied += u64::from(forced.count_ones());
        self.bill.surplus += u64::from(extra.count_ones());
        self.work.read_bytes += 16;
        self.work.sorted += 1;
        let slot = self.out.entry(id).or_insert_with(|| {
            self.work.buffered += 1;
            0
        });
        *slot |= forced;
    }

    /// Check a whole interval without materializing absent labels.
    fn covered(&mut self, lo: u64, hi: u64, mask: u64) -> bool {
        let width = u128::from(hi - lo) + 1;
        if width > self.out.len() as u128 {
            return false;
        }
        let mut seen = 0u128;
        for (_, &old) in self.out.range(lo..=hi) {
            self.bill.checked += 1;
            self.work.read_bytes += 16;
            if old & mask != mask {
                return false;
            }
            seen += 1;
        }
        seen == width
    }
}

#[derive(Default)]
struct Verdict {
    possible: bool,
    imperfect: bool,
    required: bool,
}

impl Transfer<'_> {
    fn project(
        &mut self,
        y: Extent,
        facts: Facts,
        occupied: bool,
        share: bool,
        status: &mut Verdict,
    ) {
        if facts.possible == 0 {
            return;
        }
        status.possible = true;
        for [lo, hi] in y.intervals() {
            let mandatory = if occupied && lo == hi {
                facts.occupied
            } else {
                0
            };
            let forced = mandatory | facts.frequent;
            if forced != 0 {
                for id in lo..=hi {
                    self.publish(id, forced, forced & !mandatory);
                }
            }
            let remaining = facts.possible & !forced;
            if remaining != 0 {
                status.imperfect = true;
                status.required |= !share || !self.covered(lo, hi, remaining);
            }
        }
    }
}

impl Layer {
    fn needs_child(
        &mut self,
        child: Child,
        plan: Propagation,
        again: bool,
        bill: &mut Claims,
        w: &mut Work,
    ) -> io::Result<bool> {
        let Child { entry, span, mask } = child;
        if again {
            bill.reconsidered += 1;
        } else {
            bill.examined += 1;
        }
        let pure = entry.low[1] == entry.high[1];
        let try_presence = pure && !again && plan != Propagation::Reject;
        let try_mass = try_presence && plan != Propagation::Occupied;
        let share = matches!(plan, Propagation::Shared | Propagation::Siblings);
        let mut status = Verdict::default();
        for side in 0..2 {
            if self.frontier[side].is_empty() {
                continue;
            }
            let target = 2 - 2 * side;
            let bins = mask.products(entry, self.search.predicate, side);
            let absent = if try_mass {
                let missing = bins.miss_budget(span.rows);
                guard(missing.is_some())?;
                missing
            } else {
                None
            };
            let mut transfer = Transfer {
                front: &self.frontier[side],
                out: &mut self.output[side],
                bill,
                work: w,
            };
            for (x, y, joint) in bins.regions() {
                transfer.bill.regions += 1;
                let every = joint || entry.low[target] == entry.high[target];
                let facts = transfer.facts(x, every, absent);
                transfer.project(y, facts, try_presence, share, &mut status);
            }
        }
        if !status.required {
            if !status.possible {
                bill.empty += 1;
            } else if !status.imperfect {
                bill.certain += 1;
            } else {
                bill.covered += 1;
            }
            bill.subtrees += span.bytes;
            bill.rows += span.rows;
        }
        Ok(status.required)
    }

    pub(super) fn resolve<R: Read + Seek>(
        &mut self,
        archive: &mut Archive<R>,
        span: Span,
        traffic: &mut Traffic,
        transcript: &mut Proofs,
        plan: Propagation,
        held: usize,
    ) -> io::Result<()> {
        let mut children = archive.classify(span, traffic, |entry, span, mask, _| {
            self.intersects(entry)
                .then_some(Child { entry, span, mask })
        })?;
        let retained_bytes = held + children.capacity() * size_of::<Child>();
        transcript.claims.peak = transcript.claims.peak.max(retained_bytes);
        let again = plan == Propagation::Siblings;
        if again {
            // Publish all sibling guarantees before committing any read.
            let mut retained = 0;
            for i in 0..children.len() {
                let child = children[i];
                if self.needs_child(
                    child,
                    plan,
                    false,
                    &mut transcript.claims,
                    &mut traffic.local,
                )? {
                    children[retained] = child;
                    retained += 1;
                }
            }
            children.truncate(retained);
        }
        for child in children {
            if self.needs_child(
                child,
                plan,
                again,
                &mut transcript.claims,
                &mut traffic.local,
            )? {
                self.visit(
                    archive,
                    child.span,
                    traffic,
                    transcript,
                    plan,
                    retained_bytes,
                )?;
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests;
