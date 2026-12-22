//! Stream outputs hold local PS ordinals. A fixed P needs only S.
//! Across all P, the first predicate on a 64-row page and the mask of
//! internal predicate changes decode any owner in constant time.
use super::{Monotone, OnceLock, Relation, Selection, Work};

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Mode {
    Rows,
    Direct,
    Stream,
}

impl Mode {
    pub(super) fn requested() -> Self {
        static MODE: OnceLock<Mode> = OnceLock::new();
        *MODE.get_or_init(
            || match std::env::var("TL_SUCCINCT_MONOTONE_OWNERS").as_deref() {
                Ok("direct") => Self::Direct,
                Ok("stream") => Self::Stream,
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
        let p = index.domain[1].len();
        let mut subjects = vec![0u32; m];
        if mode == Mode::Stream {
            let stats = Monotone::source(&index.subjects, &index.predicates, w, |row, s| {
                subjects[row] = s
            });
            w.buffered += m as u64;
            cost.depth = index.predicates.remaining() as u64;
            cost.bound = Monotone::source_bytes(&index.subjects, &index.predicates) as u64;
            cost.peak = stats.queue_bytes as u64;
            cost.appends = stats.queued;
        } else {
            index.owner_tags(&mut subjects, &mut vec![0u32; m / 2], w);
        }
        let mut first = vec![0u32; pages(m)];
        let mut changes = Vec::<u64>::with_capacity(masks(m, p));
        let mut end = 0;
        for i in 0..p {
            let span = index.p_rows(i, w);
            if span.start != end || span.is_empty() || span.end > m {
                return None;
            }
            end = span.end;
            first[pages(span.start)..pages(end)].fill(i as u32);
            if !span.start.is_multiple_of(64) {
                let header = &mut first[span.start / 64];
                if *header >> 16 == 0 {
                    changes.push(0);
                    *header |= (changes.len() as u32) << 16;
                }
                *changes.last_mut().unwrap() |= 1 << (span.start % 64);
            }
        }
        if end != m {
            return None;
        }
        w.buffered += (first.len() + changes.len() + p - 1) as u64;
        Some(Self {
            subjects,
            predicates: Predicates::Pages {
                first,
                masks: changes,
            },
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
        let p = match &self.predicates {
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
        };
        [s, p, object]
    }
}
