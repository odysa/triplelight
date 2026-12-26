//! One batch clock. F counts selected deliveries, U counts their distinct
//! posting cells and R counts funded deliveries on the shared opposite side.
#[derive(Default, Clone, Copy, Debug, PartialEq, Eq)]
pub(super) struct Clock {
    f: u64,
    u: u64,
    r: u64,
}

// Compare the two adjacent prices using prospective F,U and prior R.
// Widen before adding one, even if R is already the maximal u64.
fn fund(f: u64, u: u64, r: u64) -> bool {
    let r = u128::from(r);
    r * (r + 1) < u128::from(f) * u128::from(u)
}

impl Clock {
    pub(super) fn advance(&mut self, fresh: bool) -> Option<bool> {
        let f = self.f.checked_add(1)?;
        let u = self.u.checked_add(u64::from(fresh))?;
        let paired = fund(f, u, self.r);
        let r = self.r.checked_add(u64::from(paired))?;
        // The physical event meter also needs room for both deliveries.
        // Decline before opening a round. Never correct a prior choice.
        f.checked_add(r)?;
        if u > r || r > f { return None }
        *self = Self { f, u, r };
        Some(paired)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn strict_ties_and_full_width_products() {
        assert!(fund(1, 1, 0));
        assert!(!fund(6, 5, 5));
        assert!(fund(9, 7, 7));
        let m = u64::MAX;
        assert!(!fund(m, m, m));
        assert!(!fund(m, m - 1, m - 1));
        assert!(fund(m, m, m - 1));
        // A tie fits the final event. A paired round would overflow.
        let n = m / 2;
        let mut clock = Clock { f: n, u: n, r: n };
        let saved = clock;
        assert_eq!(clock.advance(true), None);
        assert_eq!(clock, saved);
        assert_eq!(clock.advance(false), Some(false));
        assert_eq!(clock.f + clock.r, m);
        let saved = clock;
        assert_eq!(clock.advance(false), None);
        assert_eq!(clock, saved);
    }

    #[test]
    fn short_histories_choose_the_cheaper_adjacent_integer_with_no_catchup() {
        for bits in 0..(1u32 << 12) {
            let mut clock = Clock::default();
            for i in 0..=12 {
                let fresh = i == 0 || bits & (1 << (i - 1)) != 0;
                let old = clock.r;
                let buy = clock.advance(fresh).unwrap();
                let Clock { f, u, r } = clock;
                // Compare (F+n)(U+n)/n at n=old and n=old+1.
                let numerator = |n| (f + n) * (u + n);
                let cheaper = old == 0 || numerator(old + 1) * old < numerator(old) * (old + 1);
                assert_eq!(buy, cheaper);
                assert_eq!(r, old + u64::from(buy));
                assert!(u <= r && r <= f);
                assert!(!fresh || buy);
            }
        }
    }
}
