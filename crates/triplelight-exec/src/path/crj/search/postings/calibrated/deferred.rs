//! Integer scheduling for a fixed set of oriented FIFO roots.
//!
//! A root keeps one exposed head across pair switches. The kernel shares
//! positions by stable ordinal. The adapter alone owns the posting values.
mod clock;

use super::{Pair, Record, SERVICE_TICKS, Space, Table, TermId, UNBOUND};
use clock::{Clock, Error, Head, Position, Role};

/// Aborting a batch always discards its speculative decisions. Preserve
/// why the clock stopped so that invalid evidence cannot count as a
/// memory refusal in a capped experiment.
#[derive(Debug, PartialEq, Eq)]
pub(super) enum Refusal {
    Capacity,
    Clock(Error),
}

impl From<Error> for Refusal {
    fn from(error: Error) -> Self {
        Self::Clock(error)
    }
}

impl Refusal {
    pub(super) const INVALID: Self = Self::Clock(Error::Invariant);

    pub(super) fn reason(self) -> &'static str {
        match self {
            Self::Capacity => "capacity",
            Self::Clock(Error::Overflow) => "clock_overflow",
            Self::Clock(Error::Bounds | Error::CopyLimit) => "clock_limit",
            Self::Clock(
                Error::Configuration
                | Error::Stale
                | Error::Role
                | Error::Delivered
                | Error::Invariant,
            ) => "clock_invariant",
        }
    }
}

pub(super) type Attempt<T> = Result<T, Refusal>;

struct Cell {
    key: Pair,
    id: u32,
    // UNBOUND denotes a list end only after the first paid read.
    value: TermId,
    paid: bool,
}

impl Record for Cell {
    type Key = Pair;
    fn key(&self) -> Pair {
        self.key
    }
}

struct Pending {
    slot: u32,
    head: Head,
}

struct Lane {
    cells: Table<Cell>,
    roots: Vec<Option<Pending>>,
}

/// Only a completed head gets access to a posting. An earlier delivery
/// from a different cursor can satisfy it without another storage probe.
pub(super) struct Move<'a>(Option<&'a mut Cell>);

impl Move<'_> {
    pub(super) fn take(
        self,
        read: impl FnOnce() -> Option<TermId>,
    ) -> Option<(Option<TermId>, bool)> {
        let cell = self.0?;
        let reused = cell.paid;
        if !reused {
            cell.value = read().unwrap_or(UNBOUND);
            cell.paid = true;
        }
        Some(((cell.value != UNBOUND).then_some(cell.value), reused))
    }
}

impl Lane {
    fn new(count: usize, space: &mut Space<'_>) -> Option<Self> {
        let mut roots = Vec::new();
        space.grow(&mut roots, count)?;
        while roots.len() < count {
            space.check();
            roots.resize_with(count.min(roots.len().saturating_add(4096)), || None);
        }
        Some(Self {
            cells: Table::new(),
            roots,
        })
    }

    fn bytes(&self) -> u64 {
        self.cells.bytes() + (self.roots.capacity() * size_of::<Option<Pending>>()) as u64
    }

    fn select(
        &mut self,
        root: u32,
        key: Pair,
        role: Role,
        clock: &mut Clock,
        positions: &mut Vec<Position>,
        space: &mut Space<'_>,
    ) -> Attempt<&mut Head> {
        let pending = self.roots.get_mut(root as usize).ok_or(Error::Stale)?;
        if pending.is_none() {
            let candidate = Cell {
                key,
                id: u32::try_from(positions.len()).map_err(|_| Error::Bounds)?,
                value: UNBOUND,
                paid: false,
            };
            let (slot, fresh) = self
                .cells
                .intern(candidate, space)
                .ok_or(Refusal::Capacity)?;
            let id = self.cells.get(slot).id;
            if fresh {
                if id == u32::MAX {
                    return Err(Error::Bounds.into());
                }
                if positions.len() == positions.capacity() {
                    let capacity = positions
                        .len()
                        .checked_mul(2)
                        .ok_or(Error::Overflow)?
                        .max(4);
                    space.grow(positions, capacity).ok_or(Refusal::Capacity)?;
                }
                positions.push(Position::default());
            }
            let head = clock.expose(positions, id, role)?;
            *pending = Some(Pending { slot, head });
        }
        let parked = pending.as_mut().ok_or(Error::Stale)?;
        let cell = self.cells.get(parked.slot);
        if cell.key != key || cell.id != parked.head.id() {
            return Err(Error::Stale.into());
        }
        Ok(&mut parked.head)
    }

