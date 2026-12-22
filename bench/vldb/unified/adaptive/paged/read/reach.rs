//! Demand graph matching in deterministic breadth-first layers.
//! A matched pair always advances both endpoints. The two roles of
//! an ID are independent. Every row retains its input position.
mod cache;
mod certificate;
use super::{Archive, Entry, Span, Traffic};
use crate::{
    adaptive::{Delivery, Exchange, Expansion, Flow, Relation, Totals},
    contract::Work,
};
pub(crate) use cache::{retained, Account, Billing, Epoch, Tariff};
pub(crate) use certificate::{Claims, Propagation};
use std::{
    collections::BTreeMap,
    io::{self, Read, Seek},
};

type Frontier = BTreeMap<u64, u64>;

#[derive(Clone, Copy)]
pub(crate) struct Search {
    pub(crate) access: crate::adaptive::Access,
    pub(crate) predicate: u64,
    pub(crate) star: bool,
    pub(crate) expansion: Expansion,
    pub(crate) serial: bool,
}

#[derive(Default)]
pub(crate) struct Round {
    pub(crate) selected: Vec<[usize; 2]>,
    pub(crate) frontier: [usize; 2],
    pub(crate) positions: [u64; 2],
    pub(crate) reached: [usize; 2],
    pub(crate) inserted: [u64; 2],
    pub(crate) exhausted: [u64; 2],
    pub(crate) bytes: u64,
    pub(crate) leaves: u64,
    pub(crate) blocks: u64,
}

#[derive(Default)]
pub(crate) struct Proofs {
    pub(crate) accepted: Vec<usize>,
    pub(crate) rounds: Vec<Round>,
    pub(crate) flow: Flow,
    pub(crate) claims: Claims,
    pub(crate) transmission: Totals,
}

struct Direction {
    pending: Frontier,
    reached: Frontier,
    exhausted: u64,
}

impl Direction {
    fn new(ids: &[u64], w: &mut Work) -> Self {
        let pending: Frontier = ids
            .iter()
            .enumerate()
            .map(|(i, &id)| (id, 1u64 << i))
            .collect();
        w.buffered += 2 * ids.len() as u64;
        Self {
            reached: pending.clone(),
            pending,
            exhausted: 0,
        }
    }

    fn counts(&self, active: u64) -> [u64; 64] {
        let mut counts = [0u64; 64];
        for &entries in self.pending.values() {
            let mut lanes = entries & active;
            while lanes != 0 {
                counts[lanes.trailing_zeros() as usize] += 1;
                lanes &= lanes - 1;
            }
        }
        counts
    }

    fn pending_in(&self, entry: Entry, axis: usize, active: u64) -> u64 {
        let mut found = 0;
        if active != 0 {
            for (_, mask) in self.pending.range(entry.low[axis]..=entry.high[axis]) {
                found |= active & mask;
                if found == active {
                    break;
                }
            }
        }
        found
    }

    fn take(&mut self, selected: u64, w: &mut Work) -> Frontier {
        let mut result = Frontier::new();
        self.pending.retain(|&id, mask| {
            let active = *mask & selected;
            if active != 0 {
                result.insert(id, active);
                *mask ^= active;
                w.buffered += 1;
                w.sorted += 1;
            }
            *mask != 0
        });
        result
    }

    /// The new arrivals have nonzero length. The opposite visited
    /// set may include its seed. Publish before removing duplicates
    /// so a nonempty cycle can certify its own root.
    fn publish_meetings(&self, side: usize, out: &Frontier, certified: &mut [u64]) {
        for (id, &new) in out {
            if let Some(&old) = self.reached.get(id) {
                let (mut left, right) = if side == 0 { (new, old) } else { (old, new) };
                while left != 0 {
                    certified[left.trailing_zeros() as usize] |= right;
                    left &= left - 1;
                }
            }
        }
    }

    fn advance(&mut self, active: u64, out: Frontier, w: &mut Work) -> (u64, usize, u64) {
        let mut moved = 0;
        let mut count = 0;
        for (id, arrivals) in out {
            let seen = self.reached.entry(id).or_insert_with(|| {
                w.buffered += 1;
                0
            });
            w.sorted += 1;
            let fresh = arrivals & !*seen;
            if fresh != 0 {
                count += u64::from(fresh.count_ones());
                *seen |= fresh;
                *self.pending.entry(id).or_insert_with(|| {
                    w.buffered += 1;
                    0
                }) |= fresh;
                w.sorted += 1;
                moved |= fresh;
            }
        }
        self.exhausted |= active & !moved;
        (count, self.reached.len(), self.exhausted)
    }
}

