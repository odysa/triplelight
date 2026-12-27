//! Fixed-width, tariff-oblivious two-way search for materialized rows.
//! Each cursor retains its own BFS. Only immutable posting values and
//! common credit cross roots, within one snapshot and one orientation.
mod deferred;
mod ledger;

use deferred::{Attempt, Refusal};

use super::super::super::{
    Verdict,
    protocol::{Calibration, Plateau, SERVICE_TICKS},
    telemetry::BidReceipt,
};
use super::super::{Meter, Pair, Proof, Record, Reply, Searches, Space, Table, TermId, UNBOUND};

enum Policy {
    Calibrated(Calibration),
    Concave(Option<Plateau>),
}

// These policies buy the same immutable postings for the same retained
// cursors. Only the pricing state and the winning heads differ.
enum Clock {
    Calibrated(ledger::Clock),
    Single(ledger::Clock),
    Concave(deferred::Batch),
    Saturated(deferred::Saturated),
}

enum Move<'a> {
    Calibrated(ledger::Move<'a>),
    Concave(deferred::Move<'a>),
}

impl Move<'_> {
    fn take(self, read: impl FnOnce() -> Option<TermId>) -> Option<(Option<TermId>, bool)> {
        match self {
            Self::Calibrated(action) => action.take(read),
            Self::Concave(action) => action.take(read),
        }
    }
}

impl Clock {
    fn new(policy: Policy, counts: (usize, usize), space: &mut Space<'_>) -> Attempt<Self> {
        match policy {
            Policy::Calibrated(rule) => ledger::Clock::new(rule, counts, space)
                .map(Self::Calibrated)
                .ok_or(Refusal::Capacity),
            // With at most one root per role, every position is fresh.
            Policy::Concave(_) if counts.0.max(counts.1) <= 1 => {
                ledger::Clock::new(Calibration::Linear, counts, space)
                    .map(Self::Single)
                    .ok_or(Refusal::Capacity)
            }
            Policy::Concave(None) => deferred::Batch::new(counts, space).map(Self::Concave),
            Policy::Concave(Some(limit)) => {
                deferred::Saturated::new(counts, limit, space).map(Self::Saturated)
            }
        }
    }

    fn bid(
        &mut self,
        roots: (u32, u32),
        keys: [Pair; 2],
        space: &mut Space<'_>,
    ) -> Attempt<[Move<'_>; 2]> {
        match self {
            Self::Calibrated(c) | Self::Single(c) => {
                Ok(c.bid(roots, keys, space)?.map(Move::Calibrated))
            }
            Self::Concave(c) => Ok(c.bid(roots, keys, space)?.map(Move::Concave)),
            Self::Saturated(c) => Ok(c.bid(roots, keys, space)?.map(Move::Concave)),
        }
    }

    fn close(self, meter: &mut Meter, space: &mut Space<'_>) -> Attempt<()> {
        let receipt = match self {
            Self::Calibrated(c) => BidReceipt::Calibrated(c.close(space)),
            Self::Single(c) => BidReceipt::Reserve(deferred::single(c.close(space))?),
            Self::Concave(c) => BidReceipt::Reserve(c.close(space)?),
            Self::Saturated(c) => {
                let (reserve, counts) = c.close(space)?;
                BidReceipt::Plateau(reserve, counts)
            }
        };
        meter.settle(receipt).ok_or(Refusal::INVALID)
    }
}

