//! Accumulate carrier degrees at their stored coordinates.
//! A private support gives dense ordinals. A narrow raw displacement
//! also has a finite universe. Other columns retain the run tournament.
use super::{guard, Merge, Natural, Work};
use crate::adaptive::packed::axis::{Occurrences, Slot};
use std::io;

#[derive(Clone, Copy, Default, Debug, Eq, PartialEq)]
pub(crate) enum Grouping {
    #[default]
    Runs,
    /// Admit every representable histogram, including sparse controls.
    Histogram,
    /// Require a certificate in the header and the repeat mask.
    Static,
    /// Reconsider after observing every directional descent.
    Adaptive,
}

#[derive(Default)]
pub(crate) struct Tables {
    pub(crate) parts: u64,
    pub(crate) rows: u64,
    pub(crate) bins: u64,
    pub(crate) keys: u64,
    pub(crate) writes: u64,
    pub(crate) replayed: u64,
    pub(crate) replay_reads: u64,
    pub(crate) provisional: u64,
    pub(crate) avoided: u64,
}

/// D bins, at most min(D,c) output pairs. A nondecreasing run
/// contains at most D literals when equal neighbors are linked.
#[derive(Clone, Copy)]
struct Price {
    n: usize,
    bins: usize,
    literals: usize,
    linked: bool,
}

impl Price {
    fn initial(self) -> usize {
        if self.linked {
            self.literals.div_ceil(self.bins)
        } else {
            1
        }
    }

    fn covered(self, runs: usize, provisional: usize) -> bool {
        self.bins <= self.n
            && self.bins <= 20 * runs
            && self.bins + self.bins.min(self.literals) + provisional < self.n + 2 * runs
    }
}

#[derive(Default)]
struct Pending {
    code: u8,
    literal: u8,
    count: u16,
}

struct Counts {
    cells: Box<[u8]>,
    pending: Pending,
    rows: u16,
    updates: u16,
}

impl Counts {
    fn new(d: usize) -> Self {
        Self {
            cells: vec![0; d].into_boxed_slice(),
            pending: Pending::default(),
            rows: 0,
            updates: 0,
        }
    }

    fn commit(&mut self) -> io::Result<()> {
        let Pending { code, count, .. } = self.pending;
        if count != 0 {
            let total = u16::from(self.cells[usize::from(code)]) + count;
            // At least two distinct keys occur on every valid carrier.
            guard(total <= 255)?;
            self.cells[usize::from(code)] = total as u8;
            self.pending.count = 0;
            self.updates += 1;
        }
        Ok(())
    }

    fn accept(&mut self, code: u64, literal: u8) -> io::Result<()> {
        if literal != self.pending.literal {
            self.commit()?;
        }
        guard(code < self.cells.len() as u64)?;
        self.pending.code = code as u8;
        self.pending.literal = literal;
        self.pending.count += 1;
        self.rows += 1;
        Ok(())
    }

    fn finish(
        mut self,
        column: &Occurrences,
        first: u64,
        out: &mut Vec<(u64, u64)>,
        work: &mut Work,
        stats: &mut Natural,
        runs: usize,
    ) -> io::Result<u64> {
        self.commit()?;
        let mut keys = 0;
        for (code, &mass) in self.cells.iter().enumerate() {
            if mass > 0 {
                let value = first + column.displacement(code as u64, work);
                out.push((value, u64::from(mass)));
                keys += 1;
            }
        }
        let d = self.cells.len() as u64;
        let literals = u64::from(self.updates);
        stats.tables.parts += 1;
        stats.tables.rows += u64::from(self.rows);
        stats.tables.bins += d;
        stats.tables.keys += keys;
        stats.tables.writes += d + literals;
        stats.tables.avoided += runs as u64;
        stats.cache_reads += d + literals;
        stats.keys += keys;
        work.buffered += d + keys;
        Ok(d)
    }
}

enum Reduction {
    Merge(Merge, Option<Price>),
    Counts(Counts),
}

/// If the header is inconclusive, collect the normal run heads.
/// Only a complete count of descents may retire those heads. Any
/// second pass reads the packed codes and masks from this same leaf.
pub(super) struct Collector {
    method: Reduction,
    runs: usize,
}

impl Collector {
    pub(super) fn new(values: &Occurrences, n: usize, group: Grouping) -> Self {
        let price = values.domain().map(|(bins, literals)| Price {
            n,
            bins,
            literals,
            linked: values.link_bytes() != 0,
        });
        let method = match (group, price) {
            (Grouping::Runs, _) | (_, None) => Reduction::Merge(Merge::default(), None),
            (_, Some(p)) if group == Grouping::Histogram || p.covered(p.initial(), 0) => {
                Reduction::Counts(Counts::new(p.bins))
            }
            (_, Some(p)) => {
                Reduction::Merge(Merge::default(), (group == Grouping::Adaptive).then_some(p))
            }
        };
        Self { method, runs: 0 }
    }

    pub(super) fn accept(&mut self, slot: &Slot, n: usize) -> io::Result<()> {
        self.runs += usize::from(slot.fresh);
        match &mut self.method {
            Reduction::Counts(hist) => hist.accept(slot.code, slot.literal)?,
            Reduction::Merge(heap, _) if slot.fresh => heap.start(slot, n),
            _ => {}
        }
        Ok(())
    }

    pub(super) fn finish(
        self,
        column: &Occurrences,
        first: u64,
        out: &mut Vec<(u64, u64)>,
        work: &mut Work,
        stats: &mut Natural,
    ) -> io::Result<u64> {
        let (hist, earlier) = match self.method {
            Reduction::Counts(hist) => (hist, 0),
            Reduction::Merge(heads, p) => {
                let Some(price) = p.filter(|v| v.covered(self.runs, self.runs)) else {
                    return heads.finish(column, first, out, work, stats);
                };
                let old = heads.memory() as u64;
                drop(heads);
                let mut hist = Counts::new(price.bins);
                let prior = work.read_bytes;
                for (code, literal, _) in column.codes(work) {
                    hist.accept(code, literal)?;
                }
                stats.tables.replayed += 1;
                stats.tables.provisional += self.runs as u64;
                work.buffered += self.runs as u64;
                stats.tables.replay_reads += work.read_bytes - prior;
                (hist, old)
            }
        };
        let heap = hist.finish(column, first, out, work, stats, self.runs)?;
        Ok(earlier.max(heap))
    }
}
