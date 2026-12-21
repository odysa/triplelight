//! Every live start has a threshold after this list. They are
//! nondecreasing by start. Equal thresholds need only the latest
//! start, so there is at most one token per accepted slot.
//!
//! The last value of the previous list is the terminal, held in
//! a register. Only propagated interior thresholds enter the queues.
use super::{Charge, Head, Merge, Slot};
use crate::adaptive::image::guard;
use std::io;

#[derive(Default, Clone, Copy, Debug, PartialEq, Eq)]
struct Score {
    saved: u8,
    jumps: u8,
}

impl Score {
    fn prefer(self, other: Self) -> bool {
        self.saved > other.saved || self.saved == other.saved && self.jumps <= other.jumps
    }
}

#[derive(Clone, Copy)]
struct State {
    threshold: u64,
    root: u8,
    slot: u8,
    prefix: Score,
}

#[derive(Default)]
pub(super) struct Forward {
    // Each list consumes some prefix of a sorted frontier, then
    // swaps buffers. The terminal has the largest threshold.
    prior: Vec<State>,
    next: Vec<State>,
    at: usize,
    terminal: Option<State>,
    ready: Option<State>,
    // One back pointer per possible interior pivot, allocated
    // only upon encountering a second consecutive split.
    links: Vec<u8>,
    // One (root,token) per run that improves or ties the best prefix.
    // Token zero is impossible since there is a physical predecessor.
    path: Vec<[u8; 2]>,
    total: Score,
    head: Option<Head>,
    previous: Option<(u8, u64)>,
    n: usize,
}

impl Forward {
    pub(super) fn new(n: usize) -> Self {
        Self {
            n,
            ..Self::default()
        }
    }

    fn load(&mut self, cost: &mut Charge) {
        self.ready = if let Some(&state) = self.prior.get(self.at) {
            self.at += 1;
            cost.table_reads += 12;
            Some(state)
        } else {
            self.terminal.take()
        };
    }

    fn cross(&mut self, x: u64, cost: &mut Charge) -> Option<State> {
        let mut event = None;
        while self.ready.is_some_and(|s| s.threshold <= x) {
            event = self.ready.take();
            self.load(cost);
        }
        event
    }

    fn begin(&mut self, slot: &Slot, merge: &mut Merge, cost: &mut Charge) -> io::Result<()> {
        let x = slot.value;
        self.ready = None;
        if let Some(last) = self.terminal {
            if last.threshold <= x {
                // No profitable chain uses an already good boundary.
                self.terminal = None;
                self.head
                    .as_mut()
                    .unwrap()
                    .append(slot.index as u8, slot.index as u8, false)?;
                return Ok(());
            }
            self.at = 0;
            self.load(cost);
            if let Some(end) = self.cross(x, cost) {
                let j = (cost.original - 1) as u8;
                guard(j >= 2 && end.root <= j - 2 && end.slot != 0)?;
                let price = Score {
                    saved: end.prefix.saved + 1,
                    jumps: end.prefix.jumps + (j - end.root),
                };
                if price.prefer(self.total) {
                    self.total = price;
                    if self.path.is_empty() {
                        self.path = vec![[0; 2]; self.n];
                        cost.table_entries += self.n as u64;
                    }
                    self.path[usize::from(j)] = [end.root, end.slot];
                }
            }
        }
        let head = Head::new(slot.index, slot.owner, x);
        if let Some(old) = self.head.replace(head) {
            cost.push(merge, old);
        }
        Ok(())
    }

    fn advance(&mut self, prior: (u8, u64), slot: &Slot, cost: &mut Charge) -> io::Result<()> {
        if let Some(parent) = self.cross(slot.value, cost) {
            // A cut before this slot ends its lower prefix at prior.
            // Every threshold crossed by this value maps there.
            let (token, threshold) = prior;
            if u64::from(parent.root) + 2 < cost.original {
                if self.links.is_empty() {
                    self.links = vec![0; self.n];
                    cost.table_entries += self.n as u64;
                }
                self.links[usize::from(token)] = parent.slot;
            }
            self.next.push(State {
                slot: token,
                threshold,
                ..parent
            });
            cost.table_entries += 1;
        }
        self.head
            .as_mut()
            .unwrap()
            .append(slot.index as u8, slot.index as u8, false)
    }

    pub(super) fn accept(
        &mut self,
        slot: &Slot,
        keep: bool,
        merge: &mut Merge,
        cost: &mut Charge,
    ) -> io::Result<()> {
        if keep {
            if let Some(old) = self.previous {
                self.advance(old, slot, cost)?;
            } else {
                self.begin(slot, merge, cost)?;
            }
            self.previous = Some((slot.index as u8, slot.value));
        }
        if slot.end {
            if let Some((index, x)) = self.previous.take() {
                self.terminal = Some(State {
                    slot: index,
                    threshold: x,
                    root: (cost.original - 1) as u8,
                    prefix: self.total,
                });
                std::mem::swap(&mut self.prior, &mut self.next);
                self.next.clear();
            }
        }
        Ok(())
    }

    pub(super) fn finish(mut self, merge: &mut Merge, cost: &mut Charge) -> io::Result<()> {
        if let Some(head) = self.head.take() {
            cost.push(merge, head);
        }
        cost.scratch = ((self.prior.capacity() + self.next.capacity()) * size_of::<State>()
            + self.links.capacity()
            + 2 * self.path.capacity()) as u64;
        if self.path.is_empty() {
            return Ok(());
        }
        let mut at = cost.runs as usize - 1;
        while at > 0 {
            let [root, mut token] = self.path[at];
            cost.table_reads += 2;
            if token == 0 {
                at -= 1;
                continue;
            }
            let first = usize::from(root);
            self.path[at] = [2, 0];
            for j in (first + 1..at).rev() {
                guard(token != u8::MAX)?;
                self.path[j] = [1, token + 1];
                cost.splits += 1;
                if j > first + 1 {
                    token = self.links[usize::from(token)];
                    cost.table_reads += 1;
                }
            }
            at = first;
        }
        let (count, span, jumps) = merge.rewrite(&self.path)?;
        // One 16-byte cached head and two action bytes for every run.
        cost.table_reads += 18 * cost.runs;
        cost.table_entries += cost.runs - count;
        guard(
            cost.runs - count == u64::from(self.total.saved)
                && jumps == u64::from(self.total.jumps),
        )?;
        cost.runs = count;
        cost.span = span;
        cost.jumps = jumps;
        Ok(())
    }
}
