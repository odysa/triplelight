//! Stream outputs hold local PS ordinals. A fixed P needs only S.
//! Across all P, the first predicate on a 64-row page and the mask of
//! internal predicate changes decode any owner in constant time.
use super::{Monotone, MonotoneWork, OnceLock, Relation, Selection, Span, Work};
mod slack;
pub(super) use slack::{Packed, Quote};

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Mode {
    Rows,
    Direct,
    Stream,
    Packed,
}

impl Mode {
    pub(super) fn requested() -> Self {
        static MODE: OnceLock<Mode> = OnceLock::new();
        *MODE.get_or_init(
            || match std::env::var("TL_SUCCINCT_MONOTONE_OWNERS").as_deref() {
                Ok("direct") => Self::Direct,
                Ok("stream") => Self::Stream,
                Ok("packed") => Self::Packed,
                _ => Self::Rows,
            },
        )
    }
}

#[derive(Default)]
pub(super) struct Cost {
    pub lookups: u64,
    pub reads: u64,
    pub depth: u64,
    pub bound: u64,
    pub peak: u64,
    pub appends: u64,
    pub packed: PackedWork,
}

#[derive(Default)]
pub(super) struct PackedWork {
    pub preflight: u64,
    pub words: u64,
    pub samples: u64,
    pub anchors: u64,
    pub upper: u64,
    pub lower: u64,
    pub fallback: u64,
    pub reads: u64,
    pub stores: u64,
}
impl Cost {
    fn observe(&mut self, index: &Relation, stats: &MonotoneWork) {
        self.depth = index.predicates.remaining() as u64;
        self.bound = Monotone::source_bytes(&index.subjects, &index.predicates) as u64;
        self.peak = stats.queue_bytes as u64;
        self.appends = stats.queued;
    }
}

enum Predicates {
    Fixed(u32),
    Pages { first: Vec<u32>, masks: Vec<u64> },
}

pub(super) struct Owners {
    subjects: Vec<u32>,
    predicates: Predicates,
}

fn pages(m: usize) -> usize {
    m.div_ceil(64)
}

fn masks(m: usize, p: usize) -> usize {
    pages(m).min(p - 1)
}

impl Owners {
    /// Peak while constructing owners, then live alongside the queues.
    pub(super) fn charge(
        index: &Relation,
        selection: Option<&Selection>,
        mode: Mode,
    ) -> (usize, usize) {
        let m = index.subjects.len();
        if let Some(selection) = selection {
            let count = selection.count();
            if count == index.domain[0].len() {
                return (0, 0);
            }
            let masks = selection.masks(m);
            // Include both extra guard words and at most 32 saved
            // (span, polarity) records used by the mask selector.
            let extra = if masks == 0 { 0 } else { 4 + 32 * 6 };
            return (count + masks + extra, count);
        }
        let p = index.domain[1].len();
        let live = m + pages(m) + 2 * masks(m, p);
        let scratch = if mode == Mode::Stream {
            Monotone::source_bytes(&index.subjects, &index.predicates) / 4
        } else {
            m / 2
        };
        (live.max(m + scratch), live)
    }

    pub(super) fn new(
        index: &Relation,
        selection: Option<Selection>,
        mode: Mode,
        cost: &mut Cost,
        w: &mut Work,
    ) -> Option<Self> {
        if let Some(selected) = selection {
            let p = selected.predicate() as u32;
            let mut subjects = vec![];
            if selected.count() != index.domain[0].len() {
                subjects = vec![0; selected.count()];
                selected.fill(index, &mut subjects, w);
            }
            return Some(Self {
                subjects,
                predicates: Predicates::Fixed(p),
            });
        }
        let m = index.subjects.len();
        let mut subjects = vec![0u32; m];
        if mode == Mode::Stream {
            let stats = Monotone::source(&index.subjects, &index.predicates, w, |_, _, row, s| {
                subjects[row] = s
            });
            w.buffered += m as u64;
            cost.observe(index, &stats);
        } else {
            index.owner_tags(&mut subjects, &mut vec![0u32; m / 2], w);
        }
        Some(Self {
            subjects,
            predicates: Predicates::build(index, w, |p, w| index.p_rows(p, w), |_| {})?,
        })
    }

    #[inline]
    pub(super) fn resolve(&self, ordinal: u32, object: u32) -> [u32; 3] {
        let i = ordinal as usize;
        let s = if self.subjects.is_empty() {
            ordinal
        } else {
            self.subjects[i]
        };
        [s, self.predicates.at(i), object]
    }
}

impl Predicates {
    fn intervals(
        index: &Relation,
        w: &mut Work,
        mut read: impl FnMut(usize, &mut Work) -> Span,
        mut visit: impl FnMut(usize, Span),
    ) -> Option<()> {
        let m = index.subjects.len();
        let mut end = 0;
        for i in 0..index.domain[1].len() {
            let span = read(i, w);
            if span.start != end
                || span.is_empty()
                || span.end > m
                || span.len() > index.domain[0].len()
            {
                return None;
            }
            end = span.end;
            visit(i, span);
        }
        (end == m).then_some(())
    }

    fn build(
        index: &Relation,
        w: &mut Work,
        read: impl FnMut(usize, &mut Work) -> Span,
        mut observe: impl FnMut(Span),
    ) -> Option<Self> {
        let m = index.subjects.len();
        let p = index.domain[1].len();
        let mut first = vec![0u32; pages(m)];
        let mut changes = Vec::<u64>::with_capacity(masks(m, p));
        Self::intervals(index, w, read, |i, span| {
            let end = span.end;
            first[pages(span.start)..pages(end)].fill(i as u32);
            if !span.start.is_multiple_of(64) {
                let header = &mut first[span.start / 64];
                if *header >> 16 == 0 {
                    changes.push(0);
                    *header |= (changes.len() as u32) << 16;
                }
                *changes.last_mut().unwrap() |= 1 << (span.start % 64);
            }
            observe(span);
        })?;
        w.buffered += (first.len() + changes.len() + p - 1) as u64;
        Some(Self::Pages {
            first,
            masks: changes,
        })
    }

    #[inline]
    fn at(&self, i: usize) -> u32 {
        match self {
            Predicates::Fixed(value) => *value,
            Predicates::Pages { first, masks } => {
                let word = first[i / 64];
                let one_based = (word >> 16) as usize;
                if one_based == 0 {
                    word
                } else {
                    (word & 65535) + (masks[one_based - 1] << (63 - i % 64)).count_ones()
                }
            }
        }
    }
}
