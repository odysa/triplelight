//! One table per hidden cut. Across all traversal generations a term
//! has a single weight cell. Within a generation its pending mask also
//! serves as the queue membership bit. Emptying the queue retires every
//! pending bit, so another generation needs no table-wide reset.
use super::{Attempt, ChainOutcome, Charge, PathBuffer, Scope, Seed, Snapshot, TermId, Trial};

const NONE: u32 = u32::MAX;

struct Cell {
    id: TermId,
    weight: u64,
    generation: u32,
    reached: u32,
    pending: u32,
    next: u32,
}

pub(super) struct Wave<'a> {
    cells: PathBuffer<'a, Cell>,
    slots: PathBuffer<'a, u32>,
    generation: u32,
    first: u32,
    last: u32,
}

impl<'a> Wave<'a> {
    pub(super) fn new<S: Snapshot + ?Sized>(scope: &Scope<'a, S>) -> Self {
        Self {
            cells: scope.list(size_of::<Cell>() as u64),
            slots: scope.list(size_of::<u32>() as u64),
            generation: 0,
            first: NONE,
            last: NONE,
        }
    }

    fn position(&self, id: TermId, meter: &mut Attempt<'_>) -> Trial<usize> {
        let n = self.slots.len();
        let mixed = id.0.wrapping_mul(0x9e37_79b9_7f4a_7c15);
        let mut i = ((mixed as u128 * n as u128) >> 64) as usize;
        loop {
            meter.charge(Charge::Probe)?;
            let slot = self.slots[i];
            if slot == NONE || self.cells[slot as usize].id == id {
                return Ok(i);
            }
            i = (i + 1) & (n - 1);
        }
    }

    fn grow(&mut self, meter: &mut Attempt<'_>) -> Trial<()> {
        let size = self
            .slots
            .len()
            .checked_mul(2)
            .ok_or(ChainOutcome::Overflow)?
            .max(8);
        self.slots
            .stage_capacity(size)
            .ok_or(ChainOutcome::Workspace)?;
        self.slots.values.clear();
        while self.slots.len() < size {
            meter.charge(Charge::Initialize)?;
            let end = (self.slots.len() + 64).min(size);
            self.slots.values.resize(end, NONE);
        }
        for (i, cell) in self.cells.iter().enumerate() {
            let pos = self.position(cell.id, meter)?;
            self.slots.values[pos] = i as u32;
        }
        Ok(())
    }

    fn index(&mut self, id: TermId, meter: &mut Attempt<'_>) -> Trial<u32> {
        if self.slots.is_empty() {
            self.grow(meter)?
        }
        let mut pos = self.position(id, meter)?;
        if self.slots[pos] != NONE {
            return Ok(self.slots[pos]);
        }
        if self.cells.len() >= NONE as usize {
            return Err(ChainOutcome::Overflow);
        }
        if self.cells.len() == self.slots.len() / 2 {
            self.grow(meter)?;
            pos = self.position(id, meter)?;
        }
        let idx = self.cells.len() as u32;
        self.cells
            .stage(|| Cell {
                id,
                weight: 0,
                generation: 0,
                reached: 0,
                pending: 0,
                next: NONE,
            })
            .ok_or(ChainOutcome::Workspace)?;
        self.slots.values[pos] = idx;
        Ok(idx)
    }

    pub(super) fn restart(&mut self) -> Trial<()> {
        debug_assert_eq!(self.first, NONE);
        self.generation = self
            .generation
            .checked_add(1)
            .ok_or(ChainOutcome::Overflow)?;
        Ok(())
    }

    pub(super) fn arrive(&mut self, id: TermId, bits: u32, meter: &mut Attempt<'_>) -> Trial<()> {
        meter.charge(Charge::Arrival)?;
        let index = self.index(id, meter)?;
        let cell = &mut self.cells.values[index as usize];
        if cell.generation != self.generation {
            debug_assert_eq!(cell.pending, 0);
            cell.generation = self.generation;
            cell.reached = 0;
        }
        let fresh = bits & !cell.reached;
        if fresh == 0 {
            return Ok(());
        }
        cell.reached |= fresh;
        let queued = cell.pending != 0;
        cell.pending |= fresh;
        if !queued {
            cell.next = NONE;
            if self.first == NONE {
                self.first = index;
            } else {
                self.cells.values[self.last as usize].next = index;
            }
            self.last = index;
        }
        Ok(())
    }

    pub(super) fn pop(&mut self) -> Option<(TermId, u32, u32)> {
        if self.first == NONE {
            return None;
        }
        let idx = self.first;
        let cell = &mut self.cells.values[idx as usize];
        self.first = cell.next;
        Some((cell.id, idx, std::mem::take(&mut cell.pending)))
    }

    pub(super) fn add(
        &mut self,
        id: TermId,
        slot: Option<u32>,
        weight: u64,
        meter: &mut Attempt<'_>,
    ) -> Trial<()> {
        let idx = match slot {
            Some(i) => i,
            None => self.index(id, meter)?,
        };
        let cell = &mut self.cells.values[idx as usize];
        debug_assert_eq!(cell.id, id);
        cell.weight = cell
            .weight
            .checked_add(weight)
            .ok_or(ChainOutcome::Overflow)?;
        Ok(())
    }

    pub(super) fn transfer<S: Snapshot + ?Sized>(
        self,
        scope: &Scope<'a, S>,
        input: &mut PathBuffer<'a, Seed>,
        meter: &mut Attempt<'_>,
    ) -> Trial<()> {
        // Neither the old hash table nor the consumed prefix can be
        // observed again. Release them before requesting a larger cut.
        drop(self.slots);
        if input.values.capacity() < self.cells.len() {
            *input = scope.list(size_of::<Seed>() as u64);
        } else {
            input.values.clear();
        }
        input
            .stage_capacity(self.cells.len())
            .ok_or(ChainOutcome::Workspace)?;
        for c in self.cells.iter() {
            meter.charge(Charge::Transfer)?;
            debug_assert!(c.weight > 0);
            input.values.push(Seed(c.id, c.weight));
        }
        Ok(())
    }
}
