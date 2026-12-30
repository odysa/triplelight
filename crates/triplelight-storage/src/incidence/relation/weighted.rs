//! Address incoming-star slices in PSO order on two immutable aligned
//! relations. No label array, degree map or expanded pair is materialized.
use super::{Relation, Table, check};
use crate::model::TermId;
use std::{io, ops::Range};
use triplelight_core::storage::WeightedPage;

mod continuation;

// One interval of a sorted POS-to-PSO inverse. `cut` stores a selected
// PSO slot, then the absolute POS ordinal of the split in this interval.
#[derive(Clone, Copy)]
struct Window {
    start: u32,
    end: u32,
    weight: u32,
    cut: u32,
}

impl Window {
    fn new(range: Range<usize>, weight: usize) -> Self {
        // Table::open and Relation::validate cap both lengths below 2^32.
        Self {
            start: range.start as u32,
            end: range.end as u32,
            weight: weight as u32,
            cut: 0,
        }
    }

    fn len(self) -> u32 {
        self.end - self.start
    }

    fn bits(self) -> u64 {
        (32 - self.len().leading_zeros()) as u64
    }

    fn midpoint(self) -> u32 {
        self.start + self.len() / 2
    }

    fn split(self, outer: &Relation, pivot: u32, work: &mut WeightedPage) -> u32 {
        // No inverse means PSO slots equal their POS ordinals.
        if outer.inverse.n == 0 {
            return pivot.clamp(self.start, self.end);
        }
        let mid = self.midpoint();
        let (mut a, mut b) = match self.cut.cmp(&pivot) {
            std::cmp::Ordering::Equal => return mid,
            std::cmp::Ordering::Less => (mid + 1, self.end),
            std::cmp::Ordering::Greater => (self.start, mid),
        };
        while a < b {
            let i = a + (b - a) / 2;
            work.slots += 1;
            if outer.slot(i as usize) < pivot as usize {
                a = i + 1;
            } else {
                b = i;
            }
        }
        a
    }
}

#[derive(Default, Clone, Copy)]
struct Exceptions {
    count: usize,
    bits: u64,
}

impl Exceptions {
    fn add(&mut self, w: Window) {
        self.count += 1;
        self.bits += w.bits();
    }
}

#[derive(Clone, Copy, Default)]
struct Profile {
    covered: usize,
    mass: u128,
    positive: Exceptions,
    candidate: u32,
    balance: u64,
}

impl Profile {
    fn observe(&mut self, w: Window) {
        if w.weight == 0 {
            return;
        }
        self.mass += u128::from(w.len()) * u128::from(w.weight);
        self.positive.add(w);
        self.covered += w.len() as usize;
        // Weighted majority over positive labels. Pairwise cancellation
        // preserves any class saving more than half of their bit lengths.
        if w.weight == self.candidate {
            self.balance += w.bits();
        } else if self.balance >= w.bits() {
            self.balance -= w.bits();
        } else {
            self.candidate = w.weight;
            self.balance = w.bits() - self.balance;
        }
    }
}

struct Page<'a> {
    outer: &'a Relation,
    inner: &'a Relation,
    poll: &'a dyn Fn(),
    work: WeightedPage,
    summary: Option<Profile>,
}

impl Relation {
    fn object_run(&self, g: usize) -> Range<usize> {
        self.object_start(g)..self.ends.at(g) as usize
    }
}

