//! COUNT(*) for two patterns sharing one endpoint with distinct
//! free tail variables. Coalesce local degree runs in global ID order.
//! Overlapping endpoint intervals can share one physical read without
//! bridging a gap in the pending-key bound.
mod queue;
use super::{directory::Section, Archive, Entry, Relation, Span, Traffic};
use crate::paged::guard;
use queue::{Queue, Step};
use std::io::{self, Read, Seek};

type Mapping = (usize, Box<[u64]>);
type Legs = [(u64, bool); 2];

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(crate) enum DegreePlan {
    Separate,
    Once,
    Overlap,
    Infer,
    Natural,
    Grouped(crate::adaptive::Grouping),
}

#[derive(Default)]
pub(crate) struct DegreeStats {
    pub(crate) rows: [u64; 2],
    pub(crate) joined: u128,
    pub(crate) common: u64,
    pub(crate) descriptor_rows: u128,
    pub(crate) owner_rows: u128,
    pub(crate) matrix_rows: u128,
    pub(crate) separated: u64,
    pub(crate) coalesced: u64,
    pub(crate) natural: crate::adaptive::Natural,
}

impl DegreeStats {
    fn settle(
        &mut self,
        id: u64,
        mass: [u64; 2],
        emit: &mut impl FnMut(u64, [u64; 2]),
    ) -> io::Result<()> {
        for (sum, n) in self.rows.iter_mut().zip(mass) {
            *sum = sum
                .checked_add(n)
                .ok_or_else(|| io::Error::other("degree total overflow"))?;
        }
        self.common += u64::from(!mass.contains(&0));
        let product = u128::from(mass[0]) * u128::from(mass[1]);
        self.joined = self
            .joined
            .checked_add(product)
            .ok_or_else(|| io::Error::other("join overflow"))?;
        emit(id, mass);
        Ok(())
    }
}

struct Sweep<'a> {
    legs: Legs,
    plan: DegreePlan,
    t: &'a mut Traffic,
    queue: Queue,
    bill: DegreeStats,
}

fn capacity(e: Entry, axis: usize) -> u128 {
    u128::from(e.high[axis] - e.low[axis]) + 1
}

fn legs(mask: u8) -> impl Iterator<Item = usize> {
    (0..2).filter(move |&i| mask & (1 << i) != 0)
}

