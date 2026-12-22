//! Disjoint exterior certificates over a bag product. Walks keep their
//! ordinary paired prefixes. Only the choice of *which* unresolved cell
//! to inspect and how many cells a proof settles are different.
//!
//! A column starts pending, can acquire one immutable first-exterior
//! label and is removed on reverse exhaustion. A row processes labelled
//! groups first. Columns migrating from pending never need a second
//! visit during that row. Empty groups leave the active list in O(1).
mod weighted;
pub(in crate::path) use weighted::{Weighted, sweep};

use super::{
    Cells, Crj, Mark, TermId,
    labels::{Labels, Pending},
};
use crate::id_hash::IdMap;
use std::sync::OnceLock;

const NONE: usize = usize::MAX;
const PENDING: usize = 0;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(in crate::path) enum Strategy {
    Cells,
    Contact,
    ContactLive,
    ContactGroups,
    ContactRetire,
    ContactForecast,
    ContactRent,
    ContactPaid,
    ContactReplay,
    ContactFull,
    ContactRestore,
    ContactSorted,
    ContactWindow,
    ContactCompact,
    ContactReclaim,
    ContactStream,
    ContactTrim,
    ContactRobin,
    ContactSaturate,
    ContactPoints,
    ContactLabels,
    ContactMixed,
    ContactPark,
    ContactThread,
    ContactWide,
    ContactTwin,
    ContactRecover,
    ContactFrontier,
    ContactPivot,
    ContactDouble,
    ContactPrefix,
    ContactUniversal,
    ContactDense,
    ContactRuns,
    ContactBits,
    ContactCache,
    ContactBranch,
    ContactFold,
    ContactSwitch,
    Retire,
    Hub,
    Matching,
    Two,
    TwoMatched,
}

impl Strategy {
    /// Weighted factors have a checked, strictly increasing key order.
    /// A flat occurrence bag cannot use this representation.
    fn ordered(self) -> bool {
        matches!(
            self,
            Self::ContactSorted | Self::ContactCompact | Self::ContactReclaim
                | Self::ContactStream | Self::ContactTrim | Self::ContactRobin | Self::ContactSaturate
                | Self::ContactPoints | Self::ContactLabels | Self::ContactMixed
                | Self::ContactPark | Self::ContactThread | Self::ContactWide
                | Self::ContactTwin | Self::ContactRecover
        )
    }

    fn contact(self) -> Option<super::search::ContactPlan> {
        use super::search::ContactPlan;
        match self {
            Self::Contact => Some(ContactPlan::Sample),
            Self::ContactLive => Some(ContactPlan::Live),
            Self::ContactGroups => Some(ContactPlan::Groups),
            Self::ContactRetire => Some(ContactPlan::Retire),
            Self::ContactForecast => Some(ContactPlan::Forecast),
            Self::ContactRent => Some(ContactPlan::Rent),
            Self::ContactPaid => Some(ContactPlan::Paid),
            Self::ContactReplay => Some(ContactPlan::Replay),
            Self::ContactFull => Some(ContactPlan::Full),
            Self::ContactRestore => Some(ContactPlan::Restore),
            Self::ContactSorted => Some(ContactPlan::Sorted),
            Self::ContactWindow => Some(ContactPlan::Window),
            Self::ContactCompact => Some(ContactPlan::Compact),
            Self::ContactReclaim => Some(ContactPlan::Reclaim),
            Self::ContactStream => Some(ContactPlan::Stream),
            Self::ContactTrim => Some(ContactPlan::Trim),
            Self::ContactRobin => Some(ContactPlan::Robin),
            Self::ContactSaturate => Some(ContactPlan::Saturate),
            Self::ContactPoints => Some(ContactPlan::Points),
            Self::ContactLabels => Some(ContactPlan::Labels),
            Self::ContactMixed => Some(ContactPlan::Mixed),
            Self::ContactPark => Some(ContactPlan::Park),
            Self::ContactThread => Some(ContactPlan::Thread),
            Self::ContactWide => Some(ContactPlan::Wide),
            Self::ContactTwin => Some(ContactPlan::Twin),
            Self::ContactRecover => Some(ContactPlan::Recover),
            Self::ContactFrontier => Some(ContactPlan::Frontier),
            Self::ContactPivot => Some(ContactPlan::Pivot),
            Self::ContactDouble => Some(ContactPlan::Double),
            Self::ContactPrefix => Some(ContactPlan::Prefix),
            Self::ContactUniversal => Some(ContactPlan::Universal),
            Self::ContactDense => Some(ContactPlan::Dense),
            Self::ContactRuns => Some(ContactPlan::Runs),
            Self::ContactBits => Some(ContactPlan::Bits),
            Self::ContactCache => Some(ContactPlan::Cache),
            Self::ContactBranch => Some(ContactPlan::Branch),
            Self::ContactFold => Some(ContactPlan::Fold),
            Self::ContactSwitch => Some(ContactPlan::Switch),
            _ => None,
        }
    }
}

