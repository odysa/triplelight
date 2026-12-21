//! One chronological nomination per column preserves the owner order
//! across a delayed index build. A watermark is a one-based arrival
//! ordinal on the column shore, never a clock or a count of paid ends.
use super::{Plan, Role, Searches, Shore, Space, TermId};
use std::fmt::Write;

const PROPOSED: u32 = 1;
const CLOSED: u32 = 2;

#[derive(Clone, Copy)]
struct Nomination {
    vertex: TermId,
    column: u32,
    watermark: u32,
}

struct Records {
    marks: Vec<u32>,
    items: Vec<Nomination>,
    reverse: bool,
    paid_only: bool,
}

impl Records {
    fn new(n: usize, reverse: bool, paid_only: bool, space: &Space<'_>) -> Option<Self> {
        let mut marks = Vec::new();
        let mut items = Vec::new();
        marks.try_reserve_exact(n).ok()?;
        items.try_reserve_exact(n).ok()?;
        while marks.len() < n {
            space.check();
            marks.resize((marks.len() + 4096).min(n), 0);
        }
        Some(Self {
            marks,
            items,
            reverse,
            paid_only,
        })
    }
}

/// Only restored labels and final owner assignments escape this module.
/// No prior decision or traversal event is replayed into the query.
pub(super) trait Catalog {
    fn ranked(&self, vertex: TermId) -> Option<u32>;
    fn install(&mut self, vertex: TermId, space: &mut Space<'_>) -> Option<()>;
    fn assign(&mut self, position: u32, rank: u32);
}

#[derive(Default)]
pub(super) struct Ledger {
    data: Option<Records>,
    bytes: u64,
    nominations: u64,
    retired: u64,
    promotions: u64,
    assignments: u64,
    limited: bool,
    released_at: Option<u64>,
}

impl Ledger {
    pub(super) fn prepare(
        &mut self,
        plan: Plan,
        n: usize,
        reverse: bool,
        space: &mut Space<'_>,
    ) -> bool {
        let bytes = (n * (size_of::<Nomination>() + size_of::<u32>())) as u64;
        self.limited = true;
        if space.input(bytes).is_none() {
            return false;
        }
        let Some(data) = Records::new(n, reverse, plan == Plan::Paid, space) else {
            space.release((), bytes);
            return false;
        };
        self.bytes = bytes;
        self.data = Some(data);
        self.limited = false;
        true
    }

    pub(super) fn tracking(&self) -> bool {
        self.data.is_some()
    }

    pub(super) fn protect(
        &mut self,
        walks: &Searches<'_>,
        events: u64,
        space: &mut Space<'_>,
    ) -> bool {
        let growth = walks.contact_growth();
        if space.yield_index(growth, &mut self.data, |_| self.bytes) {
            self.released_at = Some(events);
            self.limited = true;
            return false;
        }
        true
    }

    pub(super) fn close(&mut self, j: usize) {
        if let Some(log) = &mut self.data {
            log.marks[j] |= CLOSED;
        }
    }

    pub(super) fn release(&mut self, space: &mut Space<'_>) {
        if let Some(data) = self.data.take() {
            space.release(data, self.bytes)
        }
    }

    /// The first candidate may already have been owned by a prior
    /// promotion. Test only the arrivals visible at its own watermark.
    /// Compress the selected nominations in place, in visit order.
    pub(super) fn replay(
        &mut self,
        columns: Shore<'_>,
        survivors: impl Iterator<Item = (u32, Role)>,
        walks: &Searches<'_>,
        catalog: &mut impl Catalog,
        space: &mut Space<'_>,
    ) -> Option<()> {
        let log = self.data.as_mut()?;
        self.retired = 0;
        for (i, record) in log.items.iter().enumerate() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            self.retired += u64::from(log.marks[record.column as usize] & CLOSED != 0);
        }
        for i in 0..log.items.len() {
            let item = log.items[i];
            let role = walks.retained(!log.reverse, columns.key(item.column as usize))?;
            if walks
                .chronology(role, space)
                .take_while(|&(ord, _)| ord <= item.watermark)
                .any(|(_, v)| catalog.ranked(v).is_some())
            {
                continue;
            }
            if catalog.install(item.vertex, space).is_none() {
                self.limited = true;
                return None;
            }
            log.items[self.promotions as usize] = item;
            self.promotions += 1;
        }
        log.items.truncate(self.promotions as usize);
        // An incidence becomes usable when both its reverse hit and
        // promotion exist. Same-watermark ties belong to earlier ranks.
        for (k, role) in survivors {
            let first = walks
                .chronology(role, space)
                .filter_map(|(serial, vertex)| {
                    let rank = catalog.ranked(vertex)?;
                    let stamp = log.items[rank as usize - 1].watermark;
                    Some((serial.max(stamp), rank))
                })
                .min();
            if let Some((_, rank)) = first {
                catalog.assign(k, rank);
                self.assignments += 1;
            }
        }
        Some(())
    }

    /// Removed columns still contribute to dense support and can
    /// determine which of two available certificates locks a row.
    pub(super) fn closed(
        &self,
        columns: Shore<'_>,
        walks: &Searches<'_>,
        mut visit: impl FnMut(TermId, &mut Space<'_>) -> Option<()>,
        space: &mut Space<'_>,
    ) -> Option<()> {
        let log = self.data.as_ref()?;
        for (j, &mark) in log.marks.iter().enumerate() {
            if j.is_multiple_of(4096) {
                space.check()
            }
            if mark & CLOSED == 0 {
                continue;
            }
            let role = walks.retained(!log.reverse, columns.key(j))?;
            let mut mark = super::END;
            let mut visited = 0usize;
            while let Some((id, v)) = walks.after(role, mark) {
                if visited.is_multiple_of(4096) {
                    space.check()
                }
                visit(v, space)?;
                mark = id;
                visited += 1;
            }
        }
        Some(())
    }

    pub(super) fn totals(&self) -> (u64, u64) {
        (self.promotions, self.assignments)
    }

    pub(super) fn record(&self, s: &mut String) {
        write!(s,r#","history_bytes":{},"history_nominations":{},"history_retired":{},"history_promotions":{},"history_assignments":{},"history_limited":{}"#,self.bytes,self.nominations,self.retired,self.promotions,self.assignments,self.limited).unwrap();
        if let Some(at) = self.released_at {
            write!(s, r#","history_released_at":{at}"#).unwrap();
        }
    }
}

impl Ledger {
    pub(super) fn nominate(
        &mut self,
        (source, first): (TermId, TermId),
        (j, target): (usize, TermId),
        paid: bool,
        walks: &Searches<'_>,
        space: &Space<'_>,
    ) -> Option<()> {
        let Some(log) = &mut self.data else {
            return Some(());
        };
        if log.marks[j] != 0 || (!paid && log.paid_only) {
            return Some(());
        }
        let row = walks.retained(log.reverse, source)?;
        let column = walks.retained(!log.reverse, target)?;
        let last = walks.first_contact(target, !log.reverse, space)??;
        if walks.deep((row, first), (column, last)) {
            log.items.push(Nomination {
                vertex: walks.reverse_witness(row, column, space)?,
                watermark: walks.depth(!log.reverse),
                column: j as u32,
            });
            log.marks[j] = PROPOSED;
            self.nominations += 1;
        }
        Some(())
    }
}
