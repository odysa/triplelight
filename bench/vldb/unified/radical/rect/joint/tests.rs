// An independent oracle peels the first occupied rectangle and prices
// its exterior against the remaining cells. No shared row partitions,
// angle counts, component discovery or cut solver.
use super::*;

struct Prices {
    alpha: u128,
    left: fn(usize, usize) -> usize,
    above: fn(usize, usize) -> usize,
}

fn bit(y: usize, x: usize) -> usize {
    1 << (x * 4 + y)
}

impl Prices {
    fn optimum(&self, mask: usize, costs: &[u128]) -> u128 {
        let anchor = mask.trailing_zeros() as usize;
        let (y, x) = (anchor % 4, anchor / 4);
        let mut best = u128::MAX;
        for bottom in y + 1..=4 {
            for right in x + 1..=4 {
                let mut rect = 0;
                let mut price = self.alpha;
                for i in y..bottom {
                    for j in x..right {
                        rect |= bit(i, j);
                    }
                    if right < 4 && mask & bit(i, right) != 0 {
                        price += (self.left)(right, i) as u128;
                    }
                }
                if rect & mask != rect {
                    continue;
                }
                for j in x..right {
                    if y > 0 && mask & bit(y - 1, j) != 0 {
                        price += (self.above)(y, j) as u128;
                    }
                    if bottom < 4 && mask & bit(bottom, j) != 0 {
                        price += (self.above)(bottom, j) as u128;
                    }
                }
                // Nothing can be occupied in an earlier column.
                best = best.min(price + costs[mask ^ rect]);
            }
        }
        best
    }

    fn surface(&self, mask: usize) -> Vec<Cell> {
        let mut out = Vec::new();
        let occupied = |i, j| mask & bit(i, j) != 0;
        for y in 0..4 {
            for x in 0..4 {
                if occupied(y, x) {
                    let left = (x > 0 && occupied(y, x - 1)).then(|| (self.left)(x, y) as u128);
                    let above = (y > 0 && occupied(y - 1, x)).then(|| (self.above)(y, x) as u128);
                    out.push(Cell {
                        point: [y, x],
                        price: [left, above],
                    });
                }
            }
        }
        out
    }

    fn check(&self, tight: usize, gap: u128) {
        let mut exact = 0;
        let mut largest = 0;
        let mut costs = vec![0u128; 1 << 16];
        for mask in 0..costs.len() {
            if mask > 0 {
                costs[mask] = self.optimum(mask, &costs);
            }
            let cells = self.surface(mask);
            self.check_fringe(mask, &cells, costs[mask]);
            let bound = lower::bound(&cells, self.alpha);
            let mut seen = 0;
            let mut price = 0;
            // A connected component cannot skip an entire row.
            for batch in cells.chunk_by(|a, b| b.point[0] <= a.point[0] + 1) {
                let (tiles, loss) = transfer::tile(batch, self.alpha, true);
                price += loss;
                for [rows, cols] in tiles {
                    for y in rows {
                        for x in cols.clone() {
                            assert_eq!(seen & bit(y, x), 0);
                            seen |= bit(y, x);
                        }
                    }
                }
            }
            assert_eq!(seen, mask);
            assert_eq!(price, costs[mask], "transfer on mask {mask}");
            assert!(bound <= price, "lower bound on mask {mask}");
            exact += usize::from(bound == price);
            largest = largest.max(price - bound);
        }
        assert_eq!((exact, largest), (tight, gap));
    }
}

#[test]
fn all_four_by_four_rectangular_partitions_agree_with_transfer() {
    let one = |_, _| 1;
    let left = |x, y| (x + 2 * y) % 6;
    let above = |y, x| (5 * x + 3 * y + 2) % 8;
    Prices {
        alpha: 1,
        left: one,
        above: one,
    }
    .check(63_738, 3);
    Prices {
        alpha: 3,
        left,
        above: |_, _| 0,
    }
    .check(65_536, 0);
    Prices {
        alpha: 3,
        left,
        above,
    }
    .check(55_521, 11);
    Prices {
        alpha: 0,
        left,
        above,
    }
    .check(53_339, 11);
}

fn adjacent(cells: usize) -> usize {
    ((cells & 0x7777) << 1) | ((cells & 0xeeee) >> 1) | ((cells & 0x0fff) << 4) | (cells >> 4)
}

fn connected(mask: usize) -> bool {
    let mut seen = mask & mask.wrapping_neg();
    loop {
        let wave = seen | adjacent(seen) & mask;
        if wave == seen {
            return seen == mask;
        }
        seen = wave;
    }
}

