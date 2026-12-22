//! A class hit becomes eligible at the earliest raw cut shared by the two
//! tapes. Within a list, every member of a reached class is present in ID
//! order. After its first list closes no comparison is needed.
use super::{
    axis::{Endpoint, Factor},
    direct::Evidence,
    row::Hit,
    witness::Discovery,
    Budget, Failure, Navigator, Stats,
};
use std::collections::{hash_map::Entry, HashMap};
use std::mem::size_of;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Guard {
    Selected,
    Fallback,
    Narrow,
    Fold,
    Combined,
    Mask,
    Leaders,
    Dynamic,
    Finger,
    Clipped,
    Safe,
    Aligned,
    Dense,
    Hull,
    DenseHull,
    ByteHull,
    Small,
    Implicit,
    Borrowed,
    Sealed,
}

impl Guard {
    /// Sorted owner ranks and their independent setup costs.
    pub fn ranked(self) -> bool {
        self.window() || matches!(self, Self::Implicit | Self::Borrowed | Self::Sealed)
    }

    pub fn masked(self) -> bool {
        self.ranked() || matches!(self, Self::Leaders | Self::Mask)
    }

    pub fn folds(self) -> bool {
        self.masked() || matches!(self, Self::Fold | Self::Combined)
    }

    pub(super) fn window(self) -> bool {
        matches!(
            self,
            Self::Dynamic
                | Self::Finger
                | Self::Clipped
                | Self::Safe
                | Self::Aligned
                | Self::Dense
                | Self::Small
                | Self::Hull
                | Self::DenseHull
                | Self::ByteHull
        )
    }
}

/// Diagnostics for demand filtering and final suffix aggregation. The
/// register tests count *arrivals*, including repeated owners in one list.
#[derive(Debug, Default)]
pub struct Fold {
    pub rows: u64,
    pub slots: u64,
    pub credited: u64,
    pub hits: u64,
    pub capacity: u64,
    pub checks: u64,
    pub tested: u64,
    pub rejected: u64,
    pub overflow_fallback: bool,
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
    pub fold: Fold,
    pub aliases: u64,
    pub wide: bool,
    /// Count classes before positive or identity witnesses split choices.
    pub largest_axis: usize,
    pub lookup: Lookup,
    live: usize,
    simultaneous: [usize; 2],
}

impl Selection {
    /// Occupied and usable payload, each maximized at a common cut of
    /// the selection, open direct registers and discovery tables.
    pub fn aligned(&self) -> [usize; 2] {
        [
            self.occupied.max(self.simultaneous[0]),
            self.extra_peak.max(self.simultaneous[1]),
        ]
    }

    pub(super) fn observe(&mut self, tables: [usize; 2]) {
        let headers = self.live * self.cursor_extra;
        let bytes = [self.occupied, self.capacity];
        for i in 0..2 {
            self.simultaneous[i] = self.simultaneous[i].max(bytes[i] + headers + tables[i]);
        }
    }