/// A malformed request must never silently run the uncapped plan.
pub(in crate::path) fn strip_slots() -> Option<usize> {
    static SLOTS: OnceLock<Option<usize>> = OnceLock::new();
    *SLOTS.get_or_init(|| {
        std::env::var_os("TL_CRJ_STRIP")
            .map(|s| s.to_str().and_then(|n| n.parse().ok()).unwrap_or(0))
    })
}

fn strip_retirement(slots: Option<usize>) -> bool {
    static RETIRE: OnceLock<bool> = OnceLock::new();
    slots.is_some()
        && *RETIRE.get_or_init(|| std::env::var("TL_CRJ_STRIP_RETIRE").as_deref() == Ok("1"))
}

struct Axis {
    keys: Vec<TermId>,
    mass: Vec<u64>,
    rank: IdMap<usize>,
}

impl Axis {
    fn new(values: &[TermId], check: impl Fn()) -> Self {
        Self::collect(values.iter().map(|&id| (id, 1)), None, false, check)
            .expect("a flat axis contains exactly one occurrence per entry")
    }

    // Validate the producer's checked mass while building the index.
    // Flat inputs may repeat keys and have unit weights by construction.
    fn collect(
        values: impl ExactSizeIterator<Item = (TermId, u64)>,
        mut expected: Option<u128>,
        ordered: bool,
        check: impl Fn(),
    ) -> Option<Self> {
        let mut axis = Self {
            keys: Vec::with_capacity(values.len()),
            mass: Vec::with_capacity(values.len()),
            rank: IdMap::default(),
        };
        if ordered {
            expected?;
        } else {
            axis.rank.reserve(values.len());
        }
        for (i, (key, weight)) in values.enumerate() {
            if i.is_multiple_of(4096) {
                check()
            }
            if let Some(total) = &mut expected {
                if key == crate::UNBOUND || weight == 0 || axis.keys.last().is_some_and(|&k| k >= key) {
                    return None;
                }
                *total = total.checked_sub(u128::from(weight))?;
            }
            if ordered {
                axis.keys.push(key);
                axis.mass.push(weight);
                continue;
            }
            let j = *axis.rank.entry(key).or_insert_with(|| {
                axis.keys.push(key);
                axis.mass.push(0);
                axis.keys.len() - 1
            });
            axis.mass[j] += weight;
        }
        (expected.unwrap_or(0) == 0).then_some(axis)
    }

    fn shore(&self) -> super::Shore<'_> {
        super::Shore::new(&self.keys, &self.mass, &self.rank)
    }

    fn band(&self, start: usize, end: usize, retire: bool) -> Band<'_> {
        Band {
            keys: &self.keys[start..end],
            mass: &self.mass[start..end],
            rank: &self.rank,
            suffix: if retire { &self.mass[end..] } else { &[] },
            start,
        }
    }
}

/// A strip borrows the global dictionary so every replay uses exactly
/// the same definition of an exterior witness. For an arrival scan,
/// convert a global rank to the current strip or the remaining
/// suffix. Only a scheduler retiring entire rows lends the suffix.
#[derive(Clone, Copy)]
struct Band<'a> {
    keys: &'a [TermId],
    mass: &'a [u64],
    rank: &'a IdMap<usize>,
    suffix: &'a [u64],
    start: usize,
}

/// When enabled, each row owns a successor rank. Unlinking an
/// exhausted row and testing membership during a later column scan
/// both take constant time. The plain schedule allocates no links.
#[derive(Default)]
struct LiveRows {
    links: Vec<usize>,
    head: usize,
    current: usize,
    previous: usize,
}

