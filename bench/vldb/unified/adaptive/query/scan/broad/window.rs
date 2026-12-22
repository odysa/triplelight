//! One temporary row per low endpoint. A predicate can have only one
//! live next rank. Consequently a row's mask of up to 64 predicates
//! can live in the slot of any one of those predicates. Detach the
//! whole mask before a winning predicate reuses its slot.
pub(super) const BUDGET: usize = 1 << 20;

#[derive(Default)]
pub(crate) struct Cost {
    pub(crate) followers: u64,
    pub(crate) cells: u64,
    pub(crate) clusters: u64,
    pub(crate) rows: u64,
    pub(crate) advances: u64,
    pub(crate) reads: u64,
    pub(crate) writes: u64,
    pub(crate) bytes: usize,
    pub(crate) fixed: usize,
    pub(crate) refused: bool,
    pub(crate) cached: u64,
    pub(crate) cached_rows: u64,
    pub(crate) rebuilt: u64,
    pub(crate) replayed: u64,
}

impl Cost {
    pub(super) fn zeroed<T: Default + Clone>(&mut self, len: usize) -> Vec<T> {
        let buf = vec![T::default(); len];
        let bytes = buf.capacity() * size_of::<T>();
        self.bytes += bytes;
        self.writes += bytes as u64;
        buf
    }

    pub(super) fn read(&mut self, words: &[u64], i: usize) -> u64 {
        self.reads += 8;
        words[i]
    }
    pub(super) fn put(&mut self, words: &mut [u64], i: usize, value: u64) {
        words[i] = value;
        self.writes += 8;
    }
}

struct Cells {
    owners: Vec<u8>,
    words: Vec<u64>,
}

impl Cells {
    fn new(len: usize, lanes: usize, compact: bool, cost: &mut Cost) -> Self {
        Self {
            owners: cost.zeroed(if compact { len } else { 0 }),
            words: cost.zeroed(if compact { lanes } else { len }),
        }
    }

    fn address(&self, cell: usize, group: usize, cost: &mut Cost) -> usize {
        if self.owners.is_empty() {
            return cell;
        }
        cost.reads += 1;
        64 * group + usize::from(self.owners[cell])
    }

    fn add(&mut self, cell: usize, i: usize, fresh: bool, cost: &mut Cost) {
        let bit = 1 << (i % 64);
        if fresh {
            let at = if self.owners.is_empty() {
                cell
            } else {
                self.owners[cell] = (i % 64) as u8;
                cost.writes += 1;
                i
            };
            cost.put(&mut self.words, at, bit);
        } else {
            let at = self.address(cell, i / 64, cost);
            let old = cost.read(&self.words, at);
            debug_assert!(old & bit == 0);
            cost.put(&mut self.words, at, old | bit);
        }
    }

    fn take(&self, cell: usize, group: usize, cost: &mut Cost) -> u64 {
        let slot = self.address(cell, group, cost);
        cost.read(&self.words, slot)
    }
}

pub(super) struct Rows {
    mask: usize,
    first: Option<u64>,
    root: u64,
    words: Vec<u64>,
}

impl Rows {
    pub(super) fn first(&self) -> Option<u64> {
        self.first
    }
    pub(super) fn new(width: usize, cost: &mut Cost) -> Self {
        Self {
            mask: width - 1,
            first: None,
            root: 0,
            words: cost.zeroed(width / 64),
        }
    }
    pub(super) fn insert(&mut self, x: u64, cost: &mut Cost) {
        let row = x as usize & self.mask;
        let i = row / 64;
        let old = cost.read(&self.words, i);
        cost.put(&mut self.words, i, old | (1 << (row % 64)));
        self.root |= 1 << i;
        self.first = Some(self.first.map_or(x, |y| x.min(y)));
        cost.rows += 1;
    }
    pub(super) fn erase(&mut self, x: u64, cost: &mut Cost) {
        let i = (x as usize & self.mask) / 64;
        let old = cost.read(&self.words, i);
        let left = old & (old - 1);
        cost.put(&mut self.words, i, left);
        if left == 0 {
            self.root &= !(1 << i);
        }
        self.first = if self.root == 0 {
            None
        } else {
            cost.advances += 1;
            let next = self.root.trailing_zeros() as usize;
            let word = cost.read(&self.words, next);
            let low = next * 64 + word.trailing_zeros() as usize;
            Some(x & !(self.mask as u64) | low as u64)
        };
    }
}

