//! Every live follower belongs to a distinct predicate. Its cursor
//! can therefore link to the next member of the same endpoint row.
//! Rebuild just an out-of-order row, in a single shared set, after
//! its membership has become final.
use super::window::{Cost, Rows, BUDGET};

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Mode {
    Replay,
    Sorted,
    Cache,
}

#[derive(Default, Clone, Copy)]
struct Row {
    head: usize,
    tail: usize,
    mixed: bool,
}

impl Row {
    fn single(i: usize) -> Self {
        Self {
            head: i,
            tail: i,
            mixed: false,
        }
    }

    // One-based head reserves the all-zero word. No link is stored
    // on a tail. Lane numbers are strictly below 2^18.
    fn encode(self) -> u64 {
        (self.head as u64 + 1) | ((self.tail as u64) << 32) | (u64::from(self.mixed) << 63)
    }

    fn decode(word: u64) -> Self {
        debug_assert_ne!(word, 0);
        Self {
            head: word as u32 as usize - 1,
            tail: ((word >> 32) & 0x7fff_ffff) as usize,
            mixed: word >> 63 != 0,
        }
    }

    fn add(&mut self, i: usize, store: impl FnOnce(usize, u32), cost: &mut Cost) {
        cost.reads += 4;
        cost.writes += 4;
        if i < self.head {
            store(i, self.head as u32);
            self.head = i;
        } else {
            store(self.tail, i as u32);
            self.mixed |= i < self.tail;
            self.tail = i;
        }
    }

    fn remaining(&mut self, mut load: impl FnMut(usize) -> u32, cost: &mut Cost) -> bool {
        if self.head == self.tail {
            return false;
        }
        cost.reads += 4;
        cost.writes += 4;
        self.head = load(self.head) as usize;
        true
    }
}

/// Only one detached row may need restoring to predicate order.
/// Each nonempty word is cleared on extraction before another row
/// uses this same storage.
struct Ordered {
    bits: Vec<u64>,
    upper: Vec<u64>,
    root: u64,
    base: usize,
    pending: u64,
}

impl Ordered {
    fn new(groups: usize, clusters: usize, cost: &mut Cost) -> Self {
        Self {
            bits: cost.zeroed(groups),
            upper: cost.zeroed(clusters),
            root: 0,
            base: 0,
            pending: 0,
        }
    }

    fn build(&mut self, mut row: Row, mut load: impl FnMut(usize) -> u32, cost: &mut Cost) {
        debug_assert_eq!(self.root | self.pending, 0);
        cost.rebuilt += 1;
        loop {
            let i = row.head;
            let group = i / 64;
            let word = cost.read(&self.bits, group);
            cost.put(&mut self.bits, group, word | (1 << (i % 64)));
            if word == 0 {
                cost.cells += 1;
                let cluster = group / 64;
                let prior = cost.read(&self.upper, cluster);
                cost.put(&mut self.upper, cluster, prior | (1 << (group % 64)));
                if prior == 0 {
                    cost.clusters += 1;
                }
                self.root |= 1 << cluster;
            }
            cost.replayed += 1;
            if !row.remaining(&mut load, cost) {
                break;
            }
        }
        self.refill(cost);
    }

    fn refill(&mut self, cost: &mut Cost) {
        if self.root == 0 {
            return;
        }
        let cluster = self.root.trailing_zeros() as usize;
        let word = cost.read(&self.upper, cluster);
        let group = 64 * cluster + word.trailing_zeros() as usize;
        let left = word & (word - 1);
        cost.put(&mut self.upper, cluster, left);
        if left == 0 {
            self.root &= self.root - 1;
        }
        self.base = 64 * group;
        self.pending = cost.read(&self.bits, group);
        cost.put(&mut self.bits, group, 0);
    }

    fn first(&self) -> usize {
        debug_assert_ne!(self.pending, 0);
        self.base + self.pending.trailing_zeros() as usize
    }

    fn remaining(&mut self, cost: &mut Cost) -> bool {
        self.pending &= self.pending - 1;
        if self.pending == 0 {
            self.refill(cost);
        }
        self.pending != 0
    }
}

struct Lists {
    rows: Rows,
    entries: Vec<u64>,
    cached: Option<(u64, Row)>,
    enable_cache: bool,
}

impl Lists {
    fn new(width: usize, enable_cache: bool, cost: &mut Cost) -> Self {
        Self {
            rows: Rows::new(width, cost),
            entries: cost.zeroed(width),
            cached: None,
            enable_cache,
        }
    }