impl Searches<'_> {
    pub(in super::super) fn schedule_calibrated(
        &mut self,
        table: &mut Table<Verdict>,
        meeting: bool,
        rule: Calibration,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Result<(), &'static str> {
        self.schedule_fixed(table, meeting, Policy::Calibrated(rule), meter, space)
            .map_err(Refusal::reason)
    }

    pub(in super::super) fn schedule_concave(
        &mut self,
        table: &mut Table<Verdict>,
        meeting: bool,
        limit: Option<Plateau>,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Result<(), &'static str> {
        self.schedule_fixed(table, meeting, Policy::Concave(limit), meter, space)
            .map_err(Refusal::reason)
    }

    fn schedule_fixed(
        &mut self,
        table: &mut Table<Verdict>,
        meeting: bool,
        policy: Policy,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Attempt<()> {
        let n = u32::try_from(table.len()).map_err(|_| Refusal::Capacity)?;
        // Every orientation-specific cursor visits a posting position
        // at most once, even for + cycles. The larger root count bounds
        // every alias set before any bids, including unseen positions.
        if self.counts() != (0, 0) {
            return Err(Refusal::Capacity);
        }
        for i in 0..n {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let (s, t) = table.demand(i);
            if s == UNBOUND || t == UNBOUND || table.answer(i).is_some() {
                return Err(Refusal::Capacity);
            }
            self.forward
                .open(s, false, space)
                .ok_or(Refusal::Capacity)?;
            self.reverse
                .open(t, false, space)
                .ok_or(Refusal::Capacity)?;
        }

        let mut clock = Clock::new(policy, self.counts(), space)?;
        for i in 0..n {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let pair = table.demand(i);
            let proof = self.calibrated_pair(pair, meeting, &mut clock, meter, space)?;
            meter.decide(pair, proof, space).ok_or(Refusal::Capacity)?;
            table.commit(i, proof.yes());
        }
        clock.close(meter, space)
    }

    fn calibrated_pair(
        &mut self,
        pair: Pair,
        meeting: bool,
        clock: &mut Clock,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Attempt<Proof> {
        if let Some(proof) = self.trivial(pair, meter) {
            return Ok(proof);
        }
        let p = self.p.ok_or(Refusal::Capacity)?;
        let f = self.forward.lookup(pair.0).ok_or(Refusal::Capacity)?;
        let r = self.reverse.lookup(pair.1).ok_or(Refusal::Capacity)?;
        if let Some(proof) = self.known(pair, (f, r), None, &mut None, space) {
            return Ok(proof);
        }
        if meeting && self.forward.intersects(f, &self.reverse, r, space) {
            return Ok(Proof::Meet);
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
                let reply = if reused {
                    Reply::Cached(value)
                } else {
                    Reply::Read(value)
                };
                arrivals[i] = side
                    .deliver(root, reply, pair, reverse, meter, space)
                    .ok_or(Refusal::Capacity)?;
            }
            if let Some(proof) = self.known(pair, (f, r), meter.direct(arrivals), &mut None, space)
            {
                return Ok(proof);
            }
            let [x, y] = arrivals;
            if meeting
                && (x.is_some_and(|v| self.reverse.reached(r, p, v, meter))
                    || y.is_some_and(|v| self.forward.reached(f, p, v, meter)))
            {
                return Ok(Proof::Meet);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn invalid_root_cannot_index_the_unit_price_ledger() {
        for price in [None, Some(Plateau::Two)] {
            for (counts, roots) in [
                ((1, 1), (1, 0)),
                ((1, 1), (0, u32::MAX)),
                ((0, 1), (0, 0)),
                ((1, 0), (0, 0)),
                ((0, 0), (0, 0)),
            ] {
                let mut space = Space::new(None, 0, None).unwrap();
                let mut clock = Clock::new(Policy::Concave(price), counts, &mut space).unwrap();
                let before = space.peak();
                let keys = [(TermId(1), UNBOUND), (TermId(2), UNBOUND)];
                let error = clock.bid(roots, keys, &mut space).err().unwrap();
                assert_eq!(error, Refusal::INVALID);
                assert_eq!(space.peak(), before);
            }
        }
    }

    #[test]
    fn one_root_per_role_reports_unit_rounds() {
        let mut space = Space::new(None, 0, None).unwrap();
        let mut clock = Clock::new(Policy::Concave(None), (1, 1), &mut space).unwrap();
        for last in [UNBOUND, TermId(3)] {
            let [left, right] = clock
                .bid((0, 0), [(TermId(1), last), (TermId(2), last)], &mut space)
                .unwrap();
            let next = (last == UNBOUND).then_some(TermId(3));
            assert_eq!(left.take(|| next), Some((next, false)));
            assert_eq!(right.take(|| next), Some((next, false)));
        }
        let Clock::Single(linear) = clock else {
            panic!("single root should use a unit clock");
        };
        let ([ties, free, cells, _], work) = deferred::single(linear.close(&mut space)).unwrap();
        assert_eq!([ties, free, cells], [2, 0, 4]);
        assert_eq!(work, [0, 2, 2 * u64::from(SERVICE_TICKS)]);
        assert_eq!(
            deferred::single([u64::MAX, 0, 0, 0]).unwrap_err().reason(),
            "clock_overflow"
        );
    }
}
