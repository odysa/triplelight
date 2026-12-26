//! One plan at a fixed delivery-to-distinct price. The optional rebate
//! preserves the control clock while omitting a repeated selected event
//! when the already-due opposite event can settle the pivot alone.
use super::super::protocol::Ratio;
use super::{Meter, Pair, Proof, Scheduler, Searches, Space, TermId, UNBOUND, watermark};

/// Experimental layout for the same physical schedule. Take the
/// setting once. It can only affect the opposite-tie arm.
pub(super) fn packed_marks() -> bool {
    static PACKED: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *PACKED.get_or_init(|| std::env::var("TL_CRJ_PENDING").as_deref() == Ok("packed"))
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Lead {
    Selected,
    Opposite,
    // At gap q the next increment is p or p+q. In either case the
    // control buys exactly one opposite step in this proposal.
    Guaranteed,
    // Zero gap plus a first classification. Both legs are due on a tie.
    Fresh,
}

/// The physical keys covered on any immutable posting are a prefix of
/// the shadow keys, possibly missing just its final predecessor. An
/// insertion ordinal, never a term ID, indexes the bitmap. Its bits
/// live in the posting directory or a separately charged vector that
/// stays empty until the first canceled fresh tie.
#[derive(Default)]
struct Pending {
    words: Vec<u64>,
    live: u64,
    issued: u64,
}

impl Pending {
    fn defer(
        &mut self, visit: &watermark::Visit, table: &mut watermark::Directory,
        space: &mut Space<'_>,
    ) -> Option<()> {
        let slot = visit.ordinal()?;
        match table.mark(slot, true) {
            Some(true) => return None,
            Some(false) => {}
            None => self.allocate(slot as usize, space)?,
        }
        self.live = self.live.checked_add(1)?;
        self.issued = self.issued.checked_add(1)?;
        Some(())
    }

    fn allocate(&mut self, slot: usize, space: &mut Space<'_>) -> Option<()> {
        let word = slot / 64;
        if word >= self.words.capacity() {
            let target = (word+1).checked_next_power_of_two()?;
            space.grow(&mut self.words, target)?;
        }
        while self.words.len() <= word {
            space.check();
            self.words.resize((word+1).min(self.words.len()+4096), 0);
        }
        let flag = 1u64 << (slot % 64);
        let bits = &mut self.words[word];
        if *bits & flag != 0 { return None }
        *bits |= flag;
        Some(())
    }

    fn delivered(&mut self, visit: &watermark::Visit, table: &mut watermark::Directory) -> Option<()> {
        if self.live == 0 { return Some(()) }
        let Some(slot) = visit.at_watermark() else { return Some(()) };
        let paid = table.mark(slot, false).unwrap_or_else(|| {
            let Some(bits) = self.words.get_mut(slot as usize / 64) else { return false };
            let flag = 1u64 << (slot % 64);
            let old = *bits & flag != 0;
            *bits &= !flag;
            old
        });
        if paid { self.live = self.live.checked_sub(1)?; }
        Some(())
    }
}


#[derive(Default)]
pub(super) struct Clock {
    // p (F + rebates) + q U - (p+q) R. Only F is physically delivered.
    gap: i64,
    // Paid pivots, F, U, R, opposite-first, waived F, head lookups.
    totals: [u64; 7],
    rebate: bool,
    omitted: u64,
    opposite_ties: bool,
    pending: Pending,
}

impl Clock {
    pub(super) fn new(rebate: bool, opposite_ties: bool) -> Self {
        Self { rebate, opposite_ties, ..Self::default() }
    }

    fn quote(
        &mut self, visit: &watermark::Visit, table: &watermark::Directory, key: Pair,
    ) -> Option<bool> {
        if key.1 == UNBOUND {
            self.totals[6] = self.totals[6].checked_add(1)?;
        }
        visit.quote(table, key)
    }

    fn propose(
        &mut self, price: Ratio, visit: &mut watermark::Visit, table: &mut watermark::Directory,
        key: Pair, meter: &mut Meter, space: &mut Space<'_>,
    ) -> Option<(Lead, Option<bool>)> {
        // At zero, the control classifies this cell unconditionally.
        // Reuse that one decision to detect a fresh tie. This does not
        // require an extra hash lookup, even at posting START.
        let classified = if self.opposite_ties && self.gap == 0 {
            Some(visit.classify(table, key.0, key.1, meter, space)?)
        } else { None };
        let lead = if classified == Some(true) {
            Lead::Fresh
        } else {
            self.before(price, visit, table, key)?
        };
        Some((lead, classified))
    }

    fn before(
        &mut self, price: Ratio, visit: &watermark::Visit, table: &watermark::Directory,
        key: Pair,
    ) -> Option<Lead> {
        let (_,q) = price.parts();
        if self.gap <= 0 { return Some(Lead::Selected) }
        if self.gap > q { return Some(Lead::Opposite) }
        if self.rebate && self.gap == q { return Some(Lead::Guaranteed) }
        Some(if self.quote(visit, table, key)? { Lead::Opposite } else { Lead::Selected })
    }

    fn cancel(
        &mut self, price: Ratio, lead: Lead, visit: &watermark::Visit,
        table: &mut watermark::Directory, key: Pair, space: &mut Space<'_>,
    ) -> Option<()> {
        // Delay the quote until the opposite proof actually cancels F.
        // Fresh means the control also canceled F. A repeat means it
        // paid p on a tie, so keep this amount only in its virtual bill.
        if lead == Lead::Guaranteed && !self.quote(visit, table, key)? {
            self.gap += price.parts().0;
            self.omitted = self.omitted.checked_add(1)?;
        }
        if lead == Lead::Fresh {
            let (p, q) = price.parts();
            self.gap += p + q;
            self.pending.defer(visit, table, space)?;
            // Count classifications here. Exclude the outstanding
            // unpaid cells at close to recover physical distinct keys.
            self.totals[2] = self.totals[2].checked_add(1)?;
        }
        self.commit(price, lead, table, None)?;
        Some(())
    }

    /// Return whether the selected delivery needs a following tie event.
    fn commit(
        &mut self, price: Ratio, lead: Lead, table: &mut watermark::Directory,
        cell: Option<(&watermark::Visit, bool, bool)>,
    ) -> Option<bool> {
        let (p,q) = price.parts();
        let unit = p+q;
        let early = lead != Lead::Selected;
        let [paid,f,u,r,cross,waived,_] = &mut self.totals;
        let mut tie = false;
        if let Some((visit,fresh,first)) = cell {
            self.pending.delivered(visit, table)?;
            self.gap += if fresh { unit } else { p };
            match lead {
                Lead::Fresh if !fresh || self.gap != unit => return None,
                Lead::Guaranteed if self.gap < unit => return None,
                Lead::Opposite if self.gap <= unit => return None,
                Lead::Selected if self.gap > unit => return None,
                _ => {}
            }
            tie = !early && self.gap == unit;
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
        (*u <= *r && *r <= f.checked_add(self.pending.issued)? && self.gap.abs() < unit).then_some(tie)
    }

    pub(super) fn close(&self, price: Ratio, meter: &mut Meter) -> Option<()> {
        let (p,q) = price.parts();
        let [_,f,u,r,..] = self.totals;
        let virtual_f = f.checked_add(self.omitted)?.checked_add(self.pending.issued)?;
        let residual = i128::from(p)*i128::from(virtual_f) + i128::from(q)*i128::from(u)
            - i128::from(p+q)*i128::from(r);
        if residual != i128::from(self.gap) { return None }
        let mut physical = self.totals;
        physical[2] = u.checked_sub(self.pending.live)?;
        meter.composite_close(physical, [self.omitted, self.pending.issued, self.pending.live])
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
        let (lead, classified) = clock.propose(price, visit, table, key, meter, space)?;
        meter.round(space);
        let mut changed = [None;2];
        if lead != Lead::Selected {
            changed[opposite] = self.side_mut(!reverse)
                .step(other, predicate, pair, !reverse, meter, space)?;
            if let Some(proof) = self.composite_answer(pair, roots, meeting, changed, meter, space) {
                let Scheduler::Composite(table, clock) = &mut self.scheduler else { return None };
                clock.cancel(price, lead, visit, table, key, space)?;
                // A canceled fresh tie has already classified its cell.
                // Others close only a previously opened continuation.
                if lead == Lead::Fresh || key.1 != UNBOUND { visit.finish(table, meter)? }
                return Some((false, Some(proof)))
            }
            // The earlier opposite event was checked against all existing
            // arrivals. The new F event below tests against the updated side.
            changed[opposite] = None;
        }
        let Scheduler::Composite(table, clock) = &mut self.scheduler else { return None };
        let fresh = match classified {
            Some(initial) => initial,
            None => visit.classify(table, key.0, key.1, meter, space)?,
        };
        let tie = clock.commit(price, lead, table, Some((visit,fresh,first)))?;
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
