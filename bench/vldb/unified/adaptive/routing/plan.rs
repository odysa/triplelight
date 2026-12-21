//! An ordered block of at most 256 distinct targets. At a node one
//! interval may bridge gaps in fragment support. The gap fees add,
//! and a tree recurrence decides which adjacent targets share a cover.
use super::super::Prices;

pub(super) const BLOCK: usize = 256;

pub(super) struct Target {
    pub(super) id: u64,
    pub(super) fragments: Vec<u32>,
    pub(super) visits: u16,
}

struct Leaf {
    high: u64,
    ranges: Vec<[u32; 2]>,
}

struct Plan {
    support: Vec<u32>,
    n: u128,
    cost: u128,
    leaves: Vec<Leaf>,
}

fn union(a: &[u32], b: &[u32]) -> Vec<u32> {
    let mut out = Vec::with_capacity(a.len() + b.len());
    let (mut i, mut j) = (0, 0);
    while i < a.len() || j < b.len() {
        let left = a.get(i).copied().unwrap_or(u32::MAX);
        let right = b.get(j).copied().unwrap_or(u32::MAX);
        out.push(left.min(right));
        i += usize::from(left <= right);
        j += usize::from(right <= left);
    }
    out
}

pub(super) struct Model {
    interval: u128,
    interval_read: u128,
    leaf: u128,
    probe: u128,
    search: u128,
    count: u128,
}

impl Model {
    pub(super) fn new(p: Prices, width: usize, fragments: usize) -> Self {
        let b = u128::from(p.stored_byte);
        let a = u128::from(p.build_record);
        let r = u128::from(p.read_byte);
        let d = u128::from(p.decode_word);
        let w = 2 * width as u128;
        Self {
            interval: w * b + a,
            interval_read: w * r + d,
            leaf: 16 * b + a,
            probe: 4 * (8 * r + d) + u128::from(p.cache_line) + u128::from(p.page_io),
            search: 8 * r + d,
            count: fragments as u128,
        }
    }

    fn cover(&self, support: &[u32], n: u128) -> (u128, Vec<[u32; 2]>) {
        let fee = self.interval + n * self.interval_read;
        let step = n * self.probe;
        let mut cost = self.leaf + fee + step * support.len() as u128;
        let mut out = Vec::new();
        let mut first = support[0];
        for pair in support.windows(2) {
            let gap = u128::from(pair[1] - pair[0] - 1) * step;
            if gap > fee {
                out.push([first, pair[0]]);
                first = pair[1];
                cost += fee;
            } else {
                cost += gap;
            }
        }
        out.push([first, *support.last().unwrap()]);
        (cost, out)
    }

    fn choose(&self, keys: &[Target]) -> Plan {
        let high = keys.last().unwrap().id;
        if keys.len() == 1 {
            let support = keys[0].fragments.clone();
            let n = u128::from(keys[0].visits);
            let (cost, ranges) = self.cover(&support, n);
            return Plan {
                support,
                n,
                cost,
                leaves: vec![Leaf { high, ranges }],
            };
        }
        let (a, b) = keys.split_at(keys.len() / 2);
        let mut left = self.choose(a);
        let right = self.choose(b);
        let support = union(&left.support, &right.support);
        let n = left.n + right.n;
        let (leaf, ranges) = self.cover(&support, n);
        let split = left.cost + right.cost;
        if leaf <= split {
            Plan {
                support,
                n,
                cost: leaf,
                leaves: vec![Leaf { high, ranges }],
            }
        } else {
            left.leaves.extend(right.leaves);
            Plan {
                support,
                n,
                cost: split,
                leaves: left.leaves,
            }
        }
    }

    pub(super) fn block(
        &self,
        keys: &[Target],
        emit: &mut impl FnMut(u64, &[[u32; 2]]),
    ) -> (u128, u128) {
        let answer = self.choose(keys);
        for leaf in answer.leaves {
            emit(leaf.high, &leaf.ranges);
        }
        (answer.n, answer.cost)
    }

    pub(super) fn admit(&self, n: u128, cost: u128, targets: usize) -> bool {
        let depth = targets.ilog2() as u128 + 1;
        self.leaf + cost + n * self.search * depth < n * self.probe * self.count
    }
}

#[test]
fn compare_dyadic_splits_against_all_fragment_supersets() {
    for trial in 0..2048u64 {
        let mut state = trial + 9;
        let mut random = || {
            state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
            state >> 32
        };
        let price = Prices {
            stored_byte: (random() % 53 + 1) as u16,
            ..Prices::default()
        };
        let keys: Vec<_> = (0..4)
            .map(|id| {
                let mask = 1 + random() % 31;
                let fragments = (0..5).filter(|&i| mask >> i & 1 == 1).collect();
                Target {
                    id,
                    fragments,
                    visits: (random() % 27) as u16,
                }
            })
            .collect();
        let leaf = |rows: &[Target]| {
            let mut required = 0u32;
            let mut n = 0u128;
            for row in rows {
                n += u128::from(row.visits);
                for &v in &row.fragments {
                    required |= 1 << v;
                }
            }
            let b = u128::from(price.stored_byte);
            (1..32u32)
                .filter(|&s| s & required == required)
                .map(|s| {
                    let runs = u128::from((s & !(s << 1)).count_ones());
                    16 * b + 8 + runs * (2 * b + 8 + 6 * n) + n * 64 * u128::from(s.count_ones())
                })
                .min()
                .unwrap()
        };
        let half = |rows: &[Target]| leaf(rows).min(leaf(&rows[..1]) + leaf(&rows[1..]));
        let expected = leaf(&keys).min(half(&keys[..2]) + half(&keys[2..]));
        let model = Model::new(price, 1, 5);
        let mut start = 0;
        let (_, cost) = model.block(&keys, &mut |high, ranges| {
            for row in &keys[start..=high as usize] {
                for &f in &row.fragments {
                    assert!(ranges.iter().any(|&[a, b]| a <= f && f <= b));
                }
            }
            start = high as usize + 1;
        });
        assert_eq!(start, 4);
        assert_eq!(cost, expected);
    }
}
