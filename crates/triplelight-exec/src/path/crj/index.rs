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
        self.reserve(buf, capacity, None)
    }

    // Try a smaller geometric step only after the preferred charge is
    // refused, before attempting the allocation. Both charges account
    // for the entire old buffer. An allocator failure still aborts.
    fn reserve<T>(&mut self, buf: &mut Vec<T>, preferred: usize, smaller: Option<usize>) -> Option<()> {
        let mut charge = |n: usize| self.input(n.checked_mul(size_of::<T>())? as u64);
        let capacity = if charge(preferred).is_some() { preferred } else {
            let n = smaller?;
            charge(n)?;
            n
        };
        let old = buf.capacity() * size_of::<T>();
        buf.try_reserve_exact(capacity - buf.len()).ok()?;
        self.resize(self.bytes - old as u64)
    }
}

pub(super) trait Record {
    type Key: Copy + Eq + Hash;
    fn key(&self) -> Self::Key;
}

/// Keep auxiliary bits inside the charged slot allocation. Ordinary
/// tables use a zero-sized layout and the full power-of-two hash mask.
pub(super) trait SlotPrefix {
    fn words(&self, capacity: usize) -> usize;
}

impl SlotPrefix for () {
    fn words(&self, _: usize) -> usize { 0 }
}

/// A single flag per stable ordinal. Never used by reclaiming tables
/// or sorted tails, where ordinals can change or exceed the slot count.
pub(super) struct Marks(bool);

impl SlotPrefix for Marks {
    fn words(&self, capacity: usize) -> usize {
        // At most 3m/4 keys before rehash. Even m=8 leaves one empty
        // slot after placing six keys and the single metadata word.
        if self.0 { (capacity / 4 * 3).div_ceil(32) } else { 0 }
    }
}

/// Slot values are ordinals into the insertion-ordered record array.
/// Keys never change, so linear probing needs neither tombstones nor
/// per-record control bytes.
pub(super) struct Table<T, L = ()> {
    records: Vec<T>,
    slots: Vec<u32>,
    hash: IdState,
    layout: L,
}

impl<T: Record> Table<T> {
    pub(super) fn new() -> Self {
        Self::empty(())
    }
}

impl<T: Record> Table<T, Marks> {
    pub(super) fn with_marks(packed: bool) -> Self { Self::empty(Marks(packed)) }

    /// Replace one bit, returning its previous state. None selects
    /// external storage for this table's entire lifetime.
    pub(super) fn mark(&mut self, id: u32, value: bool) -> Option<bool> {
        if !self.layout.0 { return None }
        assert!((id as usize) < self.len());
        let word = &mut self.slots[id as usize / 32];
        let bit = 1 << (id % 32);
        let old = *word & bit != 0;
        if value { *word |= bit } else { *word &= !bit }
        Some(old)
    }
}

impl<T: Record, L: SlotPrefix> Table<T, L> {
    fn empty(layout: L) -> Self {
        Self { records: Vec::new(), slots: Vec::new(), hash: IdState::default(), layout }
    }

    pub(super) fn len(&self) -> usize { self.records.len() }

    pub(super) fn get(&self, i: u32) -> &T { &self.records[i as usize] }
    pub(super) fn edit(&mut self, i: u32) -> &mut T { &mut self.records[i as usize] }

