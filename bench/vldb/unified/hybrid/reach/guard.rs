//! A class hit becomes eligible at the earliest raw cut shared by the two
//! tapes. Within a list, every member of a reached class is present in ID
//! order. After its first list closes no comparison is needed.
use super::{
    axis::Endpoint, direct::Evidence, row::Hit, witness::Discovery, Budget, Failure, Navigator,
    Stats,
};
use std::collections::{hash_map::Entry, HashMap};
use std::mem::size_of;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Guard {
    Selected,
    Fallback,
}

/// Extra vector payload retained by the selected product. This excludes
/// ordinary factor storage and allocator metadata. Table fields, including
/// first generations, belong to the existing discovery meter.
#[derive(Default, Debug)]
pub struct Selection {
    pub left: usize,
    pub right: usize,
    pub collisions: u64,
    pub cells: u64,
    pub fallback: bool,
    pub occupied: usize,
    pub capacity: usize,
    pub cursor_extra: usize,
    pub extra_peak: usize,
    pub comparisons: u64,
    live: usize,
}

impl Selection {
    pub(super) fn push<T>(&mut self, entries: &mut Vec<T>, value: T) {
        let old = entries.capacity();
        entries.push(value);
        self.occupied += size_of::<T>();
        if old != entries.capacity() {
            let bytes = entries.capacity() * size_of::<T>();
            // Conservatively count old and new buffers together on resize.
            self.extra_peak = self.extra_peak.max(self.capacity + bytes);
            self.capacity += bytes - old * size_of::<T>();
        }
    }
}

type Generation = u64;

pub(super) struct Horizon {
    first: HashMap<u64, Generation>,
    current: Generation,
    last: u64,
}

impl Evidence for Horizon {
    fn open<const J: bool>(_: &Navigator<J>, _: bool, _: Option<usize>, stats: &mut Stats) -> Self {
        let s = &mut stats.selection;
        s.cursor_extra = size_of::<Generation>() + size_of::<u64>();
        s.live += 1;
        s.extra_peak = s.extra_peak.max(s.capacity + s.live * s.cursor_extra);
        Self {
            first: HashMap::new(),
            current: 0,
            last: 0,
        }
    }

    fn release(&self, stats: &mut Stats) {
        stats.selection.live -= 1;
    }

    fn slots(&self) -> usize {
        self.first.len()
    }

    fn bytes(&self, discovery: &Discovery) -> [usize; 4] {
        discovery.bytes(
            [self.first.len(), self.first.capacity()].map(|n| n * size_of::<(u64, Generation)>()),
        )
    }

    fn has(&self, goal: Endpoint<'_>, _: &Discovery, stats: &mut Stats) -> bool {
        let Some(origin) = goal.key().and_then(|k| self.first.get(&k)) else {
            return false;
        };
        if *origin == self.current {
            stats.selection.comparisons += 1;
            self.last >= goal.literal
        } else {
            true
        }
    }

    fn register(
        &mut self,
        hit: &Hit,
        _: Endpoint<'_>,
        _: &Discovery,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<(), Failure> {
        self.last = hit.id;
        let owner = hit.reached.expect("positive arrival has a role");
        if let Entry::Vacant(slot) = self.first.entry(owner) {
            budget.add(1, stats)?;
            slot.insert(self.current);
        }
        Ok(())
    }

    fn end(&mut self) {
        // One end per distinct expanded key. The discovery set must fit in
        // the process address space, hence the counter cannot wrap.
        self.current += 1;
    }
}
