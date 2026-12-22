//! Ordinal directories for a speculative batch. Ordinary users append
//! records and can request stable sweeps. A private unordered directory
//! can instead relinquish slots with their complete retired tape.
//! Charges include empty slots and overlap during growth.
use crate::{Interrupt, MemoryBudget, Reservation, id_hash::IdState};
use std::fmt::Write;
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

/// Slot values are ordinals into the record array. A key is immutable
/// while indexed. The ordinary append path and the optional shifted
/// deletion path both leave probe sequences free of tombstones.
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

    fn home(&self, key: T::Key) -> usize {
        self.hash.hash_one(key) as usize & (self.slots.len() - 1)
    }

    fn slot(&self, key: T::Key) -> usize {
        let mask = self.slots.len() - 1;
        let mut i = self.home(key);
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

    /// The same threshold and old/new overlap govern ordered tails
    /// and private hash queues. An unused ordinal needs no new payload
    /// and guarantees a spare seat at the existing load bound.
    fn slot_growth(&self, first: usize) -> Option<usize> {
        (self.len() - first >= self.slots.len() / 4 * 3)
            .then(|| (self.slots.len() * 2).max(8))
    }

    fn grow_slots(&mut self, capacity: usize, space: &mut Space<'_>) -> Option<()> {
        space.grow(&mut self.slots, capacity)?;
        self.reset_slots(capacity, space);
        Some(())
    }

    fn reset_slots(&mut self, capacity: usize, space: &Space<'_>) {
        self.slots.clear();
        for _ in 0..capacity.div_ceil(4096) {
            space.check();
            self.slots.resize(capacity.min(self.slots.len() + 4096), END);
        }
    }

    fn fill_tail(&mut self, first: usize, space: &Space<'_>) {
        for i in first..self.len() {
            if i.is_multiple_of(4096) { space.check() }
            let slot = self.slot(self.records[i].key());
            self.slots[slot] = i as u32;
        }
    }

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
        self.reset_slots(slots, space);
        self.fill_tail(sorted, space);
        Some((n, slots))
    }

    /// Match intern_tail's load test and append's preferred growth.
    /// Old and new vectors may coexist until each allocation succeeds.
    fn next_growth(&self, first: usize) -> u64 {
        let count = self.len();
        let keys = self.slot_growth(first).unwrap_or(0) * size_of::<u32>();
        let data = if count == self.records.capacity() {
            (2 * count).max(4) * size_of::<T>()
        } else { 0 };
        (keys + data) as u64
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
        let slot = if let Some(capacity) = self.slot_growth(first) {
            self.grow_slots(capacity, space)?;
            self.fill_tail(first, space);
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

// Private ordinal recycling. A moving hash slot keeps the ordinal of
// its live arrival, preserving the intrusive traversal order. All load,
// reservation and payload growth decisions use Table's ordinary path.
//
// Robin Hood insertion orders homes through each occupied cluster.
// Deletion moves every following displaced key one step towards its
// home until the first home occupant or empty seat. Erasure consumes
// previous displacement, including displacement acquired on a rebuild.
#[derive(Default)]
struct Placements {
    count: u64,
    displaced: u64,
    swapped: u64,
    longest: u64,
}

impl Placements {
    fn record(&self, out: &mut String, phase: &str) {
        write!(
            out,
            r#","robin_{phase}":{},"robin_{phase}_steps":{},"robin_{phase}_swaps":{},"robin_{phase}_max":{}"#,
            self.count, self.displaced, self.swapped, self.longest
        ).unwrap();
    }
}

/// A vacant index belongs to the caller's intrusive free list.
/// The directory verifies its exact cardinality before growth.
#[derive(Default)]
pub(super) struct Robin {
    insert: Placements,
    rebuild: Placements,
    duplicates: u64,
    duplicate_reads: u64,
    preflight: u64,
    reset: u64,
    current: u64,
    clear: u64,
    removed: u64,
    shifted: u64,
    located: u64,
    longest: u64,
    reused: u64,
    sampled: u64,
    cluster: u64,
    timed: bool,
}

struct Seat {
    slot: usize,
    depth: usize,
    resident: u32,
    distance: usize,
}

enum Location {
    Existing(u32, usize),
    Available(Seat),
}

impl<T: Record> Table<T> {
    /// A duplicate would already have passed this slot in its own
    /// probe sequence. Encountering a shorter displacement proves
    /// absence before we displace the first incumbent.
    fn locate(&self, key: T::Key, space: &Space<'_>) -> Location {
        let mask = self.slots.len() - 1;
        let mut slot = self.home(key);
        let mut depth = 0;
        loop {
            let resident = self.slots[slot];
            if resident == END {
                return Location::Available(Seat {
                    slot,
                    depth,
                    resident,
                    distance: 0,
                });
            }
            let other = self.get(resident).key();
            if other == key {
                return Location::Existing(resident, depth);
            }
            let distance = slot.wrapping_sub(self.home(other)) & mask;
            if distance < depth {
                return Location::Available(Seat {
                    slot,
                    depth,
                    resident,
                    distance,
                });
            }
            depth += 1;
            if depth.is_multiple_of(4096) {
                space.check();
            }
            slot = (slot + 1) & mask;
        }
    }

    /// Continue from the saved first vacancy or first displacement.
    /// A handoff changes only the key in flight. Its next step starts
    /// one slot beyond the displaced key's previous location.
    fn install(
        &mut self,
        mut id: u32,
        seat: Seat,
        totals: &mut Placements,
        space: &Space<'_>,
    ) -> u64 {
        let mask = self.slots.len() - 1;
        let Seat {
            mut slot,
            depth,
            mut resident,
            mut distance,
        } = seat;
        let mut incoming = depth;
        let mut steps = depth as u64;
        while resident != END {
            if distance < incoming {
                self.slots[slot] = id;
                id = resident;
                incoming = distance;
                totals.swapped += 1;
            }
            slot = (slot + 1) & mask;
            steps += 1;
            incoming += 1;
            if steps.is_multiple_of(4096) {
                space.check()
            }
            resident = self.slots[slot];
            if resident != END {
                distance = slot.wrapping_sub(self.home(self.get(resident).key())) & mask;
            }
        }
        self.slots[slot] = id;
        totals.count += 1;
        totals.displaced += steps;
        totals.longest = totals.longest.max(steps + 1);
        steps
    }

    /// Sample wrapped clusters at allocation boundaries and close.
    fn observe_clusters(&self, counters: &mut Robin, space: &Space<'_>) {
        if !counters.timed {
            return;
        }
        let slots = &self.slots;
        let mut first = None;
        let mut run = 0;
        for block in slots.chunks(4096) {
            space.check();
            for &item in block {
                if item == END {
                    first.get_or_insert(run);
                    counters.cluster = counters.cluster.max(run);
                    run = 0;
                } else {
                    run += 1;
                }
            }
        }
        counters.cluster = counters.cluster.max(run + first.unwrap_or(0));
        counters.sampled += slots.len() as u64;
    }

    fn expand_recycled(
        &mut self,
        capacity: usize,
        counters: &mut Robin,
        space: &mut Space<'_>,
    ) -> Option<()> {
        // Callers first drain every vacancy. All records now have
        // live keys, so dictionary order is irrelevant on growth.
        self.observe_clusters(counters, space);
        self.grow_slots(capacity, space)?;
        counters.clear += capacity as u64;
        counters.reset += std::mem::take(&mut counters.current);
        for i in 0..self.len() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let Location::Available(at) = self.locate(self.get(i as u32).key(), space) else {
                return None;
            };
            counters.current += self.install(i as u32, at, &mut counters.rebuild, space);
        }
        Some(())
    }

    fn enroll(
        &mut self,
        counters: &mut Robin,
        value: T,
        vacant: Option<u32>,
        space: &mut Space<'_>,
    ) -> Option<(u32, bool)> {
        let key = value.key();
        let available = if self.slots.is_empty() {
            None
        } else {
            match self.locate(key, space) {
                Location::Existing(h, depth) => {
                    counters.duplicates += 1;
                    counters.duplicate_reads += depth as u64 + 1;
                    return Some((h, false));
                }
                Location::Available(at) => Some(at),
            }
        };
        let inspect = available.as_ref().map_or(0, |a| a.depth as u64 + 1);
        let bucket = if let Some(capacity) = self.slot_growth(0).filter(|_| vacant.is_none()) {
            counters.preflight += inspect;
            if counters.removed != counters.reused {
                return None;
            }
            self.expand_recycled(capacity, counters, space)?;
            let Location::Available(at) = self.locate(key, space) else {
                return None;
            };
            at
        } else {
            available?
        };
        let id = if let Some(id) = vacant {
            if counters.reused >= counters.removed {
                return None;
            }
            *self.edit(id) = value;
            counters.reused += 1;
            id
        } else {
            let Some(id) = self.append(value, false, space) else {
                counters.preflight += bucket.depth as u64 + 1;
                return None;
            };
            id
        };
        counters.current += self.install(id, bucket, &mut counters.insert, space);
        Some((id, true))
    }

    /// The hash table relinquishes a single ordinal to the caller.
    /// The record itself still carries the next old FIFO link.
    fn unlink(&mut self, counters: &mut Robin, id: u32, space: &Space<'_>) -> Option<()> {
        let mask = self.slots.len() - 1;
        let key = self.get(id).key();
        let home = self.home(key);
        let mut hole = home;
        // Identity is known, so a locator need only compare ordinals.
        while self.slots[hole] != id {
            if self.slots[hole] == END {
                return None;
            }
            hole = (hole + 1) & mask;
            if hole.is_multiple_of(4096) {
                space.check()
            }
        }
        let depth = (hole.wrapping_sub(home) & mask) as u64;
        let mut shifted = 0u64;
        loop {
            let next = (hole + 1) & mask;
            let following = self.slots[next];
            if following == END || self.home(self.get(following).key()) == next {
                break;
            }
            self.slots[hole] = following;
            shifted += 1;
            hole = next;
            if shifted.is_multiple_of(4096) {
                space.check()
            }
        }
        self.slots[hole] = END;
        counters.removed += 1;
        counters.located += depth;
        counters.shifted += shifted;
        counters.longest = counters.longest.max(depth + shifted + 2);
        counters.current = counters.current.checked_sub(depth + shifted)?;
        Some(())
    }
}

/// A private queue can borrow erasure rights only on a hash-only
/// stream. Callers never obtain a mutable table or a sorted prefix.
/// The lease exposes whole-key operations, leaving payload movement
/// and the home-order invariant entirely inside this module.
pub(super) struct Erasable<'a, T>(&'a mut Table<T>);

