use super::*;
use std::collections::BTreeMap;

fn inputs(axis: usize) -> Frontier {
    (0..axis)
        .map(|i| {
            let mut mask = 0;
            for subset in 1..1usize << axis {
                if subset & (1 << i) != 0 {
                    mask |= 1u64 << subset;
                }
            }
            (i as u64, mask)
        })
        .collect()
}

#[derive(Default)]
struct World {
    min: [u64; 4],
    max: [u64; 4],
    count: u64,
}

impl World {
    fn offer(&mut self, reach: [u64; 4]) {
        if self.count == 0 {
            self.min = reach;
        }
        for (i, v) in reach.into_iter().enumerate() {
            self.min[i] &= v;
            self.max[i] |= v;
        }
        self.count += 1;
    }
}

#[test]
fn exact_for_every_relation_in_the_relaxed_occupancy_model() {
    // Ignore the additional fact that each global extremum must occur.
    // All 4 by 3 Boolean matrices, all lane subsets and both directions.
    let bounds = Entry {
        bytes: 88,
        low: [0, 7, 0],
        high: [3, 7, 2],
    };
    for side in 0..2 {
        let front = inputs([4, 3][side]);
        let mut worlds = BTreeMap::new();
        for raw in 1..4096u32 {
            let mut footprint = 0u128;
            let mut result = [0u64; 4];
            for j in 0..12 {
                if raw & (1 << j) == 0 {
                    continue;
                }
                let positions = [j / 3, j % 3];
                footprint |= 1u128 << ((positions[0] / 2) + 2 * (positions[1] / 2));
                result[positions[1 - side]] |= front[&(positions[side] as u64)];
            }
            worlds
                .entry((footprint, u64::from(raw.count_ones())))
                .or_insert_with(World::default)
                .offer(result);
        }
        let mut strict = 0;
        for ((key, n), want) in worlds {
            let parts = Screen::quadrants(key).products(bounds, 7, side);
            let d = parts.miss_budget(n).unwrap();
            let mut low = Frontier::default();
            let mut high = [0u64; 4];
            let mut counter = Claims::default();
            let mut work = Work::default();
            let mut status = Verdict::default();
            for (x, y, joint) in parts.regions() {
                let mut action = Transfer {
                    front: &front,
                    out: &mut low,
                    bill: &mut counter,
                    work: &mut work,
                };
                let facts = action.facts(x, joint, Some(d));
                for [a, b] in y.intervals() {
                    high[a as usize..=b as usize].fill(facts.possible);
                }
                action.project(y, facts, true, false, &mut status);
            }
            let got = std::array::from_fn(|i| low.get(&(i as u64)).copied().unwrap_or(0));
            assert_eq!((got, high), (want.min, want.max));
            assert_eq!(status.required, got != high);
            strict += u64::from(counter.surplus > 0 && want.count > 1);
        }
        assert!(strict > 0);
    }
}

#[test]
fn no_arithmetic_wrap_on_unsigned_square_or_short_output() {
    let e = Entry {
        bytes: 75,
        low: [0, 2, 0],
        high: [u64::MAX, 2, u64::MAX],
    };
    let rows = Screen::default().products(e, 2, 0);
    let missing = rows.miss_budget(1).unwrap();
    assert!(missing > u128::from(u64::MAX));
    let front = Frontier::from([(0, 7), (u64::MAX, 1)]);
    let mut out = Frontier::new();
    let mut stats = Claims::default();
    let mut work = Work::default();
    let mut transfer = Transfer {
        front: &front,
        out: &mut out,
        bill: &mut stats,
        work: &mut work,
    };
    let (x, y, joint) = rows.regions().next().unwrap();
    let facts = transfer.facts(x, joint, Some(missing));
    assert_eq!((facts.possible, facts.frequent, facts.occupied), (7, 0, 0));
    let mut status = Verdict::default();
    transfer.project(y, facts, true, true, &mut status);
    assert!(status.required && out.is_empty());
}
