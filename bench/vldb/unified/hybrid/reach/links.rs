//! A partial map between the two physical position spaces. One probe
//! learns an endpoint at the current position and, optionally, its inverse.
//! Tags use the full quotient. A collision can only cause a miss.
use super::{Navigator, Stats};
use std::mem::size_of;
mod pages;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Routing {
    Local,
    Both,
    Empty,
    Delayed,
    Pinned,
    Fill,
    Fill12,
    Fill16,
    Pin,
    Replace,
}

#[derive(Debug, Default)]
pub struct LinkWork {
    pub lookups: u64,
    pub hits: u64,
    pub inverse_hits: u64,
    pub installed: u64,
    pub seeded: u64,
    pub replaced: u64,
    pub skipped: u64,
    pub refused: u64,
    pub payload_bytes: usize,
    pub capacity_bytes: usize,
}

pub(super) struct Links {
    policy: Routing,
    lanes: Vec<u32>,
    bits: [u32; 2],
    origin: [u64; 2],
    shift: u32,
    remaining: usize,
    limit: usize,
}

/// The high bit marks an installation paid for in the other direction.
/// Zero is reserved for a vacant slot. The low b bits encode an exact
/// offset. The remaining bits store the full position quotient plus one.
const INVERSE: u32 = 1 << 31;

impl Routing {
    // Reuse the u64 carried by the inverse installer. A page never
    // installs in the opposite direction. MAX cannot precede a further
    // ID in a strictly increasing list, so it marks the first call.
    pub(super) fn cursor(self, owner: u64) -> u64 {
        if self.page().is_some() {
            u64::MAX
        } else {
            owner
        }
    }
}

impl Links {
    pub(super) fn new<const J: bool>(nav: &Navigator<J>) -> Option<Self> {
        let (policy, limit) = nav.routing?;
        if !nav.positions || !nav.db.core.has_positions(2) {
            return None;
        }
        Some(Self {
            policy,
            lanes: Vec::new(),
            bits: [0; 2],
            origin: [0; 2],
            shift: 0,
            remaining: usize::from(policy == Routing::Delayed) * 1024,
            limit,
        })
    }

    fn allocate<const J: bool>(&mut self, nav: &Navigator<J>, stats: &mut Stats) -> Option<()> {
        let d = &nav.db.core.domain;
        for (i, ids) in [&d[0], &d[2]].into_iter().enumerate() {
            let last = ids.len().checked_sub(1)?;
            let base = ids.get(0, &mut stats.work);
            let high = ids.get(last, &mut stats.work);
            self.origin[i] = base;
            self.bits[i] = u64::BITS - (high - base).leading_zeros();
        }
        // A large user cap must not force a large allocation on a tiny graph.
        let pairs = self.limit / (2 * size_of::<u32>());
        let max = nav.db.core.bands.edges().checked_next_power_of_two()?;
        self.shift = pairs.min(max).checked_ilog2()?;
        let n = 1usize << self.shift;
        let slots = 2 * self.policy.page().map_or(n, |p| p.usable(n));
        if slots == 0 {
            return None;
        }
        let mut cells = Vec::new();
        cells.try_reserve_exact(slots).ok()?;
        if cells.capacity() > self.limit / size_of::<u32>() {
            return None;
        }
        cells.resize(slots, 0);
        stats.links.payload_bytes = slots * size_of::<u32>();
        stats.links.capacity_bytes = cells.capacity() * size_of::<u32>();
        self.lanes = cells;
        Some(())
    }

    fn address(&self, side: usize, pos: usize) -> Option<(usize, u32)> {
        let width = self.bits[side];
        if width >= 31 {
            return None;
        }
        let quotient = pos >> self.shift;
        if quotient >= (INVERSE >> width) as usize - 1 {
            return None;
        }
        let at = (pos << 1 | side) & (self.lanes.len() - 1);
        Some((at, (quotient as u32 + 1) << width))
    }

    fn lookup(&self, side: usize, pos: usize, cost: &mut LinkWork) -> Option<u64> {
        cost.lookups += 1;
        let (at, tag) = self.address(side, pos)?;
        let entry = self.lanes[at];
        let mask = (1 << self.bits[side]) - 1;
        if entry & !(INVERSE | mask) != tag {
            return None;
        }
        cost.hits += 1;
        cost.inverse_hits += u64::from(entry & INVERSE != 0);
        Some(self.origin[side] + u64::from(entry & mask))
    }

