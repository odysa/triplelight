//! Resource scope shared by speculative path operators. In-memory
//! buffers and diagnostic files each have their own admission rules.
pub(super) mod diagnostics;

use super::{PathBuffer, Snapshot};
use crate::{Interrupt, MemoryBudget};

/// The physical operator needs only the active snapshot, a query budget
/// and an interrupt. Parsing, variable resolution and dispatch stay in Ctx.
pub(super) struct Scope<'a, S: Snapshot + ?Sized> {
    pub(super) graph: &'a S,
    pub(super) budget: Option<&'a MemoryBudget>,
    pub(super) interrupt: Option<&'a Interrupt>,
}

impl<'a, S: Snapshot + ?Sized> Scope<'a, S> {
    pub(super) fn check(&self) {
        if let Some(i) = self.interrupt {
            i.check()
        }
    }
    pub(super) fn list<T>(&self, unit: u64) -> PathBuffer<'a, T> {
        PathBuffer {
            values: Vec::new(),
            charge: self
                .budget
                .map(|b| b.try_charge(0).expect("zero bytes fit every budget")),
            unit,
        }
    }
}

/// A buffer belongs solely to this speculation. Before growth reserve both
/// allocations. Any refusal drops the entire stage, including prior output.
impl<T> PathBuffer<'_, T> {
    pub(super) fn stage_capacity(&mut self, capacity: usize) -> Option<()> {
        let old = self.values.capacity();
        if capacity <= old {
            return Some(());
        }
        let bytes = |n: usize| (n as u64).checked_mul(self.unit);
        if let Some(c) = &mut self.charge {
            c.try_resize(bytes(capacity.checked_add(old)?)?).ok()?;
        }
        self.values
            .try_reserve_exact(capacity - self.values.len())
            .ok()?;
        if let Some(c) = &mut self.charge {
            c.try_resize(bytes(self.values.capacity())?).ok()?;
        }
        Some(())
    }

    pub(super) fn stage(&mut self, make: impl FnOnce() -> T) -> Option<()> {
        self.stage_bounded(usize::MAX, make)
    }

    /// Bound the retained capacity as well as the number of rows.
    /// The query budget charges both buffers while resizing.
    pub(super) fn stage_bounded(&mut self, max: usize, make: impl FnOnce() -> T) -> Option<()> {
        if self.len() >= max {
            return None;
        }
        if self.len() == self.values.capacity() {
            self.stage_capacity(self.len().checked_mul(2)?.max(4).min(max))?;
        }
        if self.values.capacity() > max {
            return None;
        }
        self.values.push(make());
        Some(())
    }
}
