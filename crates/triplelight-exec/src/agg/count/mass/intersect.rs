//! The mandatory posting total already includes one copy of every
//! witness. An excess copy requires a mandatory and an optional root.
mod heads;
mod lookahead;

use super::{Mass, Mode, Star, TermId, Work, stream::Roots};
use crate::storage::Snapshot;
use heads::Heads;
use lookahead::Lookahead;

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
        Support::Union(Heads::new(star, work))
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
                    if held {
                        degree = next.point(false, work, |work| {
                            check();
                            source.degree(star.graph, target, work)
                        });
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

/// With several mandatory postings their join weight is unavailable
/// from prefix totals. Consume ordered live keys from either a unary
/// intersection or the ordinary source scan, retaining OPTIONAL heads.
pub(super) fn joined<S: Snapshot + ?Sized>(
    star: &Star<'_, S>,
    first: usize,
    mode: Mode,
    counts: &[u64],
    work: &mut Work,
    check: &dyn Fn(),
) -> Mass {
    let mut heads = Heads::new(star, work);
    let mut next = Lookahead::new(mode, true);
    let mut pending = Some(crate::UNBOUND);
    let mut total = Mass::ZERO;
    work.joined += 1;
    work.intersections += 1;
    work.exceptions += 1;
    // Every mandatory total was resolved and positive on entry.
    work.base_probes += star.mandatory.len() as u128;
    let mut add = |key, weight, work: &mut Work| {
        work.live += 1;
        total = total.plus(weight);
        if pending.is_some_and(|k| k < key) {
            pending = heads.seek(star, key, true, &mut next, work, check);
        }
        if pending == Some(key) {
            work.meetings += 1;
            total = total.plus(heads.correction(star, key, Some(weight), &mut next, work));
        }
    };
    if mode.packed()
        && let Some(keys) =
            super::super::ordered::TailJoin::new(star.mandatory.iter().map(super::Spoke::unary))
    {
        work.root_requests += 1;
        work.root_lists += counts.len();
        // Every fixed-prefix tail is a set. Matching all mandatory
        // restrictions, including duplicates, gives weight exactly one.
        if let Some(n) = keys.visit(star.graph, counts, check, |key| add(key, Mass::ONE, work)) {
            work.root_keys += u128::from(n);
            return total;
        }
        work.root_declines += 1;
    }
    let mut left = star.mandatory[first].roots(star.graph);
    let mut start = work.probes();
    while let Some((key, n)) = left.next(work, check) {
        let weight = star.weight(key, Some((first, n)), work);
        if weight == Mass::ZERO {
            continue;
        }
        work.base_probes += work.probes() - start;
        add(key, weight, work);
        start = work.probes();
    }
    work.base_probes += work.probes() - start;
    total
}
