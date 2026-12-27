//! An affine cell bill splits into a private allowance for each delivery
//! and a common allowance for the first read. Every comparison is exact,
//! including ties when the radicand is a square.
use super::{Attempt, Calibration, Pair, Record, Refusal, Space, Table, TermId, UNBOUND};
use std::cmp::Ordering;

// a + b sqrt(d). Overflow refuses the entire speculative batch. The
// difference of two i32 coefficients fits i64. Squaring that difference
// and multiplying by d < 2^35 needs fewer than 100 bits.
#[derive(Clone, Copy, Debug)]
struct Coin(i32, i32);

impl Coin {
    const ZERO: Self = Self(0, 0);

    fn add(self, rhs: Self) -> Option<Self> {
        Some(Self(self.0.checked_add(rhs.0)?, self.1.checked_add(rhs.1)?))
    }

    fn sub(self, rhs: Self) -> Option<Self> {
        Some(Self(self.0.checked_sub(rhs.0)?, self.1.checked_sub(rhs.1)?))
    }

    fn compare(self, rhs: Self, d: u64) -> Ordering {
        let a = i64::from(self.0) - i64::from(rhs.0);
        let b = i64::from(self.1) - i64::from(rhs.1);
        match (a.signum(), b.signum()) {
            (0, _) => b.cmp(&0),
            (_, 0) => a.cmp(&0),
            (x, y) if x == y => x.cmp(&0),
            _ => {
                let cmp = i128::from(a)
                    .pow(2)
                    .cmp(&(i128::from(b).pow(2) * i128::from(d)));
                if a > 0 { cmp } else { cmp.reverse() }
            }
        }
    }
}

#[derive(Clone, Copy)]
struct Rate {
    private: Coin,
    common: Coin,
    d: u64,
}

impl Rate {
    fn new(rule: Calibration, width: u32) -> Self {
        let (private, common, d) = match (rule, width) {
            (Calibration::Linear, _) | (_, 0 | 1) => (1, Coin::ZERO, 1),
            (_, 2) => (4, Coin(-1, 1), 17),
            (Calibration::Subadditive, n) => (1, Coin(0, 1), u64::from(n - 2)),
            (Calibration::Endpoint, n) => (2, Coin(-1, 1), 4 * u64::from(n) - 3),
        };
        Self {
            private: Coin(private, 0),
            common,
            d,
        }
    }
}

// A pending entry always has at least one stationary owner. Its head
// cannot move before someone reads this cell. At any instant there are
// at most as many pending entries as roots. Paid entries persist and
// store even END, encoded as the unbound sentinel.
#[derive(Clone, Copy)]
enum State {
    Pending(Coin),
    Paid(TermId),
}

struct Cell {
    key: Pair,
    state: State,
}

impl Record for Cell {
    type Key = Pair;
    fn key(&self) -> Pair {
        self.key
    }
}

struct Ledger {
    remaining: Vec<Coin>,
    cells: Table<Cell>,
}

struct Quote {
    root: u32,
    key: Pair,
    slot: Option<u32>,
    amount: Coin,
}

/// The only capability to read a winning posting. A paid end is a real
/// delivery. The return value distinguishes it from an idle head.
pub(super) struct Move<'a>(Option<&'a mut State>);

impl Move<'_> {
    pub(super) fn take(
        self,
        read: impl FnOnce() -> Option<TermId>,
    ) -> Option<(Option<TermId>, bool)> {
        let state = self.0?;
        match *state {
            State::Paid(value) => Some(((value != UNBOUND).then_some(value), true)),
            State::Pending(_) => {
                let value = read();
                *state = State::Paid(value.unwrap_or(UNBOUND));
                Some((value, false))
            }
        }
    }
}

impl Ledger {
    fn new(count: usize, rate: Rate, space: &mut Space<'_>) -> Option<Self> {
        let mut remaining = Vec::new();
        space.grow(&mut remaining, count)?;
        remaining.resize(count, rate.private);
        Some(Self {
            remaining,
            cells: Table::new(),
        })
    }

    fn retire(self, space: &mut Space<'_>) -> (u64, u64) {
        let cells = self.cells.len() as u64;
        let bytes = self.cells.bytes() + (self.remaining.capacity() * size_of::<Coin>()) as u64;
        space.release(self, bytes);
        (cells, bytes)
    }

    fn quote(&self, root: u32, key: Pair, rate: Rate) -> Attempt<Quote> {
        // Validate a root when borrowing its balance. Both quotes are
        // read-only, so an invalid pair cannot consume space or credit.
        let private = self.remaining.get(root as usize).ok_or(Refusal::INVALID)?;
        let slot = self.cells.find(key);
        let common = match slot.map(|i| self.cells.get(i).state) {
            None => rate.common,
            Some(State::Pending(room)) => room,
            Some(State::Paid(_)) => Coin::ZERO,
        };
        let amount = private.add(common).ok_or(Refusal::Capacity)?;
        Ok(Quote {
            root,
            key,
            slot,
            amount,
        })
    }

