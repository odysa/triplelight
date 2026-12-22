// During the prefix all registrations on a cursor are in encounter
// order. Check the exact advice needed to recover the saved position.
#[derive(Default, Clone, Copy)]
struct Prelude {
    issued: usize,
    in_use: usize,
    saved: usize,
    prepared: usize,
    extra: usize,
    cursors: usize,
}

impl Prelude {
    fn print(&self) {
        print!(
            " {} {} {} {} {} {}",
            self.issued, self.in_use, self.saved, self.prepared, self.extra, self.cursors
        );
    }

    fn arrive(
        &mut self,
        amount: usize,
        number: usize,
        oracle: &OwnerOrder,
        state: &Saved,
        active: usize,
        live: u128,
        issue: Option<usize>,
        x: usize,
    ) {
        if self.prepared != 0 {
            return;
        }
        let seen = state.seen.count_ones() as usize;
        let old = (state.seen & !state.flags).count_ones() as usize;
        let prefix = |length: usize| {
            if length == 0 {
                0
            } else {
                oracle.through[oracle.permutation[length - 1]]
            }
        };
        let reached = prefix(seen);
        let prior = prefix(old);
        let pos = if seen == old {
            0
        } else {
            1 + oracle.permutation[seen - 1]
        };
        let missing = lower(oracle.sorted.len()) & !reached;
        assert_eq!(reached, state.seen);
        assert_eq!(state.flags, (reached ^ prior) | (lower(pos) & missing));
        assert_eq!(live, missing & !lower(pos));
        let Some(&rank) = oracle.permutation.get(seen) else {
            assert_eq!((issue, amount), (None, 0));
            return;
        };
        if x == oracle.sorted[rank] {
            assert_eq!(issue, Some(rank));
            assert!(amount > 0);
            self.saved += amount - 1;
            self.issued += 1;
            self.in_use += 1;
        } else {
            self.prepared = number;
            self.extra = usize::from(!asked(&oracle.sorted, live, rank, x));
            self.cursors = active;
        }
    }
}

// Return whether the optional early comparison is reused at the switch.
fn asked(keys: &[usize], live: u128, target: usize, x: usize) -> bool {
    if live == 0 {
        return false;
    }
    let mut lo = live.trailing_zeros() as usize;
    let mut hi = 127 - live.leading_zeros() as usize;
    if target == lo {
        return true;
    }
    if x <= keys[lo] {
        return false;
    }
    if target == hi {
        return true;
    }
    if x >= keys[hi] || live.count_ones() <= 2 {
        return false;
    }
    lo += 1;
    while lo < hi {
        let mid = (lo + hi) / 2;
        if mid == target {
            return true;
        }
        match x.cmp(&keys[mid]) {
            Ordering::Less => hi = mid,
            Ordering::Greater => lo = mid + 1,
            Ordering::Equal => break,
        }
    }
    false
}