    fn slot(&self, key: T::Key) -> usize {
        let mask = self.slots.len() - 1;
        let hash = self.hash.hash_one(key);
        let start = self.layout.words(self.slots.len());
        if start != 0 {
            // High half of a full-width product maps into
            // the remaining slots. A wrap must skip the entire prefix.
            let range = (self.slots.len() - start) as u128;
            let mut i = start + ((u128::from(hash) * range) >> 64) as usize;
            while self.slots[i] != END && self.get(self.slots[i]).key() != key {
                i = if i == mask { start } else { i + 1 };
            }
            return i
        }
        let mut i = (hash as usize) & mask;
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

    fn rehash(&mut self, first: usize, space: &mut Space<'_>) -> Option<()> {
        let capacity = self.slots.len().checked_mul(2)?.max(8);
        space.grow(&mut self.slots, capacity)?;
        self.reindex(first, capacity, space);
        Some(())
    }

    fn reindex(&mut self, first: usize, capacity: usize, space: &Space<'_>) {
        // grow preserves the old vector. Keep only the existing marks,
        // zero the added words, then reconstruct every hash slot.
        self.slots.truncate(self.layout.words(self.slots.len()));
        let prefix = self.layout.words(capacity);
        while self.slots.len() < prefix {
            space.check();
            self.slots.resize(prefix.min(self.slots.len() + 4096), 0);
        }
        while self.slots.len() < capacity {
            space.check();
            self.slots.resize(capacity.min(self.slots.len() + 4096), END);
        }
        for i in first..self.len() {
            if i.is_multiple_of(4096) { space.check() }
            let slot = self.slot(self.records[i].key());
            self.slots[slot] = i as u32;
        }
    }

    pub(super) fn intern(&mut self, value: T, space: &mut Space<'_>) -> Option<(u32, bool)> {
        self.intern_tail(value, 0, false, space)
    }

    fn intern_tail(&mut self, value: T, first: usize, limited: bool, space: &mut Space<'_>) -> Option<(u32, bool)> {
        let key = value.key();
        let slot = if self.slots.is_empty() { 0 } else {
            let i = self.slot(key);
            if self.slots[i] != END { return Some((self.slots[i], false)) }
            i
        };
        if self.len() >= END as usize { return None }
        let slot = if self.len() - first >= self.slots.len() / 4 * 3 {
            self.rehash(first, space)?;
            self.slot(key)
        } else { slot };
        let id = self.append(value, limited, space)?;
        self.slots[slot] = id;
        Some((id, true))
    }

    fn append(&mut self, value: T, limited: bool, space: &mut Space<'_>) -> Option<u32> {
        let id = self.len() as u32;
        if id == END { return None }
        if self.len() == self.records.capacity() {
            let capacity = self.len().checked_mul(2)?.max(4);
            let retry = (limited && self.len() > 0).then(|| self.len() + self.len().div_ceil(2));
            space.reserve(&mut self.records, capacity, retry)?;
        }
        self.records.push(value);
        Some(id)
    }

    pub(super) fn bytes(&self) -> u64 {
        (self.records.capacity() * size_of::<T>() + self.slots.capacity() * size_of::<u32>()) as u64
    }
}

impl<T: Record> Table<T> {
    /// Stable in-place filtering for one closed set of ordinal users.
    /// A callback may relink the current record into the rebuilt prefix.
    /// No code may retain an old ordinal across a successful sweep.
    fn reclaim(
        &mut self,
        first: &mut usize,
        dead: usize,
        space: &Space<'_>,
        mut retain: impl FnMut(u32, u32, &mut [T], &mut T) -> Option<bool>,
    ) -> Option<(usize, usize)> {
        let n = self.len();
        if dead > n { return None }
        if dead == 0 || dead < self.records.capacity().div_ceil(4) {
            return Some((0, 0))
        }
        let (mut written, mut sorted) = (0usize, 0usize);
        for i in 0..n {
            if i.is_multiple_of(4096) { space.check() }
            let (past, tail) = self.records.split_at_mut(i);
            if retain(i as u32, written as u32, &mut past[..written], &mut tail[0])? {
                if i < *first { sorted += 1 }
                if i != written { self.records.swap(i, written) }
                written += 1;
            }
        }
        if n - written != dead { return None }
        self.records.truncate(written);
        *first = sorted;
        let slots = self.slots.len();
        self.reindex(sorted, slots, space);
        Some((n, slots))
    }

    /// Match intern_tail's load test and append's preferred growth.
    /// Old and new vectors may coexist until each allocation succeeds.
    fn next_growth(&self, first: usize) -> u64 {
        let count = self.len();
        let slots = self.slots.len();
        let keys = if count - first >= slots / 4 * 3 {
            (2 * slots).max(8) * size_of::<u32>()
        } else { 0 };
        let data = if count == self.records.capacity() {
            (2 * count).max(4) * size_of::<T>()
        } else { 0 };
        (keys + data) as u64
    }

    fn ordered(&self, n: usize, key: T::Key) -> Option<u32> where T::Key: Ord {
        if n == 0 || key > self.records[n-1].key() || key < self.records[0].key() { return None }
        self.records[..n].binary_search_by_key(&key, Record::key).ok().map(|i| i as u32)
    }

    fn residency(&self, first: usize) -> [u64; 4] {
        [first as u64, (self.len() - first) as u64, self.slots.capacity() as u64, self.records.capacity() as u64]
    }

