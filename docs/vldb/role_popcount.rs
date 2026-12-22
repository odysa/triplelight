// Price the new stopping threshold after an entire *unfolded* selected row.
// The previous event tape and demand arithmetic come from role_guard_prices.rs.

#[derive(Default)]
struct Suffix {
    rows: usize,
    slots: usize,
    identities: usize,
    cells: usize,
    hits: usize,
    capacity: usize,
    credited: usize,
    amount: u128,
}

impl Suffix {
    fn price(
        &mut self,
        demand: &Demand,
        s: Endpoint,
        targets: &[Endpoint],
        cursor: &Cursor,
        mask: bool,
    ) {
        // Count demand owners by inspecting the whole opposite factor.
        // No rank, residual payment map or generation table is simulated.
        let hits = demand
            .right
            .groups
            .keys()
            .filter(|k| cursor.first.contains_key(k))
            .count();
        let capacity = if mask {
            hits
        } else {
            match hits {
                0 => 0,
                1..=3 => 3,
                _ => 7 * hits.div_ceil(7).next_power_of_two(),
            }
        };
        if targets.len() <= capacity + 1 {
            return;
        }
        self.rows += 1;
        self.slots += targets.len();
        self.hits += hits;
        self.capacity += capacity;
        for &t in targets {
            let Some(due) = demand.amount(s, t, true) else {
                self.identities += 1;
                continue;
            };
            if due > 0 {
                self.cells += 1;
                if cursor.direct(t, true) {
                    self.credited += 1;
                    self.amount += due;
                }
            }
        }
    }
}

impl Run<'_> {
    fn emit(mut self, demand: &Demand) {
        if !self.guard {
            return;
        }
        let left = demand.left.endpoints(true);
        let right = demand.right.endpoints(true);
        let widths = [demand.left.groups.len(), demand.right.groups.len()];
        let mask = widths.iter().all(|&n| n <= 128);
        let mut state = [HashMap::new(), HashMap::new()];
        let mut prices = Suffix::default();
        self.log.mass = demand.diagonal.values().sum();
        for &s in &left {
            // The position after the last forward advance is exactly the
            // candidate cut if the forward cursor ends exhausted. It is zero
            // for a promoted source whose first row already exhausted.
            let mut cut = 0;
            for (i, &t) in right.iter().enumerate() {
                if let Some(due) = demand.amount(s, t, true) {
                    let before = self.log.events;
                    self.log.pairs += 1;
                    self.log.cells += usize::from(due > 0);
                    if self.decide(&mut state, s, t) {
                        self.log.mass += due;
                    }
                    self.log.reuse += usize::from(before == self.log.events);
                    if before[0] != self.log.events[0] {
                        cut = i + 1;
                    }
                }
            }
            if let Some(f) = state[0].get(&s.class).filter(|f| f.exhausted()) {
                assert!(cut > 0 || s.term != demand.left.groups[&s.class].ids[0]);
                prices.price(demand, s, &right[cut..], f, mask);
            }
        }
        let log = self.log;
        println!(
            "{:?} {:?} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {}",
            self.mode,
            self.policy,
            u8::from(demand.star),
            log.mass,
            demand.diagonal.values().sum::<u128>(),
            log.cells,
            log.pairs,
            log.events[0],
            log.events[1],
            log.starts[0],
            log.starts[1],
            log.ends,
            log.meetings,
            log.reuse,
            demand.collisions,
            left.len(),
            right.len(),
            widths[0],
            widths[1],
            prices.rows,
            prices.slots,
            prices.identities,
            prices.cells,
            prices.hits,
            prices.capacity,
            prices.credited,
            prices.amount
        );
    }
}