impl<T> Discoveries<T> {
    pub(super) fn erasable(&mut self) -> Option<Erasable<'_, T>> {
        (self.layout == Layout::Hash).then_some(Erasable(&mut self.entries))
    }
}

impl<T: Record> Erasable<'_, T> {
    pub(super) fn start(self, timed: bool) -> Option<Robin> {
        (self.0.len() == 0).then_some(Robin {
            timed,
            ..Robin::default()
        })
    }
    pub(super) fn finish(self, counters: &mut Robin, space: &Space<'_>) {
        self.0.observe_clusters(counters, space)
    }
    pub(super) fn enroll(
        self,
        counters: &mut Robin,
        value: T,
        vacant: Option<u32>,
        space: &mut Space<'_>,
    ) -> Option<(u32, bool)> {
        if vacant.is_some_and(|id| id as usize >= self.0.len()) {
            return None;
        }
        self.0.enroll(counters, value, vacant, space)
    }
    pub(super) fn unlink(
        self,
        counters: &mut Robin,
        id: u32,
        space: &Space<'_>,
    ) -> Option<()> {
        if id as usize >= self.0.len() {
            return None;
        }
        self.0.unlink(counters, id, space)
    }
}

impl Robin {
    pub(super) fn record(&self, out: &mut String) {
        self.insert.record(out, "insert");
        self.rebuild.record(out, "rebuild");
        write!(out,r#","robin_duplicates":{},"robin_duplicate_reads":{},"robin_preflight":{},"robin_initializations":{}"#,
               self.duplicates,self.duplicate_reads,self.preflight,self.clear).unwrap();
        write!(out,r#","robin_erased":{},"robin_reused":{},"robin_located":{},"robin_shifted":{},"robin_erase_max":{}"#,
               self.removed,self.reused,self.located,self.shifted,self.longest).unwrap();
        write!(out,r#","robin_reset":{},"robin_remaining":{},"robin_sample_reads":{},"robin_cluster_sample":{}"#,
               self.reset,self.current,self.sampled,self.cluster).unwrap();
    }
}

#[cfg(test)]
mod tests;
