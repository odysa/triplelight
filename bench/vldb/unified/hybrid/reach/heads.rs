//! Freeze a compressed interval once per FIFO expansion. The cursor never
//! owns an adjacency vector. One position recovers exactly one leader.
use super::{Index, Key, Navigator, Order, Stats};
use crate::succinct::Tail;

pub(super) enum Heads {
    Empty,
    Seek([u64; 2], Key),
    Positions(Tail),
    Linked(std::ops::Range<usize>, u64),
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
        if !nav.positions || !db.has_positions(order[2]) {
            return Self::Seek(prefix, Some(0));
        }
        stats.seeks += 1;
        db.fixed(order, &prefix, &mut stats.work)
            .and_then(|ids| db.tail(order[2], ids, &mut stats.work))
            .map_or(Self::Empty, |tail| {
                if let Some((policy, _)) = nav.routing.filter(|_| db.has_positions(2)) {
                    Self::Linked(db.link_positions(tail), policy.cursor(prefix[0]))
                } else {
                    Self::Positions(tail)
                }
            })
    }

    pub(super) fn next<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        order: Order,
        budget: &mut super::Budget,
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
            Self::Positions(cursor) => core.next_position(cursor, w)?,
            Self::Linked(range, state) => {
                let pos = range.next()?;
                stats.positions += 1;
                let links = budget.links.as_mut().expect("enabled routing");
                return Some(links.resolve(nav, (order[2], pos, range.end), state, stats));
            }
        };
        stats.positions += 1;
        w.decoded += 1;
        Some(core.domain[order[2]].get(ordinal, w))
    }
}