/// One word per 64 predicate groups, and a summary word per row
/// only when more than 4,096 predicates are active.
struct Groups {
    columns: usize,
    stride: usize,
    map: Vec<u64>,
    upper: Vec<u64>,
    rows: Rows,
}

impl Groups {
    fn new(width: usize, columns: usize, stride: usize, cost: &mut Cost) -> Self {
        Self {
            columns,
            stride,
            map: cost.zeroed(width * stride),
            upper: cost.zeroed(if stride > 1 { width } else { 0 }),
            rows: Rows::new(width, cost),
        }
    }

    fn first(&self) -> Option<u64> {
        self.rows.first
    }

    fn same_window(&self, x: u64, next: u64) -> bool {
        (x ^ next) <= self.rows.mask as u64
    }

    fn insert(&mut self, x: u64, group: usize, cost: &mut Cost) -> (usize, bool) {
        let row = x as usize & self.rows.mask;
        let cell = row * self.columns + group;
        let part = group / 64;
        let i = row * self.stride + part;
        let bit = 1 << (group % 64);
        let old = cost.read(&self.map, i);
        if old & bit != 0 {
            return (cell, false);
        }
        cost.cells += 1;
        cost.put(&mut self.map, i, old | bit);
        if old == 0 {
            cost.clusters += 1;
            if self.stride > 1 {
                let prior = cost.read(&self.upper, row);
                cost.put(&mut self.upper, row, prior | (1 << part));
                if prior != 0 {
                    return (cell, true);
                }
            }
            self.rows.insert(x, cost);
        }
        (cell, true)
    }

    fn take(
        &mut self,
        rival: Option<(u64, usize)>,
        cost: &mut Cost,
    ) -> Option<(u64, usize, usize)> {
        let x = self.rows.first?;
        if rival.is_some_and(|(other, _)| other < x) {
            return None;
        }

        let row = x as usize & self.rows.mask;
        let upper = if self.stride > 1 {
            cost.read(&self.upper, row)
        } else {
            1
        };
        let part = upper.trailing_zeros() as usize;
        let i = row * self.stride + part;
        let old = cost.read(&self.map, i);
        let left = old & (old - 1);
        cost.put(&mut self.map, i, left);
        if left == 0 {
            let remaining = upper & (upper - 1);
            if self.stride > 1 {
                cost.put(&mut self.upper, row, remaining);
            }
            if remaining == 0 {
                self.rows.erase(x, cost);
            }
        }
        let group = 64 * part + old.trailing_zeros() as usize;
        Some((x, group, row * self.columns + group))
    }
}

#[derive(Default)]
struct Held {
    x: u64,
    group: usize,
    mask: u64,
}

pub(super) struct Window {
    groups: Groups,
    cells: Cells,
    held: Held,
}

impl Window {
    pub(super) fn new(lanes: usize, width: usize, compact: bool, cost: &mut Cost) -> Option<Self> {
        debug_assert!(lanes > 0 && width.is_power_of_two() && (64..=4096).contains(&width));
        let columns = lanes.div_ceil(64);
        let stride = columns.div_ceil(64);
        if stride > 64 {
            cost.refused = true;
            return None;
        }
        let len = width * columns;
        let membership = if compact { len + 8 * lanes } else { 8 * len };
        let coverage = 8 * width * (stride + usize::from(stride > 1)) + width / 8;
        if membership + coverage > BUDGET {
            cost.refused = true;
            return None;
        }
        let groups = Groups::new(width, columns, stride, cost);
        let cells = Cells::new(len, lanes, compact, cost);
        debug_assert_eq!(cost.bytes, membership + coverage);
        Some(Self {
            groups,
            cells,
            held: Held::default(),
        })
    }

    pub(super) fn same_window(&self, x: u64, next: u64) -> bool {
        self.groups.same_window(x, next)
    }

    pub(super) fn add(&mut self, x: u64, i: usize, cost: &mut Cost) {
        let (cell, fresh) = self.groups.insert(x, i / 64, cost);
        self.cells.add(cell, i, fresh, cost);
        cost.followers += 1;
    }

    pub(super) fn first(&self) -> Option<u64> {
        if self.held.mask != 0 {
            Some(self.held.x)
        } else {
            self.groups.first()
        }
    }

