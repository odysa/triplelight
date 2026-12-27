//! For each live continuation retain its least positive arrival. The
//! expansion root is already known to the cursor. Only its *return*
//! can certify a meeting. Never manufacture an arrival at time zero.
use super::{leaf::Leaf, Budget, Failure, Key, Stats, Tables, Witness};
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
    Vector(usize),
}

impl Seed {
    pub(super) fn delayed(self) -> bool {
        matches!(self, Self::Late | Self::Vector(_))
    }
}

#[derive(Default)]
struct Hashed {
    values: HashMap<u64, Witness>,
    units: HashSet<u64>,
}

impl Hashed {
    fn from_leaf(leaf: &Leaf, units: bool) -> Self {
        // Include the incoming key in the reservation. Raw and joint
        // traversal have canonical first arrivals by construction.
        let n = leaf.len() + 1;
        if units {
            let mut set = HashSet::with_capacity(n);
            for (k, w) in leaf.arrivals() {
                debug_assert!(w.is_unit(k));
                set.insert(k);
            }
            Self {
                units: set,
                ..Self::default()
            }
        } else {
            let mut values = HashMap::with_capacity(n);
            values.extend(leaf.arrivals());
            Self {
                values,
                ..Self::default()
            }
        }
    }

    fn bytes(&self) -> [usize; 2] {
        let wide = size_of::<(u64, Witness)>();
        let thin = size_of::<u64>();
        [
            self.values.len() * wide + self.units.len() * thin,
            self.values.capacity() * wide + self.units.capacity() * thin,
        ]
    }

    fn get(&self, k: u64) -> Option<Witness> {
        if !self.units.is_empty() && self.units.contains(&k) {
            Some(Witness::unit(k))
        } else {
            self.values.get(&k).copied()
        }
    }

    fn decrease(&mut self, k: u64, w: Witness) -> bool {
        // An exact unit is already its owner's minimum.
        if let Some(prior) = self.values.get_mut(&k) {
            if w.id < prior.id {
                *prior = w;
                return true;
            }
        } else {
            debug_assert!(self.units.contains(&k));
        }
        false
    }

    fn any(&self, mut test: impl FnMut((u64, Witness)) -> bool) -> bool {
        self.values.iter().any(|(&k, &w)| test((k, w)))
            || self.units.iter().any(|&k| test((k, Witness::unit(k))))
    }
}

enum Index {
    Hashed(Hashed),
    Sorted(Leaf),
}

pub(super) struct Least {
    index: Index,
    empty: bool,
    seed: Seed,
    unit_classes: bool,
}

impl Least {
    pub(super) fn new(root: Key, seed: Seed, unit_classes: bool) -> Self {
        let index = if matches!(seed, Seed::Vector(_)) {
            Index::Sorted(Leaf::default())
        } else {
            let mut table = Hashed::default();
            if seed == Seed::Eager {
                if let Some(k) = root {
                    table.values.insert(k, Witness::default());
                }
            }
            Index::Hashed(table)
        };
        Self {
            index,
            empty: root.is_none(),
            seed,
            unit_classes,
        }
    }

    fn len(&self) -> usize {
        match &self.index {
            Index::Hashed(t) => t.values.len() + t.units.len(),
            Index::Sorted(t) => t.len(),
        }
    }

    pub(super) fn records(&self, seeded: bool) -> usize {
        let reserved = seeded && self.seed != Seed::Eager && !self.seed.delayed();
        self.len() + usize::from(self.empty) + usize::from(reserved)
    }

    pub(super) fn bytes(&self) -> [usize; 2] {
        match &self.index {
            Index::Hashed(t) => t.bytes(),
            Index::Sorted(t) => t.bytes(),
        }
    }

    fn get(&self, k: u64) -> Option<Witness> {
        match &self.index {
            Index::Hashed(t) => t.get(k),
            Index::Sorted(t) => t.get(k),
        }
    }

    pub(super) fn minimum(&self, k: u64) -> Option<u64> {
        self.get(k).map(|w| w.id)
    }

    pub(super) fn seen(&self, key: Key) -> bool {
        key.map_or(self.empty, |k| self.get(k).is_some())
    }

    fn insert(&mut self, k: u64, w: Witness, tables: &mut Tables) {
        if let Index::Sorted(t) = &mut self.index {
            let Seed::Vector(limit) = self.seed else {
                unreachable!()
            };
            if t.len() < limit {
                t.insert(k, w, tables);
                return;
            }
            tables.lift(t.bytes()[1], t.len());
            self.index = Index::Hashed(Hashed::from_leaf(t, self.unit_classes));
        }
        let Index::Hashed(t) = &mut self.index else {
            unreachable!()
        };
        let unit = match self.seed {
            Seed::Vector(_) => self.unit_classes,
            Seed::Unit => true,
            Seed::Split => w.is_unit(k),
            _ => false,
        };
        if unit {
            debug_assert!(w.is_unit(k));
            t.units.insert(k);
        } else {
            t.values.insert(k, w);
        }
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
        debug_assert!(w.id >= k);
        if first {
            if !fresh && self.seed.delayed() {
                budget.add(1, stats)?;
            }
            self.insert(k, w, &mut stats.tables);
            stats.tables.inserts += 1;
            return Ok(Some(w));
        }
        let changed = match &mut self.index {
            Index::Sorted(t) => t.decrease(k, w),
            Index::Hashed(t) => t.decrease(k, w),
        };
        if changed {
            stats.tables.replacements += 1;
        }
        Ok(changed.then_some(w))
    }

    pub(super) fn matches(&self, w: Witness) -> bool {
        self.get(w.opposite).is_some_and(|v| v.id == w.id)
    }

    pub(super) fn smaller_than(&self, other: &Self) -> bool {
        self.len() <= other.len()
    }

    pub(super) fn any(&self, test: impl FnMut((u64, Witness)) -> bool) -> bool {
        match &self.index {
            Index::Hashed(t) => t.any(test),
            Index::Sorted(t) => t.arrivals().any(test),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_lift_includes_incoming_slot_and_keeps_terminal_identity() {
        for unit in [false, true] {
            let mut t = Least::new(Some(2), Seed::Vector(8), unit);
            let mut tables = Tables::default();
            for k in 0..14 {
                let [a, b] = t.bytes();
                let w = if !unit && k == 2 {
                    Witness { id: 5, opposite: 1 }
                } else {
                    Witness::unit(k)
                };
                t.insert(k, w, &mut tables);
                let [c, d] = t.bytes();
                tables.replace([a, b, a, b], [c, d, c, d]);
                assert_eq!(tables.lifts, u64::from(k >= 8));
            }
            assert_eq!(tables.lifted_keys, 8);
            assert_eq!(t.get(2).unwrap().opposite, if unit { 2 } else { 1 });
            let wide = if unit { 8 } else { 24 };
            assert_eq!(t.bytes(), [14 * wide; 2]);
            assert_eq!(
                tables.transient,
                [14 * wide + if unit { 64 } else { 128 }; 2]
            );
        }
    }
}
