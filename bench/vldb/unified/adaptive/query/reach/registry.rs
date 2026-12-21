//! Query-local identifiers shared by the axes of already resident
//! strips. Move their matrices into the query. No edge list is built.
mod admit;
use super::{insert, Expansion, Flow, Frontier, Matrix, Relation, Work};
use std::{collections::HashMap, io, ops::Range};

const END: u32 = u32::MAX;

#[derive(Clone, Copy, PartialEq, Eq)]
pub(crate) enum Access {
    Local,
    Handles,
    Links,
    Paid(u16),
}

pub(crate) enum Stored {
    Local(Relation),
    Moved(Range<usize>),
    Waiting(usize),
}

#[derive(Default, Debug)]
pub(crate) struct Residency {
    pub(crate) vertices: u64,
    pub(crate) slots: u64,
    pub(crate) links: u64,
    pub(crate) groups: u64,
    pub(crate) retained: u64,
    pub(crate) lookups: u64,
    pub(crate) probes: u64,
    pub(crate) hits: u64,
    pub(crate) ranks: u64,
    pub(crate) emitted: u64,
    pub(crate) considered: u64,
    pub(crate) floor: u64,
    pub(crate) setup: u64,
    pub(crate) allowance: u64,
}

fn handle(value: usize) -> io::Result<u32> {
    if value >= END as usize {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "too many query-local handles",
        ));
    }
    Ok(value as u32)
}

#[derive(Default)]
struct Terms {
    index: HashMap<u64, (u32, u8)>,
    ids: Vec<u64>,
    front: Vec<[u64; 2]>,
    accumulated: Vec<[u64; 2]>,
    dirty: Vec<u32>,
    active: [Vec<u32>; 2],
}

impl Terms {
    fn intern(
        &mut self,
        id: u64,
        side: usize,
        w: &mut Work,
        stats: &mut Residency,
    ) -> io::Result<u32> {
        let slot = self.index.entry(id);
        if let std::collections::hash_map::Entry::Occupied(mut found) = slot {
            found.get_mut().1 |= 1 << side;
            return Ok(found.get().0);
        }
        let k = handle(self.ids.len())?;
        slot.or_insert((k, 1 << side));
        self.ids.push(id);
        stats.vertices += 1;
        self.front.push([0, 0]);
        self.accumulated.push([0, 0]);
        w.buffered += 4;
        Ok(k)
    }

    fn start(&mut self, front: &[Frontier; 2], w: &mut Work, stats: &mut Residency) {
        for (side, terms) in front.iter().enumerate() {
            for (id, &mask) in terms {
                stats.lookups += 1;
                if let Some(&(k, roles)) = self.index.get(id) {
                    if roles & (1 << side) == 0 {
                        continue;
                    }
                    self.front[k as usize][side] = mask;
                    self.active[side].push(k);
                    w.buffered += 1;
                }
            }
        }
    }

    fn take(&mut self, side: usize) -> Option<(u32, u64)> {
        let k = self.active[side].pop()?;
        let mask = std::mem::take(&mut self.front[k as usize][side]);
        Some((k, mask))
    }

    fn source(&self, slot: u32, side: usize) -> u64 {
        self.front[slot as usize][side]
    }

    fn send(&mut self, k: u32, side: usize, mask: u64, w: &mut Work) {
        if mask == 0 {
            return;
        }
        let cell = &mut self.accumulated[k as usize];
        if *cell == [0, 0] {
            self.dirty.push(k);
            w.buffered += 1;
        }
        cell[side] |= mask;
    }

    fn finish(&mut self, out: &mut [Frontier; 2], w: &mut Work, stats: &mut Residency) {
        for k in self.dirty.drain(..) {
            let cell = std::mem::take(&mut self.accumulated[k as usize]);
            let id = self.ids[k as usize];
            for (side, mask) in cell.into_iter().enumerate() {
                if mask != 0 {
                    stats.emitted += 1;
                    insert(&mut out[side], id, mask, w);
                }
            }
        }
        for (side, active) in self.active.iter_mut().enumerate() {
            for k in active.drain(..) {
                self.front[k as usize][side] = 0;
            }
        }
    }
}

