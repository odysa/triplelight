//! Freeze a compressed interval once per FIFO expansion. The cursor never
//! owns an adjacency vector. One position recovers exactly one leader.
use super::{Index, Key, Navigator, Order, Stats};
use crate::succinct::Tail;

pub(super) enum Heads {
    Empty,
    Seek([u64; 2], Key),
    Positions(Tail),
}

impl Heads {
    pub(super) fn open<const J: bool>(
        nav: &Navigator<J>,
        order: Order,
        prefix: Option<[u64; 2]>,
        stats: &mut Stats,
    ) -> Self {
        let Some(prefix) = prefix else {
            return Self::Empty;
        };
        let db = &nav.db.core;
        // Factored terminals can extend the same prefix. Only the general
        // successor merges those sources in the correct order.
        if !nav.positions || db.terminals.is_some() {
            return Self::Seek(prefix, Some(0));
        }
        stats.seeks += 1;
        db.fixed(order, &prefix, &mut stats.work)
            .and_then(|ids| db.tail(order[2], ids, &mut stats.work))
            .map_or(Self::Empty, Self::Positions)
    }

    pub(super) fn next<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        order: Order,
        stats: &mut Stats,
    ) -> Key {
        let core = &nav.db.core;
        let w = &mut stats.work;
        let ordinal = match self {
            Self::Empty => return None,
            Self::Seek(prefix, lower) => {
                let lo = lower.take()?;
                stats.seeks += 1;
                let id = core.seek(order, prefix, lo, w)?[order[2]];
                *lower = id.checked_add(1);
                return Some(id);
            }
            Self::Positions(Tail::Objects(edges)) => core.objects.route(edges.next()?, w).0,
            Self::Positions(Tail::Subjects(rows)) => rows.next_subject(core, w)?,
            Self::Positions(Tail::Predicates { .. }) => unreachable!("fixed predicate"),
        };
        stats.positions += 1;
        w.decoded += 1;
        Some(core.domain[order[2]].get(ordinal, w))
    }
}
