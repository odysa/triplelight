//! Merging the least positive arrival per expansion class into discovery.
//! A seeded root is present in the FIFO before it is a meeting witness.
use super::{row::Hit, Budget, Failure, Key, Stats};
mod least;
use least::Least;
pub use least::Seed;
use std::collections::HashSet;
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
    Refined(Seed),
    Stamped(Seed),
}

impl Reuse {
    pub(super) fn direct(self) -> Self {
        match self {
            Self::Refined(_) => Self::Minimum,
            Self::Stamped(_) => Self::Epoch,
            _ => self,
        }
    }

    fn seed(self, unit_classes: bool) -> Option<Seed> {
        match self {
            Self::Separate | Self::Leader => None,
            Self::Refined(k) | Self::Stamped(k) => Some(if k == Seed::Unit && !unit_classes {
                Seed::Implicit
            } else {
                k
            }),
            _ => Some(Seed::Eager),
        }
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
    Least(Least),
}

pub(super) struct Discovery {
    root: Key,
    returned: bool,
    store: Store,
}

impl Discovery {
    /// Reserve the cursor and initial queue record before constructing any table.
    pub(super) fn open(
        root: Key,
        meeting: Option<Reuse>,
        unit_classes: bool,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<Self, Failure> {
        let seed = meeting.and_then(|r| r.seed(unit_classes));
        let delayed = seed == Some(Seed::Late) && root.is_some();
        budget.add(if delayed { 2 } else { 3 }, stats)?;
        let store = if let Some(seed) = seed {
            Store::Least(Least::new(root, seed))
        } else {
            Store::Full {
                seen: HashSet::from([root]),
                literals: HashSet::new(),
            }
        };
        Ok(Self {
            root,
            returned: false,
            store,
        })
    }

    pub(super) fn records(&self) -> usize {
        match &self.store {
            Store::Full { seen, literals } => seen.len() + literals.len(),
            Store::Least(index) => index.records(self.root.is_some() && !self.returned),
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
            Store::Least(index) => {
                let [used, capacity] = index.bytes();
                totals[0] += used;
                totals[1] += capacity;
            }
        }
        totals
    }

    fn contains(&self, key: Key) -> bool {
        match &self.store {
            Store::Full { seen, .. } => seen.contains(&key),
            Store::Least(index) => self.root == key || index.seen(key),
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
            Store::Least(_) => unreachable!("minimum mode stores direct credit separately"),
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
            Store::Least(index) => {
                update = index.accept(key, arrival, fresh, first, budget, stats)?;
            }
        }
        self.returned |= key == self.root;
        Ok((fresh, update))
    }

    pub(super) fn matches(&self, value: Witness, stats: &mut Stats) -> bool {
        stats.tables.probes += 1;
        match &self.store {
            Store::Full { literals, .. } => literals.contains(&value.id),
            Store::Least(index) => {
                (self.returned || self.root != Some(value.opposite)) && index.matches(value)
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
            (Store::Least(a), Store::Least(b)) => {
                let (small, base, large) = if a.smaller_than(b) {
                    (a, self, other)
                } else {
                    (b, other, self)
                };
                small.arrivals().any(|(k, w)| {
                    (base.returned || base.root != Some(k)) && large.matches(w, stats)
                })
            }
            _ => unreachable!("both roles share a meeting policy"),
        }
    }
}