    fn open(&mut self, bytes: usize) {
        self.cursor_extra = bytes;
        self.live += 1;
        self.extra_peak = self.extra_peak.max(self.capacity + self.live * bytes);
    }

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

mod implicit;
pub(super) use implicit::{Borrowed, Implicit, Lanes, Sealed};
mod window;
use window::{Lookup, Window};

type Generation = u64;

pub(super) struct Horizon<const NARROW: bool> {
    first: HashMap<u64, Generation>,
    current: Generation,
    last: u64,
}

impl<const NARROW: bool> Evidence for Horizon<NARROW> {
    type State = super::row::Separate;
    type Retention = super::direct::Inline;
    fn open<const J: bool>(_: &Navigator<J>, _: bool, _: Option<usize>, stats: &mut Stats) -> Self {
        stats
            .selection
            .open(size_of::<Generation>() + size_of::<u64>());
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

    fn has(&self, goal: Endpoint<'_>, _: &Discovery, _: Option<u64>, stats: &mut Stats) -> bool {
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
        goal: Endpoint<'_>,
        _: &Discovery,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<(), Failure> {
        // A discarded owner can still advance the raw cut for a different
        // owner. Never filter the traversal, discovery or list-end events.
        self.last = hit.id;
        if NARROW {
            stats.selection.fold.tested += 1;
            if !goal.demanded(hit.reached) {
                stats.selection.fold.rejected += 1;
                return Ok(());
            }
        }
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

/// The suffix consumer uses encounter ranks. The hash arm must pay
/// for lookup failures and empty buckets too. The rank arm touches a
/// bit only when a demanded owner was actually reached.
pub(super) trait Terminal: Evidence {
    fn cost(&self) -> usize;
    fn ranks<'a>(&'a self, axis: &'a Factor) -> impl Iterator<Item = Option<usize>> + 'a;
}

impl<const N: bool> Terminal for Horizon<N> {
    fn cost(&self) -> usize {
        self.first.capacity()
    }

    fn ranks<'a>(&'a self, axis: &'a Factor) -> impl Iterator<Item = Option<usize>> + 'a {
        self.first.keys().map(|&owner| axis.lookup(Some(owner)))
    }
}

/// One permanent bit and one first-arrival bit per demanded owner.
/// The mask positions are factor ranks, not literal IDs. Up to two
/// selected terms can share an owner in either factor encounter order.
#[derive(Default)]
pub(super) struct Mask<const LEADERS: bool, W = u128> {
    prior: W,
    recent: W,
    last: u64,
    window: Option<Window>,
}

impl<const LEADERS: bool, W> Mask<LEADERS, W>
where
    W: Copy + Into<u128> + TryFrom<u128>,
{
    fn seen(&self) -> u128 {
        self.prior.into() | self.recent.into()
    }

    // Dispatch uses the larger factor including the missing ordinal. Every
    // inserted rank fits W, including unions across complete lists.
    fn store(bits: u128) -> W {
        W::try_from(bits).unwrap_or_else(|_| unreachable!("unadmitted terminal rank"))
    }
}

impl<const LEADERS: bool, W> Evidence for Mask<LEADERS, W>
where
    W: Copy + Default + Into<u128> + TryFrom<u128>,
{
    type State = super::row::Separate;
    type Retention = super::direct::Inline;
    fn open<const J: bool>(
        nav: &Navigator<J>,
        _: bool,
        _: Option<usize>,
        stats: &mut Stats,
    ) -> Self {
        stats.selection.open(size_of::<Self>());
        Self {
            window: Window::new(nav.guard),
            ..Self::default()
        }
    }

    fn release(&self, stats: &mut Stats) {
        stats.selection.live -= 1;
    }

    fn slots(&self) -> usize {
        // Preserve the old refusal boundary. One logical record per owner
        // and cursor, even though the physical register has a fixed size.
        self.seen().count_ones() as usize
    }

    fn bytes(&self, discovery: &Discovery) -> [usize; 4] {
        // Both masks, last and padding are charged at cursor construction.
        discovery.bytes([0, 0])
    }

    fn has(&self, goal: Endpoint<'_>, _: &Discovery, _: Option<u64>, stats: &mut Stats) -> bool {
        let bit = if self.window.is_some() {
            goal.sorted_bit()
        } else {
            1u128 << goal.rank()
        };
        if self.prior.into() & bit != 0 {
            true
        } else if self.recent.into() & bit != 0 {
            stats.selection.comparisons += 1;
            self.last >= goal.literal
        } else {
            false
        }
    }

    fn register(
        &mut self,
        hit: &Hit,
        goal: Endpoint<'_>,
        _: &Discovery,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<(), Failure> {
        // An alias or rejected owner can cross another owner's threshold.
        // Only registration may be elided, never this clock advance.
        self.last = hit.id;
        let selection = &mut stats.selection;
        selection.fold.tested += 1;
        if LEADERS && hit.reached != Some(hit.id) {
            selection.aliases += 1;
            return Ok(());
        }
        let seen = self.seen();
        let found = if let Some(window) = &mut self.window {
            // A miss only means that no *new* bit is due. Do not spend a
            // second lookup classifying an already-covered leader.
            window.find(goal.roster(), seen, hit.id, &mut selection.lookup)
        } else {
            goal.owner_rank(hit.reached)
        };
        let Some(rank) = found else {
            selection.fold.rejected += 1;
            return Ok(());
        };
        let bit = 1u128 << rank;
        if seen & bit == 0 {
            budget.add(1, stats)?;
            self.recent = Self::store(self.recent.into() | bit);
            if self.window.is_some() {
                stats.selection.lookup.issued += 1;
            }
        }
        Ok(())
    }

    fn end(&mut self) {
        self.prior = Self::store(self.seen());
        self.recent = Self::store(0);
        if let Some(window) = &mut self.window {
            window.end();
        }
    }
}

impl<const LEADERS: bool, W> Terminal for Mask<LEADERS, W>
where
    W: Copy + Default + Into<u128> + TryFrom<u128>,
{
    fn cost(&self) -> usize {
        self.prior.into().count_ones() as usize
    }

    fn ranks<'a>(&'a self, axis: &'a Factor) -> impl Iterator<Item = Option<usize>> + 'a {
        debug_assert_eq!(self.recent.into(), 0, "completed cursor required");
        let mut bits = self.prior.into();
        std::iter::from_fn(move || {
            if bits == 0 {
                return None;
            }
            let rank = bits.trailing_zeros() as usize;
            bits &= bits - 1;
            let original = if self.window.is_some() {
                axis.roster().encounter(rank)
            } else {
                rank
            };
            Some(Some(original))
        })
    }
}

#[cfg(test)]
mod tests {
    use super::Selection;

    #[test]
    fn independent_table_and_cursor_peaks_need_not_coincide() {
        let mut s = Selection {
            occupied: 1_024,
            capacity: 1_280,
            extra_peak: 1_920,
            ..Selection::default()
        };
        assert_eq!(s.aligned(), [1_024, 1_920]);
        for _ in 0..16 {
            s.open(16);
        }
        s.observe([2_048, 2_400]);
        s.open(16);
        s.observe([1_024, 1_952]);
        assert_eq!(s.aligned(), [3_328, 3_936]);
        assert!(s.aligned()[1] < s.capacity + 17 * 16 + 2_400);
    }
}