impl LiveRows {
    fn retained(n: usize, check: impl Fn()) -> Option<Self> {
        let mut rows = Self::default();
        rows.links.try_reserve_exact(n).ok()?;
        for i in 0..n {
            if i.is_multiple_of(4096) {
                check()
            }
            rows.links.push(i + 1);
        }
        Some(rows)
    }

    fn rewind(&mut self) {
        self.current = self.head;
        self.previous = NONE;
    }

    fn pending(&self, rank: usize) -> bool {
        rank >= self.current && self.links.get(rank) != Some(&NONE)
    }

    fn advance(&mut self, exhausted: bool) -> bool {
        let i = self.current;
        let Some(link) = self.links.get_mut(i) else {
            self.current += 1;
            return false;
        };
        self.current = *link;
        if exhausted {
            *link = NONE;
            if self.previous == NONE {
                self.head = self.current
            } else {
                self.links[self.previous] = self.current
            }
        } else {
            self.previous = i;
        }
        exhausted
    }
}

struct Column {
    mark: Mark,
    group: usize,
    visited: usize,
    next: usize,
}

struct Group {
    first: usize,
    last: usize,
    mass: u64,
    label: Option<TermId>,
}

impl Group {
    fn new(label: Option<TermId>) -> Self {
        Self {
            label,
            first: NONE,
            last: NONE,
            mass: 0,
        }
    }
}

/// Column ordinals and group ordinals are stable. Each column owns its
/// link, so migration and retirement cannot allocate a membership node.
struct Partition {
    columns: Vec<Column>,
    groups: Vec<Group>,
    labels: IdMap<usize>,
    active: Vec<usize>,
}

impl Partition {
    fn new(targets: Band<'_>, check: impl Fn()) -> Self {
        let m = targets.keys.len();
        let mut state = Self {
            columns: Vec::with_capacity(m),
            groups: Vec::with_capacity(m + 1),
            labels: IdMap::default(),
            active: Vec::with_capacity(m),
        };
        state.labels.reserve(m);
        state.groups.push(Group::new(None));
        for (j, &weight) in targets.mass.iter().enumerate() {
            if j.is_multiple_of(4096) {
                check()
            }
            state.columns.push(Column {
                mark: None,
                group: NONE,
                visited: NONE,
                next: NONE,
            });
            state.attach(j, PENDING, weight);
        }
        state
    }

    fn attach(&mut self, j: usize, id: usize, weight: u64) {
        let g = &mut self.groups[id];
        if g.first == NONE {
            g.first = j;
            if id != PENDING {
                self.active.push(id)
            }
        } else {
            self.columns[g.last].next = j;
        }
        g.last = j;
        g.mass += weight;
        self.columns[j].group = id;
        self.columns[j].next = NONE;
    }

    fn detach(&mut self, j: usize, previous: usize, weight: u64) {
        let col = &mut self.columns[j];
        let g = &mut self.groups[col.group];
        col.group = NONE;
        if g.last == j {
            g.last = previous
        }
        g.mass -= weight;
        if previous == NONE {
            g.first = col.next
        } else {
            self.columns[previous].next = col.next
        }
    }

    fn classify(&mut self, j: usize, label: TermId, weight: u64) {
        let id = *self.labels.entry(label).or_insert_with(|| {
            self.groups.push(Group::new(Some(label)));
            self.groups.len() - 1
        });
        self.attach(j, id, weight);
    }
}

#[derive(Default)]
struct Tally {
    answers: u64,
    bulk: u64,
    scanned: u64,
    future: u64,
}

impl Tally {
    /// A reverse exhaustion settles only still-live rows. A forward
    /// exhaustion in a previous strip already paid its entire suffix.
    fn column(
        &mut self,
        batch: &Crj<'_>,
        rows: &LiveRows,
        sources: &Axis,
        target: TermId,
        weight: u64,
    ) {
        for v in batch.arrivals(target, true) {
            self.scanned += 1;
            if let Some(&r) = sources.rank.get(&v)
                && rows.pending(r)
            {
                self.answers += sources.mass[r] * weight;
            }
        }
    }

