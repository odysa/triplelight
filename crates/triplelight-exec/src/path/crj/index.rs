//! Append-only directories with dense ordinals. Both the records and
//! the empty hash slots are explicit, including during growth. All
//! allocations are local to one speculative batch and die with it.
use crate::{Interrupt, MemoryBudget, Reservation, id_hash::IdState};
use std::hash::{BuildHasher, Hash};

pub(super) const END: u32 = u32::MAX;

pub(super) struct Space<'a> {
    held: Option<(&'a MemoryBudget, Reservation<'a>)>,
    bytes: u64,
    high: u64,
    interrupt: Option<&'a Interrupt>,
}

impl<'a> Space<'a> {
    pub(super) fn new(budget: Option<&'a MemoryBudget>, bytes: u64, interrupt: Option<&'a Interrupt>) -> Option<Self> {
        let held = match budget { Some(b) => Some((b, b.try_charge(bytes).ok()?)), None => None };
        Some(Self { held, bytes, high: bytes, interrupt })
    }

    pub(super) fn check(&self) { if let Some(i) = self.interrupt { i.check() } }
    pub(super) fn peak(&self) -> u64 { self.high }

    pub(super) fn input(&mut self, bytes: u64) -> Option<()> { self.resize(self.bytes.checked_add(bytes)?) }

    /// The previous phase has ended. Do not allow this hand-off
    /// to grow the reservation or reset the observed high-water mark.
    pub(super) fn keep(&mut self, bytes: u64) {
        assert!(bytes <= self.bytes);
        self.resize(bytes).expect("a smaller reservation always fits")
    }

    fn resize(&mut self, bytes: u64) -> Option<()> {
        if let Some((_, r)) = &mut self.held { r.try_resize(bytes).ok()? }
        self.bytes = bytes;
        self.high = self.high.max(bytes);
        Some(())
    }

    /// Drop a temporary buffer before returning its payload charge.
    pub(super) fn release<T>(&mut self, buffer: T, bytes: u64) {
        drop(buffer);
        self.keep(self.bytes - bytes);
    }

    /// Yield a dispensable index before a retained search may grow.
    /// The next charge still checks the actual shared query budget.
    pub(super) fn yield_index<T>(
        &mut self, needed: u64, index: &mut Option<T>, refund: impl FnOnce(&T) -> u64,
    ) -> bool {
        if needed == 0 || self.held.as_ref().is_none_or(|(b, _)| b.available() >= needed) {
            return false
        }
        let Some(data) = index.take() else { return false };
        let released = refund(&data);
        self.release(data, released);
        true
    }

    /// Buffers charged inside this scope must die before it returns.
    /// Their peak still competes with the live batch for the same budget.
    pub(super) fn scratch(&mut self, build: impl FnOnce(&mut Self) -> Option<()>) -> Option<()> {
        let before = self.bytes;
        build(self)?;
        self.resize(before)
    }

    /// Both stages coexist during construction. Once the earlier stage
    /// drops, transfer at most its reserved payload to the replacement.
    /// The outer None aborts the batch. A denied charge before construction
    /// returns Some(None), so an optional index can still fall back.
    pub(super) fn exchange<T, U>(
        &mut self, prior: T, retired: u64, bytes: u64,
        build: impl FnOnce(&T, &Self) -> Option<U>,
    ) -> Option<Option<U>> {
        self.upgrade(prior, retired.min(bytes), bytes, build).map(Result::ok)
    }

    /// An optional replacement may be denied after the old structure
    /// has already processed rows. Preserve it in that case. Otherwise
    /// charge both until the old one is dropped, then refund its payload.
    pub(super) fn upgrade<T, U>(
        &mut self, prior: T, retired: u64, bytes: u64,
        build: impl FnOnce(&T, &Self) -> Option<U>,
    ) -> Option<Result<U, T>> {
        if self.input(bytes).is_none() { return Some(Err(prior)) }
        let replacement = build(&prior, self)?;
        self.release(prior, retired);
        Some(Ok(replacement))
    }

    /// Allocation and copying can coexist with the previous buffer.
    /// A failure abandons the whole speculation, including all charges.
    pub(super) fn grow<T>(&mut self, buf: &mut Vec<T>, capacity: usize) -> Option<()> {
        let bytes = capacity.checked_mul(size_of::<T>())? as u64;
        let old = buf.capacity() * size_of::<T>();
        self.resize(self.bytes.checked_add(bytes)?)?;
        buf.try_reserve_exact(capacity - buf.len()).ok()?;
        self.resize(self.bytes - old as u64)
    }
}

pub(super) trait Record {
    type Key: Copy + Eq + Hash;
    fn key(&self) -> Self::Key;
}

