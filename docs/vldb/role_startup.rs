// The registered cursor below is still responsible for every traversal decision.
// This observer records only ordered comparisons, paid events and concurrent bytes.
#[derive(Default)]
struct OwnerOrder {
    sorted: Vec<usize>,
    through: Vec<u128>,
    setup: usize,
    writes: usize,
    width: usize,
}

impl OwnerOrder {
    fn from(axis: &Axis, absent: usize) -> Self {
        let width = axis.groups.len();
        let mut sorted = Vec::new();
        let mut setup = 0;
        let mut writes = 0;
        for endpoint in &axis.nodes {
            let owner = endpoint.class;
            if owner == absent || endpoint.term != axis.groups[&owner].ids[0] {
                continue;
            }
            let (mut lo, mut hi) = (0, sorted.len());
            while lo < hi {
                let mid = lo + (hi - lo) / 2;
                setup += 1;
                if sorted[mid] < owner {
                    lo = mid + 1;
                } else {
                    hi = mid;
                }
            }
            writes += 2 + sorted.len() - lo;
            sorted.insert(lo, owner);
        }
        let mut through = vec![0; sorted.len()];
        let mut bits = 0u128;
        if width <= 128 {
            for endpoint in &axis.nodes {
                let owner = endpoint.class;
                if owner != absent && endpoint.term == axis.groups[&owner].ids[0] {
                    let rank = sorted.binary_search(&owner).unwrap();
                    bits |= 1 << rank;
                    through[rank] = bits;
                }
            }
        }
        assert_eq!(
            sorted.len() + usize::from(axis.groups.contains_key(&absent)),
            width
        );
        Self {
            sorted,
            through,
            setup,
            writes,
            width,
        }
    }
}

fn lower(length: usize) -> u128 {
    u128::MAX.checked_shr(128 - length as u32).unwrap_or(0)
}

#[derive(Clone, Copy, Default)]
struct Work {
    deliveries: usize,
    leaders: usize,
    issued: usize,
    dynamic: usize,
    finger: usize,
    linear: usize,
}

impl Work {
    fn print(self) {
        for field in [
            self.deliveries,
            self.leaders,
            self.issued,
            self.dynamic,
            self.finger,
            self.linear,
        ] {
            print!(" {field}");
        }
    }
}

#[derive(Default)]
struct Saved {
    seen: u128,
    flags: u128,
    position: usize,
}

#[derive(Default)]
struct Observer {
    ranks: [OwnerOrder; 2],
    wide: bool,
    costs: Work,
    active: [usize; 2],
    occupied: usize,
    capacity: usize,
    frontier: Vec<Vec<[usize; 2]>>,
    probes: Traffic,
    dynamic: Traffic,
    first: Option<([usize; 2], Work)>,
    repay: Option<usize>,
    stable: Option<usize>,
}

fn slots(n: usize) -> usize {
    match n {
        0 => 0,
        1..=3 => 3,
        _ => 7 * n.div_ceil(7).next_power_of_two(),
    }
}

impl Observer {
    fn start(&mut self, demand: &Demand, absent: usize) {
        self.ranks = [&demand.right, &demand.left].map(|axis| OwnerOrder::from(axis, absent));
        self.wide = self.ranks.iter().any(|order| order.width > 128);
        if !self.wide && self.setup() == 0 {
            self.repay = Some(0);
            self.stable = Some(0);
        }
    }

    fn setup(&self) -> usize {
        if self.wide {
            0
        } else {
            self.ranks[0].setup + self.ranks[1].setup
        }
    }

    fn sample(&mut self) {
        let [a, b] = self.active;
        if self.frontier.len() <= a {
            self.frontier.resize_with(a + 1, Vec::new);
        }
        if self.frontier[a].len() <= b {
            self.frontier[a].resize(b + 1, [0; 2]);
        }
        let record = &mut self.frontier[a][b];
        record[0] = record[0].max(self.occupied);
        record[1] = record[1].max(self.capacity);
    }

    fn enter(&mut self, d: usize) {
        self.active[d] += 1;
        self.occupied += 16;
        self.capacity += 16 * slots(1);
        self.sample();
    }

    fn leave(&mut self, d: usize, cursor: Cursor) {
        self.active[d] -= 1;
        self.occupied -= 16 * cursor.seen.len() + 8 * cursor.labels.len();
        self.capacity -= 16 * slots(cursor.seen.len()) + 8 * slots(cursor.labels.len());
        self.sample();
    }

