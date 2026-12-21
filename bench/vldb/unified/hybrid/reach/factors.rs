//! Positive-length reachability is constant on S × O cells. Zero-length
//! evidence is diagonal in the *original* active terms. Keep only nonzero
//! diagonal masses, then enumerate the outer product in first-use order.
use super::{axis::Factor, search::Searches, Budget, Failure, Key, Navigator, Schedule, Stats};
use std::collections::HashMap;

type Bag<'a> = &'a [(u64, u64)];

#[derive(Default)]
struct Demand {
    left: Factor,
    right: Factor,
    diagonal: HashMap<[Key; 2], u128>,
}

impl Demand {
    /// Positive-path mass for this class cell. Star identities were already
    /// handled in the original ID space. This is also the prepayment rule.
    fn due(&self, source: Key, target: Key) -> Result<u128, Failure> {
        let mass = self
            .left
            .mass(source)
            .checked_mul(self.right.mass(target))
            .ok_or(Failure::Overflow)?;
        Ok(mass - self.diagonal.get(&[source, target]).copied().unwrap_or(0))
    }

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
        let mut demand = Demand::prepare(self, bags, star, &mut budget, stats)?;
        let mut total = stats.diagonal;
        // A predicate-only term is not a vertex. Conversely, an absent
        // label allows precisely the identity payment made above.
        if demand.left.len() == 0
            || demand.right.len() == 0
            || !self.has_predicate(p, &mut stats.work)
        {
            return Ok(total);
        }
        let mut searches = Searches::new(p, schedule);
        // Column-major pivots for a reverse-only search permute independent
        // cursors, preserving the sequence of demands within each one.
        let reverse = self.retire && schedule == Schedule::Reverse;
        let shape = [demand.left.len(), demand.right.len()];
        let fixed = budget.used;
        for outer in 0..shape[usize::from(reverse)] {
            for inner in 0..shape[usize::from(!reverse)] {
                let (i, j) = if reverse {
                    (inner, outer)
                } else {
                    (outer, inner)
                };
                let left = demand.left.at(i);
                let right = demand.right.at(j);
                let (s, t) = (left.key(), right.key());
                let due = demand.due(s, t)?;
                if due != 0 {
                    stats.class_pairs += 1;
                    let before = stats.events;
                    if searches.positive(self, [left, right], &mut budget, stats)? {
                        total = total.checked_add(due).ok_or(Failure::Overflow)?;
                    }
                    stats.reused += u64::from(stats.events == before);
                }
                // Expire even star-only pivots. A direct key can have been
                // reached much earlier through a different pivot.
                if self.support.trims() {
                    let mut prepaid = 0;
                    let settled = searches.finish(
                        self.support,
                        [left, right],
                        &mut budget,
                        stats,
                        |key| {
                            let amount = demand.due(key, t)?;
                            total = total.checked_add(amount).ok_or(Failure::Overflow)?;
                            prepaid += u64::from(amount != 0);
                            Ok(())
                        },
                    )?;
                    stats.prepaid_pairs += prepaid;
                    if settled {
                        demand.right.settle(t);
                    }
                }
            }
            if self.retire {
                let factor = if reverse { &demand.right } else { &demand.left };
                searches.retire(factor.at(outer).key(), &mut budget, stats);
                if matches!(schedule, Schedule::Forward | Schedule::Reverse) {
                    debug_assert_eq!(budget.used, fixed);
                }
            }
        }
        Ok(total)
    }
}
