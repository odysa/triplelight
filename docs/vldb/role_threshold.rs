// The forecast driver adds this observer to the frozen raw cursor. The
// observer never changes a delivery or a result used to choose the next pivot.

use std::cmp::Ordering;

type Rank = usize;

#[derive(Default)]
struct Traffic {
    empty: u64,
    exterior: u64,
    boundary: u64,
    gap: u64,
    interior: u64,
    comparisons: u64,
    probes: u64,
    exact: u64,
}

impl Traffic {
    fn ask(&mut self, ranks: u128, keys: &[usize], x: usize) -> (Option<Rank>, Rank) {
        let stop = keys.len();
        if ranks == 0 {
            self.empty += 1;
            return (None, stop);
        }
        let lo = ranks.trailing_zeros() as usize;
        let hi = 127 - ranks.leading_zeros() as usize;
        self.comparisons += 1;
        match x.cmp(&keys[lo]) {
            Ordering::Less => {
                self.exterior += 1;
                return (None, lo);
            }
            Ordering::Equal => {
                self.boundary += 1;
                return (Some(lo), lo + 1);
            }
            Ordering::Greater => {}
        }
        if lo == hi {
            self.exterior += 1;
            return (None, stop);
        }
        self.comparisons += 1;
        match x.cmp(&keys[hi]) {
            Ordering::Greater => {
                self.exterior += 1;
                return (None, stop);
            }
            Ordering::Equal => {
                self.boundary += 1;
                return (Some(hi), stop);
            }
            Ordering::Less => {}
        }
        if ranks.count_ones() == 2 {
            self.gap += 1;
            return (None, hi);
        }
        // The two boundary keys are already priced. Search the original
        // sorted array between them, including any inactive interior slots.
        self.interior += 1;
        let (mut left, mut right) = (lo + 1, hi);
        while left < right {
            self.probes += 1;
            let i = left + (right - left) / 2;
            match x.cmp(&keys[i]) {
                Ordering::Less => right = i,
                Ordering::Greater => left = i + 1,
                Ordering::Equal => {
                    self.exact += 1;
                    let found = (ranks & (1 << i) != 0).then_some(i);
                    return (found, i + 1);
                }
            }
        }
        (None, left)
    }

    fn print(&self) {
        print!(
            " {} {} {} {} {} {} {} {}",
            self.empty,
            self.exterior,
            self.boundary,
            self.gap,
            self.interior,
            self.comparisons,
            self.probes,
            self.exact
        );
    }
}

// Alternative probes for the same interior search. The two extreme
// keys are known to bracket x and carry no additional charge here.
fn gallop(keys: &[Rank], lo: usize, hi: usize, x: usize) -> (Option<Rank>, usize, u64) {
    let (mut left, mut right, mut jump) = (lo + 1, hi, 1);
    let mut probes = 0;
    while lo + jump < right {
        let i = lo + jump;
        probes += 1;
        match x.cmp(&keys[i]) {
            Ordering::Less => {
                right = i;
                break;
            }
            Ordering::Equal => return (Some(i), i + 1, probes),
            Ordering::Greater => {
                left = i + 1;
                jump *= 2;
            }
        }
    }
    while left < right {
        let i = left + (right - left) / 2;
        probes += 1;
        match x.cmp(&keys[i]) {
            Ordering::Less => right = i,
            Ordering::Equal => return (Some(i), i + 1, probes),
            Ordering::Greater => left = i + 1,
        }
    }
    (None, left, probes)
}

#[derive(Default)]
struct Position {
    seen: u128,
    next: u8,
    pending: Pending,
}

#[derive(Default)]
struct Survey {
    keys: [Vec<Rank>; 2],
    wide: bool,
    leaders: u64,
    accepted: u64,
    issued: u64,
    aliases: u64,
    allowance: u64,
    gallops: u64,
    leaps: u64,
    gallop_limit: u64,
    fixed: Traffic,
    dynamic: Traffic,
    finger: Traffic,
    schedule: [Schedule; 2],
    sweep: Sweep,
}

impl Survey {
    fn begin(&mut self, demand: &Demand, empty: usize) {
        self.keys = [&demand.right, &demand.left].map(|factor| {
            self.wide |= factor.groups.len() > 128;
            let mut keys: Vec<_> = factor
                .groups
                .keys()
                .copied()
                .filter(|&i| i < empty)
                .collect();
            keys.sort_unstable();
            keys
        });
        if !self.wide {
            self.schedule = [
                Schedule::new(&demand.right, &self.keys[0]),
                Schedule::new(&demand.left, &self.keys[1]),
            ];
        }
    }

