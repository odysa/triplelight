//! Each reverse root may sponsor one new witness. Its permanent rank
//! provides a sufficient proof at every later forward root holding the
//! same witness. All secondary structures are optional accelerators.
mod cache;
mod maxima;
mod slots;
mod support;
use super::{END, Layer, Plan, Role, Row, Searches, Slot, Space, Stats, TermId, Visit};
use cache::Memo;
use maxima::Maxima;
use std::fmt::Write;
use support::Directory;

#[derive(Default)]
pub(super) struct Work {
    assignments: u64,
    unowned: u64,
    conflicts: u64,
    ordering: u64,
    jumps: u64,
    alternations: u64,
    full: u64,
    locks: u64,
    dense_jumps: u64,
    labels: u64,
    postings: u64,
    layers: u64,
    bytes: u64,
    exposures: u64,
    limited: bool,
    released: Option<[u64; 2]>,
    started: bool,
    mask: cache::Work,
    slots: slots::Work,
}

impl Work {
    pub(super) fn record(&self, out: &mut String) {
        if !self.started {
            return;
        }
        self.mask.record(out);
        self.slots.record(out);
        if self.limited {
            write!(out, r#","rank_limited_at":{}"#, self.exposures).unwrap();
        }
        write!(out, r#","rank_released":{}"#, self.released.is_some()).unwrap();
        if let Some([events, calls]) = self.released {
            write!(
                out,
                r#","rank_released_after":{events},"rank_released_calls":{calls}"#
            )
            .unwrap();
        }
        write!(
            out,
            r#","rank_assignments":{},"rank_cached_new":{},"rank_conflicts":{},"rank_order":{}"#,
            self.assignments, self.unowned, self.conflicts, self.ordering
        )
        .unwrap();
        write!(out,r#","rank_jumps":{},"rank_alternations":{},"rank_full":{},"rank_locks":{},"rank_dense_jumps":{}"#,self.jumps,self.alternations,self.full,self.locks,self.dense_jumps).unwrap();
        write!(out,r#","rank_labels":{},"rank_postings":{},"rank_layers":{},"rank_bytes":{},"rank_limited":{}"#,self.labels,self.postings,self.layers,self.bytes,self.limited || self.released.is_some()).unwrap();
    }
}

/// Track the union of consecutive ranks reached by the current row.
/// Each insertion corresponds to one distinct forward discovery.
struct Intervals {
    active: Layer,
    touched: Vec<u32>,
}
impl Intervals {
    fn new(n: usize, space: &Space<'_>) -> Option<Self> {
        let mut active = Layer::default();
        active.prepare(n, space)?;
        let mut touched = Vec::new();
        touched.try_reserve_exact(n).ok()?;
        Some(Self { active, touched })
    }

    fn include(&mut self, rank: u32, space: &Space<'_>) {
        if self.active.interval(rank - 1).is_none() {
            self.active.erase(rank - 1, space);
            self.touched.push(rank - 1);
        }
    }

    fn reset(&mut self, space: &Space<'_>) {
        self.active.reset(&mut self.touched, space)
    }
    fn containing(&self, rank: u32) -> Option<(u32, u32)> {
        self.active.interval(rank - 1).map(|(a, b)| (a + 1, b))
    }
}

#[derive(Default)]
struct Progress {
    through: u32,
    full: bool,
    lock: Option<usize>,
    ranked: bool,
    reached: u32,
}

pub(super) struct Ranked {
    reserved: u64,
    directory: Directory,
    maxima: Maxima,
    promoted: Vec<TermId>,
    intervals: Option<Intervals>,
    plan: Plan,
    memo: Option<Memo>,
    row: Progress,
}

impl Ranked {
    /// Every prior skip has already been paid or certified. Dropping
    /// the acceleration structure changes only future lookup costs.
    pub(super) fn protect(
        index: &mut Option<Self>,
        pages: u64,
        checkpoint: [u64; 2],
        stats: &mut Work,
        space: &mut Space<'_>,
    ) {
        if space.yield_index(pages, index, |r| {
            stats.bytes + r.reserved + stats.slots.bytes() + r.memo.as_ref().map_or(0, Memo::bytes)
        }) {
            stats.released = Some(checkpoint);
        }
    }

    pub(super) fn charge(plan: Plan, n: usize) -> usize {
        if !plan.ranked() {
            return 0;
        }
        let runs = plan == Plan::Runs;
        Maxima::charge(n, runs)
            + if plan.masked() { 256 } else { 0 }
            + n * size_of::<TermId>()
            + if runs {
                Layer::charge(n) + n * size_of::<u32>()
            } else {
                0
            }
    }

    pub(super) fn new(plan: Plan, n: usize, space: &Space<'_>) -> Option<Self> {
        let runs = plan == Plan::Runs;
        let mut promoted = Vec::new();
        promoted.try_reserve_exact(n).ok()?;
        Some(Self {
            reserved: Self::charge(plan, n) as u64,
            maxima: Maxima::new(n, runs, plan.packed(), space)?,
            plan,
            memo: plan.masked().then(|| Memo::new(plan)),
            promoted,
            directory: Directory::new(plan, n),
            intervals: if runs {
                Some(Intervals::new(n, space)?)
            } else {
                None
            },
            row: Progress::default(),
        })
    }

    pub(super) fn prime(
        &mut self,
        slots: &[Slot],
        walks: &Searches<'_>,
        stats: &mut Work,
        space: &mut Space<'_>,
    ) {
        stats.started = true;
        for (k, slot) in slots.iter().enumerate() {
            if k.is_multiple_of(4096) {
                space.check()
            }
            let mut list = walks.after(slot.cursor, END);
            let mut steps = 0usize;
            while let Some((id, v)) = list {
                steps += 1;
                if steps.is_multiple_of(4096) {
                    space.check()
                }
                self.reverse((k as u32, v), None, slots, walks, stats, space);
                list = walks.after(slot.cursor, id);
            }
        }
        self.directory.measure(stats);
    }

    fn reverse(
        &mut self,
        (k, v): (u32, TermId),
        row: Option<Row>,
        slots: &[Slot],
        walks: &Searches<'_>,
        stats: &mut Work,
        space: &mut Space<'_>,
    ) {
        if stats.limited {
            return;
        }
        stats.exposures += 1;
        let unowned = self.maxima.at(k) == END;
        let Some(rank) = self.directory.add((k, v), unowned, slots, walks, space) else {
            stats.limited = true;
            return;
        };
        if unowned && rank != 0 {
            self.maxima.lower(k, rank);
            stats.assignments += 1;
            if let Some(row) = row {
                self.remap(rank, row.cursor, slots, walks, stats, space);
            }
        }
        if let Some(row) = row
            && walks.arrived(row.cursor, v).is_some()
        {
            self.directory.cover(v, &mut self.row, stats);
        }
    }

    fn remap(
        &mut self,
        rank: u32,
        row: Role,
        slots: &[Slot],
        walks: &Searches<'_>,
        stats: &mut Work,
        space: &mut Space<'_>,
    ) {
        if !self.plan.adaptive_slots() {
            return;
        }
        let initial = stats.slots.bytes() == 0;
        // Once every live row has the same first label, a column that
        // already reaches it can never be an exception. Its weight still
        // belongs to the provisional row sum, only its rank is hidden.
        let common = if stats.slots.discount(rank, self.plan) {
            walks.common_first(row, space)
        } else {
            None
        };
        let passive =
            |k: usize| common.is_some_and(|v| walks.arrived(slots[k].cursor, v).is_some());
        if !self
            .maxima
            .admit(rank, self.plan, &mut stats.slots, space, passive)
        {
            return;
        }
        if initial && let Some(memo) = &mut self.memo {
            stats
                .slots
                .discarded(memo.invalidate(&mut stats.mask, space));
        }
        // The current row may already have reached newly encoded
        // witnesses before this nomination or reverse purchase.
        self.row.reached = 0;
        for (i, &v) in self.promoted.iter().enumerate() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let bit = self.maxima.bit(i as u32 + 1);
            if bit != 0 && walks.arrived(row, v).is_some() {
                self.row.reached |= bit;
            }
        }
    }

    fn include(&mut self, rank: u32, space: &Space<'_>) {
        if self.plan.packed() {
            self.row.reached |= self.maxima.bit(rank);
        } else if let Some(intervals) = &mut self.intervals {
            intervals.include(rank, space)
        }
    }

    fn forward(
        &mut self,
        role: Role,
        mut mark: u32,
        walks: &Searches<'_>,
        stats: &mut Work,
        space: &Space<'_>,
    ) {
        let mut steps = 0usize;
        while let Some((id, v)) = walks.after(role, mark) {
            steps += 1;
            if steps.is_multiple_of(4096) {
                space.check()
            }
            mark = id;
            self.directory.cover(v, &mut self.row, stats);
            if (self.plan.packed() || self.intervals.is_some())
                && let Some(rank) = self.directory.rank(v)
            {
                self.include(rank, space);
            }
        }
    }

    pub(super) fn begin(
        &mut self,
        row: Row,
        walks: &Searches<'_>,
        stats: &mut Work,
        space: &Space<'_>,
    ) {
        self.row = Progress::default();
        if let Some(intervals) = &mut self.intervals {
            intervals.reset(space)
        }
        self.forward(row.cursor, END, walks, stats, space);
    }

    pub(super) fn retire(&mut self, k: u32) {
        self.maxima.lower(k, 0)
    }

    /// Nominate only on a column without an owner. The scan of its
    /// retained reverse tape can therefore occur at most once.
    pub(super) fn observe(
        &mut self,
        slots: &[Slot],
        visit: &Visit,
        walks: &Searches<'_>,
        stats: &mut Stats,
        space: &mut Space<'_>,
    ) -> Option<()> {
        let k = visit.k;
        let slot = slots[k as usize];
        let row = visit.row;
        let work = &mut stats.rank;
        let mut mark = visit.prior[1];
        let mut steps = 0usize;
        while let Some((id, v)) = walks.after(slot.cursor, mark) {
            steps += 1;
            if steps.is_multiple_of(4096) {
                space.check()
            }
            mark = id;
            self.reverse((k, v), Some(row), slots, walks, work, space);
        }
        self.forward(row.cursor, visit.prior[0], walks, work, space);
        self.directory.measure(work);
        if work.limited || !visit.deep(slot, walks) {
            return Some(());
        }
        let rank = self.maxima.at(k);
        if rank != END {
            if !visit.paid {
                if walks
                    .arrived(row.cursor, self.promoted[rank as usize - 1])
                    .is_some()
                {
                    work.ordering += 1
                } else {
                    work.conflicts += 1
                }
            }
            return Some(());
        }
        let vertex = walks.reverse_witness(row.cursor, slot.cursor, space)?;
        self.promoted.push(vertex);
        let rank = self.promoted.len() as u32;
        self.directory
            .assign(vertex, rank, &mut self.maxima, work, space)?;
        debug_assert_eq!(self.maxima.at(k), rank);
        self.remap(rank, row.cursor, slots, walks, work, space);
        self.include(rank, space);
        stats.promotions += 1;
        work.unowned += u64::from(!visit.paid);
        Some(())
    }

    pub(super) fn candidate(
        &mut self,
        start: u32,
        first: TermId,
        local: impl Fn(u32) -> bool,
        stats: &mut Work,
        space: &mut Space<'_>,
    ) -> Option<u32> {
        let memo = self.memo.as_mut()?;
        if !memo.active(stats.alternations) {
            return None;
        }
        Some(memo.first(
            &self.maxima,
            (first, start, self.row.reached),
            local,
            &mut stats.mask,
            space,
        ))
    }

    pub(super) fn complete(&self) -> bool {
        self.row.full
    }

    /// In prefix mode only the first consecutive ranks can hide
    /// columns. Run mode uses the interval containing this rank.
    /// Packed mode combines up to 31 exact ranks in one search.
    /// Exact leaf membership still handles a larger rank individually.
    pub(super) fn skip(
        &mut self,
        k: u32,
        start: u32,
        row: Row,
        walks: &Searches<'_>,
        stats: &mut Work,
        space: &Space<'_>,
    ) -> Option<u32> {
        if self.row.ranked && k != start {
            stats.alternations += 1
        }
        self.row.ranked = false;
        let rank = self.maxima.at(k);
        let next = if self.plan.packed() {
            let bit = self.maxima.bit(rank);
            let reached = if bit != 0 {
                self.row.reached & bit != 0
            } else {
                rank != 0
                    && rank != END
                    && walks
                        .arrived(row.cursor, self.promoted[rank as usize - 1])
                        .is_some()
            };
            reached.then(|| self.maxima.uncovered(k + 1, self.row.reached))
        } else if let Some(intervals) = &self.intervals {
            intervals
                .containing(rank)
                .map(|(lo, hi)| self.maxima.outside(k + 1, lo, hi))
        } else {
            while let Some(&v) = self.promoted.get(self.row.through as usize) {
                if walks.arrived(row.cursor, v).is_none() {
                    break;
                }
                if self.row.through.is_multiple_of(4096) {
                    space.check()
                }
                self.row.through += 1;
            }
            (rank <= self.row.through).then(|| self.maxima.outside(k + 1, 1, self.row.through))
        };
        if let Some(next) = next {
            stats.jumps += 1;
            self.row.ranked = true;
            return Some(next);
        }
        if let Some(index) = self.row.lock
            && let Some(j) = self.directory.missing(index, k)
        {
            stats.dense_jumps += 1;
            return Some(j);
        }
        None
    }
}