    // Only successful deliveries reset private credit. Another root
    // can pay the common balance of a parked head, allowing it to move
    // at zero on a later pivot.
    fn apply(
        &mut self,
        q: Quote,
        debit: Coin,
        serves: bool,
        rate: Rate,
        space: &mut Space<'_>,
    ) -> Option<Move<'_>> {
        let private = &mut self.remaining[q.root as usize];
        if !serves {
            if debit.compare(Coin::ZERO, rate.d).is_eq() {
                return Some(Move(None));
            }
            match private.compare(debit, rate.d) {
                Ordering::Greater => {
                    *private = private.sub(debit)?;
                    return Some(Move(None));
                }
                Ordering::Equal => {
                    *private = Coin::ZERO;
                    return Some(Move(None));
                }
                Ordering::Less => *private = Coin::ZERO,
            }
        } else {
            *private = rate.private;
        }
        let index = if let Some(index) = q.slot {
            index
        } else {
            let cell = Cell {
                key: q.key,
                state: State::Pending(Coin::ZERO),
            };
            let (id, new) = self.cells.intern(cell, space)?;
            debug_assert!(new);
            id
        };
        let state = &mut self.cells.edit(index).state;
        if serves {
            return Some(Move(Some(state)));
        }
        debug_assert!(matches!(state, State::Pending(_)));
        *state = State::Pending(q.amount.sub(debit)?);
        Some(Move(None))
    }
}

pub(super) struct Clock {
    rate: Rate,
    sides: [Ledger; 2],
    ties: u64,
    free: u64,
}

impl Clock {
    pub(super) fn new(
        rule: Calibration,
        (f, r): (usize, usize),
        space: &mut Space<'_>,
    ) -> Option<Self> {
        let rate = Rate::new(rule, f.max(r).try_into().ok()?);
        Some(Self {
            rate,
            sides: [Ledger::new(f, rate, space)?, Ledger::new(r, rate, space)?],
            ties: 0,
            free: 0,
        })
    }

    /// Quote both heads before modifying either. Each belongs to a
    /// different orientation even for equal (node, predecessor) pairs.
    pub(super) fn bid(
        &mut self,
        roots: (u32, u32),
        keys: [Pair; 2],
        space: &mut Space<'_>,
    ) -> Attempt<[Move<'_>; 2]> {
        let rate = self.rate;
        let [f, r] = &mut self.sides;
        let x = f.quote(roots.0, keys[0], rate)?;
        let y = r.quote(roots.1, keys[1], rate)?;
        let order = x.amount.compare(y.amount, rate.d);
        let debit = if order.is_gt() { y.amount } else { x.amount };
        self.free += u64::from(debit.compare(Coin::ZERO, rate.d).is_eq());
        self.ties += u64::from(order.is_eq());
        Ok([
            f.apply(x, debit, !order.is_gt(), rate, space)
                .ok_or(Refusal::Capacity)?,
            r.apply(y, debit, !order.is_lt(), rate, space)
                .ok_or(Refusal::Capacity)?,
        ])
    }

    pub(super) fn close(self, space: &mut Space<'_>) -> [u64; 4] {
        let [(f, left), (r, right)] = self.sides.map(|side| side.retire(space));
        [self.ties, self.free, f + r, left + right]
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parked_head_takes_a_paid_end_at_zero_without_charging_its_opponent() {
        let mut space = Space::new(None, 0, None).unwrap();
        let mut clock = Clock::new(Calibration::Subadditive, (6, 3), &mut space).unwrap();
        let key = |x| (TermId(x), UNBOUND);
        let [f, r] = clock.bid((0, 0), [key(1), key(1)], &mut space).unwrap();
        let edge = Some(TermId(u64::MAX));
        assert_eq!(f.take(|| None), Some((None, false)));
        assert_eq!(r.take(|| edge), Some((edge, false)));
        // One private unit versus three for an unseen cell.
        let [f, r] = clock.bid((0, 1), [key(2), key(1)], &mut space).unwrap();
        assert_eq!(f.take(|| unreachable!()), None);
        assert_eq!(r.take(|| unreachable!()), Some((edge, true)));
        // A second forward root pays for the parked position.
        let [f, r] = clock.bid((1, 2), [key(2), key(3)], &mut space).unwrap();
        assert_eq!(f.take(|| None), Some((None, false)));
        assert_eq!(r.take(|| None), Some((None, false)));
        let [f, r] = clock.bid((0, 0), [key(2), key(4)], &mut space).unwrap();
        assert_eq!(f.take(|| unreachable!()), Some((None, true)));
        assert_eq!(r.take(|| unreachable!()), None);
        let [ties, free, cells, bytes] = clock.close(&mut space);
        assert_eq!((ties, free, cells), (2, 1, 4));
        assert!(bytes != 0 && bytes <= space.peak());
    }

    #[test]
    fn compares_near_cancellation_and_checks_overflow() {
        // 131836323^2 - 2 * 93222358^2 = 1. Binary64 rounds this
        // pair to equality. Exact delivery ordering is observable.
        assert_eq!(131836323i64.pow(2) - 2 * 93222358i64.pow(2), 1);
        let c = Coin(131836323, -93222358);
        assert_eq!(c.compare(Coin::ZERO, 2), Ordering::Greater);
        assert_eq!(Coin::ZERO.compare(c, 2), Ordering::Less);
        assert_eq!(Coin(-6, 3).compare(Coin::ZERO, 4), Ordering::Equal);
        let large = Coin(i32::MAX, i32::MIN);
        let small = Coin(i32::MIN, i32::MAX);
        assert!(large.compare(small, 4 * u64::from(u32::MAX) - 3).is_lt());
        assert!(large.sub(small).is_none());
        assert!(large.add(Coin(1, 0)).is_none());
    }
}
