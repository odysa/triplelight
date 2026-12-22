//! Clip lexical suffixes and endpoint intervals on the packed values.
//! Both coordinates are nondecreasing until the occurrence value falls.
use super::{
    merge::{Advance, Merge, Native, Planner, RunOrder},
    Bound, Columns,
};
use crate::{
    adaptive::{
        image::{guard, Input},
        packed::Endpoints,
    },
    contract::Work,
};
use std::io;

#[derive(Default)]
pub(crate) struct Traversal {
    pub(crate) local: super::super::axis::Local,
    pub(crate) order: RunOrder,
    pub(crate) peers: u64,
    pub(crate) natural: u64,
    pub(crate) splits: u64,
    pub(crate) jumps: u64,
    pub(crate) followed: u64,
    pub(crate) jump_reads: u64,
    pub(crate) span: u64,
    pub(crate) steps: u64,
    pub(crate) table_reads: u64,
    pub(crate) table_entries: u64,
    pub(crate) setup_reads: u64,
    pub(crate) peak_table_bytes: u64,
    pub(crate) parts: u64,
    pub(crate) slots: u64,
    pub(crate) runs: u64,
    pub(crate) chosen: u64,
    pub(crate) intervals: u64,
    /// Physical interval census after additionally fixing the leading ID.
    pub(crate) prefix_intervals: u64,
    pub(crate) trees: u64,
    pub(crate) native: u64,
    pub(crate) reverse: u64,
    pub(crate) refills: u64,
    pub(crate) copies: u64,
    pub(crate) literal_reads: u64,
    pub(crate) comparisons: u64,
    pub(crate) updates: u64,
    pub(crate) packed_reads: u64,
    pub(crate) cache_reads: u64,
    pub(crate) cursor_bytes: u64,
    pub(crate) peak_cursor_bytes: u64,
    pub(crate) peak_parts_bytes: u64,
    pub(crate) peak_stream_bytes: u64,
    pub(crate) peak_control_bytes: u64,
}

type Limit = (u64, Option<u64>);

#[derive(Clone, Copy)]
pub(in crate::adaptive) struct Window {
    pub(in crate::adaptive) leading: usize,
    pub(in crate::adaptive) limits: [Limit; 2],
    /// In requested endpoint order. True excludes equality.
    pub(in crate::adaptive) after: Option<(u64, u64, bool)>,
}

struct Clipped {
    leading: usize,
    limits: [Limit; 2],
    front: Option<(Limit, Option<u64>)>,
}

impl Clipped {
    /// Map only the bounds. Neither a global ID per slot nor a rank
    /// for every repeated target is needed to compare a candidate.
    fn new(query: Window, source: &Bound, minimum: u64, w: &mut Work) -> Self {
        let mut map = |j: usize, x: u64| {
            if j == source.major {
                if x == 0 {
                    0
                } else {
                    source.peer.lower(x, w) as u64
                }
            } else {
                x.saturating_sub(minimum)
            }
        };
        let leading = query.leading;
        let limits = [0, 1].map(|j| {
            let (lo, hi) = query.limits[j];
            (map(j, lo), hi.map(|v| map(j, v)))
        });
        let front = query.after.map(|(a, b, strict)| {
            let same = (map(leading, a), a.checked_add(1).map(|x| map(leading, x)));
            let y = if strict { b.checked_add(1) } else { Some(b) };
            (same, y.map(|y| map(1 - leading, y)))
        });
        Self {
            leading,
            limits,
            front,
        }
    }

    fn keep(&self, pair: [u64; 2]) -> bool {
        if !pair
            .iter()
            .zip(self.limits)
            .all(|(&v, (lo, hi))| lo <= v && hi.is_none_or(|x| v < x))
        {
            return false;
        }
        let Some(((lo, hi), y)) = self.front else {
            return true;
        };
        let first = pair[self.leading];
        first >= lo
            && (hi.is_some_and(|b| first >= b) || y.is_some_and(|v| pair[1 - self.leading] >= v))
    }
}

pub(in crate::adaptive) enum Ordered {
    Ranked(Endpoints),
    Events(Option<Cursor>),
}

