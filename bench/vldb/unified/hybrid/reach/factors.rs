//! Positive-length reachability is constant on S × O cells. Zero-length
//! evidence is diagonal in the *original* active terms. Keep only nonzero
//! diagonal masses, then enumerate the outer product in first-use order.
use super::{axis::Factor, search::Searches, Budget, Failure, Key, Navigator, Schedule, Stats};
use super::{
    guard::{Horizon, Implicit, Lanes, Mask},
    Guard, Projection, Reuse, Support,
};
use std::collections::HashMap;
mod selected;
use selected::{Picks, Product};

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
        mut picks: Option<&mut [Picks; 2]>,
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
            let rank = demand.left.add(key, weight, budget, stats)?;
            if let Some(chosen) = picks.as_mut() {
                chosen[0].offer(rank, id, star, budget, stats)?;
            }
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
            let rank = demand.right.add(target, weight, budget, stats)?;
            if let Some(chosen) = picks.as_mut() {
                chosen[1].offer(rank, id, star, budget, stats)?;
            }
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
        if self.reuse.ordered()
            && (matches!(self.guard, None | Some(Guard::Fallback)) || schedule != Schedule::Meeting)
        {
            return Err(Failure::Incompatible);
        }
        if self.guard.is_some()
            && (self.defer
                || self.support != Support::All
                || (!self.reuse.ordered() && self.reuse != Reuse::Separate)
                || schedule == Schedule::Early)
        {
            return Err(Failure::Incompatible);
        }
        let mut selected = self.guard.map(|_| <[Picks; 2]>::default());
        let mut demand = Demand::prepare(self, bags, star, selected.as_mut(), &mut budget, stats)?;
        stats.selection.left = demand.left.len();
        stats.selection.right = demand.right.len();
        let mut total = stats.diagonal;
        // A predicate-only term is not a vertex. Conversely, an absent
        // label allows precisely the identity payment made above.
        if demand.left.len() == 0
            || demand.right.len() == 0
            || !self.has_predicate(p, &mut stats.work)
        {
            return Ok(total);
        }
        if let Some(picks) = selected {
            let plan = Product::plan(&demand, picks, star, stats)?;
            if self.guard == Some(Guard::Fallback) && stats.selection.collisions > 0 {
                // Make a fresh decision before starting any cursor. Charge
                // the discarded selection and retain the larger peak.
                drop(plan);
                drop(demand);
                let raw = Navigator {
                    db: self.db,
                    mode: Projection::Raw,
                    masks: [super::Mask::All, super::Mask::All],
                    positions: self.positions,
                    retire: self.retire,
                    defer: false,
                    support: Support::All,
                    reuse: Reuse::Separate,
                    guard: None,
                };
                let prior = std::mem::take(stats);
                let result = raw.count(bags, p, star, schedule, max_records, stats);
                let (l, r) = (stats.selection.left, stats.selection.right);
                stats.selection = prior.selection;
                stats.selection.left = l;
                stats.selection.right = r;
                stats.selection.cells = stats.class_pairs;
                stats.selection.fallback = true;
                stats.peak_records = stats.peak_records.max(prior.peak_records);
                stats.work.read_bytes += prior.work.read_bytes;
                stats.work.decoded += prior.work.decoded;
                stats.work.sorted += prior.work.sorted;
                stats.work.buffered += prior.work.buffered;
                return result;
            }
            let width = demand.left.len().max(demand.right.len());
            stats.selection.largest_axis = width;
            let fits = width <= u128::BITS as usize;
            return match self.guard {
                Some(Guard::Mask) if fits => {
                    plan.evaluate::<J, Mask<false>>(&demand, self, p, schedule, &mut budget, stats)
                }
                Some(
                    Guard::Leaders
                    | Guard::Dynamic
                    | Guard::Finger
                    | Guard::Small
                    | Guard::Implicit,
                ) if fits => {
                    if self.guard != Some(Guard::Leaders) {
                        stats.selection.lookup.prepare(&mut demand.left);
                        stats.selection.lookup.prepare(&mut demand.right);
                    }
                    if self.guard == Some(Guard::Implicit) {
                        return match width {
                            0..=32 => plan.evaluate::<J, Implicit<u32>>(
                                &demand,
                                self,
                                p,
                                schedule,
                                &mut budget,
                                stats,
                            ),
                            33..=64 => plan.evaluate::<J, Implicit<u64>>(
                                &demand,
                                self,
                                p,
                                schedule,
                                &mut budget,
                                stats,
                            ),
                            _ => plan.evaluate::<J, Implicit<Lanes>>(
                                &demand,
                                self,
                                p,
                                schedule,
                                &mut budget,
                                stats,
                            ),
                        };
                    }
                    if self.guard == Some(Guard::Small) && width <= u16::BITS as usize {
                        return plan.evaluate::<J, Mask<true, u16>>(
                            &demand,
                            self,
                            p,
                            schedule,
                            &mut budget,
                            stats,
                        );
                    }
                    plan.evaluate::<J, Mask<true>>(&demand, self, p, schedule, &mut budget, stats)
                }
                Some(
                    Guard::Narrow
                    | Guard::Combined
                    | Guard::Mask
                    | Guard::Leaders
                    | Guard::Dynamic
                    | Guard::Finger
                    | Guard::Small
                    | Guard::Implicit,
                ) => {
                    stats.selection.wide = matches!(
                        self.guard,
                        Some(
                            Guard::Mask
                                | Guard::Leaders
                                | Guard::Dynamic
                                | Guard::Finger
                                | Guard::Small
                                | Guard::Implicit
                        )
                    );
                    plan.evaluate::<J, Horizon<true>>(
                        &demand,
                        self,
                        p,
                        schedule,
                        &mut budget,
                        stats,
                    )
                }
                _ => plan.evaluate::<J, Horizon<false>>(
                    &demand,
                    self,
                    p,
                    schedule,
                    &mut budget,
                    stats,
                ),
            };
        }
        let mut searches = Searches::<super::direct::Direct>::new(p, schedule);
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