    fn add(&mut self, x: u64, i: usize, store: impl FnOnce(usize, u32), cost: &mut Cost) {
        if let Some((key, row)) = &mut self.cached {
            if x == *key {
                row.add(i, store, cost);
                cost.cached += 1;
                return;
            }
        } else if self.enable_cache && self.rows.first().is_none() {
            self.cached = Some((x, Row::single(i)));
            cost.cached += 1;
            cost.cached_rows += 1;
            cost.rows += 1;
            return;
        }
        let at = x as usize & (self.entries.len() - 1);
        let word = cost.read(&self.entries, at);
        let row = if word == 0 {
            self.rows.insert(x, cost);
            Row::single(i)
        } else {
            let mut row = Row::decode(word);
            row.add(i, store, cost);
            row
        };
        cost.put(&mut self.entries, at, row.encode());
    }

    fn first(&self) -> Option<u64> {
        match (self.cached, self.rows.first()) {
            (Some((x, _)), Some(y)) => Some(x.min(y)),
            (Some((x, _)), None) => Some(x),
            (None, row) => row,
        }
    }

    fn take(&mut self, x: u64, cost: &mut Cost) -> Row {
        if self.cached.is_some_and(|(key, _)| key == x) {
            return self.cached.take().unwrap().1;
        }
        let at = x as usize & (self.entries.len() - 1);
        self.rows.erase(x, cost);
        let row = Row::decode(cost.read(&self.entries, at));
        cost.put(&mut self.entries, at, 0);
        row
    }
}

enum Active {
    Chain(Row),
    Set,
}

pub(super) struct Chains {
    mask: u64,
    replay: bool,
    waiting: Lists,
    ordered: Ordered,
    held: Option<(u64, Active)>,
}

impl Chains {
    pub(super) fn new(lanes: usize, width: usize, mode: Mode, cost: &mut Cost) -> Option<Self> {
        debug_assert!(width.is_power_of_two() && (64..=4096).contains(&width));
        let groups = lanes.div_ceil(64);
        let clusters = groups.div_ceil(64);
        if clusters > 64 || 8 * (width + groups + clusters) + width / 8 > BUDGET {
            cost.refused = true;
            return None;
        }
        // The sibling is part of the cursor. Count its initialization
        // even though the same four bytes were previously zeroed.
        cost.writes += 4 * lanes as u64;
        Some(Self {
            mask: width as u64 - 1,
            replay: mode == Mode::Replay,
            waiting: Lists::new(width, mode == Mode::Cache, cost),
            ordered: Ordered::new(groups, clusters, cost),
            held: None,
        })
    }

    pub(super) fn same_window(&self, x: u64, next: u64) -> bool {
        (x ^ next) <= self.mask
    }

    pub(super) fn add(
        &mut self,
        x: u64,
        i: usize,
        store: impl FnOnce(usize, u32),
        cost: &mut Cost,
    ) {
        self.waiting.add(x, i, store, cost);
        cost.followers += 1;
    }

    pub(super) fn first(&self) -> Option<u64> {
        match &self.held {
            Some((x, _)) => Some(*x),
            None => self.waiting.first(),
        }
    }