struct Group {
    axes: [Range<usize>; 2],
    grid: Matrix,
}

struct Batch<'a> {
    slots: &'a [u32],
    terms: &'a mut Terms,
    w: &'a mut Work,
    stats: &'a mut Residency,
}

impl Group {
    fn probe(&self, side: usize, slot: usize, mask: u64, b: &mut Batch<'_>) {
        let other = &self.axes[1 - side];
        let rank = slot - self.axes[side].start;
        let mut iter = self.grid.stripe(side, rank, 0..other.len(), b.w);
        while let Some(j) = iter.next(b.w) {
            b.stats.ranks += 1;
            b.w.read_bytes += 4;
            b.terms.send(b.slots[other.start + j], side, mask, b.w);
        }
    }

    fn scan(&self, b: &mut Batch<'_>, flow: &mut Flow, mode: Expansion) {
        if let (Expansion::Exact, Matrix::Bands(bands)) = (mode, &self.grid) {
            let masks: [Vec<_>; 2] = std::array::from_fn(|side| {
                self.axes[side]
                    .clone()
                    .map(|slot| {
                        let mask = b.terms.source(b.slots[slot], side);
                        b.stats.probes += 1;
                        b.stats.hits += u64::from(mask != 0);
                        b.w.read_bytes += 4;
                        mask
                    })
                    .collect()
            });
            b.w.buffered += (masks[0].len() + masks[1].len()) as u64;
            if masks.iter().flatten().all(|&m| m == 0) {
                return;
            }
            let mut x = vec![0; masks[1].len()];
            let mut y = vec![0; masks[0].len()];
            b.w.buffered += (x.len() + y.len()) as u64;
            bands.transfer([&masks[0], &masks[1]], [&mut x, &mut y], mode, b.w, flow);
            for (side, values) in [x, y].into_iter().enumerate() {
                for (slot, mask) in self.axes[1 - side].clone().zip(values) {
                    if mask != 0 {
                        b.w.read_bytes += 4;
                        b.terms.send(b.slots[slot], side, mask, b.w);
                    }
                }
            }
            return;
        }
        for side in 0..2 {
            for slot in self.axes[side].clone() {
                let mask = b.terms.source(b.slots[slot], side);
                b.w.read_bytes += 4;
                b.stats.probes += 1;
                if mask != 0 {
                    b.stats.hits += 1;
                    self.probe(side, slot, mask, b);
                }
            }
        }
    }
}

#[derive(Default)]
struct Incidence {
    heads: Vec<[u32; 2]>,
    links: Vec<[u32; 2]>,
}

impl Incidence {
    /// Slot order is group, axis, rank. Subtracting the axis
    /// start from the link's own position recovers the local rank.
    fn add(&mut self, group: u32, side: usize, id: u32, w: &mut Work) -> io::Result<()> {
        if id as usize == self.heads.len() {
            self.heads.push([END; 2]);
            w.buffered += 1;
        }
        let head = &mut self.heads[id as usize][side];
        let k = handle(self.links.len())?;
        self.links.push([group, *head]);
        *head = k;
        w.buffered += 1;
        Ok(())
    }

    fn apply(&self, groups: &[Group], b: &mut Batch<'_>) {
        for side in 0..2 {
            while let Some((id, mask)) = b.terms.take(side) {
                let mut slot = self.heads[id as usize][side];
                b.w.read_bytes += 4;
                while slot != END {
                    let [group, next] = self.links[slot as usize];
                    b.w.read_bytes += 8;
                    b.stats.probes += 1;
                    b.stats.hits += 1;
                    groups[group as usize].probe(side, slot as usize, mask, b);
                    slot = next;
                }
            }
        }
    }
}

impl Relation {
    fn registration_cost(&self) -> u64 {
        8 * self.parts.len() as u64
    }

