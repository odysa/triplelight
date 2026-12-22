// Frequency-only observer for opaque leader comparisons, independent of the worker.

#[derive(Default)]
struct Profile(HashMap<[usize; 5], u64>);

impl Traffic {
    fn price(&self) -> u64 {
        self.comparisons + self.probes
    }
}

impl Profile {
    fn add(
        &mut self,
        masks: [u128; 2],
        keys: &[Rank],
        x: usize,
        exact: Option<Rank>,
        next: Rank,
        costs: [u64; 2],
    ) {
        let [unseen, live] = masks;
        let [d, f] = costs;
        let active = live.count_ones() as usize;
        let (n, m, y) = if active <= 2 {
            (0, active, 0)
        } else {
            let lo = live.trailing_zeros() as usize;
            let hi = 127 - live.leading_zeros() as usize;
            let n = hi + 1 - unseen.trailing_zeros() as usize;
            let m = hi + 1 - lo;
            let y = if x < keys[lo] {
                0
            } else if x > keys[hi] {
                2 * m
            } else if let Some(i) = exact {
                2 * (i - lo) + 1
            } else {
                assert!(lo < next && next <= hi);
                2 * (next - lo)
            };
            (n, m, y)
        };
        *self.0.entry([n, m, y, d as usize, f as usize]).or_default() += 1;
    }

    fn write(&self) {
        let mut ordered = self.0.iter().collect::<Vec<_>>();
        ordered.sort_unstable_by_key(|(shape, _)| **shape);
        print!(" |");
        for ([n, m, y, d, f], c) in ordered {
            print!(" {n} {m} {y} {d} {f} {c}");
        }
    }
}