impl Page<'_> {
    fn poll(&self, i: usize) {
        if i.is_multiple_of(512) {
            (self.poll)();
        }
    }

    // Inspect the smaller anchor dictionary for positive weights. Only
    // an explicitly nonzero baseline requires the unmatched outer groups.
    // The second argument retains the matched inner POS end for optional
    // continuation. Address-only passes can discard it.
    fn groups(&mut self, all: bool, mut visit: impl FnMut(Window, usize)) {
        let a = self.outer;
        let b = self.inner;
        let same = std::ptr::eq(a, b);
        let reverse = !all && b.objects.n < a.objects.n;
        let driver = if reverse { b } else { a };
        for i in 0..driver.objects.n {
            self.poll(i);
            self.work.groups += 1;
            let range = driver.object_run(i);
            if same {
                let (len, end) = (range.len(), range.end);
                visit(Window::new(range, len), end);
            } else {
                let key = driver.objects.at(i);
                if reverse {
                    let positions = a.range(true, &[key]);
                    if !positions.is_empty() {
                        visit(Window::new(positions, range.len()), range.end);
                    }
                } else {
                    let inner = b.range(true, &[key]);
                    visit(Window::new(range, inner.len()), inner.end);
                }
            }
        }
    }

    fn baseline(&mut self, p: &Profile) -> (u32, Exceptions) {
        let missing = self.outer.objects.n - p.positive.count;
        if p.balance != 0 && (missing as u64) < p.positive.bits {
            let mut other = Exceptions::default();
            self.groups(true, |w, _| {
                if w.weight != p.candidate {
                    other.add(w);
                }
            });
            if other.bits < p.positive.bits {
                return (p.candidate, other);
            }
        }
        (0, p.positive)
    }

    // A direct probe reads one PSO occurrence and locates its POS run,
    // without decoding either subject or any skipped inner row.
    fn run(&mut self, row: usize) -> Range<usize> {
        self.work.outer += 1;
        let g = self.outer.ordinals.at(row) as usize;
        if std::ptr::eq(self.outer, self.inner) {
            self.outer.object_run(g)
        } else {
            self.inner.range(true, &[self.outer.objects.at(g)])
        }
    }

    fn walk(
        &mut self,
        rows: Range<usize>,
        reverse: bool,
        skip: &mut u128,
    ) -> Option<(usize, usize)> {
        for j in 0..rows.len() {
            self.poll(j);
            let row = if reverse {
                rows.end - 1 - j
            } else {
                rows.start + j
            };
            let n = self.run(row).len() as u128;
            if *skip < n {
                let local = if reverse { n - 1 - *skip } else { *skip };
                return Some((row, local as usize));
            }
            *skip -= n;
        }
        None
    }

    fn summarize(&mut self) -> Profile {
        let mut profile = Profile::default();
        self.groups(false, |w, _| profile.observe(w));
        profile
    }

    // WINDOW and the frontier never coexist. A single charged vector
    // serves both, and refusal permanently selects direct traversal.
    fn admit(
        &mut self,
        active: &mut Vec<Window>,
        n: usize,
        reserve: &mut dyn FnMut(usize) -> bool,
    ) -> io::Result<bool> {
        if self.work.scratch_denied {
            return Ok(false);
        }
        if self.work.scratch != 0 {
            check(active.capacity() >= n, "short weighted workspace")?;
            return Ok(true);
        }
        let bytes = n * size_of::<Window>();
        if !reserve(bytes) {
            self.work.scratch_denied = true;
            return Ok(false);
        }
        self.work.scratch = bytes;
        active.try_reserve_exact(n).map_err(io::Error::other)?;
        check(
            active.capacity() == n,
            "weighted allocation exceeded charge",
        )?;
        Ok(true)
    }

    fn locate<const SPARSE: bool>(
        &mut self,
        offset: usize,
        limit: usize,
        active: &mut Vec<Window>,
        reserve: &mut dyn FnMut(usize) -> bool,
    ) -> io::Result<Option<(usize, usize)>> {
        let n = self.outer.len();
        let g = self.outer.objects.n.min(self.inner.objects.n);
        // Spend at most one anchor pass before profiling. A short tail
        // cannot repay even that pass, so finish directly in that case.
        let prefix = if n <= 2 * g { n } else { g };
        let mut left = offset as u128;
        self.work.skipped = offset;
        if let Some(hit) = self.walk(0..prefix, false, &mut left) {
            return Ok(Some(hit));
        }
        if prefix == n {
            self.work.skipped -= left as usize;
            return Ok(None);
        }

        let profile = self.summarize();
        if SPARSE {
            self.summary = Some(profile);
        }
        if offset as u128 >= profile.mass {
            self.work.skipped = profile.mass as usize;
            return Ok(None);
        }
        let (mut base, mut exceptions) = self.baseline(&profile);
        // In sparse mode one cursor per positive label must always
        // suffice, even when a positive baseline has more exceptions.
        if SPARSE && exceptions.count > profile.positive.count {
            base = 0;
            exceptions = profile.positive;
        }
        if exceptions.count == 0 {
            check(base != 0, "empty weighted domain")?;
            return Ok(Some((offset / base as usize, offset % base as usize)));
        }

        // Estimate only which end to try, never the address. Cap the
        // attempt at one exception potential even on adversarial skew.
        let right = profile.mass - 1 - offset as u128;
        let reverse = right < left;
        let mut skip = right.min(left);
        let mut rest = prefix..n;
        let budget = (exceptions.bits as usize).min(rest.len());
        if (skip + 1) * rest.len() as u128 <= (left + right + 1) * budget as u128 {
            let trial = if reverse {
                rest.end -= budget;
                rest.end..n
            } else {
                rest.start += budget;
                prefix..rest.start
            };
            if let Some(hit) = self.walk(trial, reverse, &mut skip) {
                return Ok(Some(hit));
            }
        }

        let capacity = if SPARSE && limit > 1 && right != 0 && self.gate() < n {
            profile.positive.count
        } else {
            exceptions.count
        };
        if exceptions.bits as usize >= rest.len() || !self.admit(active, capacity, reserve)? {
            let hit = self.walk(rest, reverse, &mut skip);
            check(hit.is_some(), "weighted prefix disagrees with mass")?;
            return Ok(hit);
        }
        let mut overflow = false;
        self.groups(base != 0, |w, _| {
            if w.weight != base {
                if active.len() < exceptions.count {
                    active.push(w);
                } else {
                    overflow = true;
                }
            }
        });
        check(
            !overflow && active.len() == exceptions.count,
            "weighted exception count",
        )?;
        let result = self.window(active, base, offset as u128, 2 * exceptions.bits);
        if !SPARSE {
            drop(std::mem::take(active));
        }
        result.map(Some)
    }

    // Keep exactly the inverse ordinals in [left,right) for each
    // exceptional label. The unlisted positions all cost base.
    fn window(
        &mut self,
        active: &mut Vec<Window>,
        base: u32,
        mut rank: u128,
        mut credit: u64,
    ) -> io::Result<(usize, usize)> {
        let (mut left, mut right) = (0, self.outer.len() as u32);
        let base = u128::from(base);
        while !active.is_empty() {
            check(
                active.len() as u64 <= credit,
                "weighted potential exhausted",
            )?;
            credit -= active.len() as u64;
            self.work.windows += 1;
            self.work.slots += active.len() as u64;
            for (i, w) in active.iter_mut().enumerate() {
                self.poll(i);
                w.cut = self.outer.slot(w.midpoint() as usize) as u32;
            }
            let mid = active.len() / 2;
            let mut inspected = 0;
            let owner = *active
                .select_nth_unstable_by_key(mid, |w| {
                    self.poll(inspected);
                    inspected += 1;
                    w.cut
                })
                .1;
            let x = owner.cut;
            check(left <= x && x < right, "weighted pivot outside bracket")?;
            let mut mass = 0;
            let mut count = 0;
            for (i, w) in active.iter_mut().enumerate() {
                self.poll(i);
                w.cut = w.split(self.outer, x, &mut self.work);
                count += w.cut - w.start;
                mass += u128::from(w.cut - w.start) * u128::from(w.weight);
            }
            check(count <= x - left, "weighted partition overlap")?;
            mass += u128::from(x - left - count) * base;
            // Either direction halves at least half the ordinal windows.
            let trim_left = rank >= mass + u128::from(owner.weight);
            if rank < mass {
                right = x;
            } else if trim_left {
                left = x + 1;
                rank -= mass + u128::from(owner.weight);
            } else {
                return Ok((x as usize, (rank - mass) as usize));
            }
            let mut i = 0;
            active.retain_mut(|w| {
                self.poll(i);
                if trim_left {
                    w.start = w.cut + u32::from(i == mid);
                } else {
                    w.end = w.cut;
                }
                i += 1;
                w.start < w.end
            });
        }
        check(
            rank < u128::from(right - left) * base,
            "weighted baseline gap",
        )?;
        Ok((
            left as usize + (rank / base) as usize,
            (rank % base) as usize,
        ))
    }

    fn expand(
        &mut self,
        row: usize,
        run: Range<usize>,
        skip: usize,
        limit: usize,
        emit: &mut dyn FnMut(usize, [TermId; 3]),
    ) -> io::Result<()> {
        check(skip < run.len(), "weighted local rank outside run")?;
        let [s, o] = self.outer.pair(false, row);
        for j in (run.start + skip..run.end).take(limit - self.work.rows) {
            self.poll(self.work.rows);
            let t = self.inner.second(true, j);
            check(s != 0 && o != 0 && t != 0, "unbound incidence row")?;
            emit(self.work.rows, [TermId(s), TermId(o), TermId(t)]);
            self.work.rows += 1;
        }
        Ok(())
    }

    fn emit<const SPARSE: bool>(
        &mut self,
        (row, within): (usize, usize),
        mut limit: usize,
        active: &mut Vec<Window>,
        reserve: &mut dyn FnMut(usize) -> bool,
        emit: &mut dyn FnMut(usize, [TermId; 3]),
    ) -> io::Result<()> {
        let mut misses = 0;
        let mut gate = usize::MAX;
        if SPARSE {
            limit = self.cap(limit)?;
            gate = self.gate();
        }
        for i in row..self.outer.len() {
            self.poll(i - row);
            let run = self.run(i);
            if i != row && run.is_empty() {
                // Only wasted probes buy more work. A hit always emits
                // at least one row. Never pre-scan or buffer a dense page.
                if SPARSE {
                    misses += 1;
                    if misses == gate {
                        if self.summary.is_none() {
                            self.summary = Some(self.summarize());
                            limit = self.cap(limit)?;
                            if self.work.rows == limit {
                                return Ok(());
                            }
                            gate = self.gate();
                        } else if self.outer.len() - i - 1 > gate
                            && self.frontier(i + 1, limit, active, reserve, emit)?
                        {
                            return Ok(());
                        }
                    }
                }
                continue;
            }
            self.expand(i, run, if i == row { within } else { 0 }, limit, emit)?;
            if self.work.rows == limit {
                return Ok(());
            }
        }
        check(self.summary.is_none(), "weighted continuation ended early")
    }
}

impl Table {
    pub(in super::super) fn weighted<const SPARSE: bool>(
        &self,
        predicates: [TermId; 2],
        offset: usize,
        limit: usize,
        reserve: &mut dyn FnMut(usize) -> bool,
        poll: &dyn Fn(),
        emit: &mut dyn FnMut(usize, [TermId; 3]),
    ) -> io::Result<WeightedPage> {
        poll();
        // A missing predicate proves the join empty before either frame
        // needs to be loaded, validated or retained by the snapshot.
        let [Some(a), Some(b)] = predicates.map(|p| self.find(p.0)) else {
            poll();
            return Ok(WeightedPage::default());
        };
        let outer = self.get_checked(a, poll)?;
        poll();
        let inner = self.get_checked(b, poll)?;
        poll();
        let mut page = Page {
            outer,
            inner,
            poll,
            work: WeightedPage::default(),
            summary: None,
        };
        let mut active = Vec::new();
        if let Some(start) = page.locate::<SPARSE>(offset, limit, &mut active, reserve)?
            && limit != 0
        {
            page.emit::<SPARSE>(start, limit, &mut active, reserve, emit)?;
        }
        poll();
        Ok(page.work)
    }
}
