//! A linked column leaves no retained arrival handle once its final
//! positive credits are posted and it is removed from the bucket scan.
//! Root IDs stay stable. The remaining cursor queues are their own
//! relocation maps during an ordered in-place compaction.
use super::super::{Arrival, Cursor};
use super::{END, Searches, Side, Space, TermId};
use std::fmt::Write;

impl Cursor {
    fn retire_tape(&mut self, saturated: bool) -> Option<usize> {
        if (!self.done() && !saturated) || self.len == 0 {
            return None;
        }
        self.node = super::UNBOUND;
        self.first = END;
        self.next = END;
        self.tail = END;
        Some(std::mem::take(&mut self.len) as usize)
    }

    /// A nonempty role is still live. Moving a queued arrival can only
    /// decrease its ordinal, so the saved head cannot match any later
    /// old index. After the first hit, tail always names the latest
    /// already-moved arrival of this origin.
    fn relink(&mut self, old: u32, new: u32, prefix: &mut [Arrival]) -> Option<bool> {
        if self.len == 0 {
            return Some(false);
        }
        if self.first == old {
            self.first = new;
        } else {
            prefix.get_mut(self.tail as usize)?.next = new;
        }
        if self.next == old {
            self.next = new;
        }
        self.tail = new;
        Some(true)
    }
}

impl Side<'_> {
    fn reclaim_column(
        &mut self,
        column: TermId,
        saturated: bool,
        prior: usize,
        space: &Space<'_>,
    ) -> Option<(usize, usize, usize)> {
        let id = self.lookup(column)?;
        let released = self.roots.edit(id).retire_tape(saturated)?;
        let (read, slots) = self.seen.reclaim(
            prior.checked_add(released)?,
            space,
            |old, new, prefix, entry| {
                entry.next = END;
                self.roots.edit(entry.origin).relink(old, new, prefix)
            },
        )?;
        Some((released, read, slots))
    }
}

#[derive(Default)]
pub(super) struct Garbage {
    pending: usize,
    marked: u64,
    scans: u64,
    reads: u64,
    slots: u64,
}

impl Searches<'_> {
    /// The product names a direction and root. Only the search engine
    /// selects the private directory and invalidates its ordinals.
    pub(super) fn release_column(
        &mut self,
        reverse: bool,
        column: TermId,
        saturated: bool,
        collector: &mut Garbage,
        space: &Space<'_>,
    ) -> Option<()> {
        let side = self.side_mut(reverse);
        let result = side.reclaim_column(column, saturated, collector.pending, space)?;
        collector.observe(result);
        Some(())
    }
}

impl Garbage {
    fn observe(&mut self, (marked, read, slots): (usize, usize, usize)) {
        self.marked += marked as u64;
        if read == 0 {
            self.pending += marked;
        } else {
            self.pending = 0;
            self.scans += 1;
            self.reads += read as u64;
            self.slots += slots as u64;
        }
    }

    pub(super) fn record(&self, out: &mut String) {
        write!(out,r#","reclaim_marked":{},"reclaim_pending":{},"reclaim_scans":{},"reclaim_records":{},"reclaim_slots":{}"#,self.marked,self.pending,self.scans,self.reads,self.slots).unwrap();
    }
}
