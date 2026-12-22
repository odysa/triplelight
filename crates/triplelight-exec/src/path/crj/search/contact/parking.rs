//! A nearly settled column can leave exactly one obligation in the
//! ordered stream. Its deadline is a future row. The stable bucket
//! ordinal and the column ordinal together recover its position.
//!
//! At most one deadline is created per column. Short ordinals can
//! use the existing suffix cursor and future credit words in place.
//! The explicit queue is an independent control and the fallback
//! for wide supports. Its min-heap of future deadlines grows from
//! the start of one fixed buffer. At row entry,
//! pop all due records into the far end in ascending priority. The
//! current row reads this ordered suffix backwards while new jobs
//! enter the heap. Each job occupies just one slot in either phase.
mod thread;

use super::ledger::Order;
use super::{END, Plan, Shore, Space, ledger::Credit};
use std::{fmt::Write, ops::Range};
use thread::Roster;

type Job = (u32, u32, u32);
pub(super) type Position = (usize, usize);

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
pub(super) struct Parking {
    roster: Option<Roster>,
    current: Option<u32>,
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
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Coverage {
    Open,
    Complete,
    Parked,
}

impl Parking {
    fn bytes(n: usize) -> u64 {
        (n * (size_of::<u32>() + size_of::<Job>())) as u64
    }

    /// Short factors support an intrusive directory. Wide factors
    /// keep the ordinary queue and all its explicit admission checks.
    pub(super) fn prepare_for(&mut self, m: usize, n: usize, plan: Plan, space: &mut Space<'_>) {
        if plan != Plan::Park {
            self.roster = Roster::choose(m, n, plan == Plan::Wide);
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

    /// Read one saved miss along with the ordinary suffix position.
    /// An unresolved row is written back at the end of this visit.
    pub(super) fn resume(&mut self, j: usize, word: &mut u32, at: &Credit) {
        self.current = if let Some(roster) = &self.roster {
            roster.read(word, at)
        } else {
            self.holes.get(j).copied().filter(|&v| v != END)
        };
    }

    pub(super) fn reconsider(
        &mut self,
        order: &Order<'_>,
        from: usize,
        known: impl FnOnce(usize) -> bool,
    ) {
        let Some(i) = self.current.map(|k| order.row(k as usize)) else {
            return;
        };
        if i < from {
            self.expired += 1;
        } else if known(i) {
            self.released += 1;
        } else {
            return;
        }
        self.current = None;
    }

    pub(super) fn skip_first(&mut self, ordinal: usize) -> bool {
        if self.declined || self.current.is_some() {
            return false;
        }
        self.current = Some(ordinal as u32);
        self.tentative += 1;
        true
    }

    pub(super) fn settle(
        &mut self,
        (group, j): Position,
        remaining: usize,
        done: bool,
        word: &mut u32,
        ledger: &mut [Credit],
    ) -> Coverage {
        let hole = self.current.take();
        if let Some(slot) = self.holes.get_mut(j) {
            *slot = hole.unwrap_or(END);
        }
        let Some(k) = hole.filter(|_| done && remaining > 1) else {
            if let Some(roster) = &self.roster {
                roster.save(word, &mut ledger[j], hole);
            }
            return if done && hole.is_none() {
                Coverage::Complete
            } else {
                Coverage::Open
            };
        };
        // The saved ordinal belongs to the compact opening, so the
        // corresponding factor position can exceed 16 bits.
        let i = Order::new(ledger, ledger.len()).row(k as usize);
        if let Some(roster) = &self.roster {
            roster.post(word, (group, j), ledger, i);
        } else {
            self.schedule.push((i as u32, group as u32, j as u32));
        }
        self.parked += 1;
        self.peak = self
            .peak
            .max((self.parked - self.resumed - self.skipped) as usize);
        Coverage::Parked
    }

    pub(super) fn enter(
        &mut self,
        i: usize,
        ledger: &mut [Credit],
        columns: Shore<'_>,
        words: &mut [u32],
        space: &Space<'_>,
    ) -> Option<Credit> {
        if let Some(roster) = &mut self.roster {
            return roster.start(i, ledger, columns, words, space);
        }
        let row = &mut ledger[i];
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

    pub(super) fn before(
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

    pub(super) fn settled(&mut self, yes: bool) {
        self.resumed += 1;
        self.negative += u64::from(!yes);
    }

    pub(super) fn superseded(&mut self, words: &[u32], ledger: &[Credit]) -> Option<usize> {
        let column = self.before(None, words, ledger)?;
        self.skipped += 1;
        Some(column)
    }

    pub(super) fn finish(&self) -> Option<()> {
        (self.roster.as_ref().is_none_or(Roster::empty)
            && self.schedule.pending == 0
            && self.schedule.ready.is_empty()
            && self.parked == self.resumed + self.skipped)
            .then_some(())
    }

    pub(super) fn record(&self, out: &mut String, plan: Plan) {
        if plan != Plan::Park {
            Roster::record(self.roster.as_ref(), out, plan == Plan::Wide);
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
        use super::super::{TermId, UNBOUND, ledger::arrange};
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
        park.reconsider(&Order::new(&ledger, opened), m - 2, |i| {
            assert_eq!(i, m - 1);
            false
        });
        assert!(matches!(
            park.settle((1, 2), 2, true, &mut next, &mut ledger),
            Coverage::Parked
        ));
        assert_eq!(ledger[m - 1].link_due(0), 3);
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
