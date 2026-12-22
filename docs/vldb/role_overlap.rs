// Paused Meeting probes. Extend the frozen graph reader and guarded cursor.
// Only the undiscovered order of an already-built hash set is left free.

#[derive(Default)]
struct Budget {
    fresh: usize,
    scans: usize,
    successful: usize,
    seen: usize,
    capacity: usize,
    common: usize,
    low: usize,
    high: usize,
    insertion: usize,
    ascending: usize,
    descending: usize,
    reverse: usize,
    journals: Vec<Vec<usize>>,
    live: usize,
    reserved: usize,
    occupied: usize,
    steady: usize,
    transient: usize,
    grows: usize,
    copied: usize,
    roots: usize,
    headers: usize,
}

impl Budget {
    fn resume(&mut self, record: &Record, large: &Cursor, d: usize, root: usize) -> bool {
        let order = &record.order;
        let small = &record.c;
        let n = order.len();
        assert_eq!(n, small.labels.len());
        let mut journal = vec![d, root, n, large.labels.len(), small.labels.capacity()];
        self.scans += 1;
        self.seen += n;
        self.capacity += small.labels.capacity();
        let mut least = usize::MAX;
        let mut greatest = 0;
        for (i, &x) in order.iter().enumerate() {
            if large.labels.contains(&x) {
                journal.push(i + 1);
                least = least.min(x);
                greatest = greatest.max(x);
            }
        }
        self.journals.push(journal);
        let ranks = &self.journals.last().unwrap()[5..];
        let count = ranks.len();
        self.common += count;
        if count == 0 {
            self.low += n;
            self.high += n;
            self.insertion += n;
            self.reverse += n;
            self.ascending += n;
            self.descending += n;
            return false;
        }
        self.successful += 1;
        self.low += 1;
        self.high += n + 1 - count;
        self.insertion += ranks[0];
        self.reverse += n + 1 - ranks[count - 1];
        self.ascending += 1 + order.iter().filter(|&&x| x < least).count();
        self.descending += 1 + order.iter().filter(|&&x| x > greatest).count();
        true
    }

    fn check(&mut self, hit: Option<usize>, other: &Cursor) -> bool {
        hit.is_some_and(|id| {
            self.fresh += 1;
            other.labels.contains(&id)
        })
    }
}

#[derive(Default)]
struct Record {
    c: Cursor,
    order: Vec<usize>,
}

impl Record {
    fn open(&mut self, run: &mut Run<'_>, d: usize, root: Endpoint, q: &mut Budget) {
        if self.c.seen.is_empty() {
            q.roots += 1;
            q.headers = q.headers.max(q.roots);
        }
        self.c.acquire(root, d, &mut run.log);
    }
    fn take(&mut self, run: &mut Run<'_>, d: usize, q: &mut Budget) -> Option<usize> {
        let x = self.c.step(run.g, d, run.mode, false, &mut run.log)?;
        if self.c.labels.insert(x) {
            let old = self.order.capacity();
            self.order.push(x);
            q.live += 1;
            q.occupied = q.occupied.max(q.live);
            let cap = self.order.capacity();
            if cap > old {
                q.transient = q.transient.max(q.reserved + cap);
                q.reserved += cap - old;
                q.steady = q.steady.max(q.reserved);
                q.grows += 1;
                q.copied += old;
            }
            Some(x)
        } else {
            None
        }
    }
}

impl Run<'_> {
    fn visit(
        &mut self,
        states: &mut [HashMap<usize, Record>; 2],
        budget: &mut Budget,
        left: Endpoint,
        right: Endpoint,
    ) -> bool {
        let [a, b] = states;
        let f = a.entry(left.class).or_default();
        f.open(self, 0, left, budget);
        if f.c.direct(right, true) || f.c.exhausted() {
            return f.c.direct(right, true);
        }
        let r = b.entry(right.class).or_default();
        r.open(self, 1, right, budget);
        if r.c.direct(left, true) || r.c.exhausted() {
            return r.c.direct(left, true);
        }
        let overlap = if f.order.len() <= r.order.len() {
            budget.resume(f, &r.c, 0, left.class)
        } else {
            budget.resume(r, &f.c, 1, right.class)
        };
        if overlap {
            self.log.meetings += 1;
            return true;
        }
        loop {
            let x = f.take(self, 0, budget);
            let y = r.take(self, 1, budget);
            if f.c.direct(right, true) || r.c.direct(left, true) {
                return true;
            }
            if f.c.exhausted() || r.c.exhausted() {
                return false;
            }
            if budget.check(x, &r.c) || budget.check(y, &f.c) {
                self.log.meetings += 1;
                return true;
            }
        }
    }

    fn emit(mut self, demand: &Demand) {
        if !self.guard || self.policy != Policy::Meeting {
            return;
        }
        let mut budget = Budget::default();
        let mut states = [HashMap::new(), HashMap::new()];
        let left = demand.left.endpoints(true);
        let right = demand.right.endpoints(true);
        let diagonal: u128 = demand.diagonal.values().sum();
        self.log.mass = diagonal;
        for &s in &left {
            for &t in &right {
                if let Some(due) = demand.amount(s, t, true) {
                    self.log.cells += usize::from(due > 0);
                    self.log.pairs += 1;
                    let old = self.log.events;
                    if self.visit(&mut states, &mut budget, s, t) {
                        self.log.mass += due;
                    }
                    self.log.reuse += usize::from(old == self.log.events);
                }
            }
            let unit = &demand.left.groups[&s.class];
            if unit.ids[unit.selected - 1] == s.term {
                if let Some(record) = states[0].remove(&s.class) {
                    budget.live -= record.order.len();
                    budget.reserved -= record.order.capacity();
                    budget.roots -= 1;
                }
            }
        }
        let l = self.log;
        let q = budget;
        print!(
            "{:?} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {}",
            self.mode,
            u8::from(demand.star),
            l.mass,
            diagonal,
            l.cells,
            l.pairs,
            l.events[0],
            l.events[1],
            l.starts[0],
            l.starts[1],
            l.ends,
            l.meetings,
            l.reuse,
            demand.collisions,
            left.len(),
            right.len(),
            q.fresh,
            q.scans,
            q.successful,
            q.seen,
            q.capacity,
            q.common,
            q.low,
            q.high,
            q.insertion,
            q.ascending,
            q.descending
        );
        println!(
            " {} {} {} {} {} {} {}|{:?}",
            q.reverse, q.occupied, q.steady, q.transient, q.grows, q.copied, q.headers, q.journals
        );
    }
}
