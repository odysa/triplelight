//! An unopened subtree contributes a lower bound. A suspended leaf
//! contributes an exact next key. Only rows beyond the least competing
//! bound need buffering. The first disjoint run streams directly.
use super::projection::{Lens, Project};
use super::{Archive, Query, Relation, Span, Traffic};
use crate::contract::{Index, Triple, Work};
use crate::paged::guard;
use std::{
    cmp::Ordering,
    collections::{BinaryHeap, VecDeque},
    io::{self, Read, Seek},
};

struct Head {
    key: Triple,
    span: Span,
    pending: VecDeque<Triple>,
    after: Option<Triple>,
    seen: u64,
    done: bool,
    view: Lens,
}

impl Head {
    fn new(key: Triple, span: Span, view: Lens) -> Self {
        Self {
            key,
            span,
            pending: VecDeque::new(),
            after: None,
            seen: 0,
            done: false,
            view,
        }
    }
    fn priority(&self) -> (Triple, u64) {
        (self.key, self.span.start)
    }
}

impl Ord for Head {
    fn cmp(&self, other: &Self) -> Ordering {
        other.priority().cmp(&self.priority())
    }
}

impl PartialOrd for Head {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}
impl PartialEq for Head {
    fn eq(&self, other: &Self) -> bool {
        self.priority() == other.priority()
    }
}
impl Eq for Head {}

#[derive(Default)]
struct Frontier {
    heap: BinaryHeap<Head>,
    rows: usize,
    slots: usize,
    labels: usize,
}

impl Frontier {
    fn push(&mut self, item: Head, t: &mut Traffic) {
        self.rows += item.pending.len();
        self.slots += item.pending.capacity();
        self.labels += Project::heap_bytes(&item.view);
        self.heap.push(item);
        t.local.sorted += 1;
        t.local.buffered += 1;
        let bytes = self.heap.capacity() * size_of::<Head>() + self.slots * size_of::<Triple>();
        let p = &mut t.schedule;
        p.pushes += 1;
        p.peak_rows = p.peak_rows.max(self.rows);
        p.peak_heads = p.peak_heads.max(self.heap.len());
        p.peak_queue_bytes = p.peak_queue_bytes.max(bytes + self.labels);
        p.projection.peak = p.projection.peak.max(self.labels);
    }

    fn take(&mut self) -> Option<(Head, Triple)> {
        let head = self.heap.pop()?;
        self.rows -= head.pending.len();
        self.slots -= head.pending.capacity();
        self.labels -= Project::heap_bytes(&head.view);
        let limit = self.heap.peek().map_or([u64::MAX; 3], |x| x.key);
        Some((head, limit))
    }
}

impl Query<'_> {
    /// Suffix strictly after the most recently consumed local key.
    /// The disjoint pieces first advance the last free coordinate,
    /// then the preceding one, ending with the prefix's range field.
    fn resume(
        &self,
        leaf: &Relation,
        after: Option<Triple>,
        w: &mut Work,
        ranges: &mut u64,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> bool {
        let mut more = true;
        let mut consume = |r| {
            more = emit(r);
            more
        };
        if let Some(previous) = after {
            for i in (self.prefix.len()..3).rev() {
                let Some(next) = previous[i].checked_add(1) else {
                    continue;
                };
                let hi = if i == self.prefix.len() {
                    self.hi
                } else {
                    None
                };
                if hi.is_some_and(|end| next >= end) {
                    continue;
                }
                *ranges += 1;
                leaf.visit(self.order, &previous[..i], next, hi, w, &mut |row| {
                    more = emit(row);
                    more
                });
                if !more {
                    break;
                }
            }
        } else {
            *ranges += 1;
            leaf.visit(self.order, self.prefix, self.lo, self.hi, w, &mut consume);
        }
        more
    }
}

impl<R: Read + Seek> Archive<R> {
    /// Only the leaf interpretation changes. Reads, queue bounds
    /// and page translation retain their shared scheduling code.
    pub(super) fn consume(
        &mut self,
        span: Span,
        q: Query<'_>,
        after: Option<Triple>,
        t: &mut Traffic,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> io::Result<bool> {
        if t.schedule.traversal.is_some() {
            let image = self.image(span, t)?;
            let request =
                crate::adaptive::OrderedRequest::new(q.order, q.prefix, q.lo, q.hi, after)?;
            t.schedule.ranges += 1;
            request.visit(
                &image,
                &mut t.local,
                t.schedule.traversal.as_mut().unwrap(),
                emit,
            )
        } else {
            let leaf = self.leaf(span, t)?;
            Ok(q.resume(&leaf, after, &mut t.local, &mut t.schedule.ranges, emit))
        }
    }

    pub(super) fn merge(
        &mut self,
        q: Query<'_>,
        batch: usize,
        t: &mut Traffic,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> io::Result<()> {
        let mut frontier = Frontier::default();
        frontier.push(Head::new([0; 3], self.root, None), t);
        while let Some((mut item, limit)) = frontier.take() {
            let span = item.span;
            let children = if span.height > 0 {
                Some(self.candidates(span, q, t)?)
            } else {
                self.wake(&item.view, q, t)?
            };
            if let Some(children) = children {
                for (key, child, view) in children {
                    frontier.push(Head::new(key, child, view), t);
                }
                continue;
            }

            while let Some(&row) = item.pending.front() {
                if q.order.map(|i| row[i]) > limit {
                    break;
                }
                item.pending.pop_front();
                if !emit(row) {
                    return Ok(());
                }
            }
            if item.pending.is_empty() && !item.done {
                let max_rows = batch.min(span.rows as usize);
                if item.after.is_some() {
                    t.schedule.reopened += 1;
                    t.schedule.repeated_bytes += span.bytes;
                } else {
                    t.schedule.upper_bytes +=
                        u128::from(span.bytes) * u128::from(span.rows.div_ceil(max_rows as u64));
                }
                let mut more = true;
                let mut direct = 0;
                let mut prefix = [0; 3];
                let localized = Project::local(&item.view, q, &mut prefix)
                    .ok_or_else(|| io::Error::other("empty projected range"))?;
                let mut valid = true;
                let done = self.consume(span, localized, item.after, t, &mut |local| {
                    let Some(row) = Project::global(&item.view, local) else {
                        valid = false;
                        return false;
                    };
                    let key = q.order.map(|i| row[i]);
                    let ordinal = q.order.map(|i| local[i]);
                    debug_assert!(item.after.is_none_or(|previous| previous < ordinal));
                    item.after = Some(ordinal);
                    item.seen += 1;
                    if key <= limit {
                        debug_assert!(item.pending.is_empty());
                        direct += 1;
                        more = emit(row);
                        return more;
                    }
                    if item.pending.capacity() == 0 {
                        item.pending.reserve_exact(max_rows);
                    }
                    item.pending.push_back(row);
                    item.pending.len() < max_rows
                })?;
                guard(valid)?;
                t.schedule.direct += direct;
                if !more {
                    return Ok(());
                }
                t.local.buffered += item.pending.len() as u64;
                t.schedule.staged += item.pending.len() as u64;
                item.done = done || item.seen == span.rows;
                if item.done {
                    item.view = None;
                }
            }
            if let Some(&row) = item.pending.front() {
                item.key = q.order.map(|i| row[i]);
                frontier.push(item, t);
            }
        }
        Ok(())
    }
}
