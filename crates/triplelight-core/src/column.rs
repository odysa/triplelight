//! A complete projection of an ordered PSO range. Subjects keep their original
//! IDs. Local object codes make group and filter state proportional to the
//! active domain. Dense functions retain the direct point-lookup interface.
mod encode;
mod pages;
mod patch;
use crate::model::{TermId, TripleBatch};
use encode::Encoded;
pub use pages::ColumnJoin;
use std::{io, sync::Arc};

/// An exact predicate in one snapshot. Point lookups require a functional
/// column. A contraction can also use sparse or many-valued subject pages.
pub struct PredicateColumn {
    layout: Arc<Layout>,
    patch: Option<Changes>,
    rows: usize,
}

enum Layout {
    Direct(Arc<FunctionalColumn>),
    Paged {
        objects: Box<[TermId]>,
        pages: Box<[pages::Page]>,
    },
}

// A single request-local set of replacements over the immutable layout.
// There is never a chain of overlays.
struct Changes {
    objects: Box<[TermId]>,
    pages: Box<[pages::Page]>,
}

impl PredicateColumn {
    /// Validate a complete PSO scan within the retained payload allowance.
    /// Avoid producing pages when the caller needs point lookups only.
    pub fn encode(
        batches: impl Iterator<Item = io::Result<TripleBatch>>,
        rows: usize,
        limit: usize,
        segmented: bool,
    ) -> io::Result<Option<Self>> {
        Ok(
            encode::scan(batches, rows, limit, segmented)?.map(|encoding| {
                let layout = match encoding {
                    Encoded::Direct {
                        first,
                        codes,
                        objects,
                    } => Layout::Direct(Arc::new(FunctionalColumn {
                        first,
                        codes,
                        objects,
                    })),
                    Encoded::Paged { pages, objects } => Layout::Paged { pages, objects },
                };
                Self {
                    layout: Arc::new(layout),
                    rows,
                    patch: None,
                }
            }),
        )
    }

    pub fn from_functional(column: Arc<FunctionalColumn>) -> Self {
        // The span (including holes) also bounds the number of edges.
        Self {
            rows: column.codes.len(),
            layout: Arc::new(Layout::Direct(column)),
            patch: None,
        }
    }

    /// Return only a certified, dense partial function for point probes.
    pub fn functional(&self) -> Option<Arc<FunctionalColumn>> {
        self.direct().cloned()
    }

    fn direct(&self) -> Option<&Arc<FunctionalColumn>> {
        match self.layout.as_ref() {
            Layout::Direct(c) if self.patch.is_none() => Some(c),
            _ => None,
        }
    }

    /// A point lookup or a patched reader may retain the payload after
    /// releasing its outer handle. The cache must skip it during eviction.
    pub fn pinned(&self) -> bool {
        Arc::strong_count(&self.layout) != 1
            || self.direct().is_some_and(|c| Arc::strong_count(c) != 1)
    }

    pub fn heap_bytes(&self) -> usize {
        let bytes = |objects: &[TermId], pages: &[pages::Page]| {
            objects.len() * 8 + pages.iter().map(pages::Page::bytes).sum::<usize>()
        };
        let stable = match self.layout.as_ref() {
            Layout::Direct(c) => c.heap_bytes(),
            Layout::Paged { objects, pages } => bytes(objects, pages),
        };
        stable
            + self
                .patch
                .as_ref()
                .map_or(0, |p| bytes(&p.objects, &p.pages))
    }

    fn objects(&self) -> &[TermId] {
        if let Some(patch) = &self.patch {
            return &patch.objects;
        }
        match self.layout.as_ref() {
            Layout::Direct(c) => &c.objects,
            Layout::Paged { objects, .. } => objects,
        }
    }

    /// Number of lanes including the absent edge marker.
    pub fn lanes(&self) -> usize {
        self.objects().len()
    }

    /// Every key can occur at most once per subject. This bounds the number
    /// of value edges contributing to any one key's accumulator.
    pub fn edge_bound(&self) -> usize {
        self.rows
    }

    pub fn translate<T: Default>(&self, f: impl FnMut(TermId) -> Option<T>) -> Option<Vec<T>> {
        translate(self.objects(), f)
    }

    pub fn groups<'a, T: 'a>(&'a self, totals: Vec<T>) -> impl Iterator<Item = (TermId, T)> + 'a {
        groups(self.objects(), totals)
    }

    /// Flat pairs can keep the tight, vectorizable loop over two slices.
    pub fn aligned<'a>(&'a self, other: &'a Self) -> Option<(&'a [u32], &'a [u32])> {
        Some(self.direct()?.aligned(other.direct()?))
    }

