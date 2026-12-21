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