/// Slot values are ordinals into the insertion-ordered record array.
/// Keys never change, so linear probing needs neither tombstones nor
/// per-record control bytes.
pub(super) struct Table<T> {
    records: Vec<T>,
    slots: Vec<u32>,
    hash: IdState,
}

impl<T: Record> Table<T> {
    pub(super) fn new() -> Self {
        Self { records: Vec::new(), slots: Vec::new(), hash: IdState::default() }
    }

    pub(super) fn len(&self) -> usize { self.records.len() }

    pub(super) fn get(&self, i: u32) -> &T { &self.records[i as usize] }
    pub(super) fn edit(&mut self, i: u32) -> &mut T { &mut self.records[i as usize] }

    fn slot(&self, key: T::Key) -> usize {
        let mask = self.slots.len() - 1;
        let mut i = (self.hash.hash_one(key) as usize) & mask;
        while self.slots[i] != END && self.get(self.slots[i]).key() != key {
            i = (i + 1) & mask;
        }
        i
    }

    pub(super) fn find(&self, key: T::Key) -> Option<u32> {
        if self.slots.is_empty() { return None }
        let id = self.slots[self.slot(key)];
        (id != END).then_some(id)
    }

    fn rehash(&mut self, space: &mut Space<'_>) -> Option<()> {
        let capacity = self.slots.len().checked_mul(2)?.max(8);
        space.grow(&mut self.slots, capacity)?;
        self.slots.clear();
        for _ in 0..capacity.div_ceil(4096) {
            space.check();
            self.slots.resize(capacity.min(self.slots.len() + 4096), END);
        }
        for i in 0..self.len() {
            if i.is_multiple_of(4096) { space.check() }
            let slot = self.slot(self.records[i].key());
            self.slots[slot] = i as u32;
        }
        Some(())
    }

    /// Additional room sufficient for the next distinct record,
    /// including any overlap with the existing buffers.
    pub(super) fn next_growth(&self) -> u64 {
        let slots = self.slots.len();
        let keys = if self.len() >= slots / 4 * 3 { (2 * slots).max(8) * size_of::<u32>() } else { 0 };
        let data = if self.len() == self.records.capacity() { (2 * self.len()).max(4) * size_of::<T>() } else { 0 };
        (keys + data) as u64
    }

    pub(super) fn intern(&mut self, value: T, space: &mut Space<'_>) -> Option<(u32, bool)> {
        let key = value.key();
        let slot = if self.slots.is_empty() { 0 } else {
            let i = self.slot(key);
            if self.slots[i] != END { return Some((self.slots[i], false)) }
            i
        };
        if self.len() >= END as usize { return None }
        let slot = if self.len() >= self.slots.len() / 4 * 3 {
            self.rehash(space)?;
            self.slot(key)
        } else { slot };
        let id = self.len() as u32;
        if self.len() == self.records.capacity() {
            let capacity = self.len().checked_mul(2)?.max(4);
            space.grow(&mut self.records, capacity)?;
        }
        self.records.push(value);
        self.slots[slot] = id;
        Some((id, true))
    }

    pub(super) fn clear(&mut self, space: &Space<'_>) {
        // A long first sweep can leave a large table for tiny later ones.
        // Remove in reverse insertion order. Even after rehash, no earlier
        // record probed through a slot installed later, so no tombstones.
        if self.len() < self.slots.len() / 16 {
            for i in (0..self.len()).rev() {
                if i.is_multiple_of(4096) { space.check() }
                let slot = self.slot(self.records[i].key());
                debug_assert_eq!(self.slots[slot] as usize, i);
                self.slots[slot] = END;
            }
            self.records.clear();
            return
        }
        self.records.clear();
        for chunk in self.slots.chunks_mut(4096) {
            space.check();
            chunk.fill(END);
        }
    }

    pub(super) fn bytes(&self) -> u64 {
        (self.records.capacity() * size_of::<T>() + self.slots.capacity() * size_of::<u32>()) as u64
    }

    pub(super) fn discard(self, space: &mut Space<'_>) {
        let bytes = self.bytes();
        drop(self);
        space.keep(space.bytes - bytes);
    }

    /// Clear a finished row or strip. Keep small buffers hot, but release
    /// oversized ones and return their charges before the next residency.
    /// Otherwise one large frontier can force all later, tiny rows to
    /// clear its entire hash table.
    pub(super) fn recycle(&mut self, space: &mut Space<'_>) {
        if self.slots.len() <= 256 {
            self.clear(space);
        } else {
            let bytes = self.bytes();
            self.records = Vec::new();
            self.slots = Vec::new();
            space.keep(space.bytes - bytes);
        }
    }
}
