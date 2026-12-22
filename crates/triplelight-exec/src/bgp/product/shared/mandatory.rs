//! Exact emptiness for a mandatory BGP with one or two shared variables.
//! Every other endpoint occurs in just one atom, so only its existence
//! matters. A positive witness never replaces ordinary enumeration.
use super::{Bgp, Mask, Pattern, Slot, Snapshot, Stop, TermId, Trace, UNBOUND, Uses, Work};

const LIMIT: usize = 4096;
type Axis = (usize, Mask);

struct Pivots {
    first: Axis,
    second: Option<Axis>,
}

impl Pivots {
    fn choose(uses: &Uses, pats: &[Pattern], row: &[TermId]) -> Option<Self> {
        let mut axes = uses.shared(row);
        let mut first = axes.next()?;
        let mut second = axes.next();
        if axes.next().is_some() {
            return None;
        }
        // Prefer a variable with more fixed opposite endpoints, then
        // more incident constraints. Preserve pattern order on a tie.
        let strength = |(_, mask): Axis| {
            let anchors = pats
                .iter()
                .enumerate()
                .filter(|(i, p)| {
                    mask & (1 << i) != 0
                        && (matches!(p[0], Slot::Const(_)) || matches!(p[2], Slot::Const(_)))
                })
                .count();
            (anchors, mask.count_ones())
        };
        if let Some(other) = &mut second
            && strength(*other) > strength(first)
        {
            std::mem::swap(&mut first, other);
        }
        Some(Self { first, second })
    }

    fn linked(&self) -> bool {
        self.second
            .is_some_and(|(_, mask)| self.first.1 & mask != 0)
    }
}

impl<S: Snapshot + ?Sized> Bgp<'_, S> {
    pub(in crate::bgp::product) fn mandatory_empty(
        &self,
        pats: &[Pattern],
        row: &[TermId],
        traced: bool,
    ) -> bool {
        if row.len() != self.w || row.iter().any(|&v| v != UNBOUND) {
            return false;
        }
        let Some(uses) = Uses::compile(pats) else {
            return false;
        };
        let Some(axes) = Pivots::choose(&uses, pats, row) else {
            return false;
        };
        // Emit completed probe work before the possibly failing ordinary
        // plan. One seed is retained for a positive witness or a cutoff.
        let trace = traced.then(|| Trace::new(&[], 1));
        let mut work = Work {
            limit: LIMIT,
            ..Work::default()
        };
        let mut trials = 0;
        let result = self.mandatory_witness(pats, row, &uses, &axes, &mut work, &mut trials);
        self.check();
        if let Some(mut tr) = trace {
            let outcome = match result {
                Ok(()) => "Witness",
                Err(Stop::Empty) => "Empty",
                Err(Stop::Budget) => "Cutoff",
            };
            tr.note("mandatory_outcome", outcome);
            tr.note("mandatory_seeks", work.seeks);
            tr.note(
                "mandatory_pivots",
                if axes.second.is_some() { 2 } else { 1 },
            );
            tr.note("mandatory_linked", u8::from(axes.linked()));
            tr.note("mandatory_trials", trials);
            tr.finish(
                "mandatory-existence",
                usize::from(result != Err(Stop::Empty)),
            );
        }
        result == Err(Stop::Empty)
    }

    fn mandatory_witness(
        &self,
        pats: &[Pattern],
        row: &[TermId],
        uses: &Uses,
        axes: &Pivots,
        work: &mut Work,
        trials: &mut usize,
    ) -> Result<(), Stop> {
        self.check_isolated(pats, row, uses, work)?;
        let mut x = self.least_support(pats, row, axes.first, TermId(0), None, work)?;
        let Some(second) = axes.second else {
            return Ok(());
        };
        let floor = self.least_support(pats, row, second, TermId(0), None, work)?;
        if !axes.linked() {
            return Ok(());
        }
        loop {
            // The unbound supports may have used incompatible witnesses.
            // Bind x in every incident edge, including repeated predicates.
            *trials += 1;
            match self.least_support(pats, row, second, floor, Some((axes.first.0, x)), work) {
                Ok(_) => return Ok(()),
                Err(Stop::Budget) => return Err(Stop::Budget),
                Err(Stop::Empty) => {}
            }
            let Some(next) = x.0.checked_add(1) else {
                return Err(Stop::Empty);
            };
            x = self.least_support(pats, row, axes.first, TermId(next), None, work)?;
        }
    }
}

#[cfg(test)]
mod tests;
