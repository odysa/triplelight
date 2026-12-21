//! The mandatory posting total already includes one copy of every
//! witness. An excess copy requires a mandatory and an optional root.
mod heads;

use super::{Mass, Star, TermId, Work, stream::Roots};
use crate::storage::Snapshot;
use heads::Heads;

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
    combine: bool,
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
    } else if combine {
        Support::Union(Heads::new(star, work))
    } else {
        return None;
    };
    work.intersections += 1;
    work.exceptions += 1;
    let mut left = base.roots(star.graph);
    let mut total = Mass::from(rows);
    let mut target = TermId(1);
    let mut held = false;
    let mut optional = false;
    loop {
        // Alternate even after equality. Each side is strictly ahead
        // of its own preceding result. The other side covers the gap.
        let hit = if optional {
            match &mut right {
                Support::Single(_, cursor) => cursor.seek(target, work, check),
                Support::Union(heads) => heads.seek(star, target, work, check),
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
                    let n = cursor.degree(key, work);
                    star.correction(key, *index, n, unit.then_some((0, 1)), work)
                }
                Support::Union(heads) => {
                    heads.correction(star, key, unit.then_some(Mass::ONE), work)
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
            target = key;
            held = true;
        }
        optional = !optional;
    }
    Some(total)
}

/// With several mandatory postings their join weight is unavailable
/// from prefix totals. Visit every source key as in the forced routes,
/// retaining optional heads only across roots that survived the join.
pub(super) fn joined<S: Snapshot + ?Sized>(
    star: &Star<'_, S>,
    first: usize,
    work: &mut Work,
    check: &dyn Fn(),
) -> Mass {
    let mut left = star.mandatory[first].roots(star.graph);
    let mut heads = Heads::new(star, work);
    let mut pending = Some(crate::UNBOUND);
    let mut total = Mass::ZERO;
    work.joined += 1;
    work.intersections += 1;
    work.exceptions += 1;
    // Every mandatory total was resolved and positive on entry.
    work.base_probes += star.mandatory.len() as u128;
    let mut start = work.probes();
    while let Some((key, n)) = left.next(work, check) {
        let weight = star.weight(key, Some((first, n)), work);
        if weight == Mass::ZERO {
            continue;
        }
        work.base_probes += work.probes() - start;
        work.live += 1;
        total = total.plus(weight);
        if pending.is_some_and(|k| k < key) {
            pending = heads.seek(star, key, work, check);
        }
        if pending == Some(key) {
            work.meetings += 1;
            total = total.plus(heads.correction(star, key, Some(weight), work));
        }
        start = work.probes();
    }
    work.base_probes += work.probes() - start;
    total
}
