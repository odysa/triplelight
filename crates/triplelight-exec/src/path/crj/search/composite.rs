//! One plan at a fixed delivery-to-distinct price. A strict crossing
//! buys the opposite first and can retire the pending selected proposal.
//! No cursor, directory entry or event is advanced for an unpaid cell.
use super::super::protocol::Ratio;
use super::{Meter, Pair, Proof, Scheduler, Searches, Space, TermId, UNBOUND, watermark};

#[derive(Default)]
pub(super) struct Clock {
    // p F + q U - (p+q) R. This stays strictly between -(p+q) and p+q.
    gap: i64,
    // Paid pivots, F, U, R, strict crossings, waived F, head previews.
    totals: [u64; 7],
}

impl Clock {
    fn before(
        &mut self, price: Ratio, visit: &watermark::Visit, table: &watermark::Directory,
        key: Pair,
    ) -> Option<bool> {
        let (_, q) = price.parts();
        // A new key contributes p+q and a repeat p. Only the middle
        // interval needs a quote before committing to a selected event.
        if self.gap <= 0 { return Some(false) }
        if self.gap > q { return Some(true) }
        if key.1 == UNBOUND {
            self.totals[6] = self.totals[6].checked_add(1)?;
        }
        visit.quote(table, key)
    }

    /// Return whether the selected delivery needs a following tie event.
    fn commit(&mut self, price: Ratio, early: bool, cell: Option<(bool, bool)>) -> Option<bool> {
        let (p,q) = price.parts();
        let unit = p+q;
        let [paid,f,u,r,cross,waived,_] = &mut self.totals;
        let mut tie = false;
        if let Some((fresh,first)) = cell {
            self.gap += if fresh { unit } else { p };
            if early != (self.gap > unit) { return None }
            tie = self.gap == unit;
            *paid = paid.checked_add(u64::from(first))?;
            *f = f.checked_add(1)?;
            *u = u.checked_add(u64::from(fresh))?;
        } else {
            if !early || self.gap <= 0 { return None }
            *waived = waived.checked_add(1)?;
        }
        if early || tie {
            *r = r.checked_add(1)?;
            self.gap -= unit;
        }
        *cross = cross.checked_add(u64::from(early))?;
        (*u <= *r && *r <= *f && self.gap.abs() < unit).then_some(tie)
    }

    pub(super) fn close(&self, price: Ratio, meter: &mut Meter) -> Option<()> {
        let (p,q) = price.parts();
        let [_,f,u,r,..] = self.totals;
        let residual = i128::from(p)*i128::from(f) + i128::from(q)*i128::from(u)
            - i128::from(p+q)*i128::from(r);
        if residual != i128::from(self.gap) { return None }
        meter.composite_close(self.totals)
    }
}

impl Searches<'_> {
    fn composite_answer(
        &self, pair: Pair, roots: (u32,u32), meeting: bool, changed: [Option<TermId>;2],
        meter: &mut Meter, space: &Space<'_>,
    ) -> Option<Proof> {
        if let Some(proof) = self.known(pair, roots, meter.direct(changed), &mut None, space) {
            return Some(proof)
        }
        (meeting && (changed[0].is_some_and(|v| self.reverse.has(roots.1,v))
            || changed[1].is_some_and(|v| self.forward.has(roots.0,v)))).then_some(Proof::Meet)
    }

    pub(super) fn composite_round(
        &mut self, pair: Pair, predicate: TermId, roots: (u32,u32),
        policy: (bool, bool, Ratio), visit: &mut watermark::Visit,
        meter: &mut Meter, space: &mut Space<'_>,
    ) -> Option<(bool, Option<Proof>)> {
        let (reverse,meeting,price) = policy;
        let (id,other) = if reverse { (roots.1,roots.0) } else { roots };
        let selected = usize::from(reverse);
        let opposite = 1-selected;
        let key = self.side(reverse).next_cell(id);
        let first = self.side(reverse).unpaid(id);
        let Scheduler::Composite(table, clock) = &mut self.scheduler else { return None };
        let early = clock.before(price, visit, table, key)?;
        meter.round(space);
        let mut changed = [None;2];
        if early {
            changed[opposite] = self.side_mut(!reverse)
                .step(other, predicate, pair, !reverse, meter, space)?;
            if let Some(proof) = self.composite_answer(pair, roots, meeting, changed, meter, space) {
                let Scheduler::Composite(table, clock) = &mut self.scheduler else { return None };
                clock.commit(price, true, None)?;
                // START has not opened a visit. A continuation closes at
                // the previous paid predecessor, never at this proposal.
                if key.1 != UNBOUND { visit.finish(table, meter)? }
                return Some((false, Some(proof)))
            }
            // The earlier opposite event was checked against all existing
            // arrivals. The new F event below tests against the updated side.
            changed[opposite] = None;
        }
        let Scheduler::Composite(table, clock) = &mut self.scheduler else { return None };
        let fresh = visit.classify(table, key.0, key.1, meter, space)?;
        let tie = clock.commit(price, early, Some((fresh,first)))?;
        changed[selected] = self.side_mut(reverse)
            .step(id, predicate, pair, reverse, meter, space)?;
        if tie {
            changed[opposite] = self.side_mut(!reverse)
                .step(other, predicate, pair, !reverse, meter, space)?;
        }
        let boundary = changed[selected].is_none();
        let proof = self.composite_answer(pair, roots, meeting, changed, meter, space);
        if boundary || proof.is_some() {
            let Scheduler::Composite(table, _) = &mut self.scheduler else { return None };
            visit.finish(table, meter)?;
        }
        Some((boundary, proof))
    }
}
