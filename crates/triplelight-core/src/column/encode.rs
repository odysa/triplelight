//! Start with a flat vector. On the first proof that it cannot represent
//! the scan, migrate only the already encoded prefix and continue in pages.
//! No second index scan, second dictionary, or predicate-wide degree array.
use super::{TermId, TripleBatch, pages};
use std::collections::HashMap;
use std::io;

pub(super) const MAX_LANES: usize = 262_145;
pub(super) const MAX_PAGE_EDGES: usize = 65_536;
const MAX_PAGES: usize = 65_536;

#[derive(Default)]
struct Segments {
    pages: Vec<pages::Page>,
    current: pages::Builder,
    bytes: usize,
}

impl Segments {
    fn push(&mut self, s: TermId, code: u32, budget: usize) -> bool {
        if self.current.crosses(s) {
            self.flush();
        }
        self.current.push(s, code);
        self.pages.len() < MAX_PAGES
            && self.current.len() <= MAX_PAGE_EDGES
            && self.bytes + self.current.len() * 4 <= budget
    }

    fn flush(&mut self) {
        let page = self.current.finish();
        self.bytes += page.bytes();
        self.pages.push(page);
    }

    fn finish(mut self, budget: usize) -> Option<Box<[pages::Page]>> {
        self.flush();
        (self.bytes <= budget).then(|| self.pages.into_boxed_slice())
    }
}

/// A scan produces only encoded data. The caller chooses whether to
/// install a point lookup, a contraction column or neither.
pub(super) enum Encoded {
    Direct {
        first: TermId,
        codes: Box<[u32]>,
        objects: Box<[TermId]>,
    },
    Paged {
        pages: Box<[pages::Page]>,
        objects: Box<[TermId]>,
    },
}

pub(super) fn scan(
    batches: impl Iterator<Item = io::Result<TripleBatch>>,
    rows: usize,
    limit: usize,
    segmented: bool,
) -> io::Result<Option<Encoded>> {
    let max_span = rows.saturating_add(rows / 4).min(limit / 4);
    if rows == 0 || rows > max_span {
        return Ok(None);
    }
    let mut first = None;
    let mut flat = Some(Vec::with_capacity(max_span));
    let mut pages = Segments::default();
    let mut objects = vec![TermId(0)];
    // Only low-bit collisions need a hash table. Check the full ID.
    let mut direct = vec![0u32; rows.min(1 << 17).next_power_of_two()];
    let mask = direct.len() - 1;
    let mut collisions = HashMap::new();
    let mut seen = 0;
    let mut previous = None;
    for batch in batches {
        let batch = batch?;
        if batch.cols[1].len() != batch.cols[2].len() {
            return Ok(None);
        }
        for (&s, &o) in batch.cols[1].iter().zip(&batch.cols[2]) {
            if o.0 == 0 || seen == rows || previous.is_some_and(|last| last >= (s, o)) {
                return Ok(None);
            }
            previous = Some((s, o));
            seen += 1;
            let slot = &mut direct[o.0 as usize & mask];
            let code = if *slot == 0 {
                *slot = objects.len() as u32;
                objects.push(o);
                *slot
            } else if objects[*slot as usize] == o {
                *slot
            } else {
                *collisions.entry(o).or_insert_with(|| {
                    objects.push(o);
                    (objects.len() - 1) as u32
                })
            };
            if objects.len() > MAX_LANES || objects.len() * 8 > limit - rows * 4 {
                return Ok(None);
            }
            let budget = limit - objects.len() * 8;
            if let Some(codes) = &mut flat {
                let base = *first.get_or_insert(s);
                let i = usize::try_from(s.0 - base.0).unwrap_or(usize::MAX);
                if i >= codes.len() && i < max_span.min(budget / 4) {
                    codes.resize(i, 0);
                    codes.push(code);
                    continue;
                }
                if !segmented {
                    return Ok(None);
                }
                for (i, c) in flat.take().unwrap().into_iter().enumerate() {
                    if c != 0 && !pages.push(TermId(base.0 + i as u64), c, budget) {
                        return Ok(None);
                    }
                }
            }
            if !pages.push(s, code, budget) {
                return Ok(None);
            }
        }
    }
    if seen != rows {
        return Ok(None);
    }
    let objects = objects.into_boxed_slice();
    let budget = limit - objects.len() * 8;
    if let Some(codes) = flat {
        return Ok(Some(Encoded::Direct {
            first: first.expect("nonempty scan"),
            codes: codes.into_boxed_slice(),
            objects,
        }));
    }
    Ok(pages
        .finish(budget)
        .map(|pages| Encoded::Paged { pages, objects }))
}