    fn action(&mut self, root: u32, ready: bool) -> Attempt<Move<'_>> {
        let pending = self.roots.get_mut(root as usize).ok_or(Error::Stale)?;
        if pending.as_ref().ok_or(Error::Stale)?.head.done() != ready {
            return Err(Error::Invariant.into());
        }
        if !ready {
            return Ok(Move(None));
        }
        let slot = pending.take().ok_or(Error::Stale)?.slot;
        Ok(Move(Some(self.cells.edit(slot))))
    }
}

/// At width one the ordinary linear ledger gives a full-reserve tie on
/// every bid, without any activations or intermediate clock steps.
pub(super) fn single(totals: [u64; 4]) -> Attempt<([u64; 4], [u64; 3])> {
    let ties = totals[0];
    Ok((
        totals,
        [
            0,
            ties,
            ties.checked_mul(u64::from(SERVICE_TICKS))
                .ok_or(Error::Overflow)?,
        ],
    ))
}

pub(super) struct Batch {
    clock: Clock,
    positions: Vec<Position>,
    lanes: [Lane; 2],
    ties: u64,
    free: u64,
}

impl Batch {
    pub(super) fn new((f, r): (usize, usize), space: &mut Space<'_>) -> Attempt<Self> {
        let cap = u32::try_from(f.max(r)).map_err(|_| Error::Bounds)?;
        Ok(Self {
            clock: Clock::new(cap, SERVICE_TICKS)?,
            positions: Vec::new(),
            lanes: [
                Lane::new(f, space).ok_or(Refusal::Capacity)?,
                Lane::new(r, space).ok_or(Refusal::Capacity)?,
            ],
            ties: 0,
            free: 0,
        })
    }

    pub(super) fn bid(
        &mut self,
        roots: (u32, u32),
        keys: [Pair; 2],
        space: &mut Space<'_>,
    ) -> Attempt<[Move<'_>; 2]> {
        let [forward, reverse] = &mut self.lanes;
        let clock = &mut self.clock;
        let positions = &mut self.positions;
        let left = forward.select(roots.0, keys[0], Role::Forward, clock, positions, space)?;
        let right = reverse.select(roots.1, keys[1], Role::Reverse, clock, positions, space)?;
        let event = clock.advance(positions, left, right)?;
        if !(1..=3).contains(&event.deliveries) {
            return Err(Error::Invariant.into());
        }
        // Both counters are bounded by the kernel's checked step count.
        self.ties += u64::from(event.deliveries == 3);
        self.free += u64::from(event.ticks == 0);
        Ok([
            forward.action(roots.0, event.deliveries & 1 != 0)?,
            reverse.action(roots.1, event.deliveries & 2 != 0)?,
        ])
    }