struct Demands {
    positions: Vec<[usize; 2]>,
    certified: Vec<u64>,
    directions: [Direction; 2],
}

impl Demands {
    fn new(rows: &[[u64; 2]], star: bool, w: &mut Work) -> io::Result<Self> {
        let axes: [Vec<u64>; 2] = std::array::from_fn(|side| {
            let mut ids: Vec<_> = rows.iter().map(|r| r[side]).collect();
            w.buffered += ids.len() as u64;
            w.sorted += ids.len() as u64;
            ids.sort_unstable();
            ids.dedup();
            ids
        });
        if axes.iter().any(|ids| ids.len() > 64) {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "at most 64 roots per direction",
            ));
        }
        let mut certified = vec![0; axes[0].len()];
        let positions = rows
            .iter()
            .map(|&[s, t]| {
                let i = axes[0].binary_search(&s).unwrap();
                let j = axes[1].binary_search(&t).unwrap();
                if star && s == t {
                    certified[i] |= 1u64 << j;
                }
                [i, j]
            })
            .collect();
        w.buffered += (rows.len() + certified.len()) as u64;
        Ok(Self {
            positions,
            certified,
            directions: axes.each_ref().map(|ids| Direction::new(ids, w)),
        })
    }

    fn counts(&self, active: [u64; 2]) -> [[u64; 64]; 2] {
        std::array::from_fn(|d| self.directions[d].counts(active[d]))
    }

    /// Which still-selected lanes need the next subtree?
    fn pending(&self, entry: Entry, users: [u64; 2]) -> [u64; 2] {
        std::array::from_fn(|i| self.directions[i].pending_in(entry, 2 * i, users[i]))
    }

    fn unresolved(&self) -> impl Iterator<Item = [usize; 2]> + '_ {
        self.positions.iter().copied().filter(|&[i, j]| {
            self.directions[0].exhausted & (1u64 << i) == 0
                && (self.directions[1].exhausted | self.certified[i]) & (1u64 << j) == 0
        })
    }

    fn choose(&self, serial: bool, round: &mut Round, w: &mut Work) -> [u64; 2] {
        let mut used = [0u64; 2];
        for [i, j] in self.unresolved() {
            let a = 1u64 << i;
            let b = 1u64 << j;
            if used[0] & a == 0 && used[1] & b == 0 {
                used[0] |= a;
                used[1] |= b;
                round.selected.push([i, j]);
                w.buffered += 1;
                if serial {
                    break;
                }
            }
        }
        used
    }

    fn take(
        &mut self,
        search: Search,
        active: [u64; 2],
        round: &mut Round,
        delivery: Option<Delivery>,
        w: &mut Work,
    ) -> Layer {
        let frontier = std::array::from_fn(|side| self.directions[side].take(active[side], w));
        round.frontier = frontier.each_ref().map(Frontier::len);
        round.positions = frontier
            .each_ref()
            .map(|f| f.values().map(|m| u64::from(m.count_ones())).sum());
        Layer {
            search,
            active,
            delivery,
            frontier,
            output: Default::default(),
        }
    }

    fn commit(&mut self, active: [u64; 2], output: [Frontier; 2], round: &mut Round, w: &mut Work) {
        for (side, arrived) in output.into_iter().enumerate() {
            self.directions[1 - side].publish_meetings(side, &arrived, &mut self.certified);
            (
                round.inserted[side],
                round.reached[side],
                round.exhausted[side],
            ) = self.directions[side].advance(active[side], arrived, w);
        }
    }

    fn finish(self, w: &mut Work) -> Vec<usize> {
        let mut accepted = Vec::new();
        for (k, [i, j]) in self.positions.into_iter().enumerate() {
            if self.certified[i] & (1u64 << j) != 0 {
                accepted.push(k);
            }
        }
        w.buffered += accepted.len() as u64;
        accepted
    }
}