// Remove all degree-zero and degree-one cells simultaneously. This is
// independent of the queue and its choice of root in a detached tree.
fn core(mut mask: usize) -> usize {
    loop {
        let mut keep = 0;
        for i in 0..16 {
            let pos = 1usize << i;
            if (adjacent(pos) & mask).count_ones() >= 2 {
                keep |= pos;
            }
        }
        if mask & keep == mask {
            return mask;
        }
        mask &= keep;
    }
}

fn cover(mask: usize, transpose: bool) -> Vec<usize> {
    let bit_at = |y, x| if transpose { bit(x, y) } else { bit(y, x) };
    let mut tiles: Vec<usize> = vec![];
    let mut last: [Option<(usize, usize)>; 4] = [None; 4];
    for y in 0..4 {
        let mut next = [None; 4];
        let mut x = 0;
        while x < 4 {
            if mask & bit_at(y, x) == 0 {
                x += 1;
                continue;
            }
            let a = x;
            let mut run = 0;
            while x < 4 && mask & bit_at(y, x) != 0 {
                run |= bit_at(y, x);
                x += 1;
            }
            let id = match last[a] {
                Some((b, id)) if b == x => id,
                _ => {
                    tiles.push(0);
                    tiles.len() - 1
                }
            };
            tiles[id] |= run;
            next[a] = Some((x, id));
        }
        last = next;
    }
    tiles
}

impl Prices {
    // Reward all internal adjacencies. A feasible partition has score
    // alpha per rectangle plus the cost of all occupied adjacencies
    // minus the total internal reward.
    fn inside(&self, mask: usize) -> u128 {
        let mut value = 0;
        for y in 0..4 {
            for x in 0..4 {
                if mask & bit(y, x) == 0 {
                    continue;
                }
                if x > 0 && mask & bit(y, x - 1) != 0 {
                    value += (self.left)(x, y) as u128;
                }
                if y > 0 && mask & bit(y - 1, x) != 0 {
                    value += (self.above)(y, x) as u128;
                }
            }
        }
        value
    }

    fn condition(
        &self,
        mask: usize,
        live: usize,
        allowed: &[usize],
        cache: &mut BTreeMap<usize, u128>,
    ) -> u128 {
        if mask == 0 {
            return 0;
        }
        if let Some(&v) = cache.get(&mask) {
            return v;
        }
        let first = mask.trailing_zeros() as usize;
        let (y, x) = (first % 4, first / 4);
        let mut best = u128::MAX;
        for bottom in y + 1..=4 {
            for right in x + 1..=4 {
                let mut rect = 0;
                for i in y..bottom {
                    for j in x..right {
                        rect |= bit(i, j);
                    }
                }
                if rect & mask != rect || (rect & live != 0 && !allowed.contains(&(rect & live))) {
                    continue;
                }
                let tail = mask ^ rect;
                let edge = self.inside(mask) - self.inside(rect) - self.inside(tail);
                let next = self.condition(tail, live, allowed, cache);
                best = best.min(self.alpha + edge + next);
            }
        }
        cache.insert(mask, best);
        best
    }

    fn check_fringe(&self, mask: usize, cells: &[Cell], optimum: u128) {
        if !connected(mask) {
            return;
        }
        let live = core(mask);
        let Some((patch, count)) = fringe::solve(cells, self.alpha) else {
            assert_eq!(live, mask);
            return;
        };
        assert_eq!(count, (mask ^ live).count_ones() as usize);
        assert!(patch.bound <= optimum && optimum <= patch.cost);
        if live == 0 {
            assert_eq!(patch.cost, patch.bound);
        }
        let mut seen = 0;
        let mut recovered = self.alpha * patch.tiles.len() as u128 + self.inside(mask);
        for [rows, cols] in patch.tiles {
            let mut rect = 0;
            for y in rows {
                for x in cols.clone() {
                    rect |= bit(y, x);
                }
            }
            assert_eq!(seen & rect, 0);
            seen |= rect;
            recovered -= self.inside(rect);
        }
        assert_eq!(seen, mask);
        assert_eq!(recovered, patch.cost);
        let expected = [false, true].map(|transpose| {
            let tiles = cover(live, transpose);
            self.condition(mask, live, &tiles, &mut BTreeMap::new())
        });
        assert_eq!(
            patch.cost,
            expected[0].min(expected[1]),
            "conditional optimum on mask {mask}"
        );
    }
}
