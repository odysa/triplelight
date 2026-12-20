//! Subject to endpoint-set map. One sorted scan forms packed rows.
//! Store the term's high bits once per page, including its RDF kind.
//! The low bits select a rank in a bitmap. The code at this rank
//! names one endpoint or a complete mask, plus the optional guard.
use crate::{id_hash::IdState, model::TermId};
use std::hash::BuildHasher;

const ABSENT: u32 = u32::MAX;
const PASSES: u16 = 1 << 15;
const FIRST_SET: usize = 128;

struct Page {
    number: u64,
    first: u32,
    words: [u64; 4],
}

impl Page {
    fn address(id: TermId) -> (usize, u64) {
        (((id.0 >> 6) & 3) as usize, 1 << (id.0 & 63))
    }

    fn insert(&mut self, id: TermId) {
        let (word, bit) = Self::address(id);
        debug_assert_eq!(self.words[word] & bit, 0);
        self.words[word] |= bit;
    }

    fn rank(&self, id: TermId) -> Option<usize> {
        let (word, bit) = Self::address(id);
        let mask = self.words[word];
        if mask & bit == 0 {
            return None;
        }
        let prior: u32 = self.words[..word].iter().map(|v| v.count_ones()).sum();
        Some((self.first + prior + (mask & (bit - 1)).count_ones()) as usize)
    }
}

/// All heap capacities are fixed before the producer opens either scan.
/// A large sparse domain or many multivalued subjects can decline the plan.
pub(super) struct Layout {
    n: usize,
    pages: usize,
    slots: usize,
    sets: usize,
}

impl Layout {
    pub(super) fn plan(rows: u64) -> Option<Self> {
        let n = usize::try_from(rows).ok()?;
        if n == 0 || n >= ABSENT as usize {
            return None;
        }
        let pages = n.min(n.div_ceil(6) + 256);
        let slots = pages.checked_mul(2)?.checked_next_power_of_two()?;
        let sets = n.min(PASSES as usize - FIRST_SET);
        Some(Self {
            n,
            pages,
            slots,
            sets,
        })
    }

    pub(super) fn bytes(&self) -> u64 {
        self.n as u64 * size_of::<u16>() as u64
            + self.pages as u64 * size_of::<Page>() as u64
            + self.slots as u64 * size_of::<u32>() as u64
            + self.sets as u64 * size_of::<u128>() as u64
    }

    pub(super) fn allocate(self) -> Option<Column> {
        fn reserve<T>(n: usize) -> Option<Vec<T>> {
            let mut v = Vec::new();
            v.try_reserve_exact(n).ok()?;
            // Column lengths also enforce the rank and guard-bit limits.
            // An allocator with spare capacity must not extend either.
            (v.capacity() == n).then_some(v)
        }
        let mut slots = reserve(self.slots)?;
        slots.resize(self.slots, ABSENT);
        Some(Column {
            pages: reserve(self.pages)?,
            slots,
            codes: reserve(self.n)?,
            sets: reserve(self.sets)?,
            hash: IdState::default(),
            last: None,
        })
    }
}

pub(super) struct Column {
    pages: Vec<Page>,
    slots: Vec<u32>,
    codes: Vec<u16>,
    sets: Vec<u128>,
    hash: IdState,
    last: Option<TermId>,
}

impl Column {
    fn slot(&self, number: u64) -> usize {
        let mut slot = self.hash.hash_one(number) as usize & (self.slots.len() - 1);
        loop {
            let i = self.slots[slot];
            if i == ABSENT || self.pages[i as usize].number == number {
                return slot;
            }
            slot = (slot + 1) & (self.slots.len() - 1);
        }
    }

    pub(super) fn append(&mut self, id: TermId, labels: u128) -> Option<()> {
        if labels == 0
            || self.codes.len() == self.codes.capacity()
            || self.last.is_some_and(|last| last.0 >= id.0)
            || (!labels.is_power_of_two() && self.sets.len() == self.sets.capacity())
        {
            return None;
        }
        let number = id.0 >> 8;
        if self.pages.last().is_none_or(|page| page.number != number) {
            if self.pages.len() == self.pages.capacity() {
                return None;
            }
            let slot = self.slot(number);
            debug_assert_eq!(self.slots[slot], ABSENT);
            self.slots[slot] = self.pages.len() as u32;
            self.pages.push(Page {
                number,
                first: self.codes.len() as u32,
                words: [0; 4],
            });
        }
        self.pages.last_mut()?.insert(id);
        let code = if labels.is_power_of_two() {
            labels.trailing_zeros() as u16
        } else {
            let code = self.sets.len() + FIRST_SET;
            self.sets.push(labels);
            code as u16
        };
        self.codes.push(code);
        self.last = Some(id);
        Some(())
    }

    fn index(&self, id: TermId) -> Option<usize> {
        let i = self.slots[self.slot(id.0 >> 8)];
        self.pages.get(i as usize)?.rank(id)
    }

    pub(super) fn mark(&mut self, id: TermId) {
        if let Some(i) = self.index(id) {
            self.codes[i] |= PASSES;
        }
    }

    pub(super) fn get(&self, id: TermId, guarded: bool) -> u128 {
        let Some(i) = self.index(id) else {
            return 0;
        };
        let code = self.codes[i];
        if guarded && code & PASSES == 0 {
            return 0;
        }
        let value = (code & !PASSES) as usize;
        if value < FIRST_SET {
            1 << value
        } else {
            self.sets[value - FIRST_SET]
        }
    }
}
