//! One validated traversal of child extents for both global order
//! cursors and compressed marginal scans. A grouped axis remains an
//! unopened physical range until a consumer requests its labels.
use super::{Archive, Entry, Span, Traffic};
use crate::paged::{
    atlas::{decode, Header},
    guard, DESCRIPTOR,
};
use std::io::{self, Read, Seek, SeekFrom};

pub(super) enum Section {
    Independent(Entry, Span),
    Group(Cluster),
}

pub(super) struct Cluster {
    first: u64,
    rows: u64,
    header: Header,
    entries: Box<[Entry]>,
}

impl Cluster {
    pub(super) fn retained(&self) -> usize {
        size_of::<Self>() + size_of_val(self.entries.as_ref())
    }

    pub(super) fn axis(&self) -> usize {
        self.header.axis
    }

    pub(super) fn strips(&self, cap: u64) -> impl Iterator<Item = (Entry, Span)> + '_ {
        let mut start = self.first + self.header.bytes as u64;
        let mut remaining = self.rows;
        self.entries.iter().map(move |&entry| {
            let rows = remaining.min(cap);
            let span = Span {
                start,
                bytes: entry.bytes,
                rows,
                height: 0,
            };
            start += entry.bytes;
            remaining -= rows;
            (entry, span)
        })
    }
}

impl<R: Read + Seek> Archive<R> {
    pub(super) fn labels(&mut self, group: &Cluster, t: &mut Traffic) -> io::Result<Vec<Vec<u64>>> {
        let h = group.header;
        let mut buf = vec![0; h.bytes];
        self.source.seek(SeekFrom::Start(group.first))?;
        self.source.read_exact(&mut buf)?;
        t.directory += h.bytes as u64;
        t.schedule.directory_calls += 1;
        t.schedule.projection.pages += 1;
        t.schedule.projection.bytes += h.bytes as u64;
        let lists = decode(&group.entries, h.axis, &buf, self.cap)?;
        t.schedule.projection.ids += lists.iter().map(|v| v.len() as u64).sum::<u64>();
        guard(
            group
                .strips(self.cap)
                .zip(&lists)
                .all(|((_, span), ids)| ids.len() as u64 <= span.rows),
        )?;
        Ok(lists)
    }

    pub(super) fn sections(&mut self, span: Span, t: &mut Traffic) -> io::Result<Vec<Section>> {
        if !self.atlas || span.height > 1 {
            return self.select(span, t, |entry, s| Some(Section::Independent(entry, s)));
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
            for (i, e) in batch.iter_mut().enumerate() {
                let (tag, bytes) = Header::split(e.bytes)?;
                guard((i == 0 || tag.is_none()) && bytes <= at - start)?;
                e.bytes = bytes;
                let rows = remaining.min(self.cap);
                start += bytes;
                remaining -= rows;
            }
            let rows = available - remaining;
            out.push(if let Some(header) = first {
                Section::Group(Cluster {
                    first: pool_at,
                    rows,
                    header,
                    entries: batch.into(),
                })
            } else {
                Section::Independent(
                    batch[0],
                    Span {
                        start: pool_at,
                        bytes: start - pool_at,
                        rows,
                        height: 0,
                    },
                )
            });
            cursor += n;
        }
        guard(start == at && remaining == 0)?;
        Ok(out)
    }
}
