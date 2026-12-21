//! Minimize reverse merge runs after selecting a subset of a peer's
//! list. A cyclic cut can replace two boundary descents by one inside
//! the peer. A chain of cuts repairs at most one net descent.
use super::{guard, Head, Merge, Occurrences, Work};
use crate::adaptive::packed::axis::Slot;
use std::io;
mod forward;

#[derive(Default, Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum RunOrder {
    #[default]
    Stored,
    Physical,
    Rotated,
    Minimum,
    Forward,
}

#[derive(Default)]
pub(in super::super) struct Charge {
    runs: u64,
    pub(in super::super) peers: u64,
    pub(in super::super) original: u64,
    pub(in super::super) splits: u64,
    pub(in super::super) jumps: u64,
    pub(in super::super) span: u64,
    pub(in super::super) table_reads: u64,
    pub(in super::super) table_entries: u64,
    pub(in super::super) scratch: u64,
}

impl Charge {
    fn push(&mut self, merge: &mut Merge, head: Head) {
        let (span, jumps) = merge.publish(head);
        self.span += span;
        self.jumps += jumps;
        self.runs += 1;
    }
}

enum Mode {
    Rotated(Rotation),
    Minimum(Intervals),
    Forward(forward::Forward),
}

pub(in super::super) struct Planner {
    mode: Mode,
    cost: Charge,
    prior: Option<(usize, u64)>,
}

impl Planner {
    pub(in super::super) fn new(order: RunOrder, n: usize) -> Option<Self> {
        let mode = match order {
            RunOrder::Stored | RunOrder::Physical => return None,
            RunOrder::Rotated => Mode::Rotated(Rotation::default()),
            RunOrder::Forward => Mode::Forward(forward::Forward::new(n)),
            RunOrder::Minimum => Mode::Minimum(Intervals::default()),
        };
        Some(Self {
            mode,
            cost: Charge::default(),
            prior: None,
        })
    }

    pub(in super::super) fn accept(
        &mut self,
        slot: &Slot,
        keep: bool,
        merge: &mut Merge,
    ) -> io::Result<()> {
        if keep {
            self.cost.peers += u64::from(self.prior.is_none_or(|(p, _)| p != slot.owner));
            self.cost.original += u64::from(self.prior.is_none_or(|(_, v)| slot.value < v));
            self.prior = Some((slot.owner, slot.value));
        }
        match &mut self.mode {
            Mode::Rotated(r) => r.accept(slot, keep, merge, &mut self.cost),
            Mode::Forward(f) => f.accept(slot, keep, merge, &mut self.cost),
            Mode::Minimum(g) => g.accept(slot, keep),
        }
    }

    pub(in super::super) fn finish(
        self,
        n: usize,
        column: &Occurrences,
        w: &mut Work,
        merge: &mut Merge,
    ) -> io::Result<Charge> {
        let mut cost = self.cost;
        match self.mode {
            Mode::Rotated(r) => {
                if let Some(head) = r.current {
                    cost.push(merge, head)
                }
            }
            Mode::Forward(f) => f.finish(merge, &mut cost)?,
            Mode::Minimum(g) => g.solve(n, column, w, merge, &mut cost)?,
        }
        let r = cost.runs;
        guard(
            r <= cost.original
                && cost.original <= 2 * r.saturating_sub(1) + u64::from(r != 0)
                && cost.span <= 2 * n as u64
                && cost.jumps <= 2 * r,
        )?;
        Ok(cost)
    }
}

/// Minimum number of descents. Keep the least final value attaining
/// that number. The prefix below the previous threshold is seen first
/// on disk but starts the next run. Publish the older run first.
#[derive(Default)]
struct Rotation {
    current: Option<Head>,
    prefix: Option<Head>,
    threshold: u64,
    last: u64,
    previous: Option<u8>,
    split: bool,
}

impl Rotation {
    fn accept(
        &mut self,
        slot: &Slot,
        keep: bool,
        merge: &mut Merge,
        cost: &mut Charge,
    ) -> io::Result<()> {
        if keep {
            let earlier = slot.value < self.threshold;
            if earlier || self.prefix.is_none() {
                self.last = slot.value;
            }
            if !earlier && self.prefix.is_some() {
                self.split = true;
            }
            let run = if earlier {
                &mut self.prefix
            } else {
                &mut self.current
            };
            let pos = slot.index as u8;
            if let Some(t) = run {
                t.append(pos, pos, self.previous != Some(t.last))?;
            } else {
                *run = Some(Head::new(slot.index, slot.owner, slot.value));
            }
            self.previous = Some(pos);
        }
        if slot.end {
            if let Some(prefix) = self.prefix.take() {
                let old = self
                    .current
                    .replace(prefix)
                    .ok_or_else(|| io::Error::other("empty predecessor"))?;
                cost.push(merge, old);
                cost.splits += u64::from(self.split);
            }
            self.threshold = self.last;
            self.split = false;
        }
        Ok(())
    }
}

#[derive(Clone, Copy)]
struct Span {
    first: u8,
    last: u8,
    peer: u8,
}

