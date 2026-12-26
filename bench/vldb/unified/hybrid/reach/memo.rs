//! Learn role facts only on actual deliveries and resumes. A miss
//! certifies nothing. The original lookup remains the fallback.
use super::{Key, Navigator, Stats, Work};
use std::{mem::size_of, ops::Range};

/// All policies preserve literal Stream events and budget decisions.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Learning {
    Roles,
    Reciprocal,
    Singletons,
}

#[derive(Default, Debug)]
pub struct Learned {
    pub activated: bool,
    pub declined: bool,
    pub bytes: usize,
    pub probes: u64,
    pub hits: u64,
    pub deliveries: u64,
    pub span_hits: u64,
    pub writes: u64,
    pub unique: u64,
    pub headers: u64,
    pub header_bytes: u64,
}

// A cell covers two independent roles of one RDF ID. The high bit
// certifies absence of aliases, never absence of incident arcs.
const EMPTY: u8 = 128;
const UNKNOWN: u8 = 0;
const DEAD: u8 = 1;
const LEADER: u8 = 2;
type Cell = [u8; 2];

fn encode(id: u64, key: Key) -> u8 {
    match key {
        None => DEAD,
        Some(owner) => id
            .checked_sub(owner)
            .filter(|&d| d < u64::from(EMPTY - LEADER))
            .map_or(UNKNOWN, |d| LEADER + d as u8),
    }
}

fn decode(id: u64, lane: u8) -> Option<Key> {
    match lane & !EMPTY {
        UNKNOWN => None,
        DEAD => Some(None),
        code => Some(Some(id - u64::from(code - LEADER))),
    }
}

pub(super) struct Memo {
    policy: Learning,
    remaining: usize,
    cap: usize,
    base: u64,
    cells: Vec<Cell>,
}

impl Memo {
    pub(super) fn new<const J: bool>(nav: &Navigator<J>) -> Option<Self> {
        let (policy, cap) = nav.learning?;
        let domain = &nav.db.core.domain;
        Some(Self {
            policy,
            cap,
            base: 0,
            cells: Vec::new(),
            remaining: domain[0].len().saturating_add(domain[2].len()),
        })
    }

    // Try once after a full domain's worth of actual head deliveries.
    // Width arithmetic includes both endpoints even at the top of u64.
    fn activate<const J: bool>(&mut self, nav: &Navigator<J>, work: &mut Work) -> Option<()> {
        let d = &nav.db.core.domain;
        let mut low = u64::MAX;
        let mut high = 0;
        for a in [&d[0], &d[2]] {
            let last = a.len().checked_sub(1)?;
            low = low.min(a.get(0, work));
            high = high.max(a.get(last, work));
        }
        let width = usize::try_from(high.checked_sub(low)?)
            .ok()?
            .checked_add(1)?;
        let limit = self.cap / size_of::<Cell>();
        if width > limit {
            return None;
        }
        let mut cells = Vec::new();
        cells.try_reserve_exact(width).ok()?;
        if cells.capacity() > limit {
            return None;
        }
        cells.resize(width, [UNKNOWN; 2]);
        self.base = low;
        self.cells = cells;
        Some(())
    }

    fn at(&mut self, id: u64) -> Option<&mut Cell> {
        let i = usize::try_from(id.checked_sub(self.base)?).ok()?;
        self.cells.get_mut(i)
    }

    pub(super) fn resolve<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        axis: usize,
        id: u64,
        head: u64,
        stats: &mut Stats,
    ) -> (Key, bool) {
        if id == head {
            stats.learned.deliveries += 1;
            if self.remaining > 0 {
                self.remaining -= 1;
            } else if !stats.learned.activated && !stats.learned.declined {
                if self.activate(nav, &mut stats.work).is_some() {
                    stats.learned.activated = true;
                    stats.learned.bytes = self.cells.capacity() * size_of::<Cell>();
                } else {
                    stats.learned.declined = true;
                }
            }
        }
        let policy = self.policy;
        let Some(pair) = self.at(id) else {
            return (nav.continuation(axis, id, head, &mut stats.work), false);
        };
        let lane = axis / 2;
        if policy != Learning::Roles && id == head {
            // The terminal leader came from an actual posting, proving it
            // is active in the reached role. Never infer this for aliases.
            pair[1 - lane] = (pair[1 - lane] & EMPTY) | LEADER;
            stats.work.read_bytes += 1;
            stats.learned.writes += 1;
        }
        let code = pair[lane];
        stats.work.read_bytes += 1;
        stats.learned.probes += 1;
        let key = if let Some(found) = decode(id, code) {
            stats.learned.hits += 1;
            found
        } else {
            let found = nav.continuation(axis, id, head, &mut stats.work);
            pair[lane] = (code & EMPTY) | encode(id, found);
            stats.learned.writes += 1;
            found
        };
        let unique = policy == Learning::Singletons && key == Some(id) && code & EMPTY != 0;
        (key, unique)
    }

    pub(super) fn span<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        axis: usize,
        head: u64,
        stats: &mut Stats,
    ) -> Range<usize> {
        let directory = nav.db.directory(axis).unwrap();
        if self.policy != Learning::Roles {
            if let Some(pair) = self.at(head) {
                let lane = &mut pair[axis / 2];
                stats.work.read_bytes += 1;
                if *lane & EMPTY != 0 {
                    stats.learned.span_hits += 1;
                    return 0..0;
                }
                let span = directory.span(head, 0, None, &mut stats.work);
                if span.is_empty() {
                    *lane |= EMPTY;
                    stats.learned.writes += 1;
                }
                return span;
            }
        }
        directory.span(head, 0, None, &mut stats.work)
    }
}

#[cfg(test)]
mod tests;
