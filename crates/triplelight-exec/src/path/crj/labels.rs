//! Live targets with at most two exterior witnesses. The index must
//! exhibit a disjoint target or establish that *every* remaining target
//! shares a witness. A fixed number of representatives suffices.
//!
//! Collapse columns with the same label set into one edge. A label of
//! degree >2 is forced in every two-element hitting set. If all forced
//! labels are hit, two forbidden labels touch at most four light edges.
//! See Bannach et al., Algorithmica (2022), dynamic hitting set, §4.2.
use crate::{
    UNBOUND,
    id_hash::{FastMap, IdMap},
    model::TermId,
};
use std::hash::Hash;

#[derive(Clone, Copy, Debug, Eq, Hash, PartialEq)]
pub(super) struct Labels([TermId; 2]);

impl Labels {
    pub(super) const EMPTY: Self = Self([UNBOUND; 2]);

    /// Keep the first two *distinct* exterior arrivals. Canonicalization
    /// affects grouping only. Neither witness can ever be replaced.
    pub(super) fn observe(&mut self, step: Option<TermId>, outside: &dyn Fn(TermId) -> bool) {
        let Some(v) = step else { return };
        let [a, b] = self.0;
        if b != UNBOUND || a == v || !outside(v) {
            return;
        }
        self.0 = if a == UNBOUND || v < a {
            [v, a]
        } else {
            [a, v]
        };
    }

    pub(super) fn hits(self, other: Self) -> bool {
        self.0
            .into_iter()
            .any(|v| v != UNBOUND && other.0.contains(&v))
    }
}

/// A dense prefix is important. Taking even one item from a hash
/// table can scan all of its old capacity after many deletions.
struct List<T> {
    values: Vec<T>,
    positions: FastMap<T, usize>,
}

impl<T> Default for List<T> {
    fn default() -> Self {
        Self {
            values: Vec::new(),
            positions: FastMap::default(),
        }
    }
}

impl<T: Copy + Hash + Eq> List<T> {
    fn len(&self) -> usize {
        self.values.len()
    }

    fn prefix(&self, n: usize) -> impl Iterator<Item = T> + '_ {
        self.values.iter().copied().take(n)
    }

    fn set(&mut self, value: T, present: bool) {
        if present {
            self.positions.entry(value).or_insert_with(|| {
                self.values.push(value);
                self.values.len() - 1
            });
        } else if let Some(i) = self.positions.remove(&value) {
            self.values.swap_remove(i);
            if let Some(new) = self.values.get(i) {
                *self.positions.get_mut(new).expect("moved item is live") = i;
            }
        }
    }
}

#[derive(Default)]
pub(super) struct Pending {
    groups: FastMap<Labels, Vec<(usize, u64)>>,
    adjacent: IdMap<List<Labels>>,
    forced: List<TermId>,
    light: List<Labels>,
    single: List<Labels>,
    mass: u64,
}

impl Pending {
    pub(super) fn remaining(&self) -> u64 {
        self.mass
    }

    fn refresh(&mut self, edge: Labels) {
        let light = edge
            .0
            .iter()
            .all(|v| self.adjacent.get(v).is_none_or(|l| l.len() <= 2));
        self.light.set(edge, light);
    }

    fn change(&mut self, labels: Labels, present: bool) {
        if labels == Labels::EMPTY {
            return;
        }
        if labels.0[1] == UNBOUND {
            self.single.set(labels, present);
            return;
        }
        for v in labels.0 {
            let incident = self.adjacent.entry(v).or_default();
            let old = incident.len();
            incident.set(labels, present);
            let now = incident.len();
            if (old > 2) != (now > 2) {
                self.forced.set(v, now > 2);
                // Crossing the threshold only touches two or three edges.
                let mut affected = [Labels::EMPTY; 3];
                for (to, edge) in affected.iter_mut().zip(incident.prefix(3)) {
                    *to = edge;
                }
                for &edge in &affected[..now] {
                    self.refresh(edge)
                }
            }
        }
        if present {
            self.refresh(labels)
        } else {
            self.light.set(labels, false)
        }
    }

    pub(super) fn add(&mut self, target: usize, labels: Labels, weight: u64) {
        self.mass += weight;
        let columns = self.groups.entry(labels).or_default();
        columns.push((target, weight));
        if columns.len() == 1 {
            self.change(labels, true)
        }
    }

    fn disjoint(&self, forbidden: Labels) -> Option<Labels> {
        if self
            .groups
            .get(&Labels::EMPTY)
            .is_some_and(|g| !g.is_empty())
        {
            return Some(Labels::EMPTY);
        }
        let allowed = |edge: &Labels| !edge.hits(forbidden);
        if let Some(key) = self.single.prefix(3).find(allowed) {
            return Some(key);
        }
        if let Some(v) = self.forced.prefix(3).find(|v| !forbidden.0.contains(v)) {
            // At most two distinct neighbors of this vertex can be blocked.
            let found = self.adjacent[&v].prefix(3).find(allowed);
            debug_assert!(found.is_some());
            return found;
        }
        self.light.prefix(5).find(allowed)
    }

    /// Remove one target before resolving it. A surviving target with
    /// updated labels must only be reinserted when the row is finished.
    pub(super) fn take(&mut self, forbidden: Labels) -> Option<usize> {
        let key = self.disjoint(forbidden)?;
        let group = self.groups.get_mut(&key).expect("live edge");
        let (column, weight) = group.pop().expect("live column");
        self.mass -= weight;
        if group.is_empty() {
            self.change(key, false)
        }
        Some(column)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn every_disjoint_query_survives_heavy_transitions_duplicates_and_deletions() {
        let mut keys = vec![Labels::EMPTY];
        for a in 1..10 {
            keys.push(Labels([TermId(a), UNBOUND]));
            for b in a + 1..10 {
                keys.push(Labels([TermId(a), TermId(b)]));
            }
        }
        let mut index = Pending::default();
        let mut live = FastMap::default();
        let mut rng = 83u64;
        for j in 0..2000 {
            rng = rng.wrapping_mul(6364136223846793005).wrapping_add(1);
            if j < 100 || rng >> 63 == 0 {
                let k = keys[(rng as usize >> 9) % keys.len()];
                index.add(j, k, j as u64 + 1);
                live.insert(j, k);
            } else {
                let q = keys[(rng as usize >> 12) % keys.len()];
                if let Some(r) = index.take(q) {
                    assert!(!live.remove(&r).unwrap().hits(q));
                } else {
                    assert!(live.values().all(|k| k.hits(q)))
                }
            }
            assert_eq!(index.remaining(), live.keys().map(|&k| k as u64 + 1).sum());
            for &q in &keys {
                assert_eq!(
                    index.disjoint(q).is_some(),
                    live.values().any(|k| !k.hits(q))
                );
            }
        }
    }
}
