//! Full SPO from a reverse-only image. The input's posting lists are
//! monotone in local position, so each list needs one scheduled cursor.
mod active;
mod calendar;
#[cfg(feature = "footprint")]
use super::super::diagnostics as footprint;
use super::super::Relation;
use super::{Lookup, Map, Routing};
use crate::contract::{Triple, Work};
use active::Active;
use calendar::Calendar;

fn reserve<T>(capacity: usize) -> Option<Vec<T>> {
    let mut out = Vec::new();
    out.try_reserve_exact(capacity).ok()?;
    Some(out)
}

fn filled<T: Copy>(n: usize, x: T) -> Option<Vec<T>> {
    let mut out = reserve(n)?;
    out.resize(n, x);
    Some(out)
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ScanMethod {
    Blocks,
    Scatter,
    Smaller,
}

#[derive(Debug, Default)]
pub struct ScanWork {
    pub blocks: bool,
    pub preflight_bytes: usize,
    pub reserved_bytes: usize,
    pub carry_bound: usize,
    pub max_live: usize,
    pub placed: usize,
    pub scheduled: usize,
    pub end_reloads: usize,
    pub slot_reloads: usize,
    pub first_read_bytes: Option<u64>,
    pub complete: bool,
}

enum Labels<'a> {
    Blocks(Calendar<'a>),
    Scatter(std::iter::Enumerate<std::vec::IntoIter<u32>>),
}
impl Labels<'_> {
    fn take(&mut self, w: &mut Work, report: &mut ScanWork) -> u32 {
        match self {
            Self::Blocks(table) => table.take(w, report),
            Self::Scatter(items) => {
                let (_i, t) = items.next().unwrap();
                #[cfg(feature = "footprint")]
                footprint::access(0, _i / 2);
                t
            }
        }
    }
}

impl Map {
    fn labels<'a>(
        &'a self,
        by_label: &'a super::Column,
        w: &mut Work,
        report: &mut ScanWork,
    ) -> Option<Labels<'a>> {
        if !matches!(self.lookup, Lookup::Reverse(_)) {
            return None;
        }
        if report.blocks {
            return Calendar::new(&self.direct, by_label, w, report).map(Labels::Blocks);
        }
        let mut out = filled(self.len(), 0)?;
        #[cfg(feature = "footprint")]
        footprint::arrays([self.len() * 4, 0, 0]);
        let mut j = 0;
        for t in 0..by_label.len() - 1 {
            let end = by_label.at(t + 1, w) as usize;
            while j < end {
                let i = self.direct.get(j, w) as usize;
                #[cfg(feature = "footprint")]
                footprint::access(0, i / 2);
                out[i] = t as u32;
                j += 1;
            }
        }
        report.placed = j;
        w.buffered += j as u64;
        w.sorted += j as u64;
        Some(Labels::Scatter(out.into_iter().enumerate()))
    }
}

impl Relation {
    // The number of live long-head labels is at most D and at most
    // N-C. When cheaper, get the exact maximum by a modular difference
    // sweep. Its scratch is released before the scan tables are allocated.
    fn carry_capacity(&self, budget: usize, w: &mut Work, report: &mut ScanWork) -> Option<usize> {
        let k = (self.total - self.mapping.len() as u64).min(self.p.len() as u64) as usize;
        let s = self.subjects.len();
        if 4 * s >= 16 * k || 4 * s > budget {
            return Some(k);
        }
        let mut deltas = filled(s, 0u32)?;
        report.preflight_bytes = 4 * s;
        let mut first = 0;
        for h in 0..self.heads() {
            let span = self.ranges.span(h, w);
            let stop = self.by_subject.at(h + 1, w);
            if span.len() > 1 {
                let n = (stop - first) as u32;
                deltas[span.start] = deltas[span.start].wrapping_add(n);
                w.buffered += 1;
                if let Some(end) = deltas.get_mut(span.end) {
                    *end = end.wrapping_sub(n);
                    w.buffered += 1;
                }
            }
            first = stop;
        }
        let mut live = 0u32;
        let mut peak = 0;
        for change in deltas {
            live = live.wrapping_add(change);
            peak = peak.max(live);
        }
        Some(peak as usize)
    }

    /// Stream a complete ascending SPO traversal from a reverse map.
    /// Refusals happen before the first callback. The budget limits
    /// requested vector storage, excluding the index and allocator slack.
    /// Any preflight reads remain charged. A false callback stops the scan.
    pub fn try_scan_spo(
        &self,
        method: ScanMethod,
        budget: usize,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> Option<ScanWork> {
        let c = self.mapping.len();
        let d = self.p.len();
        if !matches!(self.mapping.routing(), Routing::Reverse)
            || !self.receivers.implicit()
            || self.stride().is_some()
            || c > u32::MAX as usize
            || self.subjects.len() > u32::MAX as usize
            || usize::BITS < 64
        {
            return None;
        }
        let mut report = ScanWork::default();
        let start = w.read_bytes;
        let cursor_bytes = Calendar::bytes(c, d);
        let scatter_bytes = 4 * c;
        report.blocks = match method {
            ScanMethod::Blocks => true,
            ScanMethod::Scatter => false,
            ScanMethod::Smaller => cursor_bytes < scatter_bytes,
        };
        let scratch = if report.blocks {
            cursor_bytes
        } else {
            scatter_bytes
        };
        if scratch > budget {
            return None;
        }
        let capacity = self.carry_capacity(budget, w, &mut report)?;
        report.carry_bound = capacity;
        report.reserved_bytes = report.preflight_bytes.max(scratch + 16 * capacity);
        if report.reserved_bytes > budget {
            return None;
        }
        let mut active = Active::new(capacity)?;
        let mut labels = self.mapping.labels(&self.by_label, w, &mut report)?;
        let mut heads = (0..self.heads()).peekable();
        let mut pending = None;
        let mut first = 0;
        let mut initial = None;
        for rank in 0..self.subjects.len() {
            let s = self.subjects.at(rank, w);
            active.start(rank);
            let mut singleton = 0;
            while let Some(&h) = heads.peek() {
                let span = pending.take().unwrap_or_else(|| self.ranges.span(h, w));
                if span.start > rank {
                    pending = Some(span);
                    break;
                }
                let stop = self.by_subject.at(h + 1, w) as usize;
                let n = stop - first;
                if span.len() == 1 {
                    singleton = n;
                } else {
                    active.carry(n, span.end, &mut labels, w, &mut report);
                }
                first = stop;
                heads.next();
            }
            if !active.row(singleton, &mut labels, w, &mut report, |t, w| {
                let [p, o] = self.pair(t as usize, w);
                initial.get_or_insert(w.read_bytes - start);
                w.decoded += 1;
                emit([s, p, o])
            }) {
                report.first_read_bytes = initial;
                return Some(report);
            }
        }
        report.first_read_bytes = initial;
        report.complete = true;
        Some(report)
    }
}

#[cfg(test)]
mod tests;
