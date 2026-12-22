mod batch;
pub(crate) use batch::{batch, Batch, Sharing};
mod deferred;
mod degree;
mod directory;
pub(crate) use deferred::Join;
pub(crate) use degree::{degree_join, DegreePlan, DegreeStats};
mod join;
mod merge;
mod projection;
mod residual;
pub(crate) use residual::{retained_scan, Retain};
pub(crate) mod reach;
use super::{
    checksum, guard, read_word, screen, Entry, ARITY, CHECK, DESCRIPTOR, FOOTER, GRID, MAGIC,
};
use crate::{
    adaptive::Relation,
    contract::{Order, Triple, Work, ORDERS},
};
pub(crate) use join::{endpoint_counts, Witnesses};
use std::io::{self, Read, Seek, SeekFrom};

/// All file bytes are counted in addition to local index accesses.
#[derive(Default)]
pub(crate) struct Traffic {
    pub(crate) directory: u64,
    pub(crate) images: u64,
    pub(crate) leaves: u64,
    pub(crate) parts: u64,
    pub(crate) local: Work,
    pub(crate) schedule: Schedule,
}

#[derive(Default)]
pub(crate) struct Schedule {
    pub(crate) synthesis: crate::adaptive::Synthesis,
    pub(crate) traversal: Option<crate::adaptive::Traversal>,
    pub(crate) projection: AxisBill,
    pub(crate) screening: screen::Visits,
    pub(crate) directory_calls: u64,
    pub(crate) reopened: u64,
    pub(crate) repeated_bytes: u64,
    pub(crate) upper_bytes: u128,
    pub(crate) ranges: u64,
    pub(crate) staged: u64,
    pub(crate) direct: u64,
    pub(crate) pushes: u64,
    pub(crate) peak_heads: usize,
    pub(crate) peak_rows: usize,
    pub(crate) peak_marginal_pairs: usize,
    pub(crate) peak_queue_bytes: usize,
}

#[derive(Default)]
pub(crate) struct AxisBill {
    pub(crate) pages: u64,
    pub(crate) bytes: u64,
    pub(crate) ids: u64,
    pub(crate) rejected: u64,
    pub(crate) peak: usize,
}

#[derive(Clone, Copy)]
pub(crate) struct Query<'a> {
    order: Order,
    prefix: &'a [u64],
    lo: u64,
    hi: Option<u64>,
}

impl<'a> Query<'a> {
    pub(crate) fn new(
        order: Order,
        prefix: &'a [u64],
        lo: u64,
        hi: Option<u64>,
    ) -> io::Result<Self> {
        if !ORDERS.contains(&order) || prefix.len() > 3 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "invalid prefix",
            ));
        }
        // A fully fixed key has no next coordinate to restrict.
        let (lo, hi) = if prefix.len() == 3 {
            (0, None)
        } else {
            (lo, hi)
        };
        Ok(Self {
            order,
            prefix,
            lo,
            hi,
        })
    }

    /// A successful lower-bound test has already established an
    /// intersection. Clip the same prefix and half-open range on both
    /// ends without raising the key used by the merge queue.
    fn clipped(self, e: Entry) -> (Triple, Triple) {
        let (mut lo, mut hi) = (e.low, e.high);
        for (&v, &k) in self.prefix.iter().zip(&self.order) {
            lo[k] = v;
            hi[k] = v;
        }
        if let Some(&k) = self.order.get(self.prefix.len()) {
            lo[k] = lo[k].max(self.lo);
            if let Some(end) = self.hi {
                hi[k] = hi[k].min(end - 1);
            }
        }
        (lo, hi)
    }

    fn lower(&self, e: &Entry) -> Option<Triple> {
        let mut low = e.low;
        for (&v, &k) in self.prefix.iter().zip(&self.order) {
            if v < e.low[k] || v > e.high[k] {
                return None;
            }
            low[k] = v;
        }
        if let Some(&k) = self.order.get(self.prefix.len()) {
            low[k] = low[k].max(self.lo);
            if e.high[k] < low[k] || self.hi.is_some_and(|hi| hi <= low[k]) {
                return None;
            }
        }
        Some(self.order.map(|i| low[i]))
    }
}

