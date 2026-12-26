//! After the forward queue closes, every remaining call on that row
//! returns before it can open or advance a reverse cursor. Use the closed
//! horizon as a sparse, exact projection of the unpaid demand.
use super::super::super::guard::Fold as Charges;
use super::{Candidate, Demand, Failure, Guard, Picks, Product, Schedule, Searches, Terminal};

pub(super) struct Fold<'a> {
    product: &'a Product,
    demand: &'a Demand,
}

impl Picks {
    /// Each retained term has a unique encounter offset, even if both
    /// representatives of one group are interleaved with other groups.
    fn position(&self, item: Candidate) -> usize {
        let g = &self.groups[item.rank];
        if self.terms[g.first].id == item.id {
            g.first
        } else {
            g.next
        }
    }
}

impl Product {
    /// Return the sole paying column for this occurrence of the source.
    /// At a star collision either the target was promoted, or only the
    /// source could be promoted. Without promotion the cell is diagonal.
    fn payment(&self, source: Candidate, column: usize) -> Option<usize> {
        let left = self.left.first(source.rank);
        let right = &self.right.groups[column];
        let initial = source.id == left;
        if !self.star || left != self.right.first(column) {
            return initial.then_some(right.first);
        }
        match (initial, right.both) {
            (true, true) => Some(right.next),
            (false, false) => Some(right.first),
            _ => None,
        }
    }
}

impl<'a> Fold<'a> {
    pub(super) fn plan(
        product: &'a Product,
        demand: &'a Demand,
        guard: Option<Guard>,
        schedule: Schedule,
        charges: &mut Charges,
    ) -> Option<Self> {
        if schedule == Schedule::Reverse
            || !matches!(
                guard,
                Some(
                    Guard::Fold
                        | Guard::Combined
                        | Guard::Mask
                        | Guard::Leaders
                        | Guard::Dynamic
                        | Guard::Finger
                        | Guard::Clipped
                        | Guard::Safe
                        | Guard::Aligned
                        | Guard::Dense
                        | Guard::Small
                        | Guard::Implicit
                        | Guard::Borrowed
                        | Guard::Sealed
                )
            )
        {
            return None;
        }
        // The explicit path checks even unreachable cell products.
        // A sparse sum could otherwise hide a multiplication overflow.
        if demand
            .left
            .max_mass()
            .checked_mul(demand.right.max_mass())
            .is_none()
        {
            charges.overflow_fallback = true;
            return None;
        }
        Some(Self { product, demand })
    }

    pub(super) fn remaining<T: Terminal>(
        &self,
        searches: &Searches<T>,
        source: Candidate,
        next: Candidate,
        slots: usize,
        charges: &mut Charges,
    ) -> Result<Option<u128>, Failure> {
        if slots <= 1 {
            return Ok(None);
        }
        charges.checks += 1;
        let key = self.demand.left.at(source.rank).key();
        let Some(row) = searches.closed_row(key) else {
            return Ok(None);
        };
        let capacity = row.cost();
        // At most one remaining slot can be a literal identity. Use
        // capacity rather than length because hashing visits empty space.
        if slots - 1 <= capacity {
            return Ok(None);
        }
        let cut = self.product.right.position(next);
        charges.rows += 1;
        charges.slots += slots as u64;
        charges.capacity += capacity as u64;
        let mut mass = 0u128;
        for hit in row.ranks(&self.demand.right) {
            charges.hits += 1;
            let Some(rank) = hit else {
                continue;
            };
            let target = self.demand.right.at(rank).key();
            if self.product.payment(source, rank).is_some_and(|i| i >= cut) {
                mass = mass
                    .checked_add(self.demand.due(key, target)?)
                    .ok_or(Failure::Overflow)?;
                charges.credited += 1;
            }
        }
        Ok(Some(mass))
    }
}
