//! Up to two adaptive witnesses. A layer belongs to a subset of
//! promoted vertices. It hides every column that has reached any
//! member of the subset, plus every globally retired column.
use super::{Layer, Plan, Role, Searches, Slot, Space, Stats, TermId, UNBOUND, Visit};

pub(super) struct Witnesses {
    vertices: [TermId; 2],
    count: usize,
    limit: usize,
    layers: [Layer; 3],
}

impl Witnesses {
    fn limit(plan: Plan) -> usize {
        match plan {
            Plan::Double => 2,
            Plan::Pivot => 1,
            _ => 0,
        }
    }

    pub(super) fn charge(plan: Plan, n: usize) -> usize {
        ((1 << Self::limit(plan)) - 1) * Layer::charge(n)
    }

    pub(super) fn new(plan: Plan) -> Self {
        Self {
            vertices: [UNBOUND; 2],
            count: 0,
            limit: Self::limit(plan),
            layers: Default::default(),
        }
    }

    fn mask(&self, role: Role, walks: &Searches<'_>) -> usize {
        let mut mask = 0;
        for (i, &vertex) in self.vertices[..self.count].iter().enumerate() {
            if walks.arrived(role, vertex).is_some() {
                mask |= 1 << i
            }
        }
        mask
    }

    pub(super) fn overlay(&mut self, role: Role, walks: &Searches<'_>) -> Option<&mut Layer> {
        let index = self.mask(role, walks).checked_sub(1)?;
        self.layers.get_mut(index)
    }

    pub(super) fn retire(&mut self, k: u32, space: &Space<'_>) {
        for layer in &mut self.layers[..(1 << self.count) - 1] {
            layer.erase(k, space);
        }
    }

    /// One visit changes at most one reverse cursor, including when
    /// the verdict is a negative caused by the opposite role ending.
    /// A new promotion doubles the layer count. Existing layers and
    /// their compressed local links remain valid and untouched.
    pub(super) fn observe(
        &mut self,
        slots: &[Slot],
        visit: &Visit,
        walks: &Searches<'_>,
        stats: &mut Stats,
        space: &Space<'_>,
    ) -> Option<()> {
        if self.limit == 0 {
            return Some(());
        }
        let slot = slots[visit.k as usize];
        let reverse = self.mask(slot.cursor, walks);
        let old = 1 << self.count;
        for mask in 1..old {
            if mask & reverse != 0 {
                self.layers[mask - 1].erase(visit.k, space)
            }
        }
        if self.count == self.limit
            || !visit.deep(slot, walks)
            || reverse & self.mask(visit.row.cursor, walks) != 0
        {
            return Some(());
        }
        self.vertices[self.count] = walks.first_witness(visit.row.cursor, slot.cursor, space)?;
        self.count += 1;
        for mask in old..2 * old {
            self.layers[mask - 1].prepare(slots.len(), space)?
        }
        for (i, entry) in slots.iter().enumerate() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let bits = if walks.finished(entry.cursor) {
                usize::MAX
            } else {
                self.mask(entry.cursor, walks)
            };
            for mask in old..2 * old {
                if mask & bits != 0 {
                    self.layers[mask - 1].erase(i as u32, space)
                }
            }
        }
        stats.promotions += 1;
        Some(())
    }
}