    /// Inside the current strip the selector owns the unpaid cells.
    /// Every target to its right is still untouched for this row.
    fn row(
        &mut self,
        batch: &Crj<'_>,
        rows: &LiveRows,
        sources: &Axis,
        targets: Band<'_>,
        unpaid: impl Fn(usize) -> bool,
    ) {
        let i = rows.current;
        for v in batch.arrivals(sources.keys[i], false) {
            self.scanned += 1;
            let Some(&rank) = targets.rank.get(&v) else {
                continue;
            };
            let Some(j) = rank.checked_sub(targets.start) else {
                continue;
            };
            if j < targets.keys.len() {
                if unpaid(j) {
                    self.answers += sources.mass[i] * targets.mass[j];
                }
            } else if let Some(&mass) = targets.suffix.get(j - targets.keys.len()) {
                let contribution = sources.mass[i] * mass;
                self.answers += contribution;
                self.future += contribution;
            }
        }
    }
}

/// At most one column and one group per target occurrence. Allow
/// two key directories and the group map at < 50% occupancy,
/// both input arrays, all links, ranks, weights and live ordinals.
/// Raw scans may minimize the retained frontier by flipping the strip.
/// A planned product already has a chosen physical orientation.
#[derive(Clone, Copy)]
enum Order { Narrow, Directed }

fn factor_reservation(n: u64, m: u64, strategy: Strategy, slots: Option<usize>) -> Option<u64> {
    reservation([n, m], strategy, slots, Order::Narrow)
}

fn reservation([n, m]: [u64; 2], strategy: Strategy, slots: Option<usize>, order: Order) -> Option<u64> {
    let total = n.checked_add(m)?;
    if total > 1 << 24 {
        return None;
    }
    let retained = match order { Order::Narrow => n.min(m), Order::Directed => m };
    let columns = slots.map_or(m, |k| retained.min(k.saturating_sub(1) as u64));
    let extra = if strategy.contact().is_some() {
        // A fixed representative sample and the receipt fit in 2 KiB.
        // Instead of a linked partition, the existing 128-byte per-key
        // headroom covers one prepaid column ordinal per row and one
        // first-neighbor frequency map and live link per column.
        2048
    } else if matches!(strategy, Strategy::Two | Strategy::TwoMatched) {
        // A column can have only one singleton group, one permanent
        // pair and two incidences. Include spare hash capacity, dense
        // list growth, temporary restorations and all forward labels.
        4096 * columns + 4096
    } else {
        0
    };
    // Two 8-byte axis arrays, raw IDs, the ID directory with slack and
    // control bytes fit in 128 bytes per occurrence. The remaining 128
    // cover the linked partition, groups and directory per live column.
    let base = if strategy.ordered() {
        // Checked key and mass arrays need 16 bytes per term, plus
        // 4 per unmatched probe reservation. The smaller shore holds
        // first arrivals, links and the frequency map. Keep 128 bytes
        // per column for this even when most columns share one key.
        32 * total + 128 * n.min(m)
    } else if slots.is_some() {
        128 * (total + columns)
    } else {
        256 * total
    };
    let successors = if strip_retirement(slots) {
        n.max(m) * size_of::<usize>() as u64
    } else {
        0
    };
    Some(512 + base + extra + successors)
}

/// Reserve at most half the available query memory for a speculative
/// two-label index. This is a planning estimate. Every actual allocation
/// still goes through the budget, including search frontiers.
pub(in crate::path) fn select(
    [n, m]: [u64; 2],
    available: u64,
    forced: Option<usize>,
) -> (Strategy, Option<usize>) {
    let fits = |plan, slots| factor_reservation(n, m, plan, slots)
        .is_some_and(|bytes| bytes <= available / 2);
    if n.min(m) <= 1 {
        return (Strategy::Retire, forced);
    }
    if let Some(k) = forced {
        let plan = if fits(Strategy::Two, Some(k)) { Strategy::Two } else { Strategy::Retire };
        return (plan, forced);
    }
    if fits(Strategy::TwoMatched, None) {
        return (Strategy::TwoMatched, None);
    }
    // A single-label matching probe needs no complementary index.
    if fits(Strategy::Matching, None) {
        return (Strategy::Matching, None);
    }
    // Try a single transposed strip, then nested powers of two.
    let width = usize::try_from(n.min(m)).unwrap_or(usize::MAX);
    let mut power = width.checked_next_power_of_two().unwrap_or(1 << (usize::BITS - 1));
    while power > 0 {
        let slots = Some(power + 1);
        for strategy in [Strategy::Two, Strategy::Retire] {
            if fits(strategy, slots) { return (strategy, slots); }
        }
        power /= 2;
    }
    // Allow an exact hard-budget attempt even if the planning margin
    // cannot be preserved. No unlimited retry follows a forced cap.
    (Strategy::Retire, Some(2))
}

