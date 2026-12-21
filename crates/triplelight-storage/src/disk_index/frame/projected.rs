//! Retain one validated ID column across pauses and seeks. Shared
//! blocks expose their logical POS tails even when the physical OSP
//! frame boundary falls in the middle of a posting.
use super::super::reader::TailSource;
use super::{
    BLOCK_ROWS, Cell, Cursor, DiskIndex, FrameWork, HEADER, Hint, Probe, READ_INDEX, ROWS, Row,
    TermId, io, read_exact_at_traced, timed_read,
};
use triplelight_core::storage::ProjectionWork;

type Tail = [TermId; ROWS];
// A local uniform frame needs only its tail body. Wider blocks
// decline before the speculative read. A donor can be mixed.
const MAX: usize = HEADER + size_of::<Tail>();
const DONOR: usize = HEADER + ROWS * size_of::<Row>();

/// Only successful validation publishes a span. Both fences are
/// required for negative membership. The first has no lower bound.
struct Span {
    block: usize,
    n: usize,
    previous: Option<Row>,
    last: Row,
}

impl Span {
    fn covers(&self, key: Row) -> bool {
        self.last[..2] == key[..2] && key <= self.last && self.previous.is_none_or(|row| row < key)
    }
}

pub(super) fn open<'g>(
    index: &'g DiskIndex<3>,
    carry: bool,
    scratch: usize,
    reserve: &mut dyn FnMut(usize) -> bool,
) -> Box<dyn Probe + 'g> {
    if !reserve(size_of::<Projected>() - size_of::<Cursor<3>>() + scratch) {
        return Box::new(index.cursor());
    }
    Box::new(Projected {
        index,
        carry,
        ordinary: Hint::retained(),
        tail: [TermId(0); ROWS],
        span: None,
        at: 0,
        declined: None,
        points: Cell::new(0),
        work: FrameWork::default(),
        projection: ProjectionWork::default(),
    })
}

impl DiskIndex<3> {
    pub(super) fn projection_scratch(&self) -> Option<usize> {
        if !self.supports_projected_tail() {
            return None;
        }
        // One raw logical frame can coexist with two compressed OSP
        // donors and their reusable tail scratch. Charge these stack
        // buffers conservatively for the full cursor lifetime.
        let donor = if self.osp.is_some() {
            2 * DONOR + size_of::<Tail>()
        } else {
            0
        };
        Some(MAX + donor)
    }

    fn read_projection(
        &self,
        key: Row,
        after: Option<usize>,
        declined: &mut Option<usize>,
        tail: &mut Tail,
        work: &mut ProjectionWork,
    ) -> io::Result<Option<Span>> {
        let block = if let Some(i) = after {
            let Some(b) = self.continuation(i, key) else {
                return Ok(None);
            };
            b
        } else {
            self.last_keys.partition_point(|row| row < &key)
        };
        let Some(&last) = self.last_keys.get(block) else {
            return Ok(None);
        };
        // A uniform prefix must include the final key. A checked
        // rejection therefore covers every later request eligible at
        // this same fence.
        if last[..2] != key[..2] || *declined == Some(block) {
            return Ok(None);
        }
        let meta = self.blocks[block];
        let len = meta.length as usize;
        if len > MAX {
            return Ok(None);
        }
        let source = timed_read(READ_INDEX, || {
            let mut raw = [0; MAX];
            let bytes = &mut raw[..len];
            read_exact_at_traced(&self.file, bytes, meta.offset, self.trace_slot)?;
            self.project_tail(block, bytes, [key[0], key[1]], tail)
        })?;
        match source {
            Some(TailSource::Plain) => work.plain += 1,
            Some(TailSource::Gap) => work.gap += 1,
            Some(TailSource::Shared) => work.shared += 1,
            None => {
                work.fallback += 1;
                *declined = Some(block);
                return Ok(None);
            }
        }
        let n = (self.rows - block as u64 * BLOCK_ROWS).min(BLOCK_ROWS) as usize;
        let previous = block.checked_sub(1).map(|i| self.last_keys[i]);
        Ok(Some(Span {
            block,
            n,
            previous,
            last,
        }))
    }
}

struct Projected<'g> {
    index: &'g DiskIndex<3>,
    carry: bool,
    ordinary: Hint<3>,
    tail: Tail,
    span: Option<Span>,
    at: usize,
    declined: Option<usize>,
    points: Cell<u64>,
    work: FrameWork,
    projection: ProjectionWork,
}

impl Projected<'_> {
    fn fetch(&mut self, key: Row) -> io::Result<()> {
        // Invalidate the previous span before any possible overwrite.
        let prior = self.span.take();
        let after = if self.carry {
            let fence = match prior {
                Some(s) => (self.at + 1 == s.n).then_some(s.block),
                None => self.ordinary.at_fence(),
            };
            let Some(i) = fence else { return Ok(()) };
            Some(i)
        } else {
            None
        };
        self.span = self.index.read_projection(
            key,
            after,
            &mut self.declined,
            &mut self.tail,
            &mut self.projection,
        )?;
        Ok(())
    }
}

impl Probe for Projected<'_> {
    fn count(&mut self, prefix: &[TermId]) -> io::Result<u64> {
        self.index
            .range_from(&mut self.ordinary, prefix)
            .map(|r| r.end - r.start)
    }

    fn seek(&mut self, prefix: &[TermId], target: TermId) -> io::Result<Option<TermId>> {
        if let [p, x] = prefix {
            let key = [*p, *x, target];
            if !self.span.as_ref().is_some_and(|s| s.covers(key)) {
                self.fetch(key)?
            }
            if let Some(s) = &self.span {
                debug_assert!(s.covers(key));
                self.at = self.tail[..s.n].partition_point(|v| *v < target);
                self.work.seeks += 1;
                return Ok(Some(self.tail[self.at]));
            }
        }
        self.index
            .seek_value_from(&mut self.ordinary, prefix, target)
    }

    fn next_in_frame(&mut self, prefix: &[TermId; 2], last: TermId) -> Option<Option<TermId>> {
        let Some(span) = &self.span else {
            return self.ordinary.next_in_frame(prefix, last);
        };
        if self.tail[self.at] != last || span.last[..2] != *prefix || self.at + 1 == span.n {
            return None;
        }
        self.at += 1;
        self.work.advances += 1;
        Some(Some(self.tail[self.at]))
    }

    fn in_frame(&self, prefix: &[TermId; 2], key: TermId) -> Option<bool> {
        let Some(span) = &self.span else {
            return self.ordinary.in_frame(prefix, key);
        };
        if !span.covers([prefix[0], prefix[1], key]) {
            return None;
        }
        self.points.set(self.points.get() + 1);
        Some(self.tail[..span.n].binary_search(&key).is_ok())
    }

    fn frame_work(&self) -> FrameWork {
        let p = self.projection;
        FrameWork {
            reads: p.plain + p.gap + p.shared + p.fallback,
            members: self.points.get(),
            ..self.work
        }
    }

    fn projection_work(&self) -> Option<ProjectionWork> {
        Some(self.projection)
    }
}
