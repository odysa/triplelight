//! A nearly settled column can leave one or two obligations in the
//! ordered stream. Each deadline is a future row. The stable bucket
//! ordinal and the column ordinal together recover its position.
//!
//! Each column has at most one pending link. Short ordinals can
//! reuse the existing suffix cursor and future credit words. A paired
//! record carries the later opening ordinal alongside its first link.
//! Once popped, that same link can move to a second list if the
//! reverse tape still has not certified the later obligation.
//! The explicit queue is an independent control and the fallback
//! for wide supports. Its min-heap of future deadlines grows from
//! the start of one fixed buffer. At row entry,
//! pop all due records into the far end in ascending priority. The
//! current row reads this ordered suffix backwards while new jobs
//! enter the heap. Each job occupies just one slot in either phase.

use super::super::{END, Plan, Shore, Space};
use super::{
    Credit, Order,
    thread::{Due, Position, Waiting},
};
use std::{fmt::Write, ops::Range};

type Job = (u32, u32, u32);

#[derive(Default)]
struct Schedule {
    jobs: Vec<Job>,
    pending: usize,
    ready: Range<usize>,
}

impl Schedule {
    fn push(&mut self, job: Job) {
        // Jobs in the tail are distinct from all live heap entries,
        // including new ones produced by the current row.
        debug_assert!(self.pending < self.ready.start);
        let mut slot = self.pending;
        self.pending += 1;
        while slot > 0 {
            let parent = (slot - 1) / 2;
            if self.jobs[parent] <= job {
                break;
            }
            self.jobs[slot] = self.jobs[parent];
            slot = parent;
        }
        self.jobs[slot] = job;
    }

    fn pop(&mut self) -> Job {
        let job = self.jobs[0];
        self.pending -= 1;
        let last = self.jobs[self.pending];
        let mut slot = 0;
        while slot * 2 + 1 < self.pending {
            let child = slot * 2 + 1;
            let next = if child + 1 < self.pending && self.jobs[child + 1] < self.jobs[child] {
                child + 1
            } else {
                child
            };
            if last <= self.jobs[next] {
                break;
            }
            self.jobs[slot] = self.jobs[next];
            slot = next;
        }
        self.jobs[slot] = last;
        job
    }

    /// Cancel the provisional global contribution of each due cell
    /// before its row is visited. Its own decision is authoritative.
    fn start(&mut self, i: usize, mut withdraw: impl FnMut(usize) -> Option<()>) -> Option<()> {
        if !self.ready.is_empty() || self.pending > 0 && self.jobs[0].0 < i as u32 {
            return None;
        }
        let end = self.jobs.len();
        let mut first = end;
        while self.pending > 0 && self.jobs[0].0 as usize == i {
            let job = self.pop();
            withdraw(job.2 as usize)?;
            first -= 1;
            self.jobs[first] = job;
        }
        self.ready = first..end;
        Some(())
    }

    fn before(&mut self, stop: Option<Position>) -> Option<usize> {
        if self.ready.is_empty() {
            return None;
        }
        let (_, group, column) = self.jobs[self.ready.end - 1];
        if stop.is_some_and(|limit| (group as usize, column as usize) >= limit) {
            return None;
        }
        self.ready.end -= 1;
        Some(column as usize)
    }
}

#[derive(Default)]
pub(in super::super) struct Parking {
    roster: Option<Due>,
    current: Waiting,
    schedule: Schedule,
    holes: Vec<u32>,
    declined: bool,
    tentative: u64,
    released: u64,
    expired: u64,
    parked: u64,
    peak: usize,
    resumed: u64,
    negative: u64,
    skipped: u64,
    second: u64,
    checks: u64,
    cached: u64,
    refreshed: u64,
    labels: u64,
    reposted: u64,
    ratified: u64,
    corrections: u64,
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub(in super::super) enum Coverage {
    Open,
    Complete,
    Parked(usize),
}

/// A later opening is evaluated only when the first deadline moved
/// the paid frontier. A superseded or cached decision cannot change
/// any reverse evidence.
pub(in super::super) enum Review {
    Unchanged,
    Unresolved,
    Label,
    Direct,
    Negative,
}

pub(in super::super) enum Discharge {
    Release,
    Retain,
    Prepay,
}

impl Parking {
    fn bytes(n: usize) -> u64 {
        (n * (size_of::<u32>() + size_of::<Job>())) as u64
    }