    pub(super) fn pop_before(
        &mut self,
        rival: Option<(u64, usize)>,
        mut load: impl FnMut(usize) -> u32,
        cost: &mut Cost,
    ) -> Option<(u64, usize)> {
        if self.held.is_none() {
            let x = self.waiting.first()?;
            if rival.is_some_and(|(y, _)| y < x) {
                return None;
            }
            let row = self.waiting.take(x, cost);
            let active = if row.mixed || self.replay {
                self.ordered.build(row, &mut load, cost);
                Active::Set
            } else {
                Active::Chain(row)
            };
            self.held = Some((x, active));
        }
        let (x, active) = self.held.as_mut().unwrap();
        let i = match active {
            Active::Chain(row) => row.head,
            Active::Set => self.ordered.first(),
        };
        let key = (*x, i);
        if rival.is_some_and(|other| other < key) {
            return None;
        }
        // Consume the link before this lane can make another offer.
        let remaining = match active {
            Active::Chain(row) => row.remaining(load, cost),
            Active::Set => self.ordered.remaining(cost),
        };
        if !remaining {
            self.held = None;
        }
        Some(key)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;

    fn check_cost(cost: &Cost, k: usize, width: usize) {
        let groups = k.div_ceil(64);
        let bytes = 8 * (width + groups + groups.div_ceil(64)) + width / 8;
        let links = cost.followers - cost.rows;
        let rows = cost.rows - cost.cached_rows;
        let stored = cost.followers - cost.cached;
        let transfers = 8 * (stored + 3 * rows + cost.replayed + 3 * cost.cells) + 8 * links;
        assert_eq!(cost.bytes, bytes);
        assert_eq!(cost.reads, transfers + 8 * cost.advances);
        assert_eq!(cost.writes, transfers + bytes as u64 + 4 * k as u64);
        assert!(cost.clusters <= cost.cells && cost.cells <= cost.replayed);
    }

    #[test]
    fn detect_the_first_interior_member_and_reuse_a_consumed_link() {
        for (order, broken) in [([3, 2, 4, 1], false), ([1, 4, 2, 3], true)] {
            let mut cost = Cost::default();
            let mut q = Chains::new(5, 64, Mode::Cache, &mut cost).unwrap();
            let mut links = [u32::MAX; 5];
            for i in order {
                q.add(1, i, |j, n| links[j] = n, &mut cost);
            }
            assert_eq!(q.pop_before(Some((1, 0)), |j| links[j], &mut cost), None);
            assert_eq!(cost.rebuilt, u64::from(broken));
            for i in 1..5 {
                assert_eq!(q.pop_before(None, |j| links[j], &mut cost), Some((1, i)));
                q.add(2, i, |j, n| links[j] = n, &mut cost);
            }
            for i in 1..5 {
                assert_eq!(q.pop_before(None, |j| links[j], &mut cost), Some((2, i)));
            }
            assert_eq!((cost.cached, cost.cached_rows), (8, 2));
            assert_eq!(cost.replayed, 4 * u64::from(broken));
            check_cost(&cost, 5, 64);
        }
    }

    #[test]
    fn the_cached_row_can_lose_to_a_later_insert() {
        let mut cost = Cost::default();
        let mut q = Chains::new(5, 64, Mode::Cache, &mut cost).unwrap();
        let mut links = [u32::MAX; 5];
        for (x, i) in [(10, 0), (5, 2), (6, 3), (5, 1), (10, 4)] {
            q.add(x, i, |j, n| links[j] = n, &mut cost);
        }
        for key in [(5, 1), (5, 2), (6, 3), (10, 0), (10, 4)] {
            assert_eq!(q.first(), Some(key.0));
            assert_eq!(q.pop_before(None, |j| links[j], &mut cost), Some(key));
        }
        assert_eq!(
            (cost.rows, cost.advances, cost.cached_rows, cost.cached),
            (3, 1, 1, 2)
        );
        check_cost(&cost, 5, 64);
    }

    #[test]
    fn outer_order_and_duplicate_free_ties_match_a_set_over_extreme_ids() {
        let width = 1024;
        for mode in [Mode::Replay, Mode::Sorted, Mode::Cache] {
            for k in [1usize, 63, 64, 65, 4096, 4097, 16385] {
                let mut cost = Cost::default();
                let mut q = Chains::new(k, width, mode, &mut cost).unwrap();
                let mut links = vec![u32::MAX; k];
                let mut oracle = BTreeSet::new();
                let mut lanes: Vec<_> = (0..k).collect();
                lanes.sort_unstable_by_key(|i| i.wrapping_mul(12345678901) % 5669);
                for base in [0u64, u64::MAX - 1023] {
                    for &i in &lanes {
                        let x = base
                            + if i % 2 == 0 {
                                3
                            } else {
                                (i * 101 % width) as u64
                            };
                        oracle.insert((x, i));
                        q.add(x, i, |j, n| links[j] = n, &mut cost);
                    }
                    let mut remaining = 2 * k;
                    while let Some((x, i)) = oracle.pop_first() {
                        assert_eq!(q.first(), Some(x));
                        assert_eq!(q.pop_before(None, |j| links[j], &mut cost), Some((x, i)));
                        if x < base + 1023 && remaining > 0 {
                            q.add(x + 1, i, |j, n| links[j] = n, &mut cost);
                            oracle.insert((x + 1, i));
                            remaining -= 1;
                        }
                    }
                    assert_eq!(q.first(), None);
                }
                check_cost(&cost, k, width);
            }
        }
        let mut cost = Cost::default();
        assert!(Chains::new(262145, 4096, Mode::Cache, &mut cost).is_none());
        assert!(cost.refused);
        assert_eq!(cost.bytes, 0);
    }
}
