//! Descend first-level pages in global coordinates. The delayed
//! cursor represents an unread axis page by exactly its first ordinary
//! candidate key, including ties. On activation it restores the same
//! competitors, with zero-read markers for rejected owners.
use super::{Archive, Entry, Query, Span, Traffic, Triple};
use crate::paged::{
    atlas::{decode, Header},
    guard, DESCRIPTOR,
};
use std::io::{self, Read, Seek, SeekFrom};

pub(super) struct Cluster {
    first: u64,
    rows: u64,
    header: Header,
    entries: Box<[Entry]>,
}

pub(super) enum Project {
    Labels { axis: usize, labels: Vec<u64> },
    Waiting(Box<Cluster>),
    Rejected,
}

pub(super) type Lens = Option<Box<Project>>;
type Candidate = (Triple, Span, Lens);

impl Project {
    pub(super) fn heap_bytes(view: &Lens) -> usize {
        view.as_ref().map_or(0, |p| {
            size_of::<Self>()
                + match p.as_ref() {
                    Self::Labels { labels, .. } => labels.capacity() * 8,
                    Self::Waiting(c) => size_of::<Cluster>() + size_of_val(c.entries.as_ref()),
                    Self::Rejected => 0,
                }
        })
    }

    /// Prefix membership is exact on the lent coordinate. Lower
    /// and exclusive upper bounds both translate by lower_bound.
    pub(super) fn local<'a>(view: &Lens, q: Query<'_>, tmp: &'a mut Triple) -> Option<Query<'a>> {
        let n = q.prefix.len();
        tmp[..n].copy_from_slice(q.prefix);
        let (mut lo, mut hi) = (q.lo, q.hi);
        if let Some(p) = view {
            let Self::Labels { axis, labels } = p.as_ref() else {
                return None;
            };
            let pos = q.order.iter().position(|k| k == axis).unwrap();
            if pos < n {
                tmp[pos] = labels.binary_search(&tmp[pos]).ok()? as u64;
            } else if pos == n {
                lo = labels.partition_point(|&v| v < lo) as u64;
                hi = hi.map(|id| labels.partition_point(|&v| v < id) as u64);
                if lo == labels.len() as u64 || hi.is_some_and(|end| lo >= end) {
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
            let Self::Labels { axis, labels } = p.as_ref() else {
                return None;
            };
            row[*axis] = *labels.get(usize::try_from(row[*axis]).ok()?)?;
        }
        Some(row)
    }
}

impl<R: Read + Seek> Archive<R> {
    fn activate(
        &mut self,
        page: &Cluster,
        q: Query<'_>,
        t: &mut Traffic,
    ) -> io::Result<Vec<Candidate>> {
        let h = page.header;
        let mut buf = vec![0; h.bytes];
        self.source.seek(SeekFrom::Start(page.first))?;
        self.source.read_exact(&mut buf)?;
        t.directory += h.bytes as u64;
        t.schedule.directory_calls += 1;
        t.schedule.projection.pages += 1;
        t.schedule.projection.bytes += h.bytes as u64;
        let lists = decode(&page.entries, h.axis, &buf, self.cap)?;
        t.schedule.projection.ids += lists.iter().map(|v| v.len() as u64).sum::<u64>();
        let mut start = page.first + h.bytes as u64;
        let mut remaining = page.rows;
        let mut out = Vec::new();
        for (e, labels) in page.entries.iter().zip(lists) {
            let rows = remaining.min(self.cap);
            let child = Span {
                start,
                bytes: e.bytes,
                rows,
                height: 0,
            };
            start += e.bytes;
            remaining -= rows;
            guard(labels.len() as u64 <= rows)?;
            let Some(key) = q.lower(e) else { continue };
            let mut view = Some(Box::new(Project::Labels {
                axis: h.axis,
                labels,
            }));
            if Project::local(&view, q, &mut [0; 3]).is_none() {
                t.schedule.projection.rejected += 1;
                if !self.lazy {
                    continue;
                }
                // Keep the empty head until its usual turn so batching,
                // early stops and repeated reads stay coupled to control.
                view = Some(Box::new(Project::Rejected));
            }
            out.push((key, child, view));
            t.local.buffered += 1;
        }
        Ok(out)
    }

    pub(super) fn wake(
        &mut self,
        view: &Lens,
        q: Query<'_>,
        t: &mut Traffic,
    ) -> io::Result<Option<Vec<Candidate>>> {
        match view.as_deref() {
            Some(Project::Waiting(page)) => Ok(Some(self.activate(page, q, t)?)),
            Some(Project::Rejected) => Ok(Some(Vec::new())),
            _ => Ok(None),
        }
    }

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
        let mut entries = data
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
            let batch = &mut entries[cursor..cursor + n];
            let pool_at = start;
            let available = remaining;
            if let Some(h) = first {
                guard(h.bytes as u64 <= at - start)?;
                start += h.bytes as u64;
            }
            let mut winner: Option<(Triple, Span)> = None;
            for (i, e) in batch.iter_mut().enumerate() {
                let (tag, bytes) = Header::split(e.bytes)?;
                guard((i == 0 || tag.is_none()) && bytes <= at - start)?;
                e.bytes = bytes;
                let rows = remaining.min(self.cap);
                let child = Span {
                    start,
                    bytes,
                    rows,
                    height: 0,
                };
                start += bytes;
                remaining -= rows;
                if let Some(key) = q.lower(e) {
                    // Physical iteration order already breaks equal-key ties.
                    if winner.is_none_or(|(k, _)| key < k) {
                        winner = Some((key, child))
                    }
                }
            }
            if let Some((key, child)) = winner {
                if let Some(header) = first {
                    let page = Cluster {
                        first: pool_at,
                        rows: available - remaining,
                        header,
                        entries: batch.into(),
                    };
                    if self.lazy {
                        out.push((key, child, Some(Box::new(Project::Waiting(Box::new(page))))));
                        t.local.buffered += 1;
                    } else {
                        out.extend(self.activate(&page, q, t)?);
                    }
                } else {
                    out.push((key, child, None));
                    t.local.buffered += 1;
                }
            }
            cursor += n;
        }
        guard(start == at && remaining == 0)?;
        Ok(out)
    }
}