    /// A group cannot receive a new member after x becomes the minimum
    /// of both queues, even before the tie on predicate is resolved.
    pub(super) fn pop_before(
        &mut self,
        rival: Option<(u64, usize)>,
        cost: &mut Cost,
    ) -> Option<(u64, usize)> {
        if self.held.mask == 0 {
            let (x, group, cell) = self.groups.take(rival, cost)?;
            let mask = self.cells.take(cell, group, cost);
            debug_assert!(mask != 0);
            self.held = Held { x, group, mask };
        }
        let candidate = (
            self.held.x,
            self.held.group * 64 + self.held.mask.trailing_zeros() as usize,
        );
        if rival.is_some_and(|other| other < candidate) {
            return None;
        }
        self.held.mask &= self.held.mask - 1;
        Some(candidate)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;

    #[test]
    fn a_far_successor_may_join_until_the_minimum_is_certain() {
        let mut cost = Cost::default();
        let mut w = Window::new(130, 64, true, &mut cost).unwrap();
        w.add(12, 1, &mut cost);
        w.add(12, 2, &mut cost);
        w.add(12, 64, &mut cost);
        assert_eq!(w.pop_before(Some((10, 5)), &mut cost), None);
        // Predicate 5 just advanced from 10. It joins a live group.
        w.add(12, 5, &mut cost);
        assert_eq!(w.pop_before(Some((12, 0)), &mut cost), None);
        assert_eq!(w.pop_before(None, &mut cost), Some((12, 1)));
        // Owner can reuse its slot with readers still on the old mask.
        w.add(13, 1, &mut cost);
        assert_eq!(w.pop_before(None, &mut cost), Some((12, 2)));
        assert_eq!(w.pop_before(Some((12, 3)), &mut cost), None);
        assert_eq!(w.pop_before(None, &mut cost), Some((12, 5)));
        assert_eq!(w.pop_before(None, &mut cost), Some((12, 64)));
        assert_eq!(w.pop_before(None, &mut cost), Some((13, 1)));
        assert_eq!(w.pop_before(None, &mut cost), None);
        assert_eq!(
            (cost.followers, cost.rows, cost.cells, cost.clusters),
            (5, 2, 3, 2)
        );
    }

    #[test]
    fn endpoint_and_lane_boundaries_preserve_all_orders_under_reuse() {
        for compact in [false, true] {
            for lanes in [1, 63, 64, 65, 129, 1920, 1921, 4095, 4096, 4097, 7777] {
                for width in [64, 1024, 4096] {
                    let mut cost = Cost::default();
                    let Some(mut w) = Window::new(lanes, width, compact, &mut cost) else {
                        assert!(!compact && width == 4096 && lanes > 1920);
                        assert!(cost.refused);
                        continue;
                    };
                    assert!(compact || width != 4096 || lanes <= 1920);
                    assert!(cost.bytes <= BUDGET);
                    let mut live = BTreeSet::new();
                    for base in [0, u64::MAX ^ (width as u64 - 1)] {
                        for i in 0..lanes {
                            let delta = if i % 5 == 0 { 0 } else { i * 97 % width };
                            let x = base | delta as u64;
                            w.add(x, i, &mut cost);
                            live.insert((x, i));
                        }
                        let mut extra = 0;
                        while let Some((x, i)) = live.pop_first() {
                            assert_eq!(w.first(), Some(x));
                            assert_eq!(w.pop_before(None, &mut cost), Some((x, i)));
                            if extra < 2 * lanes && (x - base) + 1 < width as u64 {
                                let y = x + 1;
                                live.insert((y, i));
                                w.add(y, i, &mut cost);
                                extra += 1;
                            }
                        }
                        assert!(w.first().is_none());
                        assert_eq!(w.pop_before(None, &mut cost), None);
                    }
                    assert!(w.same_window(u64::MAX, u64::MAX - 1));
                    assert!(!w.same_window(0, u64::MAX));
                    assert!(!w.same_window(width as u64 - 1, width as u64));
                    let upper = u64::from(lanes > 4096);
                    let Cost {
                        followers: f,
                        cells: c,
                        rows: r,
                        advances: a,
                        clusters: j,
                        ..
                    } = cost;
                    assert_eq!(
                        cost.reads,
                        8 * (2 * f + c + 2 * r + a + upper * (j + c)) + u64::from(compact) * f
                    );
                    assert_eq!(
                        cost.writes,
                        cost.bytes as u64
                            + 8 * (f + 2 * c + 2 * r + upper * 2 * j)
                            + u64::from(compact) * c
                    );
                }
            }
        }
    }

    #[test]
    fn cost_guard_rejects_oversized_summaries_before_allocation() {
        for k in [65536, 262145, usize::MAX] {
            let mut cost = Cost::default();
            assert!(Window::new(k, 4096, true, &mut cost).is_none());
            assert!(cost.refused);
            assert_eq!(cost.bytes, 0);
        }
    }
}