struct Layer {
    search: Search,
    active: [u64; 2],
    delivery: Option<Delivery>,
    frontier: [Frontier; 2],
    output: [Frontier; 2],
}

impl Layer {
    fn intersects(&self, e: Entry) -> bool {
        e.contains(1, self.search.predicate)
            && [0, 2].into_iter().enumerate().any(|(side, axis)| {
                self.frontier[side]
                    .range(e.low[axis]..=e.high[axis])
                    .next()
                    .is_some()
            })
    }

    fn visit<R: Read + Seek>(
        &mut self,
        archive: &mut Archive<R>,
        span: Span,
        t: &mut Traffic,
        transcript: &mut Proofs,
        plan: Propagation,
        held: usize,
    ) -> io::Result<()> {
        if span.rows == 0 {
            return Ok(());
        }
        if span.height == 0 {
            if let Some(plan) = self.delivery {
                let bytes = archive.image(span, t)?;
                let request = Exchange {
                    plan,
                    predicate: self.search.predicate,
                    active: self.active,
                    front: &self.frontier,
                    out: &mut self.output,
                };
                return Relation::transmit(
                    &bytes,
                    request,
                    &mut t.local,
                    &mut transcript.transmission,
                );
            }
            let leaf = archive.leaf(span, t)?;
            leaf.expand(
                self.search.predicate,
                &self.frontier,
                self.search.expansion,
                &mut t.local,
                &mut transcript.flow,
                &mut self.output,
            );
        } else if plan != Propagation::Bounds {
            self.resolve(archive, span, t, transcript, plan, held)?;
        } else {
            let children = archive.select(span, t, |entry, child| {
                self.intersects(entry).then_some(child)
            })?;
            let retained_bytes = held + children.capacity() * size_of::<Span>();
            transcript.claims.peak = transcript.claims.peak.max(retained_bytes);
            for span in children {
                self.visit(archive, span, t, transcript, plan, retained_bytes)?;
            }
        }
        Ok(())
    }
}

pub(crate) fn reach<R: Read + Seek>(
    archive: &mut Archive<R>,
    search: Search,
    pairs: &[[u64; 2]],
    t: &mut Traffic,
) -> io::Result<Proofs> {
    proved(archive, search, pairs, Propagation::Bounds, None, t)
}

pub(crate) fn proved<R: Read + Seek>(
    archive: &mut Archive<R>,
    search: Search,
    pairs: &[[u64; 2]],
    plan: Propagation,
    delivery: Option<Delivery>,
    t: &mut Traffic,
) -> io::Result<Proofs> {
    if delivery.is_some() && search.expansion != Expansion::Neighbors {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "direct transfer requires neighbor expansion",
        ));
    }
    let mut demands = Demands::new(pairs, search.star, &mut t.local)?;
    let mut result = Proofs::default();
    loop {
        let mut round = Round::default();
        let active = demands.choose(search.serial, &mut round, &mut t.local);
        if round.selected.is_empty() {
            break;
        }
        let mut layer = demands.take(search, active, &mut round, delivery, &mut t.local);
        let before = (t.directory + t.images, t.leaves, t.schedule.directory_calls);
        layer.visit(archive, archive.root, t, &mut result, plan, 0)?;
        // Include positive returns to already seen vertices before duplicate
        // elimination. Compare the resulting digest with a raw-edge replay.
        for arrivals in &layer.output {
            result.claims.arrivals += arrivals.len() as u64;
            let mut record = |x: u64| {
                result.claims.digest = (result.claims.digest ^ x)
                    .rotate_left(23)
                    .wrapping_mul(0x9e3779b97f4a7c15)
            };
            record(arrivals.len() as u64);
            for (&id, &lanes) in arrivals {
                t.local.read_bytes += 16;
                record(id);
                record(lanes);
            }
        }
        round.bytes = t.directory + t.images - before.0;
        round.leaves = t.leaves - before.1;
        round.blocks = round.leaves + t.schedule.directory_calls - before.2;
        demands.commit(active, layer.output, &mut round, &mut t.local);
        result.rounds.push(round);
        t.local.buffered += 1;
    }
    result.accepted = demands.finish(&mut t.local);
    assert_eq!(
        result.flow.entries,
        result.flow.direct + result.flow.complete + result.flow.pruned
    );
    Ok(result)
}