    fn into_predicate(self, predicate: u64, w: &mut Work) -> impl Iterator<Item = super::Part> {
        w.read_bytes += self.registration_cost();
        self.parts
            .into_iter()
            .filter(move |part| part.predicate == predicate)
    }
}

pub(crate) struct Registry {
    mode: Access,
    predicate: u64,
    expansion: Expansion,
    terms: Terms,
    incidence: Incidence,
    slots: Vec<u32>,
    groups: Vec<Group>,
    pending: Vec<Option<Relation>>,
    stats: Residency,
}

impl Registry {
    pub(crate) fn new(predicate: u64, expansion: Expansion, mode: Access) -> Self {
        Self {
            mode,
            predicate,
            expansion,
            terms: Terms::default(),
            incidence: Incidence::default(),
            slots: vec![],
            groups: vec![],
            pending: vec![],
            stats: Residency::default(),
        }
    }

    pub(crate) fn store(&mut self, leaf: Relation, w: &mut Work) -> io::Result<Stored> {
        if self.mode == Access::Local {
            return Ok(Stored::Local(leaf));
        }
        if matches!(self.mode, Access::Paid(_)) {
            let k = self.pending.len();
            self.pending.push(Some(leaf));
            w.buffered += 1;
            return Ok(Stored::Waiting(k));
        }
        self.register(leaf, w)
    }

    fn register(&mut self, leaf: Relation, w: &mut Work) -> io::Result<Stored> {
        let start = self.groups.len();
        for part in leaf.into_predicate(self.predicate, w) {
            let group = handle(self.groups.len())?;
            let mut axes = [0..0, 0..0];
            for (side, axis) in part.axes.both().iter().enumerate() {
                let base = self.slots.len();
                for id in axis.sweep(w) {
                    let key = self.terms.intern(id, side, w, &mut self.stats)?;
                    if matches!(self.mode, Access::Links | Access::Paid(_)) {
                        self.incidence.add(group, side, key, w)?;
                        self.stats.links += 1;
                    }
                    self.slots.push(key);
                    w.buffered += 1;
                }
                axes[side] = base..self.slots.len();
            }
            self.stats.retained += part.count as u64;
            self.groups.push(Group {
                axes,
                grid: part.grid,
            });
            w.buffered += 1;
        }
        Ok(Stored::Moved(start..self.groups.len()))
    }

    /// Restricted to a completed layer cover. The iterator must
    /// include every resident strip containing an active endpoint.
    /// Link traversal then reaches exactly the same incident ranks.
    pub(crate) fn expand<'a>(
        &mut self,
        leaves: impl Iterator<Item = &'a Stored>,
        front: &[Frontier; 2],
        w: &mut Work,
        flow: &mut Flow,
        out: &mut [Frontier; 2],
    ) -> io::Result<u64> {
        let mut leaves = leaves;
        let mut n = if matches!(self.mode, Access::Paid(_)) {
            self.decide(leaves.by_ref(), front, w, out)?
        } else {
            0
        };
        if self.mode != Access::Local {
            self.terms.start(front, w, &mut self.stats);
        }
        let mut b = Batch {
            slots: &self.slots,
            terms: &mut self.terms,
            w,
            stats: &mut self.stats,
        };
        for leaf in leaves {
            n += 1;
            match leaf {
                Stored::Local(part) => {
                    part.expand(self.predicate, front, self.expansion, b.w, flow, out)
                }
                Stored::Moved(range) if self.mode == Access::Handles => {
                    for view in &self.groups[range.clone()] {
                        view.scan(&mut b, flow, self.expansion);
                    }
                }
                Stored::Moved(_) => {}
                Stored::Waiting(_) => unreachable!(),
            }
        }
        if matches!(self.mode, Access::Links | Access::Paid(_)) {
            self.incidence.apply(&self.groups, &mut b);
        }
        b.terms.finish(out, b.w, b.stats);
        Ok(n)
    }

    pub(crate) fn receipt(mut self) -> Residency {
        self.stats.slots = self.slots.len() as u64;
        self.stats.groups = self.groups.len() as u64;
        self.stats
    }
}