pub(in crate::path) fn count_product(
    batch: Crj<'_>,
    [n, m]: [u64; 2],
    strategy: Strategy,
    slots: Option<usize>,
    load: impl FnOnce() -> Option<[Vec<TermId>; 2]>,
) -> Option<u64> {
    let rows = usize::try_from(n.checked_mul(m)?).ok()?;
    let product = Product { rows, lengths: [n,m], order: Order::Narrow };
    count_axes(batch, product, strategy, slots, || {
        load().filter(|[a,b]| [a.len() as u64, b.len() as u64] == [n,m])
    }, |items, batch| Some(Axis::new(items, || batch.check())))
}

struct Product {
    rows: usize,
    lengths: [u64; 2],
    order: Order,
}

fn count_axes<I>(
    mut batch: Crj<'_>,
    Product { rows, lengths, order }: Product,
    strategy: Strategy,
    slots: Option<usize>,
    load: impl FnOnce() -> Option<[I; 2]>,
    index: impl Fn(&I, &Crj<'_>) -> Option<Axis>,
) -> Option<u64> {
    // No identity cell needs special handling under a positive
    // closure. Unknown predicates and nullable paths use the row plan.
    let distinct = matches!(order, Order::Directed).then_some(lengths);
    let contact = strategy.contact();
    let cells = if contact.is_some() {
        batch.start_contact()?
    } else {
        batch.start_product(strategy == Strategy::Cells, distinct)?
    };
    let charge = if (strategy.ordered() && !matches!(order, Order::Directed)) || slots
        .is_some_and(|k| k < 2 || contact.is_some() || matches!(strategy, Strategy::Cells | Strategy::Matching | Strategy::TwoMatched))
    {
        Err("policy")
    } else {
        reservation(lengths, strategy, slots, order).ok_or("capacity")
    };
    let complete = batch.staged(charge, slots, load, |batch, [left, right]| {
        let sources = index(&left, batch)?;
        let targets = index(&right, batch)?;
        let total = match (slots, contact) {
            (None, Some(plan)) => {
                let [answers, bulk, scanned] = batch.contact(plan, [sources.shore(), targets.shore()])?;
                Some(Tally { answers, bulk, scanned, future: 0 })
            }
            (None, None) => discharge(
                batch,
                &sources,
                targets.band(0, targets.keys.len(), false),
                strategy,
                cells,
                &mut LiveRows::default(),
            ),
            (Some(k), _) => strips(
                batch,
                &sources,
                &targets,
                strategy,
                k,
                strip_retirement(slots),
                order,
            ),
        }?;
        Some((sources, targets, total))
    });
    let answer = complete.map(|(sources, targets, tally)| {
        batch.record_product(
            [&sources.keys, &targets.keys],
            [&sources.mass, &targets.mass],
            [tally.answers, tally.bulk, tally.scanned],
        );
        tally.answers
    });
    batch.finish(rows);
    answer
}

fn discharge(
    batch: &mut Crj<'_>,
    sources: &Axis,
    targets: Band<'_>,
    strategy: Strategy,
    cells: Cells,
    live: &mut LiveRows,
) -> Option<Tally> {
    live.rewind();
    match strategy {
        Strategy::Cells => {
            let mut tally = Tally::default();
            for (&s, &x) in sources.keys.iter().zip(&sources.mass) {
                batch.check();
                for (&t, &y) in targets.keys.iter().zip(targets.mass) {
                    tally.scanned += 1;
                    if batch.test_cell(s, t, cells)? { tally.answers += x * y; }
                }
            }
            Some(tally)
        }
        Strategy::Two | Strategy::TwoMatched => discharge_two(
            batch,
            sources,
            targets,
            strategy == Strategy::TwoMatched,
            live,
        ),
        _ => Partition::new(targets, || batch.check())
            .discharge(batch, sources, targets, strategy, live),
    }
}

fn strips(
    batch: &mut Crj<'_>,
    left: &Axis,
    right: &Axis,
    strategy: Strategy,
    slots: usize,
    retire: bool,
    order: Order,
) -> Option<Tally> {
    let transposed = matches!(order, Order::Narrow) && left.keys.len() < right.keys.len();
    let (rows, cols) = if transposed {
        (right, left)
    } else {
        (left, right)
    };
    let width = slots - 1;
    let n = cols.keys.len();
    batch.begin_strips(transposed, n.div_ceil(width), retire);
    let mut live = if retire && n != 0 {
        LiveRows::retained(rows.keys.len(), || batch.check())?
    } else {
        LiveRows::default()
    };
    let mut sum = Tally::default();
    for start in (0..n).step_by(width) {
        batch.check();
        let band = cols.band(start, n.min(start.saturating_add(width)), retire);
        let tally = discharge(batch, rows, band, strategy, Cells::Ordinary, &mut live);
        batch.close_strip(tally.as_ref().map(|t| (t.answers, t.future)))?;
        let t = tally?;
        sum.answers = sum.answers.checked_add(t.answers)?;
        sum.bulk = sum.bulk.checked_add(t.bulk)?;
        sum.scanned = sum.scanned.checked_add(t.scanned)?;
        sum.future = sum.future.checked_add(t.future)?;
        if live.head == rows.keys.len() {
            break;
        }
    }
    Some(sum)
}

impl Partition {
    fn discharge(
        &mut self,
        batch: &mut Crj<'_>,
        sources: &Axis,
        targets: Band<'_>,
        strategy: Strategy,
        live: &mut LiveRows,
    ) -> Option<Tally> {
        let outside = |v| !sources.rank.contains_key(&v) && !targets.rank.contains_key(&v);
        let hub = strategy != Strategy::Retire;
        if strategy == Strategy::Matching {
            // Zip distinct endpoints, resolve each pivot completely, and
            // retain its paired prefixes. No output is paid in this pass.
            // Pending columns are initially linked in target rank order.
            let mut previous = NONE;
            for (j, (&s, &t)) in sources.keys.iter().zip(targets.keys).enumerate() {
                let mark = &mut self.columns[j].mark;
                batch.test_hub(s, t, &mut None, mark, outside)?;
                if let Some(key) = batch.first_outside(t, true, mark, outside) {
                    self.detach(j, previous, targets.mass[j]);
                    self.classify(j, key, targets.mass[j]);
                } else {
                    previous = j;
                }
            }
        }
        let mut tally = Tally::default();
        while let Some(&s) = sources.keys.get(live.current) {
            let i = live.current;
            batch.begin_row(i);
            if self.active.is_empty() && self.groups[PENDING].first == NONE {
                break;
            }
            let mut cursor = 0;
            let mut left = None;
            // A primed source is revisited only once. The prefix
            // scanned here is already covered by matching work.
            let mut label = if strategy == Strategy::Matching {
                batch.first_outside(s, false, &mut left, outside)
            } else {
                None
            };
            let mut paid = NONE;
            let mut done = false;
            loop {
                let id = self.active.get(cursor).copied().unwrap_or(PENDING);
                let mut j = self.groups[id].first;
                let mut suffix = self.groups[id].mass;
                let mut previous = NONE;
                while j != NONE {
                    if label.is_some() && label == self.groups[id].label {
                        let contribution = sources.mass[i] * suffix;
                        tally.answers += contribution;
                        tally.bulk += contribution;
                        paid = id;
                        break;
                    }
                    let t = targets.keys[j];
                    let weight = targets.mass[j];
                    suffix -= weight;
                    let col = &mut self.columns[j];
                    let next = col.next;
                    col.visited = i;
                    let answer = if hub {
                        let yes = batch.test_hub(s, t, &mut left, &mut col.mark, outside)?;
                        if label.is_none() {
                            label = batch.first_outside(s, false, &mut left, outside)
                        }
                        yes
                    } else {
                        batch.test(s, t)?
                    };
                    let (forward, reverse) = batch.exhausted(s, t)?;
                    if reverse {
                        // Own the current cell and every unprocessed row
                        // of this column, even on simultaneous exhaustion.
                        tally.column(batch, live, sources, t, weight);
                        self.detach(j, previous, weight);
                    } else {
                        if answer {
                            tally.answers += sources.mass[i] * weight
                        }
                        if hub
                            && id == PENDING
                            && let Some(key) = batch.first_outside(t, true, &mut col.mark, outside)
                        {
                            self.detach(j, previous, weight);
                            self.classify(j, key, weight);
                        } else {
                            previous = j;
                        }
                    }
                    if forward {
                        tally.row(batch, live, sources, targets, |k| {
                            let c = &self.columns[k];
                            c.group != NONE && c.visited != i && c.group != paid
                        });
                        done = true;
                        break;
                    }
                    j = next;
                }
                if id == PENDING {
                    break;
                }
                if self.groups[id].first == NONE {
                    self.active.swap_remove(cursor);
                } else {
                    cursor += 1
                }
                if done {
                    break;
                }
            }
            batch.close_row(live.advance(done));
        }
        Some(tally)
    }
}

/// The disjoint selector temporarily owns exactly the unvisited live
/// columns. Bulk payment ends a row, so it never needs a group stamp.
fn discharge_two(
    batch: &mut Crj<'_>,
    sources: &Axis,
    targets: Band<'_>,
    matching: bool,
    live: &mut LiveRows,
) -> Option<Tally> {
    let outside = |v| !sources.rank.contains_key(&v) && !targets.rank.contains_key(&v);
    let mut left = vec![Labels::EMPTY; if matching { sources.keys.len() } else { 0 }];
    let mut right = vec![Labels::EMPTY; targets.keys.len()];
    if matching {
        for (j, (&s, &t)) in sources.keys.iter().zip(targets.keys).enumerate() {
            batch.test_two(s, t, &mut left[j], &mut right[j], outside)?;
        }
    }
    let mut pending = Pending::default();
    let mut outstanding = vec![true; right.len()];
    for (j, &key) in right.iter().enumerate() {
        if j.is_multiple_of(4096) {
            batch.check()
        }
        pending.add(j, key, targets.mass[j]);
    }
    let mut tally = Tally::default();
    let mut visited = Vec::with_capacity(right.len());
    while let Some(&s) = sources.keys.get(live.current) {
        let i = live.current;
        batch.begin_row(i);
        if pending.remaining() == 0 {
            break;
        }
        let mut label = left.get(i).copied().unwrap_or(Labels::EMPTY);
        let mut done = false;
        loop {
            let Some(j) = pending.take(label) else {
                let contribution = sources.mass[i] * pending.remaining();
                tally.answers += contribution;
                tally.bulk += contribution;
                break;
            };
            outstanding[j] = false;
            let t = targets.keys[j];
            let yes = batch.test_two(s, t, &mut label, &mut right[j], outside)?;
            let (forward, reverse) = batch.exhausted(s, t)?;
            if reverse {
                tally.column(batch, live, sources, t, targets.mass[j]);
            } else {
                if yes {
                    tally.answers += sources.mass[i] * targets.mass[j]
                }
                visited.push(j);
            }
            if forward {
                tally.row(batch, live, sources, targets, |j| outstanding[j]);
                done = true;
                break;
            }
        }
        for (k, j) in visited.drain(..).enumerate() {
            if k.is_multiple_of(4096) {
                batch.check()
            }
            outstanding[j] = true;
            pending.add(j, right[j], targets.mass[j]);
        }
        batch.close_row(live.advance(done));
    }
    Some(tally)
}

#[cfg(test)]
mod tests {
    mod contact;
    mod strips;
    mod weighted;
    use super::*;
    use crate::{
        MemoryBudget,
        bgp::sorted_probe_tests::Triples,
        path::crj::{Config, Mode, Walk},
    };

    fn paired() -> Config {
        Config::new(Mode::Paired)
    }
    fn positive(reverse: bool) -> Walk {
        Walk {
            predicate: Some(TermId(8)),
            once: false,
            reverse,
            zero: false,
        }
    }

    #[test]
    fn products_match_transitive_closure_with_diagonals_overlap_migrations_and_weights() {
        let cfg = paired();
        let mut seed = 12345891u64;
        for bits in 0..4096 {
            let mut edges = Vec::new();
            let mut reach = [0u16; 8];
            for (i, row) in reach.iter_mut().enumerate() {
                for j in 0..8 {
                    seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
                    let chosen = if bits < 512 {
                        i < 3 && j < 3 && bits & (1 << (3 * i + j)) != 0
                    } else {
                        seed >> 60 < (bits % 11) as u64
                    };
                    if chosen {
                        edges.push([i as u64 + 1, 8, j as u64 + 1]);
                        *row |= 1 << j;
                    }
                }
            }
            for k in 0..8 {
                let destinations = reach[k];
                for row in &mut reach {
                    if *row & (1 << k) != 0 {
                        *row |= destinations
                    }
                }
            }
            let graph = Triples::new(&edges);
            let left = [1, 2, 1, 4, 3, 3, 5].map(TermId);
            let right = [2, 4, 2, 6, 5, 2, 1, 6].map(TermId);
            for inverse in [false, true] {
                let mut expected = 0;
                for s in left {
                    for t in right {
                        let (a, b) = if inverse { (t, s) } else { (s, t) };
                        expected += u64::from(reach[a.0 as usize - 1] & (1 << (b.0 - 1)) != 0);
                    }
                }
                for plan in [
                    Strategy::Retire,
                    Strategy::Hub,
                    Strategy::Matching,
                    Strategy::Two,
                    Strategy::TwoMatched,
                ] {
                    let budget = MemoryBudget::new(1 << 18);
                    let batch =
                        Crj::new(&graph, positive(inverse), &cfg, Some(&budget), 0, None).unwrap();
                    assert_eq!(
                        count_product(
                            batch,
                            [left.len() as u64, right.len() as u64],
                            plan,
                            None,
                            || { Some([left.to_vec(), right.to_vec()]) }
                        ),
                        Some(expected),
                        "{bits} {inverse} {plan:?}"
                    );
                    assert_eq!(budget.used(), 0);
                }
            }
        }
    }

    #[test]
    fn one_exterior_label_charges_every_witness_without_visiting_the_cross_product() {
        let n = 128;
        let edges: Vec<_> = (1..=n)
            .flat_map(|i| [[i, 8, 3 * n], [3 * n, 8, n + i]])
            .collect();
        let graph = Triples::new(&edges);
        let cfg = paired();
        let mut batch = Crj::new(&graph, positive(false), &cfg, None, 0, None).unwrap();
        let keys = |offset| {
            (1..=n)
                .flat_map(|i| [TermId(i + offset); 3])
                .collect::<Vec<_>>()
        };
        let sources = Axis::new(&keys(0), || {});
        let targets = Axis::new(&keys(n), || {});
        let band = targets.band(0, targets.keys.len(), false);
        let result = Partition::new(band, || {})
            .discharge(
                &mut batch,
                &sources,
                band,
                Strategy::Hub,
                &mut LiveRows::default(),
            )
            .unwrap();
        assert_eq!(result.answers, 9 * n * n);
        assert_eq!(result.bulk, 9 * (n - 1) * (n - 1));
        assert_eq!(batch.calls, 2 * n as usize - 1);
        let mut matched = Crj::new(&graph, positive(false), &cfg, None, 0, None).unwrap();
        let result = Partition::new(band, || {})
            .discharge(
                &mut matched,
                &sources,
                band,
                Strategy::Matching,
                &mut LiveRows::default(),
            )
            .unwrap();
        assert_eq!(result.answers, 9 * n * n);
        assert_eq!(result.bulk, result.answers);
        assert_eq!(matched.meter.work().0, 2 * n);
        assert_eq!(matched.calls, n as usize);
    }
}

#[cfg(test)]
mod selection_tests {
    use super::*;

    #[test]
    fn selection_respects_explicit_caps_and_uses_only_admissible_probes() {
        assert_eq!(select([64, 64], 1 << 20, None), (Strategy::TwoMatched, None));
        assert_eq!(select([64, 64], 1 << 17, None), (Strategy::Matching, None));
        assert_eq!(select([64, 64], 1 << 20, Some(5)), (Strategy::Two, Some(5)));
        assert_eq!(select([64, 64], 16 << 10, Some(5)), (Strategy::Retire, Some(5)));
        assert_eq!(select([1, 64], 1 << 20, None), (Strategy::Retire, None));
        assert_eq!(select([64, 64], 0, None), (Strategy::Retire, Some(2)));
        for n in [3, 127, 4096, 1 << 20] {
            for (m, cap) in [(n, 1 << 20), (100, 1 << 21), (1 << 18, 1 << 25)] {
                if let (_, Some(k)) = select([n, m], cap, None) {
                    assert!(k >= 2 && (k - 1).is_power_of_two());
                }
            }
        }
    }
}