    fn save(&mut self, side: usize, pos: usize, id: u64, inverse: bool, cost: &mut LinkWork) {
        let Some((at, tag)) = self.address(side, pos) else {
            cost.refused += 1;
            return;
        };
        let Some(delta) = id
            .checked_sub(self.origin[side])
            .filter(|&d| d < 1 << self.bits[side])
        else {
            cost.refused += 1;
            return;
        };
        let slot = &mut self.lanes[at];
        if *slot != 0 {
            if self.policy == Routing::Pinned || (inverse && self.policy == Routing::Empty) {
                cost.skipped += 1;
                return;
            }
            cost.replaced += 1;
        }
        cost.installed += 1;
        cost.seeded += u64::from(inverse);
        *slot = tag | delta as u32 | if inverse { INVERSE } else { 0 };
    }

    pub(super) fn resolve<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        (out, pos, end): (usize, usize, usize),
        state: &mut u64,
        stats: &mut Stats,
    ) -> u64 {
        let side = out / 2;
        if self.remaining != 0 {
            self.remaining -= 1;
        } else if self.lanes.is_empty() && self.limit > 0 && self.allocate(nav, stats).is_none() {
            self.limit = 0;
        }
        let live = !self.lanes.is_empty();
        if live {
            if let Some(codec) = self.policy.page() {
                return self.page_next(codec, side, (pos, end), state, &mut stats.links, || {
                    nav.db.core.flat_link(out, pos, &mut stats.work).0
                });
            }
            if let Some(id) = self.lookup(side, pos, &mut stats.links) {
                return id;
            }
        }
        let (value, opposite) = nav.db.core.flat_link(out, pos, &mut stats.work);
        if live {
            self.save(side, pos, value, false, &mut stats.links);
            if !matches!(self.policy, Routing::Local | Routing::Pinned) {
                self.save(1 - side, opposite, *state, true, &mut stats.links);
            }
        }
        value
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn quotient_collisions_and_unrepresentable_keys_are_misses() {
        let mut links = Links {
            policy: Routing::Both,
            lanes: vec![0; 8],
            bits: [3, 0],
            origin: [u64::MAX - 7, u64::MAX],
            limit: 32,
            remaining: 0,
            shift: 2,
        };
        let mut cost = LinkWork::default();
        links.save(0, 7, u64::MAX, false, &mut cost);
        links.save(1, 7, u64::MAX, true, &mut cost);
        assert_eq!(links.lookup(0, 3, &mut cost), None);
        assert_eq!(links.lookup(0, 7, &mut cost), Some(u64::MAX));
        assert_eq!(links.lookup(1, 7, &mut cost), Some(u64::MAX));
        links.save(0, 3, u64::MAX - 7, true, &mut cost);
        assert_eq!(links.lookup(0, 7, &mut cost), None);
        assert_eq!(links.lookup(0, 3, &mut cost), Some(u64::MAX - 7));
        links.save(0, usize::MAX, 0, true, &mut cost);
        links.save(0, 3, 0, false, &mut cost);
        assert_eq!(links.lookup(0, usize::MAX, &mut cost), None);
        assert_eq!(cost.refused, 2);
        assert_eq!(cost.inverse_hits, 2);
        assert_eq!(cost.replaced, 1);
        assert_eq!(links.lookup(0, 3, &mut cost), Some(u64::MAX - 7));
    }

    use super::super::heads::Heads;
    use super::super::{Budget, Fibers, Guard, Projection, Schedule};
    use crate::contract::{Index, Triple};

    /// Traverse all lists in both orders. Compare original IDs,
    /// including ends and the gaps between predicates.
    fn sweep<const J: bool>(data: &[Triple], policy: Routing, cap: usize) -> LinkWork {
        let db = Fibers::<J>::build(data);
        let open = || {
            Navigator::prepare(&db, Projection::First, 0, 0, &mut Default::default())
                .unwrap()
                .positions()
        };
        let ctrl = open();
        let nav = open().routes(policy, cap);
        let mut plain = Stats::default();
        let mut stats = Stats::default();
        let mut a = Budget::bare(0);
        let mut b = Budget::bare(0);
        b.links = Links::new(&nav);
        for axis in [0, 2, 2, 0] {
            let order = [axis, 1, 2 - axis];
            let domain = &db.core.domain[axis];
            for slot in 0..domain.len() {
                let owner = domain.get(slot, &mut Default::default());
                for p in [7, 9, 10] {
                    let row = Some([owner, p]);
                    let mut x = Heads::open(&ctrl, order, row, &mut plain);
                    let mut y = Heads::open(&nav, order, row, &mut stats);
                    loop {
                        let expected = x.next(&ctrl, order, &mut a, &mut plain);
                        assert_eq!(y.next(&nav, order, &mut b, &mut stats), expected);
                        if expected.is_none() {
                            break;
                        }
                    }
                }
            }
        }
        assert_eq!(plain.positions, stats.positions);
        assert_eq!(plain.work.decoded, stats.work.decoded + stats.links.hits);
        assert!(stats.links.capacity_bytes <= cap);
        stats.links
    }

    fn graph() -> Vec<Triple> {
        let mut rows = Vec::new();
        for s in 0..41 {
            for p in [7, 9] {
                for o in 0..41 {
                    if (s * 23 + p * 31 + o * 7) % 41 <= 8 {
                        rows.push([s, p, o]);
                    }
                }
            }
        }
        rows
    }

    #[test]
    fn paired_slot_learns_both_original_endpoints_without_inventing_a_crossing() {
        let data = graph();
        for cap in [0, 7, 8, 31, 47, 48, 63, 64, 71, 72, 128, 512, 1 << 16] {
            for mode in [
                Routing::Local,
                Routing::Empty,
                Routing::Both,
                Routing::Delayed,
                Routing::Pinned,
                Routing::Fill,
                Routing::Fill12,
                Routing::Fill16,
                Routing::Pin,
                Routing::Replace,
            ] {
                let s = sweep::<false>(&data, mode, cap);
                sweep::<true>(&data, mode, cap);
                if cap == 1 << 16 && mode == Routing::Both {
                    assert!(s.inverse_hits > 0, "{s:?}");
                }
                if mode == Routing::Local {
                    assert_eq!(s.inverse_hits, 0);
                }
            }
        }
    }

    #[test]
    fn high_ids_and_independent_alias_roles_preserve_weighted_products() {
        let mut data = graph();
        for s in 0..5 {
            data.push([u64::MAX, 7, s]);
            data.push([s, 7, u64::MAX]);
        }
        data.sort_unstable();
        sweep::<false>(&data, Routing::Both, 128);
        let db = Fibers::<false>::build(&data);
        let endpoints = [(0, 5), (u64::MAX, 2), (0, 3), (33, 4), (42, 8), (11, 1)];
        for mode in [
            Projection::Raw,
            Projection::Gaps,
            Projection::First,
            Projection::Cover,
        ] {
            for star in [true, false] {
                let run = |config: Option<Routing>, cap| {
                    let mut nav =
                        Navigator::prepare(&db, mode, 1 << 20, 1 << 20, &mut Default::default())
                            .unwrap()
                            .positions()
                            .retire();

                    if mode != Projection::Raw {
                        nav = nav.guard(Guard::Selected);
                    }
                    if let Some(style) = config {
                        nav = nav.routes(style, 128);
                    }
                    let mut s = Stats::default();
                    let answer = nav.count(
                        [&endpoints, &endpoints],
                        7,
                        star,
                        Schedule::Meeting,
                        cap,
                        &mut s,
                    );
                    (answer, s.events, s.alias_reads, s.peak_records, s.steps)
                };
                let expected = run(None, usize::MAX);
                assert!(expected.0.is_ok());
                for cap in [0, expected.3 - 1, expected.3] {
                    for route in [
                        Routing::Both,
                        Routing::Pinned,
                        Routing::Fill,
                        Routing::Fill12,
                        Routing::Fill16,
                        Routing::Pin,
                        Routing::Replace,
                    ] {
                        assert_eq!(run(Some(route), cap), run(None, cap));
                    }
                }
            }
        }
    }
}
