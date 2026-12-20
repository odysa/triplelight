//! Disjoint exterior certificates over a bag product. Walks keep their
//! ordinary paired prefixes. Only the choice of *which* unresolved cell
//! to inspect and how many cells a proof settles are different.
//!
//! A column starts pending, can acquire one immutable first-exterior
//! label and is removed on reverse exhaustion. A row processes labelled
//! groups first. Columns migrating from pending never need a second
//! visit during that row. Empty groups leave the active list in O(1).
use super::{Crj, Mark, Mode, TermId};
use crate::id_hash::IdMap;

const NONE: usize = usize::MAX;
const PENDING: usize = 0;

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
    fn new(targets: &Axis, check: impl Fn()) -> Self {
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

impl Crj<'_> {
    /// At most one column and one group per target occurrence. Allow
    /// two key directories and the group map at < 50% occupancy,
    /// both input arrays, all links, ranks, weights and live ordinals.
    pub(crate) fn factor_reservation(n: u64, m: u64) -> Option<u64> {
        let total = n.checked_add(m)?;
        (total <= 1 << 24).then_some(512 + 256 * total)
    }

    pub(crate) fn count_product(
        mut self,
        left: &[TermId],
        right: &[TermId],
        hub: bool,
    ) -> Option<u64> {
        // No identity cell needs special handling under a positive
        // closure. Unknown predicates and nullable paths use the row plan.
        if self.mode != Mode::Paired || self.walk.zero || self.walk.predicate.is_none() {
            return None;
        }
        let rows = left.len().checked_mul(right.len())?;
        let sources = Axis::new(left, || self.space.check());
        let targets = Axis::new(right, || self.space.check());
        let total = self.discharge(&sources, &targets, hub);
        if let Some(tally) = &total {
            self.meter.factor(
                self.cfg,
                [&sources.keys, &targets.keys],
                [&sources.mass, &targets.mass],
                [tally.answers, tally.bulk, tally.scanned],
            );
        }
        self.finish(rows);
        Some(total?.answers)
    }

    fn discharge(&mut self, sources: &Axis, targets: &Axis, hub: bool) -> Option<Tally> {
        let outside = |v| !sources.rank.contains_key(&v) && !targets.rank.contains_key(&v);
        let mut state = Partition::new(targets, || self.space.check());
        let mut tally = Tally::default();
        for (i, &s) in sources.keys.iter().enumerate() {
            self.space.check();
            if state.active.is_empty() && state.groups[PENDING].first == NONE {
                break;
            }
            let mut cursor = 0;
            let mut left = None;
            let mut label = None;
            let mut paid = NONE;
            loop {
                let id = state.active.get(cursor).copied().unwrap_or(PENDING);
                let mut j = state.groups[id].first;
                let mut suffix = state.groups[id].mass;
                let mut previous = NONE;
                let mut done = false;
                while j != NONE {
                    if label.is_some() && label == state.groups[id].label {
                        let contribution = sources.mass[i] * suffix;
                        tally.answers += contribution;
                        tally.bulk += contribution;
                        paid = id;
                        break;
                    }
                    let t = targets.keys[j];
                    let weight = targets.mass[j];
                    suffix -= weight;
                    let col = &mut state.columns[j];
                    let next = col.next;
                    col.visited = i;
                    let answer = if hub {
                        let yes = self.test_hub(s, t, &mut left, &mut col.mark, outside)?;
                        if label.is_none() {
                            label = self.first_outside(s, false, &mut left, outside)
                        }
                        yes
                    } else {
                        self.test(s, t)?
                    };
                    let (forward, reverse) = self.exhausted(s, t)?;
                    if reverse {
                        // Own the current cell and every unprocessed row
                        // of this column, even on simultaneous exhaustion.
                        for v in self.arrivals(t, true) {
                            tally.scanned += 1;
                            if let Some(&r) = sources.rank.get(&v)
                                && r >= i
                            {
                                tally.answers += sources.mass[r] * weight;
                            }
                        }
                        state.detach(j, previous, weight);
                    } else {
                        if answer {
                            tally.answers += sources.mass[i] * weight
                        }
                        if hub
                            && id == PENDING
                            && let Some(key) = self.first_outside(t, true, &mut col.mark, outside)
                        {
                            state.detach(j, previous, weight);
                            state.classify(j, key, weight);
                        } else {
                            previous = j;
                        }
                    }
                    if forward {
                        for v in self.arrivals(s, false) {
                            tally.scanned += 1;
                            if let Some(&k) = targets.rank.get(&v) {
                                let c = &state.columns[k];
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
                if state.groups[id].first == NONE {
                    state.active.swap_remove(cursor);
                } else {
                    cursor += 1
                }
                if done {
                    break;
                }
            }
        }
        Some(tally)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        MemoryBudget,
        bgp::sorted_probe_tests::Triples,
        path::crj::{Config, Walk},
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
                for hub in [false, true] {
                    let budget = MemoryBudget::new(1 << 18);
                    let batch =
                        Crj::new(&graph, positive(inverse), &cfg, Some(&budget), 0, None).unwrap();
                    assert_eq!(
                        batch.count_product(&left, &right, hub),
                        Some(expected),
                        "{bits} {inverse} {hub}"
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
        let result = batch.discharge(&sources, &targets, true).unwrap();
        assert_eq!(result.answers, 9 * n * n);
        assert_eq!(result.bulk, 9 * (n - 1) * (n - 1));
        assert_eq!(batch.calls, 2 * n as usize - 1);
    }
}
