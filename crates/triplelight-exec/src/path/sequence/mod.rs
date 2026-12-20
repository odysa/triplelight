//! Sequence operators retain private link witnesses until projection.
//! Both execute against a single active snapshot and return no rows
//! to the evaluator until every speculative allocation has succeeded.
mod closed;
mod diagnostics;
mod open;

use super::{PathBuffer, Snapshot};
use crate::{Interrupt, MemoryBudget};

/// The physical operator needs only the active snapshot, a query budget
/// and an interrupt. Parsing, variable resolution and dispatch stay in Ctx.
struct Scope<'a, S: Snapshot + ?Sized> {
    graph: &'a S,
    budget: Option<&'a MemoryBudget>,
    interrupt: Option<&'a Interrupt>,
}

impl<'a, S: Snapshot + ?Sized> Scope<'a, S> {
    fn check(&self) {
        if let Some(i) = self.interrupt {
            i.check()
        }
    }
    fn list<T>(&self, unit: u64) -> PathBuffer<'a, T> {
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
    pub(in crate::path) fn stage_capacity(&mut self, capacity: usize) -> Option<()> {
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

    pub(in crate::path) fn stage(&mut self, make: impl FnOnce() -> T) -> Option<()> {
        if self.values.len() == self.values.capacity() {
            self.stage_capacity(self.values.len().checked_mul(2)?.max(4))?;
        }
        self.values.push(make());
        Some(())
    }
}
