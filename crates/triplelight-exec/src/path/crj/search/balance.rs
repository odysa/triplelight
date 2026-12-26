//! A single funded bit per delivery, decided from the selected cell key.
//! The clock controls progress only. Reachability uses the rolling proof.
use super::super::Verdict;
use super::{Meter, Mode, Scheduler, Searches, Space, Table, UNBOUND};

#[derive(Default)]
pub(super) struct Clock {
    demands: u64,
    stride: u64,
    selected: u64,
    distinct: u64,
    opposite: u64,
    idle_fresh: u64,
    paid_repeat: u64,
    // Some(count) selects a meeting-only cap. None is v10.
    blocked: Option<u64>,
}

/// Prospective F and U, previous R. A tied product is idle. An exact
/// square on the cap is allowed. Widen before multiplying either side.
fn ceiling_choice(f: u64, u: u64, r: u64, m: u64) -> (bool, bool) {
    // MAX * (MAX + 1) already exceeds any product F * U.
    let Some(next) = r.checked_add(1) else {
        return (false, false);
    };
    let next = u128::from(next);
    let u = u128::from(u);
    if u128::from(r) * next >= u128::from(f) * u {
        return (false, false);
    }
    // The left square always fits. A positive right-side overflow
    // necessarily exceeds it, so the cap cannot block this request.
    let allowed = (u * u)
        .checked_mul(u128::from(m))
        .is_none_or(|cap| next * next <= cap);
    (allowed, !allowed)
}

impl Clock {
    pub(super) fn new(ceiling: bool) -> Self {
        Self {
            blocked: ceiling.then_some(0),
            ..Self::default()
        }
    }

    fn start(&mut self, demands: u64) -> Option<()> {
        // A batch cannot acquire a second census or revise it after a win.
        if self.stride != 0 || self.selected != 0 {
            return None;
        }
        self.demands = demands;
        self.stride = demands.saturating_sub(1).isqrt() + 1;
        Some(())
    }

    pub(super) fn fund(&mut self, fresh: bool) -> Option<bool> {
        if self.stride == 0 {
            return None;
        }
        self.advance(fresh, self.demands)
    }

    /// A rolling cursor's first paid cell need not be globally fresh.
    /// Count its root for this bid, even if the delivery settles it.
    pub(super) fn fund_online(&mut self, fresh: bool, first: bool) -> Option<bool> {
        if self.stride != 0 || self.blocked.is_none() {
            return None;
        }
        let paid_roots = self.demands.checked_add(u64::from(first))?;
        self.advance(fresh, paid_roots)
    }

    pub(super) fn close_online(&self, meter: &mut Meter) -> Option<()> {
        meter.online_close(self.report(), self.blocked?)
    }

    fn advance(&mut self, fresh: bool, demands: u64) -> Option<bool> {
        if demands == 0 {
            return None;
        }
        let selected = self.selected.checked_add(1)?;
        let distinct = self.distinct.checked_add(u64::from(fresh))?;
        let (target, blocked) = if self.blocked.is_some() {
            let (pay, blocked) = ceiling_choice(selected, distinct, self.opposite, demands);
            (self.opposite.checked_add(u64::from(pay))?, blocked)
        } else {
            (distinct.max(selected.div_ceil(self.stride)), false)
        };
        let paired = self.opposite < target;
        // A single bit regardless of how quickly the product changes.
        if self.opposite.checked_add(u64::from(paired))? != target {
            return None;
        }
        selected.checked_add(target)?;
        if blocked {
            *self.blocked.as_mut()? += 1
        }
        self.demands = demands;
        self.selected = selected;
        self.distinct = distinct;
        self.opposite = target;
        self.idle_fresh += u64::from(fresh && !paired);
        self.paid_repeat += u64::from(!fresh && paired);
        Some(paired)
    }

    fn report(&self) -> [u64; 7] {
        [
            self.demands,
            self.stride,
            self.selected,
            self.distinct,
            self.opposite,
            self.idle_fresh,
            self.paid_repeat,
        ]
    }
}

