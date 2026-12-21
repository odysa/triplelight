// Reconstruct the positive arrival multiset from terminal queue states.
// All requests use the frozen guard, including the tests a fold can omit.

#[derive(Default)]
struct Counts {
    leaders: [u64; 2],
    aliases: [u64; 2],
    ends: usize,
}

impl Run<'_> {
    fn inspect(&self, d: usize, goals: &Axis, cursors: HashMap<usize, Cursor>, stats: &mut Counts) {
        let g = self.g;
        for (_, mut cursor) in cursors {
            let mut seen = HashSet::new();
            let mut list = |root: usize, end: usize| {
                seen.clear();
                for &x in &g.lists[d][root][..end] {
                    let owner = g.key(self.mode, 1 - d, x);
                    let next = g.key(self.mode, d, x);
                    let live = next < g.minimum.len();
                    let leader = x == owner;
                    let keep = match self.mode {
                        Mode::Raw | Mode::Group => true,
                        Mode::Coalesced => g.minimum[x],
                        Mode::Cells => leader || (live && g.minimum[x]),
                        Mode::Marks => (live && seen.insert(next)) || leader,
                    };
                    if keep {
                        let i = usize::from(goals.groups.contains_key(&owner));
                        if leader {
                            stats.leaders[i] += 1;
                        } else {
                            // In a sorted list this owner had to arrive earlier.
                            assert!(owner < x && cursor.first.contains_key(&owner));
                            stats.aliases[i] += 1;
                        }
                    }
                }
            };
            // Exactly one list may be suspended. Remove every queued origin
            // before treating the residual discovery set as completed lists.
            if let Some(&root) = cursor.pending.front() {
                list(root, cursor.index);
            }
            for key in cursor.pending {
                assert!(cursor.seen.remove(&key));
            }
            stats.ends += cursor.seen.len();
            for root in cursor.seen {
                list(root, g.lists[d][root].len());
            }
        }
    }

    fn emit(mut self, demand: &Demand) {
        if !self.guard {
            return;
        }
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
                    self.log.reuse += usize::from(old == self.log.events);
                }
            }
        }
        let [left, right] = state;
        let mut counts = Counts::default();
        self.inspect(0, &demand.right, left, &mut counts);
        self.inspect(1, &demand.left, right, &mut counts);
        let c = self.log;
        assert_eq!(counts.ends, c.ends);
        assert_eq!(
            counts.leaders.iter().chain(&counts.aliases).sum::<u64>(),
            (c.events[0] + c.events[1] - c.ends) as u64
        );
        println!(
            "{:?} {:?} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {}",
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
            counts.leaders[0],
            counts.leaders[1],
            counts.aliases[0],
            counts.aliases[1],
            u8::from(demand.left.groups.len().max(demand.right.groups.len()) > 128)
        );
    }
}
