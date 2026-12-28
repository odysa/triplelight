//! Successor search over one permutation of an immutable base and its
//! frozen edits. Default and stored named graphs share the search rule.
//! The caller supplies sorted sets. Insertions are absent from the base
//! and deletions are present in the base.
use super::{range, untouched};
use crate::model::{Perm, TermId};
use crate::storage::{Snapshot, StorageError};

#[cfg(test)]
mod tests;

pub(super) fn merged_seek(
    base: &dyn Snapshot,
    adds: &[[TermId; 3]],
    dels: &[[TermId; 3]],
    perm: Perm,
    prefix: &[TermId],
    target: TermId,
) -> Result<Option<TermId>, StorageError> {
    let k = prefix.len();
    if k >= 3 {
        return Ok(None);
    }
    // A range the changes don't touch: the base's seek, without a count per candidate value.
    if untouched(adds, dels, prefix) {
        return base.seek(perm, prefix, target);
    }
    static BOUNDED: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    if *BOUNDED.get_or_init(|| matches!(std::env::var("TL_WAL_SEEK").as_deref(), Ok("bounded"))) {
        return bounded_seek(base, adds, dels, perm, prefix, target);
    }
    // Smallest base value >= target that still has a visible triple under prefix + [value].
    let mut t = target;
    let from_base = loop {
        let Some(v) = base.seek(perm, prefix, t)? else {
            break None;
        };
        let mut p = prefix.to_vec();
        p.push(v);
        if base.count(perm, &p)? > range(dels, &p).len() as u64 {
            break Some(v);
        }
        if v.0 == u64::MAX {
            break None;
        }
        t = TermId(v.0 + 1);
    };
    let adds = range(adds, prefix);
    let from_adds = adds[adds.partition_point(|r| r[k] < target)..]
        .first()
        .map(|r| r[k]);
    Ok(match (from_base, from_adds) {
        (Some(a), Some(b)) => Some(a.min(b)),
        (a, b) => a.or(b),
    })
}

/// Seek under an edited prefix. A visible insertion bounds the search even
/// when all base witnesses of that same component have been deleted.
/// Propagate every read error, including the initial seek. No further
/// reads are issued once the current candidate reaches the insertion.
fn bounded_seek(
    base: &dyn Snapshot,
    adds: &[[TermId; 3]],
    dels: &[[TermId; 3]],
    perm: Perm,
    prefix: &[TermId],
    target: TermId,
) -> Result<Option<TermId>, StorageError> {
    let k = prefix.len();
    debug_assert!(k < 3);
    let adds = range(adds, prefix);
    let added = adds
        .get(adds.partition_point(|r| r[k] < target))
        .map(|r| r[k]);
    let mut key = [TermId(0); 3];
    key[..k].copy_from_slice(prefix);
    let mut t = target;
    while let Some(v) = base.seek(perm, prefix, t)? {
        if added.is_some_and(|a| a <= v) {
            break;
        }
        key[k] = v;
        let group = &key[..=k];
        // The seek witnesses at least one triple. At full depth a
        // deletion removes that unique triple. Only a partial prefix
        // with deletions can require a count to resolve visibility.
        let deleted = range(dels, group).len() as u64;
        if deleted == 0 || (k < 2 && base.count(perm, group)? > deleted) {
            return Ok(Some(v));
        }
        let Some(next) = v.0.checked_add(1) else {
            break;
        };
        t = TermId(next);
    }
    Ok(added)
}