#[derive(Default)]
struct Intervals {
    active: Option<Span>,
    groups: Vec<Span>,
}

#[derive(Default, Clone, Copy)]
struct Score {
    saved: u8,
    jumps: u8,
    take: bool,
}

impl Intervals {
    fn accept(&mut self, slot: &Slot, keep: bool) -> io::Result<()> {
        if keep {
            let p = slot.index as u8;
            if let Some(span) = self.active.as_mut() {
                guard(usize::from(span.last) + 1 == slot.index)?;
                span.last = p;
            } else {
                self.active = Some(Span {
                    first: p,
                    last: p,
                    peer: slot.owner as u8,
                });
            }
        }
        if slot.end {
            if let Some(g) = self.active.take() {
                self.groups.push(g);
            }
        }
        Ok(())
    }

    /// A chain that repairs t+1 boundaries with t internal descents
    /// saves one run. Any longer chain with the same start is dominated.
    /// end[x] is the earliest closing peer reached by passing the last
    /// accepted value at physical slot x into the following peer.
    fn solve(
        self,
        n: usize,
        column: &Occurrences,
        w: &mut Work,
        merge: &mut Merge,
        cost: &mut Charge,
    ) -> io::Result<()> {
        let groups = self.groups;
        let m = groups.len();
        if m == 0 {
            return Ok(());
        }
        let mut end = vec![0u8; n];
        let mut pivot = vec![0u8; n];
        let mut scores = vec![Score::default(); m];
        cost.scratch = (groups.capacity() * size_of::<Span>()
            + end.capacity()
            + pivot.capacity()
            + scores.capacity() * size_of::<Score>()) as u64;
        cost.table_entries = (2 * m + 2 * n) as u64;
        let mut next_bad = false;
        // Two increasing probes over adjacent lists. Every slot is
        // inspected at most twice here. Zero is an impossible end peer.
        for i in (0..m - 1).rev() {
            let a = groups[i];
            let b = groups[i + 1];
            cost.table_reads += 6;
            let mut j = usize::from(b.first);
            let mut hi = Some(column.offset(j, w));
            for x in usize::from(a.first)..=usize::from(a.last) {
                let z = column.offset(x, w);
                while hi.is_some_and(|v| v < z) {
                    j += 1;
                    hi = (j <= usize::from(b.last)).then(|| column.offset(j, w));
                }
                if j == usize::from(b.first) {
                    end[x] = (i + 1) as u8;
                } else if hi.is_some() && next_bad {
                    end[x] = end[j - 1];
                    pivot[x] = j as u8;
                    cost.table_reads += 1;
                }
            }
            let last = usize::from(end[usize::from(a.last)]);
            next_bad = last != i + 1;
            let mut best = Score {
                take: false,
                ..scores[i + 1]
            };
            cost.table_reads += 4;
            if next_bad && last != 0 {
                let suffix = scores[last];
                cost.table_reads += 3;
                let saved = suffix.saved + 1;
                let jumps = suffix.jumps + (last - i) as u8;
                if saved > best.saved || saved == best.saved && jumps < best.jumps {
                    best = Score {
                        saved,
                        jumps,
                        take: true,
                    };
                }
            }
            scores[i] = best;
        }
        let mut closing = 0;
        let mut z = 0;
        let mut prev = 0;
        let mut open: Option<Head> = None;
        for (i, g) in groups.iter().copied().enumerate() {
            cost.table_reads += 3;
            let first = usize::from(g.first);
            if i < closing {
                let cut = pivot[z];
                cost.table_reads += 1;
                guard(g.first < cut && cut <= g.last)?;
                let mut head = open.take().unwrap();
                head.append(cut, g.last, true)?;
                cost.push(merge, head);
                let mut prefix = Head::new(first, usize::from(g.peer), column.offset(first, w));
                prefix.last = cut - 1;
                open = Some(prefix);
                z = usize::from(cut) - 1;
                cost.splits += 1;
            } else {
                let jump = i != 0 && i == closing;
                let adjacent = if i != 0 && !jump {
                    cost.table_reads += 1;
                    usize::from(end[prev]) == i
                } else {
                    false
                };
                if jump || adjacent {
                    open.as_mut().unwrap().append(g.first, g.last, jump)?;
                } else {
                    if let Some(head) = open.take() {
                        cost.push(merge, head);
                    }
                    let mut head = Head::new(first, usize::from(g.peer), column.offset(first, w));
                    head.last = g.last;
                    open = Some(head);
                }
                cost.table_reads += 1;
                if scores[i].take {
                    z = usize::from(g.last);
                    closing = usize::from(end[z]);
                    cost.table_reads += 1;
                }
            }
            prev = usize::from(g.last);
        }
        cost.push(merge, open.unwrap());
        debug_assert_eq!(
            usize::from(scores[0].saved) + cost.runs as usize,
            cost.original as usize
        );
        debug_assert_eq!(u64::from(scores[0].jumps), cost.jumps);
        Ok(())
    }
}
