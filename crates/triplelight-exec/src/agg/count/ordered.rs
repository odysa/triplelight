//! A unary intersection can drive either weighted variable elimination or
//! mandatory roots for independent OPTIONAL groups. An emitted prefix is
//! provisional until the reader confirms its exact length.
use crate::{
    UNBOUND,
    model::{Perm, TermId},
    storage::Snapshot,
    storage_failure,
};

pub(super) type Tail = (Perm, [TermId; 2]);
const LIMIT: usize = 8;

pub(super) struct TailJoin {
    lists: [Tail; LIMIT],
    len: usize,
}

impl TailJoin {
    pub(super) fn new(lists: impl ExactSizeIterator<Item = Option<Tail>>) -> Option<Self> {
        let len = lists.len();
        if !(1..=LIMIT).contains(&len) {
            return None;
        }
        let mut keys = [(Perm::Spo, [UNBOUND; 2]); LIMIT];
        for (dst, list) in keys.iter_mut().zip(lists) {
            *dst = list?;
        }
        Some(Self { lists: keys, len })
    }

    /// Only a refusal before the first key permits an ordinary cursor.
    /// The consumer may read further degrees from this same snapshot.
    pub(super) fn visit(
        &self,
        graph: &(impl Snapshot + ?Sized),
        counts: &[u64],
        check: &dyn Fn(),
        mut emit: impl FnMut(TermId),
    ) -> Option<u64> {
        debug_assert!(counts.is_empty() || counts.len() == self.len);
        let mut previous = UNBOUND;
        let mut delivered = 0u64;
        let mut visit = |key| {
            if key <= previous {
                storage_failure(std::io::Error::other("non-monotone tail intersection"));
            }
            previous = key;
            if delivered.is_multiple_of(1024) {
                check();
            }
            // Strictly increasing, positive IDs bound this counter.
            delivered += 1;
            emit(key);
        };
        let result = crate::bgp::planned_intersection(
            graph,
            &self.lists[..self.len],
            counts,
            check,
            Some(&mut visit),
        )
        .unwrap_or_else(|e| storage_failure(e));
        match result {
            Some(n) if n == delivered => Some(n),
            None if delivered == 0 => None,
            _ => storage_failure(std::io::Error::other("inconsistent tail intersection")),
        }
    }
}
