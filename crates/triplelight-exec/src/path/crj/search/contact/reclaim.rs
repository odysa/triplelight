//! A linked column leaves no retained arrival handle once its final
//! positive credits are posted and it is removed from the bucket scan.
//! Root IDs stay stable. The remaining cursor queues are their own
//! relocation maps during an ordered in-place compaction.
use super::super::{Arrival, Cursor};
use super::{END, Meter, Pair, Searches, Side, Space, TermId};
use crate::path::crj::index::{Discoveries, Robin};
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
    fn lend_vacancies(&mut self, timed: bool) -> Option<Reuse> {
        self.seen.erasable()?.start(timed).map(|index| Reuse {
            index,
            first: None,
            tail: END,
        })
    }
    fn finish_retirements(&mut self, pool: &mut Reuse, space: &Space<'_>) {
        if let Some(stream) = self.seen.erasable() {
            stream.finish(&mut pool.index, space)
        }
    }

    fn reclaim_column(
        &mut self,
        column: TermId,
        saturated: bool,
        prior: usize,
        recycling: Option<&mut Reuse>,
        space: &Space<'_>,
    ) -> Option<(usize, usize, usize)> {
        let id = self.lookup(column)?;
        let cursor = self.roots.edit(id);
        let first = cursor.first;
        let released = cursor.retire_tape(saturated)?;
        if let Some(queue) = recycling {
            queue.retire(&mut self.seen, id, first, released, space)?;
            return Some((released, 0, 0));
        }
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
    robin: Option<Reuse>,
}

/// Whole reverse tapes retire in FIFO order. Keep their own links
/// until the corresponding record is overwritten by a distinct new
/// arrival. Neither repeated deliveries nor failed insertions pop a
/// slot. No stable-order directory or external mark uses this pool.
struct Reuse {
    index: Robin,
    first: Option<u32>,
    tail: u32,
}

impl Reuse {
    fn retire(
        &mut self,
        entries: &mut Discoveries<Arrival>,
        owner: u32,
        first: u32,
        count: usize,
        space: &Space<'_>,
    ) -> Option<()> {
        let mut current = first;
        let mut last = END;
        for i in 0..count {
            if i.is_multiple_of(4096) {
                space.check()
            }
            if current == END || entries.get(current).origin != owner {
                return None;
            }
            entries
                .erasable()?
                .unlink(&mut self.index, current, space)?;
            last = current;
            current = entries.get(current).next;
        }
        if current != END || last == END {
            return None;
        }
        if self.first.is_some() {
            entries.edit(self.tail).next = first;
        } else {
            self.first = Some(first);
        }
        self.tail = last;
        Some(())
    }

    fn insert(
        &mut self,
        entries: &mut Discoveries<Arrival>,
        record: Arrival,
        space: &mut Space<'_>,
    ) -> Option<(u32, bool)> {
        let next = self.first.map(|i| entries.get(i).next);
        let (id, fresh) = entries
            .erasable()?
            .enroll(&mut self.index, record, self.first, space)?;
        if fresh && let Some(next) = next {
            self.first = (next != END).then_some(next);
        }
        Some((id, fresh))
    }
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
        collector.retire(self.side_mut(reverse), column, saturated, space)
    }

    /// Choose the column side once the product orientation is frozen.
    pub(super) fn column_collector(&mut self, reverse: bool, timed: bool) -> Garbage {
        Garbage::for_tapes(self.side_mut(reverse), timed)
    }

    pub(super) fn finish_columns(
        &mut self,
        reverse: bool,
        collector: &mut Garbage,
        space: &Space<'_>,
    ) {
        collector.sample(self.side_mut(reverse), space);
    }
}

impl Garbage {
    fn for_tapes(side: &mut Side<'_>, timed: bool) -> Self {
        Self {
            robin: side.lend_vacancies(timed),
            ..Self::default()
        }
    }

    /// Only the collector chooses between deferred and immediate
    /// retirement. The search engine never sees a free-list ordinal.
    fn retire(
        &mut self,
        side: &mut Side<'_>,
        column: TermId,
        saturated: bool,
        space: &Space<'_>,
    ) -> Option<()> {
        let result =
            side.reclaim_column(column, saturated, self.pending, self.robin.as_mut(), space)?;
        self.observe(result);
        Some(())
    }

    fn sample(&mut self, side: &mut Side<'_>, space: &Space<'_>) {
        if let Some(pool) = &mut self.robin {
            side.finish_retirements(pool, space)
        }
    }

    /// Only the logical column side passes through this gate. Rows
    /// always use the regular append-only traversal directory.
    pub(super) fn step(
        &mut self,
        side: &mut Side<'_>,
        root: u32,
        p: TermId,
        pair: Pair,
        reverse: bool,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<Option<TermId>> {
        let Some(pool) = &mut self.robin else {
            return side.step(root, p, pair, reverse, meter, space);
        };
        let y = side.read(root, p, meter);
        side.deliver_with(
            root,
            y,
            pair,
            reverse,
            meter,
            space,
            |entries, item, budget| pool.insert(entries, item, budget),
        )
    }

    fn observe(&mut self, (marked, read, slots): (usize, usize, usize)) {
        self.marked += marked as u64;
        if self.robin.is_some() {
            return;
        }
        if read == 0 {
            self.pending += marked;
        } else {
            self.pending = 0;
            self.scans += 1;
            self.reads += read as u64;
            self.slots += slots as u64;
        }
    }

    pub(super) fn record(&self, out: &mut String, requested: bool) {
        if requested {
            write!(out, r#","robin_active":{}"#, self.robin.is_some()).unwrap();
            if let Some(pool) = &self.robin {
                pool.index.record(out);
            }
        }
        write!(out,r#","reclaim_marked":{},"reclaim_pending":{},"reclaim_scans":{},"reclaim_records":{},"reclaim_slots":{}"#,self.marked,self.pending,self.scans,self.reads,self.slots).unwrap();
    }
}
