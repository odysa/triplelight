//! Fixed-width, tariff-oblivious two-way search for materialized rows.
//! Each cursor retains its own BFS. Only immutable posting values and
//! common credit cross roots, within one snapshot and one orientation.
mod ledger;

use super::super::super::{Verdict, protocol::Calibration};
use super::super::{Meter, Pair, Proof, Record, Searches, Space, Table, TermId, UNBOUND};
use ledger::Clock;

impl Searches<'_> {
    pub(in super::super) fn schedule_calibrated(
        &mut self,
        table: &mut Table<Verdict>,
        meeting: bool,
        rule: Calibration,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<()> {
        let n = u32::try_from(table.len()).ok()?;
        // Every orientation-specific cursor visits a posting position
        // at most once, even for + cycles. The larger root count bounds
        // every alias set before any bids, including unseen positions.
        if self.counts() != (0, 0) {
            return None;
        }
        for i in 0..n {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let (s, t) = table.demand(i);
            if s == UNBOUND || t == UNBOUND || table.answer(i).is_some() {
                return None;
            }
            self.forward.open(s, false, space)?;
            self.reverse.open(t, false, space)?;
        }

        let mut clock = Clock::new(rule, self.counts(), space)?;
        for i in 0..n {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let pair = table.demand(i);
            let proof = self.calibrated_pair(pair, meeting, &mut clock, meter, space)?;
            meter.decide(pair, proof, space)?;
            table.commit(i, proof.yes());
        }
        meter.close_calibrated(clock.close(space))
    }

    fn calibrated_pair(
        &mut self,
        pair: Pair,
        meeting: bool,
        clock: &mut Clock,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<Proof> {
        if let Some(proof) = self.trivial(pair, meter) {
            return Some(proof);
        }
        let p = self.p?;
        let f = self.forward.lookup(pair.0)?;
        let r = self.reverse.lookup(pair.1)?;
        if let Some(proof) = self.known(pair, (f, r), None, &mut None, space) {
            return Some(proof);
        }
        if meeting && self.forward.intersects(f, &self.reverse, r, space) {
            return Some(Proof::Meet);
        }

        loop {
            let keys = [self.forward.next_cell(f), self.reverse.next_cell(r)];
            let moves = clock.bid((f, r), keys, space)?;
            meter.round(space);
            let mut arrivals = [None, None];
            // Execute both tied deliveries before accepting any proof.
            for (i, action) in moves.into_iter().enumerate() {
                let reverse = i != 0;
                let root = if reverse { r } else { f };
                let side = self.side_mut(reverse);
                let Some((value, reused)) = action.take(|| side.read(root, p, meter)) else {
                    continue;
                };
                arrivals[i] = side.deliver(root, value, pair, reverse, meter, space)?;
                if reused {
                    meter.reuse(value.is_some(), space);
                }
            }
            if let Some(proof) = self.known(pair, (f, r), meter.direct(arrivals), &mut None, space)
            {
                return Some(proof);
            }
            let [x, y] = arrivals;
            if meeting
                && (x.is_some_and(|v| self.reverse.reached(r, p, v, meter))
                    || y.is_some_and(|v| self.forward.reached(f, p, v, meter)))
            {
                return Some(Proof::Meet);
            }
        }
    }
}
