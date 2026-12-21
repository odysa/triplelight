//! For each live continuation retain its least positive arrival. The
//! expansion root is already known to the cursor. Only its *return*
//! can certify a meeting. Never manufacture an arrival at time zero.
use super::{Budget, Failure, Key, Stats, Witness};
use std::collections::{HashMap, HashSet};
use std::mem::size_of;

/// The eager control stores a dummy value whose validity is checked by
/// Discovery. All other policies allocate a live entry only on arrival.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Seed {
    Eager,
    Implicit,
    Late,
    Unit,
    Split,
}

pub(super) struct Least {
    values: HashMap<u64, Witness>,
    units: HashSet<u64>,
    empty: bool,
    seed: Seed,
}

impl Least {
    pub(super) fn new(root: Key, seed: Seed) -> Self {
        let mut values = HashMap::new();
        if seed == Seed::Eager {
            if let Some(k) = root {
                values.insert(k, Witness::default());
            }
        }
        Self {
            values,
            units: HashSet::new(),
            empty: root.is_none(),
            seed,
        }
    }

    fn len(&self) -> usize {
        self.values.len() + self.units.len()
    }

    pub(super) fn records(&self, seeded: bool) -> usize {
        let reserved = seeded && !matches!(self.seed, Seed::Eager | Seed::Late);
        self.len() + usize::from(self.empty) + usize::from(reserved)
    }

    pub(super) fn bytes(&self) -> [usize; 2] {
        let wide = size_of::<(u64, Witness)>();
        let thin = size_of::<u64>();
        [
            self.values.len() * wide + self.units.len() * thin,
            self.values.capacity() * wide + self.units.capacity() * thin,
        ]
    }

    fn has_unit(&self, k: u64) -> bool {
        !self.units.is_empty() && self.units.contains(&k)
    }

    pub(super) fn seen(&self, key: Key) -> bool {
        key.map_or(self.empty, |k| {
            self.has_unit(k) || self.values.contains_key(&k)
        })
    }

    pub(super) fn accept(
        &mut self,
        key: Key,
        w: Witness,
        fresh: bool,
        first: bool,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<Option<Witness>, Failure> {
        if fresh {
            budget.add(2, stats)?;
        }
        let Some(k) = key else {
            self.empty |= fresh;
            return Ok(None);
        };
        // The class owner is its least member, even if other owners
        // interleave in the arrival stream. A singleton thus never moves.
        debug_assert!(w.id >= k);
        if first {
            if !fresh && self.seed == Seed::Late {
                budget.add(1, stats)?;
            }
            let unit = w.id == k && w.opposite == k;
            debug_assert!(self.seed != Seed::Unit || unit);
            if unit && matches!(self.seed, Seed::Unit | Seed::Split) {
                self.units.insert(k);
            } else {
                self.values.insert(k, w);
            }
            stats.tables.inserts += 1;
            return Ok(Some(w));
        }
        if !self.has_unit(k) {
            let prior = self.values.get_mut(&k).unwrap();
            if w.id < prior.id {
                *prior = w;
                stats.tables.replacements += 1;
                return Ok(Some(w));
            }
        }
        Ok(None)
    }

    pub(super) fn matches(&self, w: Witness) -> bool {
        let k = w.opposite;
        (w.id == k && self.has_unit(k)) || self.values.get(&k).is_some_and(|v| v.id == w.id)
    }

    pub(super) fn smaller_than(&self, other: &Self) -> bool {
        self.len() <= other.len()
    }

    pub(super) fn arrivals(&self) -> impl Iterator<Item = (u64, Witness)> + '_ {
        let thin = self
            .units
            .iter()
            .map(|&id| (id, Witness { id, opposite: id }));
        self.values.iter().map(|(&k, &v)| (k, v)).chain(thin)
    }
}
