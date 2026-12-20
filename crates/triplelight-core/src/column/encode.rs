//! Start with a flat vector. On the first proof that it cannot represent
//! the scan, migrate only the already encoded prefix and continue in pages.
//! No second index scan, second dictionary, or predicate-wide degree array.
use super::{MAX_LANES, TermId, TripleBatch, pages};
use std::collections::HashMap;
use std::io;

const MAX_PAGE_EDGES: usize = 65_536;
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

/// A direct table for nearby object IDs. Collisions keep their full ID.
struct Objects {
    ids: Vec<TermId>,
    direct: Vec<u32>,
    collisions: HashMap<TermId, u32>,
}

impl Objects {
    fn new(rows: usize) -> Self {
        Self {
            ids: vec![TermId(0)],
            direct: vec![0; rows.min(1 << 17).next_power_of_two()],
            collisions: HashMap::new(),
        }
    }

    #[inline]
    fn code(&mut self, object: TermId) -> u32 {
        let mask = self.direct.len() - 1;
        let slot = &mut self.direct[object.0 as usize & mask];
        if *slot == 0 {
            *slot = self.ids.len() as u32;
            self.ids.push(object);
            *slot
        } else if self.ids[*slot as usize] == object {
            *slot
        } else {
            *self.collisions.entry(object).or_insert_with(|| {
                self.ids.push(object);
                (self.ids.len() - 1) as u32
            })
        }
    }
}

/// Check every offset, including the middle of a block. The reduction
/// lets the compiler verify consecutive subjects several lanes at a time.
fn follows(base: TermId, start: usize, subjects: &[TermId]) -> bool {
    if base
        .0
        .checked_add((start + subjects.len() - 1) as u64)
        .is_none()
    {
        return false;
    }
    let next = base.0 + start as u64;
    subjects
        .iter()
        .enumerate()
        .fold(0, |diff, (i, s)| diff | (s.0 ^ (next + i as u64)))
        == 0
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
    let mut objects = Objects::new(rows);
    let max_objects = MAX_LANES.min((limit - rows * 4) / 8);
    let mut seen = 0;
    let mut previous = None;
    for batch in batches {
        let batch = batch?;
        let [_, subjects, values] = &batch.cols;
        let n = subjects.len();
        if n != values.len() || n > rows - seen {
            return Ok(None);
        }
        if n == 0 {
            continue;
        }
        seen += n;
        let base = *first.get_or_insert(subjects[0]);
        // When even an all-distinct block fits, validate the affine run
        // once and leave only the object lookup in the encoding loop.
        let upper = objects.ids.len().saturating_add(n);
        if let Some(codes) = &mut flat
            && upper <= max_objects
            && codes.len() + n <= max_span.min((limit - upper * 8) / 4)
            && follows(base, codes.len(), subjects)
        {
            for &o in values {
                if o.0 == 0 {
                    return Ok(None);
                }
                codes.push(objects.code(o));
            }
            previous = Some((subjects[n - 1], values[n - 1]));
            continue;
        }
        for (&s, &o) in subjects.iter().zip(values) {
            if o.0 == 0 || previous.is_some_and(|last| last >= (s, o)) {
                return Ok(None);
            }
            previous = Some((s, o));
            let code = objects.code(o);
            if objects.ids.len() > max_objects {
                return Ok(None);
            }
            let budget = limit - objects.ids.len() * 8;
            if let Some(codes) = &mut flat {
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
    let objects = objects.ids.into_boxed_slice();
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