#[derive(Clone, Copy)]
struct Span {
    start: u64,
    bytes: u64,
    rows: u64,
    height: u32,
}

pub(crate) struct Archive<R> {
    source: R,
    root: Span,
    cap: u64,
    source_order: bool,
    screened: bool,
    atlas: bool,
    lazy: bool,
}

impl<R: Read + Seek> Archive<R> {
    pub(crate) fn open(mut source: R, traffic: &mut Traffic) -> io::Result<Self> {
        let bytes = source.seek(SeekFrom::End(-(FOOTER as i64)))?;
        let mut data = [0u8; FOOTER];
        source.read_exact(&mut data)?;
        traffic.directory += FOOTER as u64;
        traffic.schedule.directory_calls += 1;
        let (head, tail) = data.split_at(FOOTER - CHECK);
        let source_order = &head[..8] == MAGIC;
        let lazy = &head[..8] == super::LAZY;
        let atlas = lazy || &head[..8] == super::ATLAS;
        let screened = &head[..8] == screen::MAGIC;
        guard((source_order || atlas || screened || &head[..8] == GRID) && checksum(head) == tail)?;
        let rows = read_word(&head[8..]);
        let cap = u64::from(u32::from_le_bytes(head[16..].try_into().unwrap()));
        guard(cap != 0 && (!screened || cap <= 256) && (bytes == 0) == (rows == 0))?;
        let mut remaining = rows.div_ceil(cap);
        let mut height = 0;
        while remaining > 1 {
            remaining = remaining.div_ceil(ARITY as u64);
            height += 1;
        }
        Ok(Self {
            source,
            cap,
            source_order,
            screened,
            atlas,
            lazy,
            root: Span {
                start: 0,
                bytes,
                rows,
                height,
            },
        })
    }

    fn image(&mut self, span: Span, t: &mut Traffic) -> io::Result<Vec<u8>> {
        guard(span.bytes >= 28)?;
        let mut bytes = vec![0u8; usize::try_from(span.bytes).map_err(io::Error::other)?];
        self.source.seek(SeekFrom::Start(span.start))?;
        self.source.read_exact(&mut bytes)?;
        t.images += span.bytes;
        t.leaves += 1;
        guard(&bytes[..8] == b"TLTILE01" && read_word(&bytes[12..]) == span.rows)?;
        t.parts += u64::from(u32::from_le_bytes(bytes[8..12].try_into().unwrap()));
        Ok(bytes)
    }
    fn leaf(&mut self, span: Span, t: &mut Traffic) -> io::Result<Relation> {
        let bytes = self.image(span, t)?;
        Relation::restore(&bytes, &mut t.local, &mut t.schedule.synthesis)
    }

    fn children(
        &mut self,
        span: Span,
        q: Query<'_>,
        t: &mut Traffic,
    ) -> io::Result<Vec<(Triple, Span)>> {
        self.select_for(span, t, Some(q), |entry, child| {
            q.lower(&entry).map(|key| (key, child))
        })
    }

    fn directory(&self, span: Span) -> io::Result<(u64, u64)> {
        // This height spans at most 64 children and all but the last
        // child contain a complete power of 64 windows.
        let height = span.height - 1;
        let width = self.cap * (ARITY as u64).pow(height);
        let n = span.rows.div_ceil(width);
        let len = n * DESCRIPTOR as u64 + CHECK as u64;
        guard(n > 0 && n <= ARITY as u64 && len < span.bytes)?;
        Ok((width, len))
    }

    fn descriptors(&mut self, span: Span, t: &mut Traffic) -> io::Result<(u64, u64, Vec<u8>)> {
        let (width, len) = self.directory(span)?;
        let at = span.start + (span.bytes - len);
        self.source.seek(SeekFrom::Start(at))?;
        let mut data = vec![0u8; len as usize];
        self.source.read_exact(&mut data)?;
        t.directory += len;
        t.schedule.directory_calls += 1;
        let (entries, tail) = data.split_at(data.len() - CHECK);
        guard(checksum(entries) == tail)?;
        data.truncate(data.len() - CHECK);
        Ok((width, at, data))
    }