    fn observe(&mut self, d: usize, owner: usize, x: usize, state: &mut Position) {
        if self.wide {
            return;
        }
        self.sweep
            .emit(&mut state.pending, &self.schedule[d].marks, x);
        if x != owner {
            self.aliases += 1;
            return;
        }
        self.leaders += 1;
        let keys = &self.keys[d];
        let all = u128::MAX
            .checked_shr((128 - keys.len()) as u32)
            .unwrap_or(0);
        let live = all ^ state.seen;
        let pending = live & u128::MAX.checked_shl(state.next.into()).unwrap_or(0);
        let (answer, _) = self.fixed.ask(all, keys, x);
        let new = answer.filter(|&i| live & (1 << i) != 0);
        self.accepted += u64::from(answer.is_some());
        self.issued += u64::from(new.is_some());
        assert_eq!(self.dynamic.ask(live, keys, x).0, new);
        let before = self.finger.interior;
        let (found, cursor) = self.finger.ask(pending, keys, x);
        assert_eq!(found, new);
        assert!(cursor >= state.next as usize && cursor <= keys.len());
        if before != self.finger.interior {
            let lo = pending.trailing_zeros() as usize;
            let hi = 127 - pending.leading_zeros() as usize;
            let (exact, end, probes) = gallop(keys, lo, hi, x);
            assert_eq!((exact, end), (answer, cursor));
            let distance = end - lo;
            let limit = 1 + 2 * distance.next_power_of_two().ilog2() as u64;
            assert!(distance > 0 && probes <= limit);
            self.gallops += probes;
            self.leaps += distance as u64;
            self.gallop_limit += limit;
        }
        state.next = cursor as u8;
        if let Some(i) = new {
            state.seen |= 1 << i;
            self.sweep
                .introduce(&mut state.pending, self.schedule[d].initial[i]);
        }
    }
}

impl Cursor {
    fn step(
        &mut self,
        g: &Graph,
        d: usize,
        mode: Mode,
        meet: bool,
        count: &mut Counters,
    ) -> Option<usize> {
        let fresh = self.index == 0;
        let value = self.raw_step(g, d, mode, meet, count);
        let stats = &mut count.survey;
        if fresh && !stats.wide {
            let width = stats.keys[d].len() - self.position.seen.count_ones() as usize;
            stats.allowance += width.saturating_sub(2) as u64;
        }
        if let Some(x) = value {
            stats.observe(d, g.key(mode, 1 - d, x), x, &mut self.position);
        } else {
            self.position.next = 0;
            stats.sweep.end(&mut self.position.pending);
        }
        value
    }
}

impl Run<'_> {
    fn emit(mut self, demand: &Demand) {
        if !self.guard {
            return;
        }
        self.log.survey.begin(demand, self.g.minimum.len());
        let mut state = [HashMap::new(), HashMap::new()];
        let right = demand.right.endpoints(true);
        self.log.mass = demand.diagonal.values().sum();
        for s in demand.left.endpoints(true) {
            for &t in &right {
                if let Some(due) = demand.amount(s, t, true) {
                    let old = self.log.events;
                    self.log.pairs += 1;
                    self.log.cells += usize::from(due > 0);
                    if self.decide(&mut state, s, t) {
                        self.log.mass += due;
                    }
                    let q = &mut self.log.survey;
                    if !q.wide {
                        for (d, a, b) in [(0, s, t), (1, t, s)] {
                            if let Some(c) = state[d].get(&a.class) {
                                q.schedule[d].check(&q.keys[d], c, b);
                                q.sweep.checks += 1;
                            }
                        }
                    }
                    self.log.reuse += usize::from(old == self.log.events);
                }
            }
        }
        let c = self.log;
        let q = c.survey;
        print!(
            "{:?} {:?} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {}",
            self.mode,
            self.policy,
            u8::from(demand.star),
            c.mass,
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
            u8::from(q.wide),
            q.keys[0].len(),
            q.keys[1].len(),
            q.leaders,
            q.accepted,
            q.issued,
            q.aliases,
            q.allowance
        );
        let pushes: usize = state
            .iter()
            .flat_map(|role| role.values())
            .map(|cursor| cursor.labels.len())
            .sum();
        print!(" {} {} {} {}", q.gallops, q.leaps, q.gallop_limit, pushes);
        let remaining: u64 = state
            .iter()
            .flat_map(|role| role.values())
            .map(|cursor| cursor.position.pending.size())
            .sum();
        q.sweep.print(remaining, &q.schedule);
        q.fixed.print();
        q.dynamic.print();
        q.finger.print();
        println!();
    }
}
