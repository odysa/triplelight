// Only map transitions start a segment. Ranks are first-encounter ordinals
// in the supplied factors, independent of the image or class labels.
#[derive(Default)]
struct Segment {
    code: usize,
    first: [usize; 2],
    peak: [usize; 2],
}

struct Roster {
    rank: HashMap<usize, usize>,
    bills: HashMap<usize, [usize; 2]>,
    closed: HashSet<usize>,
}

impl Roster {
    fn new(axis: &Axis) -> Self {
        let mut rank = HashMap::new();
        for x in &axis.nodes {
            let pos = rank.len();
            rank.entry(x.class).or_insert(pos);
        }
        Self {
            rank,
            bills: HashMap::new(),
            closed: HashSet::new(),
        }
    }
}

struct Trace {
    state: [HashMap<usize, Cursor>; 2],
    maps: [Roster; 2],
    cuts: Vec<Segment>,
    live: [usize; 2],
    widths: [usize; 2],
}

fn charge([s, l]: [usize; 2]) -> [usize; 2] {
    let buckets = |n: usize| match n {
        0 => 0,
        1..=3 => 3,
        _ => 7 * n.div_ceil(7).next_power_of_two(),
    };
    [2 * s + l, 2 * buckets(s) + buckets(l)]
}

impl Trace {
    fn new(demand: &Demand) -> Self {
        let maps = [&demand.left, &demand.right].map(Roster::new);
        let widths = [maps[0].rank.len(), maps[1].rank.len()];
        Self {
            state: Default::default(),
            maps,
            cuts: vec![Segment::default()],
            live: [0; 2],
            widths,
        }
    }

    fn bill(&mut self, d: usize, key: usize, charge: [usize; 2], transition: Option<usize>) {
        let old = self.maps[d].bills.insert(key, charge).unwrap_or([0; 2]);
        for i in 0..2 {
            self.live[i] = self.live[i] - old[i] + charge[i];
        }
        if let Some(action) = transition {
            let code = 256 * (1 + 2 * action + d) + self.maps[d].rank[&key];
            self.cuts.push(Segment {
                code,
                first: self.live,
                peak: self.live,
            });
        } else {
            let max = &mut self.cuts.last_mut().unwrap().peak;
            for (total, bill) in max.iter_mut().zip(self.live) {
                *total = (*total).max(bill);
            }
        }
    }

    fn snapshot(&mut self, keys: [usize; 2], paid: [usize; 2]) {
        for (d, &key) in keys.iter().enumerate() {
            if self.state[d].contains_key(&key) && !self.maps[d].bills.contains_key(&key) {
                self.bill(d, key, charge([1, 0]), Some(0));
            }
        }
        // Before the last advance on each side, discovery only grows.
        // The last advances themselves can remove either or both bodies.
        for (d, &key) in keys.iter().enumerate() {
            if paid[d] > 0 {
                let previous = self.state[d][&key].previous;
                self.bill(d, key, charge(previous), None);
            }
        }
        for (d, &key) in keys.iter().enumerate() {
            if paid[d] > 0 {
                let c = &self.state[d][&key];
                if c.exhausted() {
                    assert!(self.maps[d].closed.insert(key));
                    self.bill(d, key, [0; 2], Some(1));
                } else {
                    let value = charge([c.seen.len(), c.labels.len()]);
                    self.bill(d, key, value, None);
                }
            }
        }
    }

    fn retire(&mut self, d: usize, key: usize) {
        if self.state[d].remove(&key).is_some() {
            self.bill(d, key, [0; 2], Some(2));
        }
    }
}

impl Run<'_> {
    fn record(&mut self, trace: &mut Trace, demand: &Demand, s: Endpoint, t: Endpoint) {
        if let Some(due) = demand.amount(s, t, true) {
            let old = self.log.events;
            self.log.pairs += 1;
            self.log.cells += usize::from(due > 0);
            if self.decide(&mut trace.state, s, t) {
                self.log.mass += due;
            }
            self.log.reuse += usize::from(old == self.log.events);
            let paid = std::array::from_fn(|i| self.log.events[i] - old[i]);
            trace.snapshot([s.class, t.class], paid);
        }
    }

    fn emit(mut self, demand: &Demand) {
        if !self.guard {
            return;
        }
        let mut trace = Trace::new(demand);
        if trace.widths.into_iter().max().unwrap() > 128 {
            return;
        }
        let left = demand.left.endpoints(true);
        let right = demand.right.endpoints(true);
        let diagonal: u128 = demand.diagonal.values().sum();
        self.log.mass = diagonal;
        if self.policy == Policy::Reverse {
            for t in &right {
                if demand.right.groups[&t.class].ids[0] != t.term {
                    continue;
                }
                for s in &left {
                    for y in right.iter().filter(|y| y.class == t.class) {
                        self.record(&mut trace, demand, *s, *y);
                    }
                }
                trace.retire(1, t.class);
            }
        } else {
            for s in &left {
                for t in &right {
                    self.record(&mut trace, demand, *s, *t);
                }
                let group = &demand.left.groups[&s.class];
                if group.ids[group.selected - 1] == s.term {
                    trace.retire(0, s.class);
                }
            }
        }
        let c = self.log;
        print!(
            "{:?} {:?} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {}",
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
            trace.widths[0],
            trace.widths[1]
        );
        for cut in trace.cuts {
            print!(
                " {} {} {} {} {}",
                cut.code, cut.first[0], cut.first[1], cut.peak[0], cut.peak[1]
            );
        }
        println!();
    }
}