    fn select<T>(
        &mut self,
        span: Span,
        t: &mut Traffic,
        keep: impl FnMut(Entry, Span) -> Option<T>,
    ) -> io::Result<Vec<T>> {
        self.select_for(span, t, None, keep)
    }

    fn select_for<T>(
        &mut self,
        span: Span,
        t: &mut Traffic,
        query: Option<Query<'_>>,
        mut keep: impl FnMut(Entry, Span) -> Option<T>,
    ) -> io::Result<Vec<T>> {
        let query = query.filter(|_| self.screened);
        self.classify(span, t, |entry, child, filter, visits| {
            let item = keep(entry, child)?;
            if let Some(q) = query {
                let (lo, hi) = q.clipped(entry);
                if visits.reject(filter, entry, child.rows, lo, hi) {
                    return None;
                }
            }
            Some(item)
        })
    }

    /// Decode the common descriptor exactly once. Consumers decide whether
    /// to retain the summary beyond this callback and account for that state.
    fn classify<T>(
        &mut self,
        span: Span,
        t: &mut Traffic,
        mut decide: impl FnMut(Entry, Span, screen::Screen, &mut screen::Visits) -> Option<T>,
    ) -> io::Result<Vec<T>> {
        if self.atlas && span.height == 1 {
            return Err(io::Error::new(
                io::ErrorKind::Unsupported,
                "external axes require the projected cursor",
            ));
        }
        let (width, at, entries) = self.descriptors(span, t)?;
        let height = span.height - 1;
        let mut out = Vec::new();
        let (mut start, mut remaining) = (span.start, span.rows);
        for raw in entries.as_chunks::<DESCRIPTOR>().0 {
            let (entry, filter) = if self.screened {
                t.schedule
                    .screening
                    .read(raw, height as usize, &mut t.local.read_bytes)?
            } else {
                (Entry::read(raw)?, screen::Screen::default())
            };
            guard(entry.bytes <= at - start)?;
            let rows = remaining.min(width);
            let child = Span {
                start,
                bytes: entry.bytes,
                rows,
                height,
            };
            if let Some(item) = decide(entry, child, filter, &mut t.schedule.screening) {
                out.push(item);
                t.local.buffered += 1;
            }
            start += entry.bytes;
            remaining -= rows;
        }
        guard(start == at && remaining == 0)?;
        Ok(out)
    }

    fn walk(
        &mut self,
        span: Span,
        q: Query<'_>,
        t: &mut Traffic,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> io::Result<bool> {
        if span.height == 0 {
            t.schedule.upper_bytes += u128::from(span.bytes);
            let mut direct = 0;
            let more = self.consume(span, q, None, t, &mut |row| {
                direct += 1;
                emit(row)
            })?;
            t.schedule.direct += direct;
            return Ok(more);
        }
        for (_, child) in self.children(span, q, t)? {
            if !self.walk(child, q, t, emit)? {
                return Ok(false);
            }
        }
        Ok(true)
    }

    pub(crate) fn visit(
        &mut self,
        q: Query<'_>,
        traffic: &mut Traffic,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> io::Result<()> {
        self.buffered(q, 64, traffic, emit)
    }

    pub(crate) fn buffered(
        &mut self,
        q: Query<'_>,
        limit: usize,
        t: &mut Traffic,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> io::Result<()> {
        if limit == 0 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "zero merge buffer",
            ));
        }
        if self.root.rows > 0 && q.hi.is_none_or(|hi| hi > q.lo) {
            if self.root.height == 0 || self.source_order && q.order[q.prefix.len()..].is_sorted() {
                self.walk(self.root, q, t, emit)?;
            } else {
                self.merge(q, limit, t, emit)?;
            }
        }
        Ok(())
    }
}