    /// Short factors support an intrusive directory. Wide factors
    /// keep the ordinary queue and all its explicit admission checks.
    pub(in super::super) fn prepare_for(
        &mut self,
        m: usize,
        n: usize,
        plan: Plan,
        space: &mut Space<'_>,
    ) {
        if plan != Plan::Park {
            self.roster = Due::choose(m, n, plan);
        }
        if self.roster.is_none() {
            self.prepare(n, space);
        }
    }

    /// All additional buffers are optional until the first nomination.
    /// A refusal keeps the fully funded mixed coverage policy.
    fn prepare(&mut self, n: usize, space: &mut Space<'_>) {
        let bytes = Self::bytes(n);
        if space.input(bytes).is_none() {
            self.declined = true;
            return;
        }
        if self.holes.try_reserve_exact(n).is_err()
            || self.schedule.jobs.try_reserve_exact(n).is_err()
        {
            space.release(std::mem::take(self), bytes);
            self.declined = true;
            return;
        }
        while self.holes.len() < n {
            space.check();
            let end = (self.holes.len() + 4096).min(n);
            self.holes.resize(end, END);
            self.schedule.jobs.resize(end, (END, END, END));
        }
    }

    /// Read saved misses alongside the monotonically advancing cursor.
    pub(in super::super) fn resume(&mut self, j: usize, word: &mut u32, at: &Credit) {
        self.current = if let Some(roster) = &self.roster {
            roster.read(word, at)
        } else {
            [self.holes.get(j).copied().filter(|&v| v != END), None]
        };
    }

    pub(in super::super) fn reconsider(
        &mut self,
        order: &Order<'_>,
        from: usize,
        advanced: bool,
        known: impl Fn(usize) -> bool,
    ) {
        for hole in &mut self.current {
            let Some(k) = *hole else { break };
            let i = order.row(k as usize);
            if i < from {
                self.expired += 1;
            } else if !advanced && self.roster.as_ref().is_some_and(Due::two) {
                // The prior negative test used a frozen first label
                // and this column's private reverse tape. Without
                // a new payment only the deadline can have changed.
                self.cached += 1;
                continue;
            } else {
                self.checks += 1;
                if !known(i) {
                    continue;
                }
                self.released += 1;
            }
            *hole = None;
        }
        if self.current[0].is_none() {
            self.current[0] = self.current[1].take();
        }
    }

    pub(in super::super) fn skip_first(&mut self, ordinal: usize) -> bool {
        if self.declined {
            return false;
        }
        let first = self.current[0].is_none();
        if !first && (self.current[1].is_some() || !self.roster.as_ref().is_some_and(Due::two)) {
            return false;
        }
        self.current[usize::from(!first)] = Some(ordinal as u32);
        self.tentative += 1;
        true
    }

    pub(in super::super) fn settle(
        &mut self,
        (group, j): Position,
        remaining: usize,
        done: bool,
        word: &mut u32,
        ledger: &mut [Credit],
    ) -> Coverage {
        let holes = std::mem::take(&mut self.current);
        let [first, mut second] = holes;
        let count = 1 + usize::from(second.is_some());
        if let Some(slot) = self.holes.get_mut(j) {
            *slot = first.unwrap_or(END);
        }
        let Some(mut k) = first.filter(|_| done && remaining > count) else {
            if let Some(roster) = &self.roster {
                roster.save(word, &mut ledger[j], holes);
            }
            return if done && first.is_none() {
                Coverage::Complete
            } else {
                Coverage::Open
            };
        };
        // The order of the immutable opening can differ from row
        // order. Compare actual positions, retain compact ordinals.
        let order = Order::new(ledger, ledger.len());
        if let Some(other) = &mut second {
            self.second += 1;
            if order.row(*other as usize) < order.row(k as usize) {
                std::mem::swap(&mut k, other);
            }
        }
        let i = order.row(k as usize);
        if let Some(roster) = &self.roster {
            roster.post(word, (group, j), ledger, i, second);
        } else {
            self.schedule.push((i as u32, group as u32, j as u32));
        }
        self.parked += 1;
        let links = self.parked + self.reposted + self.corrections
            - self.resumed
            - self.skipped
            - self.corrected();
        self.peak = self.peak.max(links as usize);
        Coverage::Parked(count)
    }

