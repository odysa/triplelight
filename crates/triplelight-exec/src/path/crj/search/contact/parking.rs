//! A nearly settled column can leave exactly one obligation in the
//! ordered stream. Its deadline is a future row. The stable bucket
//! ordinal and the column ordinal together recover its position.
//!
//! At most one deadline is created per column. A min-heap of future
//! deadlines grows from the start of one fixed buffer. At row entry,
//! pop all due records into the far end in ascending priority. The
//! current row reads this ordered suffix backwards while new jobs
//! enter the heap. Each job occupies just one slot in either phase.
use super::{END, Shore, Space, ledger::Credit};
use std::{fmt::Write, ops::Range};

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

    /// All additional buffers are optional until the first nomination.
    /// A refusal keeps the fully funded mixed coverage policy.
    pub(super) fn prepare(&mut self, n: usize, space: &mut Space<'_>) {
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

    /// At most one saved failure is retested per visit. The rest of
    /// the proof resumes at its previous second unresolved ordinal.
    pub(super) fn reconsider(&mut self, j: usize, from: usize, known: impl FnOnce(usize) -> bool) {
        if self.holes.is_empty() || self.holes[j] == END {
            return;
        }
        let i = self.holes[j] as usize;
        if i < from {
            self.expired += 1;
        } else if known(i) {
            self.released += 1;
        } else {
            return;
        }
        self.holes[j] = END;
    }

    pub(super) fn skip_first(&mut self, j: usize, i: usize) -> bool {
        if self.holes.is_empty() || self.holes[j] != END {
            return false;
        }
        self.holes[j] = i as u32;
        self.tentative += 1;
        true
    }

    pub(super) fn settle(&mut self, (group, j): Position, remaining: usize) -> Coverage {
        if self.holes.is_empty() || self.holes[j] == END {
            return Coverage::Complete;
        }
        if remaining <= 1 {
            return Coverage::Open;
        }
        self.schedule.push((self.holes[j], group as u32, j as u32));
        self.parked += 1;
        self.peak = self
            .peak
            .max(self.schedule.pending + self.schedule.ready.len());
        Coverage::Parked
    }

    pub(super) fn enter(
        &mut self,
        i: usize,
        row: &mut Credit,
        columns: Shore<'_>,
        space: &Space<'_>,
    ) -> Option<()> {
        let mut work = 0usize;
        self.schedule.start(i, |j| {
            work += 1;
            if work.is_multiple_of(4096) {
                space.check();
            }
            row.withdraw(columns.weight(j))
        })
    }

    pub(super) fn before(&mut self, stop: Option<Position>) -> Option<usize> {
        self.schedule.before(stop)
    }

    pub(super) fn settled(&mut self, yes: bool) {
        self.resumed += 1;
        self.negative += u64::from(!yes);
    }

    pub(super) fn superseded(&mut self) -> Option<usize> {
        let column = self.schedule.before(None)?;
        self.skipped += 1;
        Some(column)
    }

    pub(super) fn finish(&self) -> Option<()> {
        (self.schedule.pending == 0
            && self.schedule.ready.is_empty()
            && self.parked == self.resumed + self.skipped)
            .then_some(())
    }

    pub(super) fn record(&self, out: &mut String) {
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
            assert_eq!(park.skip_first(43, 17), limit == cap);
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