pub(in crate::adaptive) struct Cursor {
    source: Bound,
    base: u64,
    merge: Merge,
    ends: Vec<u8>,
    arranged: bool,
    reverse: bool,
    ordering: bool,
}

impl Traversal {
    fn cache(&mut self, reads: u64, w: &mut Work) {
        self.cache_reads += reads;
        w.read_bytes += reads;
    }
    fn tree(&mut self, (updates, comparisons): (u64, u64), w: &mut Work) {
        self.updates += updates;
        self.comparisons += comparisons;
        self.cache(4 * updates + 16 * comparisons, w);
    }
}

impl Cursor {
    /// The leader has the smallest requested key. Advance just its
    /// source. A stored run is a contiguous interval. A routed
    /// run visits the accepted positions between its end points,
    /// except for up to two skips over other accepted positions.
    pub(in crate::adaptive) fn next(
        &mut self,
        w: &mut Work,
        t: &mut Traversal,
    ) -> Option<[u64; 2]> {
        let (updates, duels) = self.merge.counters();
        let mut packed = Work::default();
        let mut steps = 0;
        let mut jump_reads = 0;
        let (value, rank, refill) = self.merge.next(
            &self.source.values,
            |i, jump, has_jumps| {
                if !self.arranged {
                    steps = 1;
                    return (i + 1, usize::from(self.ends[i / 8] & (1 << (i % 8)) != 0));
                }
                t.followed += u64::from(jump.is_some());
                jump_reads = 4 * u64::from(has_jumps);
                let bound = jump.unwrap_or(i + 1);
                let (mut slot, mut owners) = (i, 0);
                loop {
                    // Bit 0 ends the current list. Bit 1 admits the next
                    // physical slot after query clipping.
                    let bits = self.ends[slot / 4] >> (2 * (slot % 4));
                    owners += usize::from(bits & 1);
                    steps += 1;
                    slot += 1;
                    if slot >= bound && bits & 2 != 0 {
                        break (slot, owners);
                    }
                }
            },
            &mut packed,
        )?;
        t.steps += steps;
        t.jump_reads += jump_reads;
        let (after, next) = self.merge.counters();
        t.tree((after - updates, next - duels), w);
        t.packed_reads += packed.read_bytes;
        w.read_bytes += packed.read_bytes;
        t.cache(9 + 2 * u64::from(self.reverse) + steps + jump_reads, w);
        if refill != Advance::Retired {
            if refill == Advance::Copy {
                t.copies += 1;
            } else if self.source.values.link_bytes() != 0 {
                t.literal_reads += 1;
                t.cache(1, w);
            }
            t.refills += 1;
            w.buffered += 1;
            w.sorted += u64::from(self.ordering && refill == Advance::Literal);
        }
        if self.reverse {
            t.reverse += 1;
        } else {
            t.native += 1;
        }
        let owner = self.source.peer.id(rank, w);
        let id = self.base + value;
        Some(if self.source.major == 0 {
            [owner, id]
        } else {
            [id, owner]
        })
    }
}