    fn corrected(&self) -> u64 {
        self.roster.as_ref().map_or(0, Due::corrected)
    }

    /// Every second deadline is retired exactly once. Only a
    /// live, unresolved one requires keeping its reverse tape.
    pub(in super::super) fn discharge(
        &mut self,
        j: usize,
        words: &mut [u32],
        ledger: &mut [Credit],
        test: impl FnOnce(usize) -> Option<Review>,
    ) -> Option<Discharge> {
        let Some((roster, k)) = self
            .roster
            .as_ref()
            .and_then(|r| r.following(&ledger[j]).map(|k| (r, k)))
        else {
            return Some(Discharge::Release);
        };
        let i = Order::new(ledger, ledger.len()).row(k as usize);
        let review = test(i)?;
        self.refreshed += u64::from(!matches!(review, Review::Unchanged));
        match review {
            Review::Label | Review::Direct => {
                self.ratified += 1;
                self.labels += u64::from(matches!(review, Review::Label));
                Some(Discharge::Prepay)
            }
            Review::Negative => {
                self.corrections += 1;
                roster.repost(&mut words[j], j, ledger, i, true);
                Some(Discharge::Release)
            }
            Review::Unchanged | Review::Unresolved => {
                self.reposted += 1;
                roster.repost(&mut words[j], j, ledger, i, false);
                Some(Discharge::Retain)
            }
        }
    }

    /// An exhausted column contributes exact individual credits.
    /// Their representation follows the chosen linked layout.
    pub(in super::super) fn deposit(&mut self, row: &mut Credit, weight: u64) -> Option<()> {
        match &mut self.roster {
            Some(roster) => roster.deposit(row, weight),
            None => row.add(weight),
        }
    }

    pub(in super::super) fn enter(
        &mut self,
        i: usize,
        ledger: &mut [Credit],
        columns: Shore<'_>,
        words: &mut [u32],
        global: &Credit,
        space: &Space<'_>,
    ) -> Option<Credit> {
        if let Some(roster) = &mut self.roster {
            return roster.start(i, ledger, columns, words, global, space);
        }
        let row = &mut ledger[i];
        row.merge(global)?;
        let mut work = 0usize;
        self.schedule.start(i, |j| {
            work += 1;
            if work.is_multiple_of(4096) {
                space.check();
            }
            row.withdraw(columns.weight(j))
        })?;
        Some(row.clone())
    }

    pub(in super::super) fn before(
        &mut self,
        stop: Option<Position>,
        words: &[u32],
        ledger: &[Credit],
    ) -> Option<usize> {
        if let Some(roster) = &mut self.roster {
            roster.before(stop, words, ledger)
        } else {
            self.schedule.before(stop)
        }
    }

    pub(in super::super) fn settled(&mut self, yes: bool) {
        self.resumed += 1;
        self.negative += u64::from(!yes);
    }

    pub(in super::super) fn superseded(
        &mut self,
        words: &[u32],
        ledger: &[Credit],
    ) -> Option<usize> {
        let column = self.before(None, words, ledger)?;
        self.skipped += 1;
        Some(column)
    }

    pub(in super::super) fn finish(&self) -> Option<()> {
        (self.roster.as_ref().is_none_or(Due::empty)
            && self.schedule.pending == 0
            && self.schedule.ready.is_empty()
            && self.second == self.reposted + self.ratified + self.corrections
            && self.corrected() == self.corrections
            && self.parked + self.reposted == self.resumed + self.skipped)
            .then_some(())
    }

