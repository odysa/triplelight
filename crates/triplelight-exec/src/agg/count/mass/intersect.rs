//! The mandatory posting total already includes one copy of every
//! witness. An excess copy requires membership in both root streams.
use super::{Mass, Star, TermId, Work};
use crate::storage::Snapshot;

/// Exactly one mandatory posting and one possibly repeating OPTIONAL
/// posting. A missing or unary spoke cannot multiply a solution by itself.
pub(super) fn try_count<S: Snapshot + ?Sized>(
    star: &Star<'_, S>,
    rows: u64,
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
    if sources.next().is_some() {
        return None;
    }
    work.intersections += 1;
    work.exceptions += 1;
    let mut left = base.roots(star.graph);
    let mut right = source.roots(star.graph);
    let mut total = Mass::from(rows);
    let mut target = TermId(1);
    let mut held = false;
    let mut optional = false;
    loop {
        // Alternate even after equality. Each cursor is strictly ahead
        // of its own preceding result. The other stream covers the gap.
        let cursor = if optional { &mut right } else { &mut left };
        let Some(key) = cursor.seek(target, work, check) else {
            break;
        };
        if held && key == target {
            work.meetings += 1;
            let degree = right.degree(key, work);
            let known = (!base.can_repeat()).then_some((0, 1));
            total = total.plus(star.correction(key, owner, degree, known, work));
            let Some(next) = key.0.checked_add(1) else {
                break;
            };
            target = TermId(next);
            held = false;
        } else if optional && key.0 == u64::MAX {
            // No suffix remains. The forced optional stream also ends
            // without a terminal seek, so charge this last candidate by
            // its own degree before probing the base for missing copies.
            work.last_candidates += 1;
            let degree = right.degree(key, work);
            total = total.plus(star.correction(key, owner, degree, None, work));
            break;
        } else {
            target = key;
            held = true;
        }
        optional = !optional;
    }
    Some(total)
}