impl Cursor {
    fn plan(
        source: Bound,
        ends: impl ExactSizeIterator<Item = bool>,
        request: Option<Window>,
        w: &mut Work,
        t: &mut Traversal,
    ) -> io::Result<Option<Cursor>> {
        let n = ends.len();
        let (minimum, rearranged) = source.values.scan_header();
        let filter = request.map(|q| Clipped::new(q, &source, minimum, w));
        let reverse = filter.as_ref().is_some_and(|f| f.leading != source.major);
        let mut merge = Merge::default();
        // A rearranged list is already in its physical
        // reverse-merge order. Only sorted lists support virtual cuts.
        let list_order = rearranged || t.order == RunOrder::Physical;
        let mut native = (!reverse && list_order).then(Native::default);
        let mut planner = Planner::new(
            if reverse && !list_order {
                t.order
            } else {
                RunOrder::Stored
            },
            n,
        );
        let arranged = planner.is_some();
        let mut mask = Vec::new();
        let mut packed = Work::default();
        let mut active = false;
        let mut previous = None;
        let (base, owners) = source.values.validated(ends, &mut packed, |slot| {
            if slot.fresh {
                t.runs += 1;
                active = false;
            }
            let mut pair = [slot.value; 2];
            pair[source.major] = slot.owner as u64;
            let keep = filter.as_ref().is_some_and(|f| f.keep(pair));
            t.chosen += u64::from(keep);
            if reverse && list_order {
                t.prefix_intervals += u64::from(keep && previous != Some(slot.value));
                previous = keep.then_some(slot.value);
            }
            if let Some(plan) = planner.as_mut() {
                plan.accept(&slot, keep, &mut merge)?;
                if keep && mask.is_empty() {
                    mask = vec![0u8; n.div_ceil(4)];
                }
                if !mask.is_empty() {
                    let i = slot.index;
                    if keep && i > 0 {
                        mask[(i - 1) / 4] |= 2 << (2 * ((i - 1) % 4));
                    }
                    if slot.end {
                        mask[i / 4] |= 1 << (2 * (i % 4));
                    }
                }
            } else {
                if let Some(native) = native.as_mut() {
                    t.prefix_intervals += native.accept(&slot, keep, &mut merge)?;
                } else if keep {
                    merge.accept(&slot, active)?;
                    active = true;
                }
                if keep {
                    if mask.is_empty() {
                        mask = vec![0u8; n.div_ceil(8)];
                    }
                    if slot.end {
                        mask[slot.index / 8] |= 1 << (slot.index % 8);
                    }
                }
            }
            Ok(())
        })?;
        guard(owners == source.peer.len())?;
        if let Some(plan) = planner {
            let before = packed.read_bytes;
            let bill = plan.finish(n, &source.values, &mut packed, &mut merge)?;
            t.setup_reads += packed.read_bytes - before;
            t.natural += bill.original;
            t.peers += bill.peers;
            t.splits += bill.splits;
            t.jumps += bill.jumps;
            t.span += bill.span;
            t.table_reads += bill.table_reads;
            t.table_entries += bill.table_entries;
            t.cache(bill.table_reads, w);
            t.peak_table_bytes = t.peak_table_bytes.max(bill.scratch);
            w.buffered += bill.table_entries;
        }
        w.read_bytes += packed.read_bytes;
        t.packed_reads += packed.read_bytes;
        t.slots += n as u64;
        t.parts += 1;
        // Include transient link storage even on a filtered-out part.
        // Summing across the leaf gives an upper bound when dropped.
        t.cursor_bytes += source.values.link_bytes() as u64;
        let r = merge.prepare(reverse);
        if r == 0 {
            return Ok(None);
        }
        let ordering = reverse && r > 1;
        t.tree(merge.counters(), w);
        t.intervals += r as u64;
        t.trees += u64::from(reverse);
        w.sorted += r as u64 * u64::from(ordering);
        w.buffered += r as u64 + u64::from(reverse) * (2 * r as u64 - 1);
        t.cursor_bytes += (merge.memory() + mask.capacity()) as u64;
        Ok(Some(Cursor {
            source,
            base,
            merge,
            ends: mask,
            arranged,
            reverse,
            ordering,
        }))
    }
}

impl Ordered {
    pub(in crate::adaptive) fn read<'a, I: ExactSizeIterator<Item = bool>>(
        src: &mut Input<'a>,
        n: usize,
        query: Option<Window>,
        w: &mut Work,
        t: &mut Traversal,
        boundaries: impl FnOnce(&mut Input<'a>, usize, usize, &mut Work) -> io::Result<I>,
    ) -> io::Result<Ordered> {
        let columns = Columns::read(src, n)?;
        let local = columns.reading();
        local.charge(w);
        // Charge even a filtered-out alphabet, as we do with link masks.
        t.cursor_bytes += local.memory();
        t.local.combine(local);
        match columns {
            Columns::Labels(axes) => Ok(Ordered::Ranked(Endpoints::ranked(axes))),
            Columns::Bound(view) => {
                let ends = boundaries(src, view.major, view.peer.len(), w)?;
                guard(ends.len() == n)?;
                Ok(Ordered::Events(Cursor::plan(view, ends, query, w, t)?))
            }
        }
    }
}
