//! Disjoint exterior certificates over a bag product. Walks keep their
//! ordinary paired prefixes. Only the choice of *which* unresolved cell
//! to inspect and how many cells a proof settles are different.
//!
//! A column starts pending, can acquire one immutable first-exterior
//! label and is removed on reverse exhaustion. A row processes labelled
//! groups first. Columns migrating from pending never need a second
//! visit during that row. Empty groups leave the active list in O(1).
use super::{
    Crj, Mark, TermId,
    labels::{Labels, Pending},
};
use crate::id_hash::IdMap;
use std::sync::OnceLock;

const NONE: usize = usize::MAX;
const PENDING: usize = 0;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(in crate::path) enum Strategy {
    Retire,
    Hub,
    Matching,
    Two,
    TwoMatched,
}

/// A malformed request must never silently run the uncapped plan.
pub(in crate::path) fn strip_slots() -> Option<usize> {
    static SLOTS: OnceLock<Option<usize>> = OnceLock::new();
    *SLOTS.get_or_init(|| {
        std::env::var_os("TL_CRJ_STRIP")
            .map(|s| s.to_str().and_then(|n| n.parse().ok()).unwrap_or(0))
    })
}

struct Axis {
    keys: Vec<TermId>,
    mass: Vec<u64>,
    rank: IdMap<usize>,
}

impl Axis {
    fn new(values: &[TermId], check: impl Fn()) -> Self {
        let mut axis = Self {
            keys: Vec::with_capacity(values.len()),
            mass: Vec::with_capacity(values.len()),
            rank: IdMap::default(),
        };
        axis.rank.reserve(values.len());
        for (i, &key) in values.iter().enumerate() {
            if i.is_multiple_of(4096) {
                check()
            }
            let j = *axis.rank.entry(key).or_insert_with(|| {
                axis.keys.push(key);
                axis.mass.push(0);
                axis.keys.len() - 1
            });
            axis.mass[j] += 1;
        }
        axis
    }

    fn band(&self, start: usize, end: usize) -> Band<'_> {
        Band {
            keys: &self.keys[start..end],
            mass: &self.mass[start..end],
            rank: &self.rank,
            start,
        }
    }
}

/// A strip borrows the global dictionary so every replay uses exactly
/// the same definition of an exterior witness. For an arrival scan,
/// convert the global rank to a local one only inside this strip.
#[derive(Clone, Copy)]
struct Band<'a> {
    keys: &'a [TermId],
    mass: &'a [u64],
    rank: &'a IdMap<usize>,
    start: usize,
}

impl Band<'_> {
    fn index(&self, key: TermId) -> Option<usize> {
        let at = self.rank.get(&key)?.checked_sub(self.start)?;
        (at < self.keys.len()).then_some(at)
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
}

