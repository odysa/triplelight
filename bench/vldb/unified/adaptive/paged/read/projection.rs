//! Descend first-level pages in global coordinates. On an endpoint hit,
//! translate only the bound axis to the leaf's ordinal coordinate. A
//! suspended cursor keeps its ordinal key and stages global rows.
use super::{Archive, Entry, Query, Span, Traffic, Triple};
use crate::paged::{
    atlas::{decode, Header},
    guard, DESCRIPTOR,
};
use std::io::{self, Read, Seek, SeekFrom};

pub(super) struct Project {
    axis: usize,
    labels: Vec<u64>,
}

pub(super) type Lens = Option<Box<Project>>;
type Candidate = (Triple, Span, Lens);

impl Project {
    fn lower(&self, id: u64) -> u64 {
        self.labels.partition_point(|&v| v < id) as u64
    }
    pub(super) fn heap_bytes(view: &Lens) -> usize {
        view.as_ref()
            .map_or(0, |p| size_of::<Self>() + p.labels.capacity() * 8)
    }

    /// Prefix membership is exact on the lent coordinate. Lower
    /// and exclusive upper bounds both translate by lower_bound.
    pub(super) fn local<'a>(view: &Lens, q: Query<'_>, tmp: &'a mut Triple) -> Option<Query<'a>> {
        let n = q.prefix.len();
        tmp[..n].copy_from_slice(q.prefix);
        let (mut lo, mut hi) = (q.lo, q.hi);
        if let Some(p) = view {
            let pos = q.order.iter().position(|&k| k == p.axis).unwrap();
            if pos < n {
                tmp[pos] = p.labels.binary_search(&tmp[pos]).ok()? as u64;
            } else if pos == n {
                lo = p.lower(lo);
                hi = hi.map(|x| p.lower(x));
                if lo == p.labels.len() as u64 || hi.is_some_and(|end| lo >= end) {
                    return None;
                }
            }
        }
        Some(Query {
            order: q.order,
            prefix: &tmp[..n],
            lo,
            hi,
        })
    }

    pub(super) fn global(view: &Lens, mut row: Triple) -> Option<Triple> {
        if let Some(p) = view {
            row[p.axis] = *p.labels.get(usize::try_from(row[p.axis]).ok()?)?;
        }
        Some(row)
    }
}

impl<R: Read + Seek> Archive<R> {
    pub(super) fn candidates(
        &mut self,
        span: Span,
        q: Query<'_>,
        t: &mut Traffic,
    ) -> io::Result<Vec<Candidate>> {
        if !self.atlas || span.height > 1 {
            return self.select(span, t, |e, s| q.lower(&e).map(|key| (key, s, None)));
        }
        let (_, at, data) = self.descriptors(span, t)?;
        let entries = data
            .as_chunks::<DESCRIPTOR>()
            .0
            .iter()
            .map(|raw| Entry::read(raw))
            .collect::<io::Result<Vec<_>>>()?;
        let mut remaining = span.rows;
        let mut start = span.start;
        let mut cursor = 0;
        let mut out = Vec::new();
        while cursor < entries.len() {
            let (first, _) = Header::split(entries[cursor].bytes)?;
            let n = first.map_or(1, |h| h.strips);
            guard(cursor + n <= entries.len())?;
            let batch = &entries[cursor..cursor + n];
            let mut ids = if let Some(h) = first {
                guard(h.bytes as u64 <= at - start)?;
                let pool_at = start;
                start += h.bytes as u64;
                if batch.iter().any(|e| q.lower(e).is_some()) {
                    let mut buf = vec![0; h.bytes];
                    self.source.seek(SeekFrom::Start(pool_at))?;
                    self.source.read_exact(&mut buf)?;
                    t.directory += h.bytes as u64;
                    t.schedule.directory_calls += 1;
                    t.schedule.projection.pages += 1;
                    t.schedule.projection.bytes += h.bytes as u64;
                    let lists = decode(batch, h.axis, &buf, self.cap)?;
                    t.schedule.projection.ids += lists.iter().map(|v| v.len() as u64).sum::<u64>();
                    Some((h.axis, lists.into_iter()))
                } else {
                    None
                }
            } else {
                None
            };
            for (i, e) in batch.iter().enumerate() {
                let (tag, bytes) = Header::split(e.bytes)?;
                guard((i == 0 || tag.is_none()) && bytes <= at - start)?;
                let rows = remaining.min(self.cap);
                let child = Span {
                    start,
                    bytes,
                    rows,
                    height: 0,
                };
                start += bytes;
                remaining -= rows;
                let view = if let Some((axis, lists)) = &mut ids {
                    let labels = lists.next().unwrap();
                    guard(labels.len() as u64 <= rows)?;
                    Some(Box::new(Project {
                        axis: *axis,
                        labels,
                    }))
                } else {
                    None
                };
                let Some(key) = q.lower(e) else { continue };
                guard(first.is_none() || view.is_some())?;
                if Project::local(&view, q, &mut [0; 3]).is_none() {
                    t.schedule.projection.rejected += 1;
                    continue;
                }
                out.push((key, child, view));
                t.local.buffered += 1;
            }
            cursor += n;
        }
        guard(start == at && remaining == 0)?;
        Ok(out)
    }
}
