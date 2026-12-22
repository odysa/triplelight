//! Full scans with one visit to each strip. The queue's exact key
//! consumes no second payload slot. A strip fixes its follower format
//! only after learning the first tuple that loses to a competing key.
mod code;
mod queue;
use self::{code::Run, queue::Front};
use super::{guard, Archive, Query, Span, Traffic};
use crate::contract::Triple;
use std::io::{self, Read, Seek};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Retain {
    Indexed,
    Rectangle,
    Upper,
    Slack,
    Shift,
}

impl Retain {
    pub(crate) fn parse(arm: &str) -> Option<Self> {
        Some(match arm {
            "disk_indexed" => Self::Indexed,
            "disk_rectangle" => Self::Rectangle,
            "disk_upper" => Self::Upper,
            "disk_slack" => Self::Slack,
            "disk_shift" => Self::Shift,
            _ => return None,
        })
    }
}

/// All sizes are byte counts. A width bucket counts follower rows,
/// excluding both the direct prefix and the heap's exact key.
#[derive(Default)]
pub(crate) struct Meter {
    active: bool,
    waits: u64,
    overflow: u64,
    widths: [u64; 25],
    writes: u64,
    reads: u64,
    fixed: usize,
    peak_payload: usize,
    peak_arena: usize,
    peak_heap: usize,
    peak_children: usize,
}

impl Meter {
    pub(crate) fn summary(&self) -> String {
        let Self {
            active,
            waits,
            overflow,
            widths,
            writes,
            reads,
            fixed,
            peak_payload,
            peak_arena,
            peak_heap,
            peak_children,
        } = self;
        format!(
            r#","hold_active":{active},"hold_waits":{waits},"hold_overflow":{overflow},"hold_widths":{widths:?},"hold_writes":{writes},"hold_reads":{reads},"hold_fixed":{fixed},"hold_peak_payload":{peak_payload},"hold_peak_arena":{peak_arena},"hold_peak_heap":{peak_heap},"hold_peak_children":{peak_children}"#
        )
    }
}

/// A closed entry has not yet earned a pending buffer. Its low
/// corner is the ticket and its upper corner sets the decoding origin.
#[derive(Clone, Copy)]
struct Closed {
    span: Span,
    high: Triple,
}

/// A scan policy over the existing archive reader. The reader stays
/// independent of the particular pending-key representation.
pub(crate) fn retained_scan<R: Read + Seek>(
    archive: &mut Archive<R>,
    q: Query<'_>,
    batch: usize,
    t: &mut Traffic,
    plan: Retain,
    emit: &mut dyn FnMut(Triple) -> bool,
) -> io::Result<Meter> {
    if archive.root.height == 0
        || archive.source_order
        || archive.screened
        || archive.atlas
        || batch < archive.cap as usize
        || !q.prefix.is_empty()
        || q.lo != 0
        || q.hi.is_some()
        || t.schedule.traversal.is_some()
    {
        archive.buffered(q, batch, t, emit)?;
        return Ok(Meter::default());
    }
    Front::scan(archive, q, t, plan, emit)
}

struct Stage {
    low: Triple,
    high: Triple,
    limit: Triple,
    first: Triple,
    previous: Option<Triple>,
    plan: Retain,
    run: Option<Run>,
    valid: bool,
    direct: usize,
    left: usize,
}

impl Stage {
    fn new(low: Triple, page: Closed, limit: Triple, plan: Retain) -> Self {
        Self {
            low,
            high: page.high,
            limit,
            first: [0; 3],
            previous: None,
            plan,
            run: None,
            valid: true,
            direct: 0,
            left: page.span.rows as usize,
        }
    }

    fn full(&self) -> bool {
        self.left == 0 && self.direct == 0
    }

    fn accept(&mut self, key: Triple, meter: &mut Meter, direct: impl FnOnce() -> bool) -> bool {
        // These checks also establish validity of the unchecked width
        // arithmetic on followers, including for a damaged descriptor.
        if self.left == 0
            || self.previous.is_some_and(|k| k >= key)
            || !(0..3).all(|i| (self.low[i]..=self.high[i]).contains(&key[i]))
        {
            self.valid = false;
            return false;
        }
        self.left -= 1;
        self.previous = Some(key);
        if key <= self.limit {
            self.direct += 1;
            return direct();
        }
        if let Some(run) = &mut self.run {
            self.valid = run.append(key, self.left, meter);
        } else {
            self.first = key;
            self.run = Run::start(self.plan, self.low, self.high, key, self.left, meter);
            self.valid = self.run.is_some();
        }
        self.valid
    }
}

#[cfg(test)]
mod tests;