    pub(in super::super) fn record(&self, out: &mut String, plan: Plan) {
        if plan != Plan::Park {
            Due::record(self.roster.as_ref(), out, plan);
        }
        if plan == Plan::Twin {
            // A held row already failed the immutable first-edge
            // test. Every refresh looks up that label. A miss also
            // checks the source ID for a direct reverse proof.
            write!(
                out,
                r#","twin_second":{},"twin_checks":{},"twin_cached":{},"twin_refreshed":{},"twin_probes":{}"#,
                self.second,
                self.checks,self.cached,
                self.refreshed,
                2 * self.refreshed - self.labels
            )
            .unwrap();
            write!(out,r#","twin_reposted":{},"twin_ratified":{},"twin_corrections":{},"twin_corrected":{}"#,
                self.reposted,self.ratified,self.corrections,self.corrected()).unwrap();
        }
        write!(
            out,
            r#","park_bytes":{},"park_declined":{},"park_tentative":{},"park_released":{},"park_expired":{}"#,
            Self::bytes(self.holes.len()),self.declined,self.tentative,self.released,self.expired
        ).unwrap();
        write!(out,r#","park_count":{},"park_peak":{},"park_resumed":{},"park_negative":{},"park_skipped":{}"#,
            self.parked,self.peak,self.resumed,self.negative,self.skipped
        ).unwrap();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_large_factor_position_can_have_a_short_deadline_ordinal() {
        use super::super::{TermId, UNBOUND, arrange};
        let m = 70000;
        let mut first = vec![UNBOUND; m];
        first[m - 1] = TermId(1);
        first[m - 2] = TermId(1);
        let mut ledger = vec![Credit::default(); m];
        let opened = arrange(&mut ledger, &first, || {});
        assert_eq!(opened, 2);
        let mut space = Space::new(None, 0, None).unwrap();
        let mut park = Parking::default();
        park.prepare_for(opened, 5, Plan::Thread, &mut space);
        let mut next = 0;
        park.resume(2, &mut next, &ledger[2]);
        assert!(park.skip_first(0));
        next += 1;
        assert!(matches!(
            park.settle((1, 2), 2, false, &mut next, &mut ledger),
            Coverage::Open
        ));
        park.resume(2, &mut next, &ledger[2]);
        park.reconsider(&Order::new(&ledger, opened), m - 2, true, |i| {
            assert_eq!(i, m - 1);
            false
        });
        assert!(matches!(
            park.settle((1, 2), 2, true, &mut next, &mut ledger),
            Coverage::Parked(1)
        ));
        assert_eq!(ledger[m - 1].link_due(0), 3);
        assert_eq!(space.peak(), 0);
    }

    #[test]
    fn reopen_in_factor_order_even_when_the_first_two_misses_have_late_positions() {
        use super::super::{TermId, UNBOUND, arrange};
        let m = 70000;
        let mut first = vec![UNBOUND; m];
        first[m - 5..].fill(TermId(1));
        let mut ledger = vec![Credit::default(); m];
        let opened = arrange(&mut ledger, &first, || {});
        assert_eq!(opened, 5);
        let mut space = Space::new(None, 0, None).unwrap();
        let mut park = Parking::default();
        let mut words = vec![0; 5];
        park.prepare_for(opened, 5, Plan::Twin, &mut space);
        park.resume(2, &mut words[2], &ledger[2]);
        assert!(park.skip_first(0));
        assert!(park.skip_first(3));
        assert!(!park.skip_first(4));
        words[2] = 5;
        assert!(matches!(
            park.settle((1, 2), 4, true, &mut words[2], &mut ledger),
            Coverage::Parked(2)
        ));
        let keys = [TermId(2); 5];
        let rank = crate::id_hash::IdMap::default();
        let columns = Shore::new(&keys, &[2; 5], &rank);
        for i in [m - 4, m - 1] {
            let mut global = Credit::default();
            global.add(2).unwrap();
            let prior = park
                .enter(i, &mut ledger, columns, &mut words, &global, &space)
                .unwrap();
            assert_eq!((prior.pairs(), prior.mass()), (0, 0));
            assert_eq!(park.before(None, &words, &ledger), Some(2));
            park.settled(true);
            let moved = park
                .discharge(2, &mut words, &mut ledger, |future| {
                    assert_eq!(future, m - 1);
                    Some(Review::Unchanged)
                })
                .unwrap();
            assert_eq!(matches!(moved, Discharge::Retain), i == m - 4);
        }
        assert!(park.finish().is_some());
        assert_eq!(space.peak(), 0);
    }

    #[test]
    fn wide_openings_fall_back_to_the_explicit_queue() {
        let mut space = Space::new(None, 0, None).unwrap();
        let mut park = Parking::default();
        park.prepare_for(65536, 5, Plan::Thread, &mut space);
        assert!(park.roster.is_none());
        assert_eq!(space.peak(), 80);
    }

    #[test]
    fn extended_openings_retain_the_explicit_and_no_queue_fallbacks() {
        for bits in [16, 21] {
            let plan = if bits == 16 { Plan::Thread } else { Plan::Wide };
            let limit = 1usize << bits;
            for opened in [limit - 1, limit, limit + 1] {
                for cap in [79u64, 80] {
                    let budget = crate::MemoryBudget::new(cap);
                    let mut space = Space::new(Some(&budget), 0, None).unwrap();
                    let mut park = Parking::default();
                    park.prepare_for(opened, 5, plan, &mut space);
                    assert_eq!(park.roster.is_some(), opened < limit);
                    assert_eq!(park.declined, opened >= limit && cap < 80);
                    assert_eq!(
                        space.peak(),
                        if opened >= limit && cap == 80 { 80 } else { 0 }
                    );
                    assert_eq!(park.skip_first(2), !park.declined);
                    park.finish().unwrap();
                    drop(park);
                    drop(space);
                    assert_eq!(budget.used(), 0);
                }
            }
        }
    }

    #[test]
    fn denied_optional_reservation_leaves_no_obligation() {
        let n = 73;
        let cap = Parking::bytes(n);
        assert_eq!(cap, 16 * n as u64);
        for limit in [cap - 1, cap] {
            let budget = crate::MemoryBudget::new(limit);
            let mut space = Space::new(Some(&budget), 0, None).unwrap();
            let mut park = Parking::default();
            park.prepare(n, &mut space);
            assert_eq!(park.declined, limit < cap);
            assert_eq!(park.skip_first(17), limit == cap);
            assert_eq!(space.peak(), if limit < cap { 0 } else { cap });
            park.finish().unwrap();
            drop(park);
            drop(space);
            assert_eq!(budget.used(), 0);
        }
    }

    #[test]
    fn sorted_deadlines_and_new_insertions_share_one_allocation() {
        let mut q = Schedule {
            jobs: vec![(END, END, END); 96],
            ..Schedule::default()
        };
        let mut expected = Vec::new();
        for row in 0..16 {
            let mut order = Vec::new();
            q.start(row, |j| {
                order.push(j as u32);
                Some(())
            })
            .unwrap();
            expected.sort_unstable();
            let due: Vec<Job> = expected
                .iter()
                .copied()
                .filter(|j: &Job| j.0 == row as u32)
                .collect();
            assert_eq!(order, due.iter().map(|j| j.2).collect::<Vec<_>>());
            for item in &due {
                assert_eq!(q.before(Some((item.1 as usize, item.2 as usize))), None);
                assert_eq!(
                    q.before(Some((item.1 as usize, item.2 as usize + 1))),
                    Some(item.2 as usize)
                );
                if item.2 < 48 {
                    let replacement = (row as u32 + 1, item.1, item.2 + 48);
                    expected.push(replacement);
                    q.push(replacement);
                }
            }
            assert_eq!(q.before(None), None);
            if row == 0 {
                for j in (0..48u32).rev() {
                    let job = (1 + j % 12, (j * 11) % 7, j);
                    q.push(job);
                    expected.push(job);
                }
            }
        }
        assert_eq!(q.pending, 0);
        assert!(q.ready.is_empty());
    }
}
