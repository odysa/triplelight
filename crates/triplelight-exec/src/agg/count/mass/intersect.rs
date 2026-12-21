//! The mandatory posting total already includes one copy of every
//! witness. An excess copy requires a mandatory and an optional root.
mod heads;
mod lookahead;

use super::{Mass, Mode, Star, TermId, Work, stream::Roots};
use crate::storage::Snapshot;
use heads::Heads;
use lookahead::{Lookahead, Read};

pub(super) fn workspace(width: usize) -> u64 {
    Heads::bytes(width)
}

enum Support<'a> {
    Single(usize, Roots<'a>),
    Union(Heads),
}

/// A mandatory posting supplies the complete base weight. Missing
/// and unary optional spokes cannot multiply solutions by themselves.
pub(super) fn try_count<S: Snapshot + ?Sized>(
    star: &Star<'_, S>,
    rows: u64,
    mode: Mode,
    work: &mut Work,
    check: &dyn Fn(),
) -> Option<Mass> {
    let [base] = star.mandatory else {
        return None;
    };
    let mut sources = star
        .optional
        .iter()
        .enumerate()
        .filter(|(_, s)| s.can_repeat());
    let (owner, source) = sources.next()?;
    let mut right = if sources.next().is_none() {
        Support::Single(owner, source.roots(star.graph))
    } else if mode.merges() {
        Support::Union(Heads::new(star, work, false))
    } else {
        return None;
    };
    work.intersections += 1;
    work.exceptions += 1;
    let mut left = base.roots(star.graph);
    let mut next = Lookahead::new(mode, false);
    let mut total = Mass::from(rows);
    let mut target = TermId(1);
    let mut held = false;
    let mut optional = false;
    loop {
        // Alternate even after equality. Each side is strictly ahead
        // of its own preceding result. The other side covers the gap.
        let mut degree = None;
        let hit = if optional {
            match &mut right {
                Support::Single(_, cursor) => {
                    if held
                        && let Read::Degree(n) = next.point(false, work, |work| {
                            check();
                            source.degree(star.graph, target, work)
                        })
                    {
                        degree = Some(n);
                    }
                    if degree.is_some() {
                        Some(target)
                    } else {
                        cursor.seek(target, work, check)
                    }
                }
                Support::Union(heads) => heads.seek(star, target, held, &mut next, work, check),
            }
        } else {
            left.seek(target, work, check)
        };
        let Some(key) = hit else {
            break;
        };
        if held && key == target {
            work.meetings += 1;
            let unit = !base.can_repeat();
            let delta = match &mut right {
                Support::Single(index, cursor) => {
                    let n = degree.unwrap_or_else(|| cursor.degree(key, work));
                    if unit && n > 1 {
                        next.grant(1, work);
                    }
                    star.correction(key, *index, n, unit.then_some((0, 1)), work)
                }
                Support::Union(heads) => {
                    heads.correction(star, key, unit.then_some(Mass::ONE), &mut next, work)
                }
            };
            total = total.plus(delta);
            let Some(next) = key.0.checked_add(1) else {
                break;
            };
            target = TermId(next);
            held = false;
        } else if optional
            && key.0 == u64::MAX
            && let Support::Single(index, cursor) = &mut right
        {
            // No suffix remains. The forced optional stream also ends
            // without a terminal seek, so charge this last candidate by
            // its own degree before probing the base for missing copies.
            work.last_candidates += 1;
            let degree = cursor.degree(key, work);
            total = total.plus(star.correction(key, *index, degree, None, work));
            break;
        } else {
            if held && !optional && matches!(right, Support::Single(..)) {
                // The mandatory posting skipped a known optional key.
                next.grant(1, work);
            }
            target = key;
            held = true;
        }
        optional = !optional;
    }
    Some(total)
}

/// Reuse the mandatory join weight at the same ascending key. OPTIONAL
/// heads can be shared regardless of the chosen mandatory source.
pub(super) fn joined<S: Snapshot + ?Sized>(
    star: &Star<'_, S>,
    source: super::live::Source<'_>,
    mode: Mode,
    work: &mut Work,
    check: &dyn Fn(),
) -> Mass {
    let mut heads = Heads::new(star, work, mode.defers());
    let mut next = Lookahead::new(mode, true);
    let mut pending = Some(crate::UNBOUND);
    work.intersections += 1;
    work.exceptions += 1;
    source.sum(star, work, check, |key, weight, work| {
        if pending.is_some_and(|k| k < key) {
            pending = heads.seek(star, key, true, &mut next, work, check);
        }
        if pending == Some(key) {
            work.meetings += 1;
            weight.plus(heads.correction(star, key, Some(weight), &mut next, work))
        } else {
            weight
        }
    })
}