    pub(super) fn clear(&mut self, space: &Space<'_>) { self.clear_tail(0, space) }

    fn clear_tail(&mut self, first: usize, space: &Space<'_>) {
        // A long first sweep can leave a large table for tiny later ones.
        // Remove in reverse insertion order. Even after rehash, no earlier
        // record probed through a slot installed later, so no tombstones.
        if self.len() - first < self.slots.len() / 16 {
            for i in (first..self.len()).rev() {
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

    pub(super) fn discard(self, space: &mut Space<'_>) {
        let bytes = self.bytes();
        drop(self);
        space.keep(space.bytes - bytes);
    }

    /// Clear a finished row or strip. Keep small buffers hot, but release
    /// oversized ones and return their charges before the next residency.
    /// Otherwise one large frontier can force all later, tiny rows to
    /// clear its entire hash table.
    pub(super) fn recycle(&mut self, space: &mut Space<'_>) { self.recycle_tail(0, space) }

    fn recycle_tail(&mut self, first: usize, space: &mut Space<'_>) {
        if self.slots.len() <= 256 && self.records.capacity() <= 256 {
            self.clear_tail(first, space);
        } else {
            let bytes = self.bytes();
            self.records = Vec::new();
            self.slots = Vec::new();
            space.keep(space.bytes - bytes);
        }
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Layout {
    Hash,
    Ordered,
    Limited,
}

/// A sorted initial interval and an unordered tail share one ordinal
/// space. Keys strictly increasing across root switches need no slots.
/// The first new out-of-order key seals the interval permanently until
/// clear. A duplicate alone does not cause a transition.
pub(super) struct Discoveries<T> {
    entries: Table<T>,
    sorted: usize,
    layout: Layout,
}

impl<T: Record> Discoveries<T> where T::Key: Ord {
    pub(super) fn new(layout: Layout) -> Self {
        Self { entries: Table::new(), sorted: 0, layout }
    }

    /// Only a consumer without externally held ordinals can request
    /// compaction. The prefix and hash tail keep their relative order.
    pub(super) fn reclaim(
        &mut self,
        dead: usize,
        space: &Space<'_>,
        retain: impl FnMut(u32, u32, &mut [T], &mut T) -> Option<bool>,
    ) -> Option<(usize, usize)> {
        self.entries.reclaim(&mut self.sorted, dead, space, retain)
    }

    pub(super) fn get(&self, id: u32) -> &T { self.entries.get(id) }
    pub(super) fn edit(&mut self, id: u32) -> &mut T { self.entries.edit(id) }

    pub(super) fn find(&self, key: T::Key) -> Option<u32> {
        self.entries.ordered(self.sorted, key).or_else(|| self.entries.find(key))
    }

    pub(super) fn bytes(&self) -> u64 { self.entries.bytes() }

    /// Return the current arrival watermark and enough room for one
    /// more discovery, including old/new buffer overlap. Only the
    /// unordered tail can trigger a rehash. Assume the next key can
    /// break ordering even if the current prefix covers every entry.
    pub(super) fn checkpoint(&self) -> (u32, u64) {
        (self.entries.len() as u32, self.entries.next_growth(self.sorted))
    }

    pub(super) fn intern(&mut self, value: T, space: &mut Space<'_>) -> Option<(u32, bool)> {
        if self.layout == Layout::Hash { return self.entries.intern(value, space) }
        let n = self.sorted;
        let limited = self.layout == Layout::Limited;
        if n == self.entries.len() && (n == 0 || self.entries.get(n as u32 - 1).key() < value.key()) {
            let id = self.entries.append(value, limited, space)?;
            self.sorted = n + 1;
            return Some((id, true));
        }
        if let Some(id) = self.entries.ordered(n, value.key()) { return Some((id, false)) }
        self.entries.intern_tail(value, n, limited, space)
    }

    pub(super) fn clear(&mut self, space: &Space<'_>) {
        self.entries.clear_tail(self.sorted, space);
        self.sorted = 0;
    }

    pub(super) fn recycle(&mut self, space: &mut Space<'_>) {
        self.entries.recycle_tail(self.sorted, space);
        self.sorted = 0;
    }

    pub(super) fn residency(&self) -> [u64; 4] {
        self.entries.residency(self.sorted)
    }
}

#[cfg(test)]
mod tests;