    fn views(&self) -> Vec<pages::View<'_>> {
        let old = match self.layout.as_ref() {
            Layout::Direct(c) => pages::split_direct(c.first, &c.codes),
            Layout::Paged { pages, .. } => pages.iter().map(pages::Page::view).collect(),
        };
        let Some(patch) = &self.patch else {
            return old;
        };
        let mut changed = patch.pages.iter().map(pages::Page::view).peekable();
        let mut out = Vec::with_capacity(old.len() + patch.pages.len());
        for view in old {
            while changed.peek().is_some_and(|p| p.id < view.id) {
                out.push(changed.next().unwrap());
            }
            out.push(changed.next_if(|p| p.id == view.id).unwrap_or(view));
        }
        out.extend(changed);
        out
    }

    /// Disjoint intersections in the subject domain. No partition cuts a
    /// subject run and absent pages do not require scanning a gap.
    pub fn intersections<'a>(&'a self, other: &'a Self) -> Vec<ColumnJoin<'a>> {
        pages::intersect(&self.views(), &other.views())
    }
}

fn translate<T: Default>(
    objects: &[TermId],
    mut f: impl FnMut(TermId) -> Option<T>,
) -> Option<Vec<T>> {
    let mut table = Vec::with_capacity(objects.len());
    table.push(T::default());
    for &id in &objects[1..] {
        table.push(f(id)?);
    }
    Some(table)
}

fn groups<'a, T: 'a>(
    objects: &'a [TermId],
    totals: Vec<T>,
) -> impl Iterator<Item = (TermId, T)> + 'a {
    assert_eq!(objects.len(), totals.len());
    objects.iter().copied().zip(totals).skip(1)
}

/// A lossless representation of a complete, single-valued predicate.
pub struct FunctionalColumn {
    first: TermId,
    codes: Box<[u32]>,
    objects: Box<[TermId]>,
}

impl FunctionalColumn {
    /// Validate a PSO scan while encoding it. Reject duplicates (including across
    /// batch boundaries), sparse subject domains and large object dictionaries.
    /// An incomplete scan or I/O failure must never publish a partial column.
    pub fn encode(
        batches: impl Iterator<Item = io::Result<TripleBatch>>,
        rows: usize,
        limit: usize,
    ) -> io::Result<Option<Self>> {
        Ok(encode::scan(batches, rows, limit, false)?.map(|encoding| {
            let Encoded::Direct {
                first,
                codes,
                objects,
            } = encoding
            else {
                unreachable!()
            };
            Self {
                first,
                codes,
                objects,
            }
        }))
    }

    /// Number of accumulator lanes, including the absent-edge lane.
    pub fn lanes(&self) -> usize {
        self.objects.len()
    }

    /// Compile a request-specific lookup table. Never pass the missing ID
    /// to a dictionary resolver. A failed translation declines the fast path.
    pub fn translate<T: Default>(&self, f: impl FnMut(TermId) -> Option<T>) -> Option<Vec<T>> {
        translate(&self.objects, f)
    }

    /// Decode one accumulator per real object, omitting the missing lane.
    pub fn groups<'a, T: 'a>(&'a self, totals: Vec<T>) -> impl Iterator<Item = (TermId, T)> + 'a {
        groups(&self.objects, totals)
    }

    /// Object at a subject, including the range and hole checks.
    pub fn get(&self, subject: TermId) -> Option<TermId> {
        let i = usize::try_from(subject.0.checked_sub(self.first.0)?).ok()?;
        let code = *self.codes.get(i)?;
        (code != 0).then(|| self.objects[code as usize])
    }

    /// Equijoin on subject by slicing the intersection of the two intervals.
    /// The caller must skip pairs where either code is zero.
    pub fn aligned<'a>(&'a self, other: &'a Self) -> (&'a [u32], &'a [u32]) {
        let start = self.first.max(other.first);
        let tail = |c: &'a Self| {
            usize::try_from(start.0 - c.first.0)
                .ok()
                .and_then(|i| c.codes.get(i..))
                .unwrap_or_default()
        };
        let (a, b) = (tail(self), tail(other));
        let n = a.len().min(b.len());
        (&a[..n], &b[..n])
    }

    pub fn heap_bytes(&self) -> usize {
        self.codes.len() * 4 + self.objects.len() * 8
    }
}

#[cfg(test)]
mod tests;