impl Searches<'_> {
    /// The ordinary staged row filter interns each demand once in first
    /// occurrence order. No publisher is visible before its own verdict.
    pub(super) fn schedule_balance(
        &mut self,
        table: &mut Table<Verdict>,
        mode: Mode,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<()> {
        let reverse = mode.certificate_direction()?;
        let n = u32::try_from(table.len()).ok()?;
        let mut goal = None;
        let mut count = 0u64;
        for i in 0..n {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let (s, t) = table.demand(i);
            if s == UNBOUND || t == UNBOUND || table.answer(i).is_some() {
                return None;
            }
            let g = if reverse { s } else { t };
            if goal.replace(g).is_some_and(|prior| prior != g) {
                return None;
            }
            count += u64::from(self.p.is_some() && (s != t || self.domain.is_none()));
        }
        let Scheduler::Balance(_, clock) = &mut self.scheduler else {
            return None;
        };
        clock.start(count)?;
        let solved = (|| {
            for i in 0..n {
                if i.is_multiple_of(4096) {
                    space.check()
                }
                let pair = table.demand(i);
                let proof = self.resolve(pair, mode, None, None, meter, space)?;
                meter.decide(pair, proof, space)?;
                table.commit(i, proof.yes());
            }
            Some(())
        })();
        // Preserve attempted counters even after a mid-round refusal.
        let Scheduler::Balance(_, clock) = &self.scheduler else {
            return None;
        };
        meter.balance_close(clock.report(), clock.blocked)?;
        solved
    }
}

#[cfg(test)]
mod tests {
    use super::{Clock, ceiling_choice};

    #[test]
    fn online_first_delivery_may_revisit_a_previously_paid_posting() {
        let mut c = Clock::new(true);
        assert_eq!(c.fund_online(true, false), None);
        for i in 0..7 {
            assert_eq!(c.fund_online(true, i == 0), Some(true))
        }
        assert_eq!(c.report(), [1, 0, 7, 7, 7, 0, 0]);
        // A second root starts with a repeated cell. Count it despite
        // a tied product leaving the opposite search stationary.
        assert_eq!(c.fund_online(false, true), Some(false));
        assert_eq!(c.report(), [2, 0, 8, 7, 7, 0, 0]);
        assert_eq!(c.fund_online(false, false), Some(true));
        assert_eq!(c.report(), [2, 0, 9, 7, 8, 0, 1]);
        assert_eq!(c.start(3), None);

        let mut fixed = Clock::new(true);
        fixed.start(3).unwrap();
        assert_eq!(fixed.fund_online(true, true), None);
        assert_eq!(Clock::new(false).fund_online(true, true), None);
    }

    #[test]
    fn ceiling_product_ties_cap_equality_and_full_width_arithmetic() {
        assert_eq!(ceiling_choice(8, 7, 7, 2), (false, false));
        assert_eq!(ceiling_choice(9, 7, 7, 2), (true, false));
        assert_eq!(ceiling_choice(12, 3, 5, 4), (true, false));
        assert_eq!(ceiling_choice(13, 7, 9, 2), (false, true));
        let n = u64::MAX;
        assert_eq!(ceiling_choice(n, n, n, 2), (false, false));
        assert_eq!(ceiling_choice(n, n, n - 1, 1), (true, false));
        assert_eq!(ceiling_choice(n, n, n - 1, 2), (true, false));
        assert_eq!(ceiling_choice(n, n, n - 1, n), (true, false));
        // Failed total-event addition must not move either cursor.
        let mut clock = Clock::new(true);
        clock.start(1).unwrap();
        clock.selected = n / 2;
        clock.distinct = n / 2;
        clock.opposite = n / 2;
        let before = clock.report();
        assert_eq!(clock.fund(true), None);
        assert_eq!(clock.report(), before);
        assert_eq!(clock.blocked, Some(0));
    }

    #[test]
    fn ceiling_scc_blocks_the_tenth_reverse_delivery_twice() {
        let mut clock = Clock::new(true);
        clock.start(2).unwrap();
        let mut product = 0u64;
        for f in 1..=14u64 {
            let u = f.min(7);
            if product * (product + 1) < f * u {
                product += 1
            }
            assert_eq!(clock.fund(f <= 7), Some(f <= 7 || f == 9 || f == 11));
        }
        assert_eq!(clock.report(), [2, 2, 14, 7, 9, 0, 2]);
        assert_eq!(clock.blocked, Some(2));
        assert_eq!((7 + clock.opposite, 7 + product), (16, 17));
    }

    #[test]
    fn classifies_fresh_and_repeat_in_both_funding_states() {
        // A shared posting (four keys) occurs three times before a fresh
        // posting. With four demands, stride two, R then leads U by two.
        let mut clock = Clock::default();
        assert_eq!(clock.fund(true), None);
        clock.start(4).unwrap();
        assert_eq!(clock.start(9), None);
        let expected = [
            true, true, true, true, false, false, false, false, true, false, true, false, true,
            false, true,
        ];
        for (i, paired) in expected.into_iter().enumerate() {
            assert_eq!(clock.fund(!(4..12).contains(&i)), Some(paired));
        }
        assert_eq!(clock.report(), [4, 2, 15, 7, 8, 1, 2]);
    }
}
