// Observe growth and release at their exact positions on the frozen overlap traversal.
// The measured worker and its counters are outside this program.

#[derive(Default, Clone, Copy)]
struct Slot {
    n: usize,
    hash: usize,
    order: usize,
    wide: [bool; 4],
}

#[derive(Default)]
struct Profile {
    used: usize,
    reserved: usize,
    occupied: usize,
    steady: usize,
    staged: usize,
    hash_first: usize,
    hold_old: usize,
    grows: usize,
    moved: usize,
    copied_bytes: usize,
    lifts: usize,
    converted: usize,
}

fn size(wide: bool) -> usize {
    if wide {
        8
    } else {
        4
    }
}

impl Profile {
    fn change(&mut self, old: Slot, new: Slot, i: usize) {
        let prev = size(old.wide[i]);
        let next = size(new.wide[i]);
        let before = 2 * prev * old.hash;
        let after = 2 * next * new.hash;
        self.used = self.used - 2 * prev * old.n + 2 * next * new.n;
        self.reserved = self.reserved - before + after;
        self.occupied = self.occupied.max(self.used);
        self.steady = self.steady.max(self.reserved);
        if after > before {
            let rest = self.reserved - after;
            let vector_first = rest + before + next * new.hash;
            self.staged = self.staged.max(self.reserved).max(vector_first);
            assert!(self.staged <= self.steady);
            self.hash_first = self.hash_first.max(self.reserved + prev * old.hash);
            self.hold_old = self.hold_old.max(self.reserved + before);
            self.grows += 1;
            self.moved += old.n;
            self.copied_bytes += old.n * next;
            if next > prev {
                self.lifts += 1;
                self.converted += old.n;
            }
        }
    }

    fn columns(&self) -> [usize; 10] {
        [
            self.occupied,
            self.steady,
            self.staged,
            self.hash_first,
            self.hold_old,
            self.grows,
            self.moved,
            self.copied_bytes,
            self.lifts,
            self.converted,
        ]
    }
}

#[derive(Default)]
struct Monitor {
    domain: u64,
    cut: [usize; 4],
    inserts: usize,
    max_cursor: usize,
    hash: usize,
    baseline: usize,
    ordinary: usize,
    default_growth: usize,
    vectors: usize,
    profiles: [Profile; 4],
}

impl Monitor {
    fn new(g: &Graph) -> Self {
        let terms = g.ranks.len();
        let domain = g.ranks.keys().fold(0u64, |s, x| s | x);
        assert_eq!(domain & 0x0fff_ffff_f000_0000, 0);
        Self {
            domain,
            cut: [terms, terms.saturating_sub(1), terms / 2, 0],
            ..Self::default()
        }
    }

    fn append(&mut self, slot: &mut Slot, x: usize, hash: usize, order: usize) {
        let old = *slot;
        slot.n += 1;
        slot.hash = hash;
        slot.order = order;
        assert!(hash == old.hash || hash >= 2 * old.hash);
        assert!(order >= slot.n && hash >= slot.n);
        self.inserts += 1;
        self.max_cursor = self.max_cursor.max(slot.n);
        for (i, cut) in self.cut.iter().enumerate() {
            slot.wide[i] |= x >= *cut;
        }
        self.replace(old, *slot);
    }

    fn replace(&mut self, old: Slot, next: Slot) {
        self.hash = self.hash - old.hash + next.hash;
        self.vectors = self.vectors - old.order + next.order;
        self.baseline = self.baseline.max(8 * self.hash);
        self.ordinary = self.ordinary.max(8 * (self.hash + self.vectors));
        let overlap = if next.order > old.order { old.order } else { 0 };
        self.default_growth = self
            .default_growth
            .max(8 * (self.hash + self.vectors + overlap));
        for (i, p) in self.profiles.iter_mut().enumerate() {
            p.change(old, next, i);
        }
    }

    fn report(&self) {
        let totals = [
            self.domain,
            self.cut[0] as u64,
            self.inserts as u64,
            self.max_cursor as u64,
            self.baseline as u64,
            self.ordinary as u64,
            self.default_growth as u64,
        ];
        let rows: Vec<_> = self.profiles.iter().map(Profile::columns).collect();
        println!("|[{:?},{:?}]", totals, rows);
    }
}
