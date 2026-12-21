// First selected owners use one permanent reached bit each. A selected
// literal larger than its owner also has one static position, sorted by ID.
#[derive(Default, Clone, Copy)]
struct Pending([u128; 2]);

impl Pending {
    fn size(self) -> u64 {
        self.0.iter().map(|n| u64::from(n.count_ones())).sum()
    }

    fn first(self) -> Option<usize> {
        let [small, large] = self.0;
        if small != 0 {
            Some(small.trailing_zeros() as usize)
        } else if large != 0 {
            Some(128 + large.trailing_zeros() as usize)
        } else {
            None
        }
    }

    fn enable(&mut self, i: usize) {
        self.0[i / 128] |= 1 << (i % 128);
    }

    fn contains(self, i: usize) -> bool {
        self.0[i / 128] & (1 << (i % 128)) != 0
    }
}

#[derive(Default)]
struct Schedule {
    marks: Vec<usize>,
    initial: Vec<Pending>,
}

impl Schedule {
    fn new(axis: &Axis, keys: &[usize]) -> Self {
        let mut slots = Vec::new();
        for (i, &key) in keys.iter().enumerate() {
            let owner = &axis.groups[&key];
            for &z in &owner.ids[..owner.selected] {
                assert!(key <= z);
                if z != key {
                    slots.push((z, i));
                }
            }
        }
        slots.sort_unstable();
        let mut initial = vec![Pending::default(); keys.len()];
        for (index, &(_, i)) in slots.iter().enumerate() {
            initial[i].enable(index);
        }
        Self {
            marks: slots.into_iter().map(|p| p.0).collect(),
            initial,
        }
    }

    fn check(&self, keys: &[usize], cursor: &Cursor, target: Endpoint) {
        let state = &cursor.position;
        let reached = keys
            .binary_search(&target.class)
            .is_ok_and(|i| state.seen & (1 << i) != 0);
        let waiting = self
            .marks
            .binary_search(&target.term)
            .is_ok_and(|i| state.pending.contains(i));
        assert_eq!(reached && !waiting, cursor.direct(target, true));
    }
}

#[derive(Default)]
struct Sweep {
    raised: u64,
    crossed: u64,
    closed: u64,
    failed: u64,
    checks: u64,
}

impl Sweep {
    fn emit(&mut self, pending: &mut Pending, marks: &[usize], x: usize) {
        while let Some(i) = pending.first() {
            if x < marks[i] {
                self.failed += 1;
                break;
            }
            let part = &mut pending.0[i / 128];
            *part &= *part - 1;
            self.crossed += 1;
        }
    }

    fn introduce(&mut self, pending: &mut Pending, add: Pending) {
        self.raised += add.size();
        for i in 0..2 {
            assert_eq!(pending.0[i] & add.0[i], 0);
            pending.0[i] |= add.0[i];
        }
    }

    fn end(&mut self, pending: &mut Pending) {
        self.closed += pending.size();
        *pending = Pending::default();
    }

    fn print(&self, remaining: u64, schedules: &[Schedule; 2]) {
        assert_eq!(self.raised, self.crossed + self.closed + remaining);
        print!(
            " {} {} {} {} {} {} {} {}",
            schedules[0].marks.len(),
            schedules[1].marks.len(),
            self.raised,
            self.crossed,
            self.closed,
            remaining,
            self.failed,
            self.checks
        );
    }
}
