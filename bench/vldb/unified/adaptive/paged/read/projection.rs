//! Descend first-level pages in global coordinates. The delayed
//! cursor represents an unread axis page by exactly its first ordinary
//! candidate key, including ties. On activation it restores the same
//! competitors, with zero-read markers for rejected owners.
use super::{
    directory::{Cluster, Section},
    Archive, Query, Span, Traffic, Triple,
};
use std::io::{self, Read, Seek};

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
                    Self::Waiting(c) => c.retained(),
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
        let lists = self.labels(page, t)?;
        let mut out = Vec::new();
        for ((e, child), labels) in page.strips(self.cap).zip(lists) {
            let Some(key) = q.lower(&e) else { continue };
            let mut view = Some(Box::new(Project::Labels {
                axis: page.axis(),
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
            return self.select_for(span, t, Some(q), |e, s| {
                q.lower(&e).map(|key| (key, s, None))
            });
        }
        let mut out = Vec::new();
        for child in self.sections(span, t)? {
            match child {
                Section::Independent(e, span) => {
                    if let Some(key) = q.lower(&e) {
                        out.push((key, span, None));
                        t.local.buffered += 1;
                    }
                }
                Section::Group(page) => {
                    let winner = page
                        .strips(self.cap)
                        .filter_map(|(e, s)| q.lower(&e).map(|k| (k, s)))
                        .min_by_key(|&(key, s)| (key, s.start));
                    if let Some((key, first)) = winner {
                        if self.lazy {
                            out.push((
                                key,
                                first,
                                Some(Box::new(Project::Waiting(Box::new(page)))),
                            ));
                            t.local.buffered += 1;
                        } else {
                            out.extend(self.activate(&page, q, t)?);
                        }
                    }
                }
            }
        }
        Ok(out)
    }
}
