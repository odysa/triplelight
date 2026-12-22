// Profile lookup types at acquisitions, row tests and retirements.
// Use the exact G14 positive search. Skip only a proved closed suffix.
#[derive(Default)]
struct Access {
    state: [HashMap<usize, Cursor>; 2],
    counts: [[[usize; 3]; 2]; 3],
    skipped: [usize; 2],
}

impl Access {
    fn lookup(&mut self, kind: usize, d: usize, key: usize) -> Option<&Cursor> {
        let value = self.state[d].get(&key);
        self.counts[kind][d][value.map_or(0, |c| 1 + usize::from(c.exhausted()))] += 1;
        value
    }

    fn retire(&mut self, d: usize, key: usize) {
        self.lookup(2, d, key);
        self.state[d].remove(&key);
    }
}

impl Run<'_> {
    fn observe(&mut self, a: &mut Access, demand: &Demand, s: Endpoint, t: Endpoint) -> bool {
        let Some(due) = demand.amount(s, t, true) else {
            return false;
        };
        let need_r = match self.policy {
            Policy::Reverse => true,
            policy => {
                let f = a.lookup(0, 0, s.class);
                policy != Policy::Forward && !f.is_some_and(|c| c.exhausted() || c.direct(t, true))
            }
        };
        if need_r {
            a.lookup(0, 1, t.class);
        }
        let before = self.log.events;
        self.log.pairs += 1;
        self.log.cells += usize::from(due != 0);
        if self.decide(&mut a.state, s, t) {
            self.log.mass += due;
        }
        self.log.reuse += usize::from(self.log.events == before);
        self.log.events[0] != before[0]
    }

    fn emit(mut self, demand: &Demand) {
        if !self.guard || demand.left.groups.len().max(demand.right.groups.len()) > 128 {
            return;
        }
        let mut a = Access::default();
        let left = demand.left.endpoints(true);
        let right = demand.right.endpoints(true);
        self.log.mass = demand.diagonal.values().sum();
        if self.policy == Policy::Reverse {
            for t in &right {
                if demand.right.groups[&t.class].ids[0] != t.term {
                    continue;
                }
                for s in &left {
                    for y in right.iter().filter(|y| y.class == t.class) {
                        self.observe(&mut a, demand, *s, *y);
                    }
                }
                a.retire(1, t.class);
            }
        } else {
            for &x in &left {
                let group = &demand.left.groups[&x.class];
                let mut check = group.ids[0] != x.term;
                for (i, &y) in right.iter().enumerate() {
                    let len = right.len() - i;
                    if check && len > 1 {
                        if let Some(f) = a.lookup(1, 0, x.class).filter(|f| f.exhausted()) {
                            let hits = f
                                .first
                                .keys()
                                .filter(|c| demand.right.groups.contains_key(c))
                                .count();
                            if len > 1 + hits {
                                for &t in &right[i..] {
                                    if let Some(due) = demand.amount(x, t, true) {
                                        if f.direct(t, true) {
                                            self.log.mass += due;
                                        }
                                    }
                                }
                                a.skipped[0] += 1;
                                a.skipped[1] += len;
                                break;
                            }
                        }
                    }
                    check = self.observe(&mut a, demand, x, y);
                }
                if group.ids[group.selected - 1] == x.term {
                    a.retire(0, x.class);
                }
            }
        }
        let c = self.log;
        assert_eq!(c.starts, [a.counts[0][0][0], a.counts[0][1][0]]);
        print!(
            "{:?} {:?} {} {}",
            self.mode,
            self.policy,
            u8::from(demand.star),
            c.mass
        );
        for x in [
            c.pairs,
            c.cells,
            c.reuse,
            c.events[0],
            c.events[1],
            c.starts[0],
            c.starts[1],
            c.meetings,
            c.ends,
            a.skipped[0],
            a.skipped[1],
            demand.collisions,
        ] {
            print!(" {x}");
        }
        for value in a.counts.into_iter().flatten().flatten() {
            print!(" {value}");
        }
        println!();
    }
}
