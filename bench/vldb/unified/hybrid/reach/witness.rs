//! Merging the least positive arrival per expansion class into discovery.
//! A seeded root is present in the FIFO before it is a meeting witness.
use super::{row::Hit, Budget, Failure, Key, Stats};
mod history;
mod leaf;
mod least;
pub use history::History;
use history::Literals;
use least::Least;
pub use least::Seed;
use std::collections::HashSet;
use std::mem::size_of;

#[derive(Clone, Copy, Default, Debug, PartialEq, Eq)]
pub enum Reuse {
    #[default]
    Separate,
    Oldest,
    Newest,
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

    pub(super) fn ordered(self) -> bool {
        matches!(self, Self::Oldest | Self::Newest)
    }

    fn seed(self, unit_classes: bool) -> Option<Seed> {
        match self {
            Self::Separate | Self::Leader | Self::Oldest | Self::Newest => None,
            Self::Refined(k) | Self::Stamped(k) => Some(if k == Seed::Unit && !unit_classes {
                Seed::Implicit
            } else {
                k
            }),
            _ => Some(Seed::Eager),
        }
    }
}

/// Combined and discovery-only occupied/usable bytes. Transient
/// includes a replaced leaf during growth or conversion. Hash allocator
/// metadata, table resize internals and cursor headers are outside this model.
#[derive(Default, Debug)]
pub struct Tables {
    now: [usize; 4],
    pub peak: [usize; 4],
    pub transient: [usize; 2],
    old_bytes: usize,
    pub replacements: u64,
    pub inserts: u64,
    pub probes: u64,
    pub grows: u64,
    pub copied_words: u64,
    pub shifted_words: u64,
    pub lifts: u64,
    pub lifted_keys: u64,
}

impl Tables {
    fn grow(&mut self, slots: usize, copied: usize) {
        self.grows += 1;
        self.copied_words += copied as u64;
        self.old_bytes = slots * size_of::<u64>();
    }

    fn lift(&mut self, old_bytes: usize, keys: usize) {
        self.lifts += 1;
        self.lifted_keys += keys as u64;
        self.old_bytes = old_bytes;
    }

    pub(super) fn replace(&mut self, old: [usize; 4], new: [usize; 4]) -> [usize; 2] {
        for i in 0..4 {
            self.now[i] = self.now[i] - old[i] + new[i];
            self.peak[i] = self.peak[i].max(self.now[i]);
        }
        let replaced = std::mem::take(&mut self.old_bytes);
        for (i, j) in [1, 3].into_iter().enumerate() {
            self.transient[i] = self.transient[i].max(self.now[j] + replaced);
        }
        [self.now[0], self.now[1]]
    }
}

#[derive(Clone, Copy, Default)]
pub(super) struct Witness {
    id: u64,
    opposite: u64,
}

impl Witness {
    fn unit(k: u64) -> Self {
        Self { id: k, opposite: k }
    }
    fn is_unit(&self, k: u64) -> bool {
        self.id == k && self.opposite == k
    }
}

enum Store {
    Full {
        seen: HashSet<Key>,
        literals: Literals,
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
        let delayed = seed.is_some_and(Seed::delayed) && root.is_some();
        budget.add(if delayed { 2 } else { 3 }, stats)?;
        let store = if let Some(seed) = seed {
            Store::Least(Least::new(root, seed, unit_classes))
        } else {
            Store::Full {
                seen: HashSet::from([root]),
                literals: Literals::open(meeting, &mut stats.history),
            }
        };
        Ok(Self {
            root,
            returned: false,
            store,
        })
    }

    pub(super) fn release(&self, stats: &mut Stats) {
        if let Store::Full { literals, .. } = &self.store {
            literals.release(&mut stats.history);
        }
    }

    pub(super) fn records(&self) -> usize {
        match &self.store {
            Store::Full { seen, literals } => seen.len() + literals.records(),
            Store::Least(index) => index.records(self.root.is_some() && !self.returned),
        }
    }

    pub(super) fn bytes(&self, direct: [usize; 2]) -> [usize; 4] {
        let n = size_of::<Key>();
        let [used, capacity] = match &self.store {
            Store::Full { seen, literals } => [
                seen.len() * n + literals.records() * size_of::<u64>(),
                seen.capacity() * n + literals.capacity_bytes(),
            ],
            Store::Least(index) => index.bytes(),
        };
        [direct[0] + used, direct[1] + capacity, used, capacity]
    }

    fn contains(&self, key: Key) -> bool {
        match &self.store {
            Store::Full { seen, .. } => seen.contains(&key),
            Store::Least(index) => self.root == key || index.seen(key),
        }
    }

    pub(super) fn dominated(&self, k: u64, id: u64) -> bool {
        if self.root == Some(k) && !self.returned {
            return false;
        }
        match &self.store {
            Store::Least(index) => index.minimum(k).is_some_and(|v| v <= id),
            Store::Full { .. } => unreachable!("first arrivals require minimum witnesses"),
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
            Store::Full { literals, .. } => key.is_some_and(|k| literals.contains(k)),
            Store::Least(_) => unreachable!("minimum mode stores direct credit separately"),
        }
    }

    pub(super) fn arrive(
        &mut self,
        hit: &Hit,
        enqueue_empty: bool,
        meet: bool,
        expand: bool,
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
                if meet && literals.insert(hit.id, budget, stats)? {
                    update = Some(arrival);
                }
                if fresh {
                    budget.add(2, stats)?;
                    seen.insert(key);
                }
            }
            Store::Least(index) => {
                if fresh {
                    // A dominated list can still owe a literal witness.
                    budget.add(1 + usize::from(expand), stats)?;
                    if !expand {
                        stats.lookahead.redundant += 1;
                    }
                }
                update = index.accept(key, arrival, fresh, first, budget, stats)?;
            }
        }
        self.returned |= key == self.root;
        Ok((fresh && expand, update))
    }

    pub(super) fn matches(&self, value: Witness, stats: &mut Stats) -> bool {
        stats.tables.probes += 1;
        match &self.store {
            Store::Full { literals, .. } => literals.contains(value.id),
            Store::Least(index) => {
                (self.returned || self.root != Some(value.opposite)) && index.matches(value)
            }
        }
    }

    pub(super) fn overlaps(&self, other: &Self, stats: &mut Stats) -> bool {
        match (&self.store, &other.store) {
            (Store::Full { literals: a, .. }, Store::Full { literals: b, .. }) => {
                a.overlaps(b, stats)
            }
            (Store::Least(a), Store::Least(b)) => {
                let (small, base, large) = if a.smaller_than(b) {
                    (a, self, other)
                } else {
                    (b, other, self)
                };
                small.any(|(k, w)| {
                    (base.returned || base.root != Some(k)) && large.matches(w, stats)
                })
            }
            _ => unreachable!("both roles share a meeting policy"),
        }
    }
}
