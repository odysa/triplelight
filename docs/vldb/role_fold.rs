// The driver includes the exact cursor from the registered G14 forecast.
// No worker code, image bytes or measured counters enter these estimates.

#[derive(Default)]
struct Fold {
    checks: usize,
    rows: usize,
    slots: usize,
    identities: usize,
    cells: usize,
    hits: usize,
    capacity: usize,
    credited: usize,
    amount: u128,
}

impl Fold {
    // Observe the *unskipped* control. Price a suffix by enumerating its
    // literal slots, independently of the proposed class-table scan.
    fn suffix(
        &mut self,
        demand: &Demand,
        f: &Cursor,
        x: Endpoint,
        remaining: &[Endpoint],
        narrow: bool,
    ) -> bool {
        let hits = if narrow {
            f.first
                .keys()
                .filter(|key| demand.right.groups.contains_key(key))
                .count()
        } else {
            f.first.len()
        };
        let capacity = match hits {
            0 => 0,
            1..=3 => 3,
            4..=7 => 7,
            _ => 7 * hits.div_ceil(7).next_power_of_two(),
        };
        if !narrow {
            assert_eq!(f.first.capacity(), capacity);
        }
        if remaining.len() <= capacity + 1 {
            return false;
        }
        self.rows += 1;
        self.slots += remaining.len();
        self.hits += hits;
        self.capacity += capacity;
        for &y in remaining {
            let Some(due) = demand.amount(x, y, true) else {
                self.identities += 1;
                continue;
            };
            self.cells += usize::from(due > 0);
            if due > 0 && f.first.contains_key(&y.class) {
                self.credited += 1;
                self.amount += due;
            }
        }
        true
    }
}

impl Run<'_> {
    fn emit(mut self, demand: &Demand) {
        if !self.guard {
            return;
        }
        let mut state = [HashMap::new(), HashMap::new()];
        let mut meter = meter::Replay::new(self.mode, self.policy, demand);
        let left = demand.left.endpoints(true);
        let right = demand.right.endpoints(true);
        let mut folds: [Fold; 2] = Default::default();
        let diagonal: u128 = demand.diagonal.values().sum();
        self.log.mass = diagonal;
        for &s in &left {
            let mut skipped = [false; 2];
            let mut lookup = demand.left.groups[&s.class].ids[0] != s.term;
            let eligible = self.policy != Policy::Reverse;
            for (i, &t) in right.iter().enumerate() {
                if eligible && lookup && right.len() - i > 1 {
                    for (j, stats) in folds.iter_mut().enumerate() {
                        if !skipped[j] {
                            stats.checks += 1;
                            if let Some(f) =
                                state[0].get(&s.class).filter(|f: &&Cursor| f.exhausted())
                            {
                                skipped[j] = stats.suffix(demand, f, s, &right[i..], j != 0);
                            }
                        }
                    }
                }
                lookup = false;
                if let Some(due) = demand.amount(s, t, true) {
                    let old = self.log.events;
                    self.log.pairs += 1;
                    self.log.cells += usize::from(due > 0);
                    if self.decide(&mut state, s, t) {
                        self.log.mass += due;
                    }
                    if skipped[0] || skipped[1] {
                        assert_eq!(old, self.log.events);
                    }
                    meter.pivot(
                        self.g,
                        [s, t],
                        &state,
                        std::array::from_fn(|i| self.log.events[i] - old[i]),
                    );
                    lookup = old[0] != self.log.events[0];
                    self.log.reuse += usize::from(old == self.log.events);
                }
            }
            meter.retire(s, demand);
        }
        let rejected = meter.rejected;
        let c = self.log;
        print!(
            "{:?} {:?} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {}",
            self.mode,
            self.policy,
            u8::from(demand.star),
            c.mass,
            diagonal,
            c.cells,
            c.pairs,
            c.events[0],
            c.events[1],
            c.starts[0],
            c.starts[1],
            c.ends,
            c.meetings,
            c.reuse,
            demand.collisions,
            left.len(),
            right.len(),
            rejected
        );
        for f in folds {
            print!(
                " {} {} {} {} {} {} {} {} {}",
                f.checks,
                f.rows,
                f.slots,
                f.identities,
                f.cells,
                f.hits,
                f.capacity,
                f.credited,
                f.amount
            );
        }
        for price in meter.peak {
            print!(" {}", price);
        }
        println!();
    }
}
