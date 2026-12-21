//! A route either runs alone or yields after each distinct source root.
//! Both modes share the exact same prefix calls and key order.
use super::{
    Mass, Mode, Star, Work,
    stream::{Roots, Spoke},
};
use crate::storage::Snapshot;

/// Select and run a schedule without exposing any suspended state to
/// the star algebra. Mandatory posting totals are common to all routes.
pub(super) fn count<S: Snapshot + ?Sized>(
    star: &Star<'_, S>,
    mode: Mode,
    work: &mut Work,
    check: &dyn Fn(),
) -> Mass {
    work.components += 1;
    let (first, rows) = star
        .mandatory
        .iter()
        .enumerate()
        .map(|(i, s)| (i, s.total(star.graph, work)))
        .min_by_key(|(_, n)| *n)
        .expect("mandatory key");
    if rows == 0 {
        return Mass::ZERO;
    }
    let singleton = star.mandatory.len() == 1;
    if star.optional.is_empty() && singleton {
        return rows.into();
    }
    let anchor = |correct| Route::new(star, first, rows, correct);
    // Joined components need their complete mandatory scan even for
    // the exception route. Reuse the live weight at its owning root.
    let mode = if matches!(mode, Mode::Joined) && !star.optional.is_empty() {
        if !star.optional.iter().any(|s| s.can_repeat()) {
            return anchor(true).finish(work, check);
        }
        if !singleton {
            return super::intersect::joined(star, first, work, check);
        }
        Mode::Union
    } else {
        mode
    };
    if matches!(mode, Mode::Intersect | Mode::Union)
        && let Some(answer) =
            super::intersect::try_count(star, rows, matches!(mode, Mode::Union), work, check)
    {
        return answer;
    }
    if matches!(mode, Mode::Race | Mode::Intersect | Mode::Union) && !star.optional.is_empty() {
        return anchor(false).race(anchor(true), work, check);
    }
    let sparse = !star.optional.is_empty()
        && match mode {
            Mode::Direct | Mode::Race | Mode::Intersect | Mode::Union | Mode::Joined => false,
            Mode::Exceptions => true,
            Mode::Auto => {
                singleton
                    && star
                        .optional
                        .iter()
                        .filter(|s| s.can_repeat())
                        .map(|s| u128::from(s.total(star.graph, work)))
                        .sum::<u128>()
                        <= u128::from(rows)
            }
        };
    anchor(sparse).finish(work, check)
}

enum Phase {
    Base { first: usize, correct: bool },
    Correction(Option<usize>),
}

impl Phase {
    fn correction(optional: &[Spoke], start: usize) -> Self {
        Self::Correction((start..optional.len()).find(|&i| optional[i].can_repeat()))
    }
}

struct Route<'a, S: Snapshot + ?Sized> {
    star: &'a Star<'a, S>,
    phase: Phase,
    roots: Option<Roots<'a>>,
    total: Mass,
    probes: u128,
}

impl<'a, S: Snapshot + ?Sized> Route<'a, S> {
    fn new(star: &'a Star<'a, S>, first: usize, rows: u64, correct: bool) -> Self {
        let singleton = correct && star.mandatory.len() == 1;
        Self {
            star,
            phase: if singleton {
                Phase::correction(star.optional, 0)
            } else {
                Phase::Base { first, correct }
            },
            roots: None,
            total: if singleton { rows.into() } else { Mass::ZERO },
            probes: 0,
        }
    }

    /// Advance by at most one seek, one source degree, and one count
    /// per other spoke. A terminal seek also pays for its own step.
    fn advance(&mut self, work: &mut Work, check: &dyn Fn()) -> Option<Mass> {
        match self.phase {
            Phase::Base { first, correct } => {
                let source = &self.star.mandatory[first];
                let roots = self
                    .roots
                    .get_or_insert_with(|| source.roots(self.star.graph));
                if let Some((key, n)) = roots.next(work, check) {
                    self.total = self
                        .total
                        .plus(self.star.base(key, first, n, correct, work));
                } else if correct && self.total != Mass::ZERO {
                    self.roots = None;
                    self.phase = Phase::correction(self.star.optional, 0);
                } else {
                    return Some(self.total);
                }
            }
            Phase::Correction(Some(i)) => {
                let source = &self.star.optional[i];
                let roots = self
                    .roots
                    .get_or_insert_with(|| source.roots(self.star.graph));
                if let Some((key, n)) = roots.next(work, check) {
                    self.total = self.total.plus(self.star.correction(key, i, n, None, work));
                } else {
                    self.roots = None;
                    self.phase = Phase::correction(self.star.optional, i + 1);
                }
            }
            Phase::Correction(None) => {}
        }
        if matches!(self.phase, Phase::Correction(None)) {
            work.exceptions += 1;
            Some(self.total)
        } else {
            None
        }
    }

    fn finish(mut self, work: &mut Work, check: &dyn Fn()) -> Mass {
        loop {
            if let Some(answer) = self.advance(work, check) {
                return answer;
            }
        }
    }

    /// The shorter prefix can never cost more than the cheaper complete
    /// route. A single advance can overshoot that cost by at most m + 1
    /// probes for a width-m star. Both prefixes include speculative work.
    fn race(mut self, mut other: Self, work: &mut Work, check: &dyn Fn()) -> Mass {
        work.races += 1;
        loop {
            let (next, waiting) = if self.probes < other.probes {
                (&mut self, &other)
            } else {
                (&mut other, &self)
            };
            let before = work.probes();
            if let Some(answer) = next.advance(work, check) {
                work.abandoned += waiting.probes;
                return answer;
            }
            next.probes += work.probes() - before;
        }
    }
}
