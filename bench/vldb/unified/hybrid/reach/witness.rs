//! Merging the least positive arrival per expansion class into discovery.
//! A seeded root is present in the FIFO before it is a meeting witness.
use super::{row::Hit, Budget, Failure, Key, Stats};
use std::collections::{HashMap, HashSet};
use std::mem::size_of;

#[derive(Clone, Copy, Default, Debug, PartialEq, Eq)]
pub enum Reuse {
    #[default]
    Separate,
    Leader,
    Minimum,
    Raw,
    Joint,
    Epoch,
}

impl Reuse {
    pub(super) fn minimum(self) -> bool {
        !matches!(self, Self::Separate | Self::Leader)
    }
}

/// Occupied bytes and usable capacity times item size in discovery, direct
/// and literal hash tables. No bucket metadata or allocator estimate.
#[derive(Default, Debug)]
pub struct Tables {
    now: [usize; 2],
    pub peak: [usize; 2],
    pub replacements: u64,
    pub inserts: u64,
    pub probes: u64,
}

impl Tables {
    pub(super) fn replace(&mut self, old: [usize; 2], new: [usize; 2]) {
        for i in 0..2 {
            self.now[i] = self.now[i] - old[i] + new[i];
            self.peak[i] = self.peak[i].max(self.now[i]);
        }
    }
}

#[derive(Clone, Copy, Default)]
pub(super) struct Witness {
    id: u64,
    opposite: u64,
}

enum Store {
    Full {
        seen: HashSet<Key>,
        literals: HashSet<u64>,
    },
    Least {
        by_class: HashMap<u64, Witness>,
        empty: bool,
    },
}

pub(super) struct Discovery {
    root: Key,
    returned: bool,
    store: Store,
}

impl Discovery {
    pub(super) fn new(root: Key, minimum: bool) -> Self {
        let store = if minimum {
            let mut by_class = HashMap::new();
            if let Some(id) = root {
                by_class.insert(id, Witness::default());
            }
            Store::Least {
                by_class,
                empty: root.is_none(),
            }
        } else {
            Store::Full {
                seen: HashSet::from([root]),
                literals: HashSet::new(),
            }
        };
        Self {
            root,
            returned: false,
            store,
        }
    }

    pub(super) fn records(&self) -> usize {
        match &self.store {
            Store::Full { seen, literals } => seen.len() + literals.len(),
            Store::Least { by_class, empty } => by_class.len() + usize::from(*empty),
        }
    }

    pub(super) fn bytes(&self, direct: &HashSet<Key>) -> [usize; 2] {
        let n = size_of::<Key>();
        let mut totals = [direct.len() * n, direct.capacity() * n];
        match &self.store {
            Store::Full { seen, literals } => {
                totals[0] += seen.len() * n + literals.len() * size_of::<u64>();
                totals[1] += seen.capacity() * n + literals.capacity() * size_of::<u64>();
            }
            Store::Least { by_class, .. } => {
                let unit = size_of::<(u64, Witness)>();
                totals[0] += by_class.len() * unit;
                totals[1] += by_class.capacity() * unit;
            }
        }
        totals
    }

    fn contains(&self, key: Key) -> bool {
        match &self.store {
            Store::Full { seen, .. } => seen.contains(&key),
            Store::Least { by_class, empty } => key.map_or(*empty, |k| by_class.contains_key(&k)),
        }
    }

    pub(super) fn positive(&self, key: Key) -> bool {
        key.is_some()
            && if key == self.root {
                self.returned
            } else {
                self.contains(key)
            }
    }

    pub(super) fn literal(&self, key: Key) -> bool {
        match &self.store {
            Store::Full { literals, .. } => key.is_some_and(|k| literals.contains(&k)),
            Store::Least { .. } => unreachable!("minimum mode stores direct credit separately"),
        }
    }

    pub(super) fn arrive(
        &mut self,
        hit: &Hit,
        enqueue_empty: bool,
        meet: bool,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<(bool, Option<Witness>), Failure> {
        let key = hit.continuation;
        let fresh = (key.is_some() || enqueue_empty) && !self.contains(key);
        let first = fresh || (key == self.root && !self.returned);
        let arrival = Witness {
            id: hit.id,
            opposite: hit.reached.expect("terminal owner"),
        };
        let mut update = None;
        match &mut self.store {
            Store::Full { seen, literals } => {
                if meet && !literals.contains(&hit.id) {
                    budget.add(1, stats)?;
                    literals.insert(hit.id);
                    update = Some(arrival);
                }
                if fresh {
                    budget.add(2, stats)?;
                    seen.insert(key);
                }
            }
            Store::Least { by_class, empty } => {
                if fresh {
                    budget.add(2, stats)?;
                }
                if let Some(k) = key {
                    // No ID is a sentinel. The seeded slot becomes readable
                    // only on its first positive arrival, even at u64::MAX.
                    if first {
                        stats.tables.inserts += 1;
                        by_class.insert(k, arrival);
                        update = Some(arrival);
                    } else {
                        let previous = by_class.get_mut(&k).unwrap();
                        if hit.id < previous.id {
                            *previous = arrival;
                            stats.tables.replacements += 1;
                            update = Some(arrival);
                        }
                    }
                } else if fresh {
                    *empty = true;
                }
            }
        }
        self.returned |= key == self.root;
        Ok((fresh, update))
    }

    pub(super) fn matches(&self, value: Witness, stats: &mut Stats) -> bool {
        stats.tables.probes += 1;
        match &self.store {
            Store::Full { literals, .. } => literals.contains(&value.id),
            Store::Least { by_class, .. } => {
                (self.returned || self.root != Some(value.opposite))
                    && by_class
                        .get(&value.opposite)
                        .is_some_and(|prior| prior.id == value.id)
            }
        }
    }

    pub(super) fn overlaps(&self, other: &Self, stats: &mut Stats) -> bool {
        match (&self.store, &other.store) {
            (Store::Full { literals: a, .. }, Store::Full { literals: b, .. }) => {
                let (small, large) = if a.len() <= b.len() { (a, b) } else { (b, a) };
                small.iter().any(|k| {
                    stats.tables.probes += 1;
                    large.contains(k)
                })
            }
            (Store::Least { by_class: a, .. }, Store::Least { by_class: b, .. }) => {
                let (small, base, large) = if a.len() <= b.len() {
                    (a, self, other)
                } else {
                    (b, other, self)
                };
                small.iter().any(|(&k, &w)| {
                    (base.returned || base.root != Some(k)) && large.matches(w, stats)
                })
            }
            _ => unreachable!("both roles share a meeting policy"),
        }
    }
}