    pub(super) fn close(self, space: &mut Space<'_>) -> Attempt<([u64; 4], [u64; 3])> {
        let cells = self.positions.len() as u64;
        let bytes = (self.positions.capacity() * size_of::<Position>()) as u64
            + self.lanes.iter().map(Lane::bytes).sum::<u64>();
        let totals = [self.ties, self.free, cells, bytes];
        let stats = self.clock.stats();
        space.release(self, bytes);
        let ticks = u64::try_from(stats.virtual_ticks).map_err(|_| Error::Overflow)?;
        Ok((totals, [stats.activations, stats.steps, ticks]))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn changing_a_parked_posting_is_a_clock_fault() {
        let mut space = Space::new(None, 0, None).unwrap();
        let mut batch = Batch::new((4, 2), &mut space).unwrap();
        let x = (TermId(5), UNBOUND);
        for cursor in 0..2 {
            // A second shared reverse position would tie the forward
            // repeat. A fresh one parks after half a unit instead.
            let y = (TermId(8 + u64::from(cursor)), UNBOUND);
            let [left, right] = batch.bid((cursor, cursor), [x, y], &mut space).unwrap();
            assert!(left.take(|| None).is_some());
            assert_eq!(right.take(|| None).is_some(), cursor == 0);
        }
        let refusal = batch.bid((2, 1), [x, x], &mut space).err().unwrap();
        assert_eq!(refusal, Refusal::Clock(Error::Stale));
        assert_eq!(refusal.reason(), "clock_invariant");
    }

    #[test]
    fn refuse_excess_copies_before_purchasing_a_reply() {
        let mut space = Space::new(None, 0, None).unwrap();
        let mut batch = Batch::new((2, 2), &mut space).unwrap();
        let key = (TermId(5), UNBOUND);
        // A broken traversal revisits an identical posting after delivery.
        for i in 0..2 {
            let other = (TermId(11 + i), UNBOUND);
            let [left, right] = batch.bid((0, 0), [key, other], &mut space).unwrap();
            assert!(left.take(|| None).is_some());
            assert_eq!(right.take(|| None).is_some(), i == 0);
        }
        let refusal = batch.bid((0, 0), [key, key], &mut space).err().unwrap();
        assert_eq!(refusal, Refusal::Clock(Error::CopyLimit));
        assert_eq!(refusal.reason(), "clock_limit");
    }

    #[test]
    fn claims_fund_a_later_copy_without_reading_its_opponent() {
        let mut space = Space::new(None, 0, None).unwrap();
        let mut batch = Batch::new((4, 4), &mut space).unwrap();
        let key = (TermId(5), UNBOUND);
        for cursor in 0..4 {
            let other = (TermId(5 + u64::from(cursor)), UNBOUND);
            let [f, r] = batch
                .bid((cursor, cursor), [key, other], &mut space)
                .unwrap();
            // Identical keys in opposite directions must stay separate.
            assert_eq!(
                f.take(|| {
                    assert_eq!(cursor, 0);
                    None
                }),
                Some((None, cursor != 0))
            );
            assert_eq!(
                r.take(|| {
                    assert_eq!(cursor, 0);
                    Some(TermId(u64::MAX))
                }),
                (cursor == 0).then_some((Some(TermId(u64::MAX)), false))
            );
        }
        let peak = space.peak();
        let ([ties, free, cells, bytes], work) = batch.close(&mut space).unwrap();
        assert_eq!(work, [1, 4, 2 * u64::from(SERVICE_TICKS)]);
        assert_eq!([ties, free, cells], [1, 1, 5]);
        assert!(bytes > 0 && bytes <= peak);
        // A charge of exactly the prior peak must fit below that peak
        // after the batch and every allocation in it have retired.
        space.input(peak).unwrap();
        assert_eq!(space.peak(), peak);
    }

    #[test]
    fn resume_a_partial_reserve_after_switching_the_other_root() {
        let mut space = Space::new(None, 0, None).unwrap();
        let mut batch = Batch::new((4, 2), &mut space).unwrap();
        let key = (TermId(5), UNBOUND);
        for (f, r, complete) in [(0, 0, true), (1, 1, false), (2, 1, true)] {
            let other = (TermId(9), TermId(2 + u64::from(r)));
            let [left, right] = batch.bid((f, r), [key, other], &mut space).unwrap();
            assert_eq!(
                left.take(|| Some(TermId(3))),
                Some((Some(TermId(3)), f != 0))
            );
            assert_eq!(right.take(|| None), complete.then_some((None, false)));
        }
        assert_eq!(batch.clock.stats().exposures, 5);
        let ([ties, free, cells, _], work) = batch.close(&mut space).unwrap();
        assert_eq!(work, [1, 3, 2 * u64::from(SERVICE_TICKS)]);
        assert_eq!([ties, free, cells], [2, 0, 3]);
    }

    #[test]
    fn activation_without_a_claim_costs_an_extra_step() {
        let mut space = Space::new(None, 0, None).unwrap();
        let mut batch = Batch::new((2, 2), &mut space).unwrap();
        let x = (TermId(5), UNBOUND);
        let y = (TermId(5), TermId(7));
        let edge = Some(TermId(7));
        let [f, r] = batch.bid((0, 0), [x, x], &mut space).unwrap();
        assert_eq!(f.take(|| edge), Some((edge, false)));
        assert_eq!(r.take(|| edge), Some((edge, false)));
        let [f, r] = batch.bid((1, 0), [x, y], &mut space).unwrap();
        assert_eq!(f.take(|| unreachable!()), Some((edge, true)));
        assert_eq!(r.take(|| unreachable!()), None);
        // The first side already owns the reserve overlap. Its opponent
        // activates, then keeps working until that posting is purchased.
        let [f, r] = batch.bid((0, 1), [y, x], &mut space).unwrap();
        assert_eq!(f.take(|| unreachable!()), None);
        assert_eq!(r.take(|| unreachable!()), Some((edge, true)));
        let ([ties, free, cells, _], work) = batch.close(&mut space).unwrap();
        let root = (2 * u128::from(SERVICE_TICKS).pow(2)).isqrt() as u64 + 1;
        assert_eq!(work, [2, 4, root + root.div_ceil(2)]);
        assert_eq!([ties, free, cells], [1, 0, 4]);
    }
}

#[cfg(test)]
mod compact;