/// At most one column and one group per target occurrence. Allow
/// two key directories and the group map at < 50% occupancy,
/// both input arrays, all links, ranks, weights and live ordinals.
fn factor_reservation(n: u64, m: u64, strategy: Strategy, slots: Option<usize>) -> Option<u64> {
    let total = n.checked_add(m)?;
    if total > 1 << 24 {
        return None;
    }
    let columns = slots.map_or(m, |k| n.min(m).min(k.saturating_sub(1) as u64));
    let extra = if matches!(strategy, Strategy::Two | Strategy::TwoMatched) {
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
    let base = if slots.is_some() {
        128 * (total + columns)
    } else {
        256 * total
    };
    Some(512 + base + extra)
}

pub(in crate::path) fn count_product(
    mut batch: Crj<'_>,
    [n, m]: [u64; 2],
    strategy: Strategy,
    slots: Option<usize>,
    load: impl FnOnce() -> Option<[Vec<TermId>; 2]>,
) -> Option<u64> {
    // No identity cell needs special handling under a positive
    // closure. Unknown predicates and nullable paths use the row plan.
    if !batch.can_retire() {
        return None;
    }
    let rows = usize::try_from(n.checked_mul(m)?).ok()?;
    let charge = if slots
        .is_some_and(|k| k < 2 || matches!(strategy, Strategy::Matching | Strategy::TwoMatched))
    {
        Err("policy")
    } else {
        factor_reservation(n, m, strategy, slots).ok_or("capacity")
    };
    let complete = batch.staged([n, m], charge, slots, load, |batch, left, right| {
        let sources = Axis::new(left, || batch.check());
        let targets = Axis::new(right, || batch.check());
        let total = match slots {
            None => discharge(
                batch,
                &sources,
                targets.band(0, targets.keys.len()),
                strategy,
            ),
            Some(k) => strips(batch, &sources, &targets, strategy, k),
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
) -> Option<Tally> {
    match strategy {
        Strategy::Two | Strategy::TwoMatched => {
            discharge_two(batch, sources, targets, strategy == Strategy::TwoMatched)
        }
        _ => Partition::new(targets, || batch.check()).discharge(batch, sources, targets, strategy),
    }
}

fn strips(
    batch: &mut Crj<'_>,
    left: &Axis,
    right: &Axis,
    strategy: Strategy,
    slots: usize,
) -> Option<Tally> {
    let transposed = left.keys.len() < right.keys.len();
    let (rows, cols) = if transposed {
        (right, left)
    } else {
        (left, right)
    };
    let width = slots - 1;
    let n = cols.keys.len();
    batch.begin_strips(transposed, n.div_ceil(width));
    let mut sum = Tally::default();
    for start in (0..n).step_by(width) {
        batch.check();
        let band = cols.band(start, n.min(start.saturating_add(width)));
        let tally = discharge(batch, rows, band, strategy);
        batch.close_strip(tally.as_ref().map(|t| t.answers))?;
        let t = tally?;
        sum.answers = sum.answers.checked_add(t.answers)?;
        sum.bulk = sum.bulk.checked_add(t.bulk)?;
        sum.scanned = sum.scanned.checked_add(t.scanned)?;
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
        for (i, &s) in sources.keys.iter().enumerate() {
            batch.check();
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
            loop {
                let id = self.active.get(cursor).copied().unwrap_or(PENDING);
                let mut j = self.groups[id].first;
                let mut suffix = self.groups[id].mass;
                let mut previous = NONE;
                let mut done = false;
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
                        for v in batch.arrivals(t, true) {
                            tally.scanned += 1;
                            if let Some(&r) = sources.rank.get(&v)
                                && r >= i
                            {
                                tally.answers += sources.mass[r] * weight;
                            }
                        }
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
                        for v in batch.arrivals(s, false) {
                            tally.scanned += 1;
                            if let Some(k) = targets.index(v) {
                                let c = &self.columns[k];
                                if c.group != NONE && c.visited != i && c.group != paid {
                                    tally.answers += sources.mass[i] * targets.mass[k];
                                }
                            }
                        }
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
            batch.close_row();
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
    for (i, &s) in sources.keys.iter().enumerate() {
        batch.check();
        if pending.remaining() == 0 {
            break;
        }
        let mut label = left.get(i).copied().unwrap_or(Labels::EMPTY);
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
                for v in batch.arrivals(t, true) {
                    tally.scanned += 1;
                    if let Some(&r) = sources.rank.get(&v)
                        && r >= i
                    {
                        tally.answers += sources.mass[r] * targets.mass[j];
                    }
                }
            } else {
                if yes {
                    tally.answers += sources.mass[i] * targets.mass[j]
                }
                visited.push(j);
            }
            if forward {
                for v in batch.arrivals(s, false) {
                    tally.scanned += 1;
                    if let Some(c) = targets.index(v)
                        && outstanding[c]
                    {
                        tally.answers += sources.mass[i] * targets.mass[c];
                    }
                }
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
        batch.close_row();
    }
    Some(tally)
}

#[cfg(test)]
mod tests {
    mod strips;
    use super::*;
    use crate::{
        MemoryBudget,
        bgp::sorted_probe_tests::Triples,
        path::crj::{Config, Mode, Walk},
    };

    fn paired() -> Config {
        Config {
            mode: Mode::Paired,
            log: None,
            trace: None,
        }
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
        let band = targets.band(0, targets.keys.len());
        let result = Partition::new(band, || {})
            .discharge(&mut batch, &sources, band, Strategy::Hub)
            .unwrap();
        assert_eq!(result.answers, 9 * n * n);
        assert_eq!(result.bulk, 9 * (n - 1) * (n - 1));
        assert_eq!(batch.calls, 2 * n as usize - 1);
        let mut matched = Crj::new(&graph, positive(false), &cfg, None, 0, None).unwrap();
        let result = Partition::new(band, || {})
            .discharge(&mut matched, &sources, band, Strategy::Matching)
            .unwrap();
        assert_eq!(result.answers, 9 * n * n);
        assert_eq!(result.bulk, result.answers);
        assert_eq!(matched.meter.work().0, 2 * n);
        assert_eq!(matched.calls, n as usize);
    }
}
