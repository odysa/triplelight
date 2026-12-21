//! Positive-length reachability is constant on S × O cells. Zero-length
//! evidence is diagonal in the *original* active terms. Keep only nonzero
//! diagonal masses, then enumerate the outer product in first-use order.
use super::{search::Searches, Budget, Failure, Key, Navigator, Schedule, Stats};
use std::collections::{hash_map::Entry, HashMap};

type Bag<'a> = &'a [(u64, u64)];

#[derive(Default)]
struct Factor {
    order: Vec<Key>,
    by_class: HashMap<Key, u128>,
}

impl Factor {
    fn add(
        &mut self,
        key: Key,
        weight: u64,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<(), Failure> {
        let mass = match self.by_class.entry(key) {
            Entry::Vacant(slot) => {
                budget.add(2, stats)?;
                self.order.push(key);
                slot.insert(0)
            }
            Entry::Occupied(slot) => slot.into_mut(),
        };
        *mass = mass.checked_add(weight.into()).ok_or(Failure::Overflow)?;
        Ok(())
    }
}

#[derive(Default)]
struct Demand {
    left: Factor,
    right: Factor,
    diagonal: HashMap<[Key; 2], u128>,
}

impl Demand {
    fn prepare<const J: bool>(
        nav: &Navigator<J>,
        [left, right]: [Bag<'_>; 2],
        star: bool,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<Self, Failure> {
        let mut sources: HashMap<u64, (Key, u128)> = HashMap::new();
        let mut demand = Self::default();
        for &(id, weight) in left {
            if weight == 0 {
                continue;
            }
            let key = nav.key(0, id, &mut stats.work);
            demand.left.add(key, weight, budget, stats)?;
            if star {
                if !sources.contains_key(&id) {
                    budget.add(1, stats)?;
                }
                let (_, w) = sources.entry(id).or_insert((key, 0));
                *w = w.checked_add(weight.into()).ok_or(Failure::Overflow)?;
            }
        }
        for &(id, weight) in right {
            if weight == 0 {
                continue;
            }
            let target = nav.key(2, id, &mut stats.work);
            demand.right.add(target, weight, budget, stats)?;
            if let Some(&(source, w)) = sources.get(&id) {
                // Predicate-only IDs do not belong to the active node set.
                let active = if nav.mode == super::Projection::Raw {
                    nav.db.role(0, id, &mut stats.work).is_some()
                        || nav.db.role(2, id, &mut stats.work).is_some()
                } else {
                    source.is_some() || target.is_some()
                };
                // Remove every original identity, including an inactive one.
                let pair = [source, target];
                if !demand.diagonal.contains_key(&pair) {
                    budget.add(1, stats)?;
                }
                let amount = w.checked_mul(weight.into()).ok_or(Failure::Overflow)?;
                let paid = demand.diagonal.entry(pair).or_default();
                *paid = paid.checked_add(amount).ok_or(Failure::Overflow)?;
                if active {
                    stats.diagonal = stats
                        .diagonal
                        .checked_add(amount)
                        .ok_or(Failure::Overflow)?;
                }
            }
        }
        budget.used -= sources.len();
        Ok(demand)
    }
}

impl<const J: bool> Navigator<'_, J> {
    /// Multiplicity of a product of two already-bound variable bags filtered
    /// by a single predicate + or *. Reverse the bags for an inverse path.
    /// No pair table and no partial answer on failure. Each call resets stats.
    pub fn count(
        &self,
        bags: [Bag<'_>; 2],
        p: u64,
        star: bool,
        schedule: Schedule,
        max_records: usize,
        stats: &mut Stats,
    ) -> Result<u128, Failure> {
        *stats = Stats::default();
        let mut budget = Budget {
            used: 0,
            limit: max_records,
        };
        let demand = Demand::prepare(self, bags, star, &mut budget, stats)?;
        let mut total = stats.diagonal;
        // A predicate-only term is not a vertex. Conversely, an absent
        // label allows precisely the identity payment made above.
        if demand.left.order.is_empty()
            || demand.right.order.is_empty()
            || !self.has_predicate(p, &mut stats.work)
        {
            return Ok(total);
        }
        let mut searches = Searches::new(p, schedule);
        // Column-major pivots for a reverse-only search permute independent
        // cursors, preserving the sequence of demands within each one.
        let reverse = self.retire && schedule == Schedule::Reverse;
        let (outer, inner) = if reverse {
            (&demand.right, &demand.left)
        } else {
            (&demand.left, &demand.right)
        };
        let fixed = budget.used;
        for &root in &outer.order {
            let a = outer.by_class[&root];
            for &other in &inner.order {
                let b = inner.by_class[&other];
                let [s, t] = if reverse {
                    [other, root]
                } else {
                    [root, other]
                };
                let mass = a.checked_mul(b).ok_or(Failure::Overflow)?;
                let due = mass - demand.diagonal.get(&[s, t]).copied().unwrap_or(0);
                if due == 0 {
                    continue;
                }
                stats.class_pairs += 1;
                let before = stats.events;
                if searches.positive(self, [s, t], &mut budget, stats)? {
                    total = total.checked_add(due).ok_or(Failure::Overflow)?;
                }
                stats.reused += u64::from(stats.events == before);
            }
            if self.retire {
                searches.retire(root, &mut budget);
                if matches!(schedule, Schedule::Forward | Schedule::Reverse) {
                    debug_assert_eq!(budget.used, fixed);
                }
            }
        }
        Ok(total)
    }
}