    fn observe(&mut self, d: usize, owner: usize, x: usize, state: &mut Saved) {
        self.costs.deliveries += 1;
        if self.wide || owner != x {
            return;
        }
        self.costs.leaders += 1;
        let order = &self.ranks[d];
        let mask = lower(order.sorted.len());
        let missing = mask & !state.seen;
        let live = missing & !state.flags;
        assert_eq!(live, missing & !lower(state.position));
        let (new, next) = self.probes.ask(live, &order.sorted, x);
        let other = self.dynamic.ask(missing, &order.sorted, x);
        assert_eq!(new, other.0);
        let unsearched = new.map_or(missing, |i| order.through[i] & missing);
        self.costs.linear += unsearched.count_ones() as usize;
        state.flags = (state.flags & state.seen) | (lower(next) & missing);
        state.position = next;
        if let Some(i) = new {
            assert_ne!(state.flags & (1 << i), 0);
            state.seen |= 1 << i;

            self.costs.issued += 1;
        }
        self.costs.finger = (self.probes.comparisons + self.probes.probes) as usize;
        self.costs.dynamic = (self.dynamic.comparisons + self.dynamic.probes) as usize;
        if self.costs.linear >= self.setup() + self.costs.finger {
            self.repay.get_or_insert(self.costs.leaders);
            self.stable.get_or_insert(self.costs.leaders);
        } else {
            self.stable = None;
        }
    }

    fn emit(&self) {
        let setup = self.setup();
        let moves = if self.wide {
            0
        } else {
            self.ranks[0].writes + self.ranks[1].writes
        };
        let first = self.first.unwrap_or_default();
        print!(
            " {} {} {} {} {} {} {} {} {}",
            self.ranks[0].width,
            self.ranks[1].width,
            setup,
            moves,
            u8::from(self.first.is_some()),
            first.0[0],
            first.0[1],
            self.repay.map_or(0, |x| x + 1),
            self.stable.map_or(0, |x| x + 1)
        );
        self.costs.print();
        first.1.print();
        for (a, rows) in self.frontier.iter().enumerate() {
            for (b, &[x, y]) in rows.iter().enumerate() {
                if x != 0 {
                    print!(" {a} {b} {} {}", x / 8, y / 8);
                }
            }
        }
        println!();
    }
}

impl Cursor {
    fn acquire(&mut self, root: Endpoint, d: usize, counts: &mut Counters) {
        if self.seen.is_empty() {
            counts.observer.enter(d);
        }
        self.raw_acquire(root, d, counts);
    }

    fn step(
        &mut self,
        graph: &Graph,
        d: usize,
        mode: Mode,
        meet: bool,
        counts: &mut Counters,
    ) -> Option<usize> {
        let before = [self.seen.len(), self.labels.len()];
        let hit = self.raw_step(graph, d, mode, meet, counts);
        let prices = &mut counts.observer;
        if let Some(x) = hit {
            let owner = graph.key(mode, 1 - d, x);
            prices.observe(d, owner, x, &mut self.saved);
            let now = [self.seen.len(), self.labels.len()];
            if now != before {
                for ((old, new), size) in before.into_iter().zip(now).zip([16, 8]) {
                    prices.occupied += size * (new - old);
                    prices.capacity += size * (slots(new) - slots(old));
                }
                prices.sample();
            }
        } else {
            self.saved.position = 0;
            self.saved.flags = 0;
        }
        hit
    }
}

impl Run<'_> {
    fn pair(
        &mut self,
        demand: &Demand,
        cursors: &mut [HashMap<usize, Cursor>; 2],
        s: Endpoint,
        t: Endpoint,
    ) {
        if let Some(due) = demand.amount(s, t, true) {
            let before = self.log.events;
            self.log.pairs += 1;
            self.log.cells += usize::from(due > 0);
            if self.decide(cursors, s, t) && due > 0 {
                self.log.mass += due;
                let observer = &mut self.log.observer;
                observer
                    .first
                    .get_or_insert((self.log.events, observer.costs));
            }
            self.log.reuse += usize::from(before == self.log.events);
        }
    }

    fn emit(mut self, demand: &Demand) {
        if !self.guard {
            return;
        }
        self.log.observer.start(demand, self.g.minimum.len());
        let [left, right] = [demand.left.endpoints(true), demand.right.endpoints(true)];
        let mut cursors = [HashMap::new(), HashMap::new()];
        let diagonal: u128 = demand.diagonal.values().sum();
        self.log.mass = diagonal;
        if self.policy == Policy::Reverse {
            for &t in &right {
                let group = &demand.right.groups[&t.class];
                if t.term != group.ids[0] {
                    continue;
                }
                for &s in &left {
                    for &y in right.iter().filter(|p| p.class == t.class) {
                        self.pair(demand, &mut cursors, s, y);
                    }
                }
                if let Some(cursor) = cursors[1].remove(&t.class) {
                    self.log.observer.leave(1, cursor);
                }
            }
        } else {
            for &s in &left {
                for &t in &right {
                    self.pair(demand, &mut cursors, s, t);
                }
                let group = &demand.left.groups[&s.class];
                if s.term == group.ids[group.selected - 1] {
                    if let Some(cursor) = cursors[0].remove(&s.class) {
                        self.log.observer.leave(0, cursor);
                    }
                }
            }
        }
        let c = self.log;
        print!(
            "{:?} {:?} {} {} {} {} {} {} {} {} {} {} {} {} {}",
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
            demand.collisions
        );
        c.observer.emit();
    }
}