impl Sweep<'_> {
    fn axis(&self, i: usize) -> usize {
        2 * usize::from(self.legs[i].1)
    }

    fn on_axis(&self, mask: u8, axis: usize) -> u8 {
        legs(mask)
            .filter(|&i| self.axis(i) == axis)
            .fold(0, |m, i| m | (1 << i))
    }

    /// Constant selected IDs or complete rectangles are exact with
    /// only a pure-predicate descriptor. This also applies above leaves.
    fn remaining(&mut self, e: Entry, rows: u64, mask: u8) -> u8 {
        let mut needed = 0;
        for i in legs(mask) {
            if !e.contains(1, self.legs[i].0) {
                continue;
            }
            let side = self.axis(i);
            if matches!(
                self.plan,
                DegreePlan::Infer | DegreePlan::Natural | DegreePlan::Grouped(_)
            ) && e.low[1] == e.high[1]
            {
                let d = capacity(e, side);
                let full = u128::from(rows).is_multiple_of(d)
                    && u128::from(rows) / d == capacity(e, 2 - side);
                if d == 1 || full {
                    self.queue
                        .dense([e.low[side], e.high[side]], rows / d as u64, 1 << i, self.t);
                    self.bill.descriptor_rows += u128::from(rows);
                    continue;
                }
            }
            needed |= 1 << i;
        }
        needed
    }

    /// A lent domain supplies the exact distinct count d. With n=d
    /// all weights are one. With n=d*w every row occupies all w
    /// possible opposite labels, so both degree runs are recoverable.
    fn infer(&mut self, e: Entry, n: u64, mask: u8, labels: &mut Option<Mapping>) -> u8 {
        let Some((axis, ids)) = labels else {
            return mask;
        };
        let d = ids.len() as u64;
        let other = 2 - *axis;
        let full = n.is_multiple_of(d) && u128::from(n / d) == capacity(e, other);
        if n != d && !full {
            return mask;
        }
        let same = self.on_axis(mask, *axis);
        let rest = mask & !same;
        debug_assert!(same != 0);
        let (_, ids) = labels.take().unwrap();
        self.queue.uniform(ids, n / d, same, self.t);
        self.bill.owner_rows += u128::from(n) * u128::from(same.count_ones());
        if full && rest != 0 {
            self.queue
                .dense([e.low[other], e.high[other]], d, rest, self.t);
            self.bill.owner_rows += u128::from(n);
            return 0;
        }
        rest
    }

    fn submit(&mut self, e: Entry, span: Span, mask: u8, mut labels: Option<Mapping>) {
        let mask = if matches!(
            self.plan,
            DegreePlan::Infer | DegreePlan::Natural | DegreePlan::Grouped(_)
        ) {
            self.infer(e, span.rows, mask, &mut labels)
        } else {
            mask
        };
        if mask == 0 {
            return;
        }
        let (a, b) = (self.axis(0), self.axis(1));
        if mask == 3
            && self.plan != DegreePlan::Once
            && (e.high[a] < e.low[b] || e.high[b] < e.low[a])
        {
            // A shared read would bind disjoint coordinate ranges.
            // Exactly one side can need a particular lent axis.
            self.bill.separated += 1;
            for i in 0..2 {
                let axis = self.axis(i);
                let map = labels.take_if(|(side, _)| *side == axis);
                self.queue.open(e.low[axis], 1 << i, span, map, self.t);
            }
        } else {
            self.bill.coalesced += u64::from(mask == 3);
            let low = legs(mask).map(|i| e.low[self.axis(i)]).min().unwrap();
            self.queue.open(low, mask, span, labels, self.t);
        }
    }

    fn expand<R: Read + Seek>(
        &mut self,
        archive: &mut Archive<R>,
        span: Span,
        mask: u8,
    ) -> io::Result<()> {
        for item in archive.sections(span, self.t)? {
            match item {
                Section::Independent(entry, child) => {
                    let needed = self.remaining(entry, child.rows, mask);
                    self.submit(entry, child, needed, None);
                }
                Section::Group(group) => {
                    let axis = group.axis();
                    let mut cached = None;
                    for (i, (entry, child)) in group.strips(archive.cap).enumerate() {
                        let needed = self.remaining(entry, child.rows, mask);
                        // The companion-axis marginal is invariant under
                        // an unknown renaming of the opposite labels.
                        let labels = if self.on_axis(needed, axis) == 0 {
                            None
                        } else {
                            if cached.is_none() {
                                let lists = archive.labels(&group, self.t)?;
                                self.t.local.buffered +=
                                    lists.iter().map(|v| v.len() as u64).sum::<u64>();
                                cached = Some(lists);
                            }
                            let ids = std::mem::take(&mut cached.as_mut().unwrap()[i]);
                            Some((axis, ids.into_boxed_slice()))
                        };
                        self.submit(entry, child, needed, labels);
                    }
                }
            }
        }
        Ok(())
    }

    fn matrix<R: Read + Seek>(
        &mut self,
        archive: &mut Archive<R>,
        span: Span,
        mask: u8,
        map: Option<Mapping>,
    ) -> io::Result<()> {
        let aliases = mask == 3 && self.legs[0] == self.legs[1];
        let requested =
            [0, 1].map(|i| (mask & (1 << i) != 0 && (!aliases || i == 0)).then_some(self.legs[i]));
        let counts = if matches!(self.plan, DegreePlan::Natural | DegreePlan::Grouped(_)) {
            let image = archive.image(span, self.t)?;
            Relation::natural_degrees(&image, requested, &mut self.t.local, &mut self.bill.natural)?
        } else {
            let leaf = archive.leaf(span, self.t)?;
            requested.map(|leg| {
                let mut pairs = Vec::new();
                if let Some((p, reverse)) = leg {
                    if let Some(rect) = leaf.rectangle(p, &mut self.t.local) {
                        rect.degrees(reverse, &mut self.t.local, |k, n| pairs.push((k, n)));
                    }
                }
                pairs
            })
        };
        for (i, mut pairs) in counts.into_iter().enumerate() {
            if pairs.is_empty() {
                continue;
            }
            let active = if aliases { mask } else { 1 << i };
            if let Some((_, ids)) = map.as_ref().filter(|(side, _)| *side == self.axis(i)) {
                guard(ids.len() == pairs.len())?;
                for (j, (key, _)) in pairs.iter_mut().enumerate() {
                    guard(*key == j as u64)?;
                    *key = ids[j];
                }
            }
            guard(pairs.windows(2).all(|w| w[0].0 < w[1].0))?;
            self.bill.matrix_rows += pairs.iter().map(|r| u128::from(r.1)).sum::<u128>()
                * u128::from(active.count_ones());
            self.queue.pairs(pairs, active, self.t);
        }
        Ok(())
    }

    fn run<R: Read + Seek>(
        mut self,
        archive: &mut Archive<R>,
        mut emit: impl FnMut(u64, [u64; 2]),
    ) -> io::Result<DegreeStats> {
        if archive.root.rows == 0 {
            return Ok(self.bill);
        }
        if self.plan == DegreePlan::Separate {
            for mask in [1, 2] {
                self.queue.open(0, mask, archive.root, None, self.t)
            }
        } else {
            self.queue.open(0, 3, archive.root, None, self.t)
        }
        let mut current = None;
        let mut mass = [0u64; 2];
        while let Some((low, mask, step)) = self.queue.pop(self.t) {
            if let Some(id) = current {
                guard(id <= low)?;
                if id < low {
                    self.bill.settle(id, mass, &mut emit)?;
                    current = None;
                    mass = [0; 2];
                }
            }
            match step {
                Step::Open(span, labels) => {
                    if span.height > 0 {
                        self.expand(archive, span, mask)?
                    } else {
                        self.matrix(archive, span, mask, labels)?;
                    }
                }
                Step::Count(n) => {
                    current = Some(low);
                    for i in legs(mask) {
                        mass[i] = mass[i]
                            .checked_add(n)
                            .ok_or_else(|| io::Error::other("degree overflow"))?;
                    }
                }
            }
        }
        if let Some(id) = current {
            self.bill.settle(id, mass, &mut emit)?;
        }
        Ok(self.bill)
    }
}

/// The bool selects O when true and S otherwise. Emit all ordered
/// nonzero marginal pairs, including IDs absent from one side.
pub(crate) fn degree_join<R: Read + Seek>(
    archive: &mut Archive<R>,
    legs: Legs,
    plan: DegreePlan,
    t: &mut Traffic,
    emit: impl FnMut(u64, [u64; 2]),
) -> io::Result<DegreeStats> {
    let mut bill = DegreeStats::default();
    if let DegreePlan::Grouped(grouping) = plan {
        bill.natural.grouping = grouping;
    }
    Sweep {
        legs,
        plan,
        t,
        queue: Queue::default(),
        bill,
    }
    .run(archive, emit)
}
