//! One table per hidden cut. Across all traversal generations a term
//! has a single weight cell. Within a generation its pending mask also
//! serves as the queue membership bit. Emptying the queue retires every
//! pending bit, so another generation needs no table-wide reset.
//!
//! Two 32-bit words encode four states per source. The high plane
//! is the pending mask. A low bit without a high bit is retired. For a
//! pending bit the low plane is its layer parity. FIFO drains both
//! parities in a single pop.
use super::contacts::{Contacts, Plan};
use super::{
    Attempt, ChainMode, ChainOutcome, Charge, PathBuffer, Scope, Seed, Snapshot, TermId, Trial,
};

const NONE: u32 = u32::MAX;

struct Cell {
    id: TermId,
    weight: u64,
    generation: u32,
    low: u32,
    pending: u32,
    next: u32,
}

pub(super) struct Wave<'a> {
    cells: PathBuffer<'a, Cell>,
    slots: PathBuffer<'a, u32>,
    generation: u32,
    first: u32,
    last: u32,
    layer: Option<Layer>,
}

impl<'a> Wave<'a> {
    pub(super) fn new<S: Snapshot + ?Sized>(scope: &Scope<'a, S>) -> Self {
        Self {
            cells: scope.list(size_of::<Cell>() as u64),
            slots: scope.list(size_of::<u32>() as u64),
            generation: 0,
            first: NONE,
            last: NONE,
            layer: None,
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
                low: 0,
                pending: 0,
                next: NONE,
            })
            .ok_or(ChainOutcome::Workspace)?;
        self.slots.values[pos] = idx;
        Ok(idx)
    }

    pub(super) fn restart(&mut self, mode: ChainMode) -> Trial<()> {
        debug_assert_eq!(self.first, NONE);
        self.layer = (mode == ChainMode::Layered || mode.contacts()).then_some(Layer {
            odd: false,
            end: NONE,
        });
        self.generation = self
            .generation
            .checked_add(1)
            .ok_or(ChainOutcome::Overflow)?;
        Ok(())
    }

    fn touch(&mut self, id: TermId, meter: &mut Attempt<'_>) -> Trial<u32> {
        meter.charge(Charge::Arrival)?;
        let index = self.index(id, meter)?;
        let cell = &mut self.cells.values[index as usize];
        if cell.generation != self.generation {
            debug_assert_eq!(cell.pending, 0);
            cell.generation = self.generation;
            cell.low = 0;
        }
        Ok(index)
    }

    fn enqueue(&mut self, idx: u32) {
        self.cells.values[idx as usize].next = NONE;
        if self.first == NONE {
            self.first = idx;
        } else {
            self.cells.values[self.last as usize].next = idx;
        }
        self.last = idx;
    }

    fn receive(&mut self, idx: u32, bits: u32) {
        let cell = &mut self.cells.values[idx as usize];
        let fresh = bits & !(cell.low | cell.pending);
        if fresh == 0 {
            return;
        }
        if self.layer.as_ref().is_none_or(|b| !b.odd) {
            cell.low |= fresh;
        }
        let queued = cell.pending != 0;
        cell.pending |= fresh;
        if !queued {
            self.enqueue(idx);
        }
    }

    pub(super) fn arrive(&mut self, id: TermId, bits: u32, meter: &mut Attempt<'_>) -> Trial<()> {
        let idx = self.touch(id, meter)?;
        self.receive(idx, bits);
        Ok(())
    }

    pub(super) fn pop(&mut self) -> Option<(TermId, u32, u32)> {
        if self.first == NONE {
            return None;
        }
        let idx = self.first;
        let cell = &mut self.cells.values[idx as usize];
        self.first = cell.next;
        let mask = match &mut self.layer {
            None => cell.pending,
            Some(layer) => {
                let odd = layer.phase(idx, self.last);
                cell.pending & if odd { cell.low } else { !cell.low }
            }
        };
        debug_assert_ne!(mask, 0);
        let id = cell.id;
        cell.pending ^= mask;
        cell.low |= mask;
        if cell.pending != 0 {
            self.enqueue(idx);
        }
        Some((id, idx, mask))
    }

    /// Route a first-layer arrival using the low plane as the
    /// seed tag. A queued nonseed has only even arrivals, so this
    /// needs no second lookup or per-cell source field.
    pub(super) fn contact(
        &mut self,
        contacts: &mut Contacts,
        target: TermId,
        source: u32,
        meter: &mut Attempt<'_>,
    ) -> Trial<()> {
        let slot = self.touch(target, meter)?;
        meter.charge(Charge::SeedTest)?;
        let owner = self.cells[slot as usize].low;
        if owner == 0 {
            self.receive(slot, source);
        } else {
            let fresh = contacts.edge(source, owner, meter.mode());
            if fresh != 0 {
                self.receive(slot, fresh);
            }
        }
        Ok(())
    }

    pub(super) fn seal(&mut self, contacts: &mut Contacts, meter: &mut Attempt<'_>) -> Trial<()> {
        let provisional = meter.mode().paid();
        if provisional || meter.mode() == ChainMode::ClosedFifo {
            self.layer = None;
        }
        let plan = contacts.prepare(
            |slot, sent| {
                let cell = &mut self.cells.values[slot as usize];
                cell.low = sent;
                cell.pending
            },
            meter,
        )?;
        if plan == Plan::Identity {
            return Ok(());
        }
        for (i, slot) in contacts.slots().enumerate() {
            let cell = &mut self.cells.values[slot as usize];
            cell.low = contacts.install(i, cell.low, plan, meter)?;
        }
        if plan != Plan::Continue {
            self.expand(contacts, provisional, meter)?;
        }
        Ok(())
    }

    /// Immediately after sealing, the low plane holds exactly the
    /// initial source transmissions used by the selected continuation.
    pub(super) fn sent(&self, slot: u32) -> u32 {
        let cell = &self.cells[slot as usize];
        debug_assert_eq!(cell.generation, self.generation);
        cell.low
    }

    fn expand(
        &mut self,
        contacts: &Contacts,
        remove_seeds: bool,
        meter: &mut Attempt<'_>,
    ) -> Trial<()> {
        let mut next = self.first;
        if remove_seeds {
            self.first = NONE;
        }
        while next != NONE {
            let slot = next;
            let cell = &mut self.cells.values[slot as usize];
            next = cell.next;
            meter.charge(Charge::Alias)?;
            if cell.low != 0 {
                // A reactivated seed. Its updates are already in the
                // closure, so no second read of this seed is needed.
                debug_assert!(remove_seeds);
                cell.pending = 0;
            } else {
                cell.pending = contacts.expand(cell.pending, meter)?;
                if remove_seeds {
                    self.enqueue(slot);
                }
            }
        }
        Ok(())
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

/// The old tail marks the last vertex still in this layer. A vertex with
/// bits in both layers moves to the tail after sending its current bits.
struct Layer {
    odd: bool,
    end: u32,
}

impl Layer {
    fn phase(&mut self, index: u32, last: u32) -> bool {
        if self.end == NONE {
            self.odd = !self.odd;
            self.end = last;
        }
        if index == self.end {
            self.end = NONE;
        }
        self.odd
    }
}

#[test]
fn fixed_width_layout() {
    assert_eq!(size_of::<Cell>(), 32);
    assert!(size_of::<Contacts>() <= 272);
}
