//! Integer scheduling for a fixed set of oriented FIFO roots.
//!
//! A root keeps one exposed head across pair switches. The kernel shares
//! positions by stable ordinal. The adapter alone owns the posting values.
mod basis;
mod clock;
mod overlap;
mod saturated;

use super::{Pair, Plateau, Record, SERVICE_TICKS, Space, Table, TermId, UNBOUND};
use basis::{Checked, Error, Event, Role};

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
    // A zero count means unread. After one purchase UNBOUND denotes a
    // list end. A count fits beside the 32-bit ID without growing this cell.
    value: TermId,
    deliveries: u32,
}

impl Record for Cell {
    type Key = Pair;
    fn key(&self) -> Pair {
        self.key
    }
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
        let reused = cell.deliveries != 0;
        if !reused {
            cell.value = read().unwrap_or(UNBOUND);
        }
        // Checked before issuing the action. No other delivery can
        // touch this cell until the action releases its mutable borrow.
        cell.deliveries += 1;
        Some(((cell.value != UNBOUND).then_some(cell.value), reused))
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

// The two policies differ in both resident types. A variant per position
// would charge every position for the larger representation.
pub(super) trait Kernel {
    type Position: Default;
    type Head;
    type Receipt;
    fn receipt(&self, usage: [u64; 4]) -> Checked<Self::Receipt>;
    // A successful schedule consumes every granted delivery. Pending
    // occurrences and failed attempts never contribute to a receipt.
    fn grant(&mut self, _previous: u32) -> Checked<()> {
        Ok(())
    }
    fn inspect(head: &Self::Head) -> (u32, bool);
    fn expose(&mut self, bank: &mut [Self::Position], id: u32, role: Role) -> Checked<Self::Head>;
    fn advance(
        &mut self,
        bank: &mut [Self::Position],
        f: &mut Self::Head,
        r: &mut Self::Head,
    ) -> Checked<Event>;
}

struct Pending<H> {
    slot: u32,
    head: H,
}
struct Lane<H> {
    cells: Table<Cell>,
    roots: Vec<Option<Pending<H>>>,
}

impl<H> Lane<H> {
    fn new(count: usize, space: &mut Space<'_>) -> Attempt<Self> {
        let mut roots = Vec::new();
        space.grow(&mut roots, count).ok_or(Refusal::Capacity)?;
        while roots.len() < count {
            space.check();
            roots.resize_with(count.min(roots.len().saturating_add(4096)), || None);
        }
        Ok(Self {
            cells: Table::new(),
            roots,
        })
    }
    fn bytes(&self) -> u64 {
        self.cells.bytes() + (self.roots.capacity() * size_of::<Option<Pending<H>>>()) as u64
    }
    fn request<K: Kernel<Head = H>>(&mut self, root: u32, key: Pair) -> Attempt<Request<'_, H>> {
        let pending = self.roots.get_mut(root as usize).ok_or(Error::Stale)?;
        if let Some(parked) = pending {
            if parked.slot as usize >= self.cells.len() {
                return Err(Error::Stale.into());
            }
            let cell = self.cells.get(parked.slot);
            let (id, done) = K::inspect(&parked.head);
            if cell.key != key || cell.id != id {
                return Err(Error::Stale.into());
            }
            if done {
                return Err(Error::Delivered.into());
            }
        }
        Ok(Request {
            key,
            pending,
            cells: &mut self.cells,
        })
    }
}

// Resolve only the two requested roots. No table hashes, allocation or
// posting reads until both parked keys have passed their checks.
struct Request<'a, H> {
    key: Pair,
    pending: &'a mut Option<Pending<H>>,
    cells: &'a mut Table<Cell>,
}

impl<'a, H> Request<'a, H> {
    fn intern(&mut self, next: usize, space: &mut Space<'_>) -> Attempt<(u32, bool)> {
        let id = u32::try_from(next).map_err(|_| Error::Bounds)?;
        if id == u32::MAX {
            // Existing keys are still legal at the ordinal limit.
            return Ok((self.cells.find(self.key).ok_or(Error::Bounds)?, false));
        }
        let candidate = Cell {
            key: self.key,
            id,
            value: UNBOUND,
            deliveries: 0,
        };
        self.cells.intern(candidate, space).ok_or(Refusal::Capacity)
    }
    fn head<K: Kernel<Head = H>>(
        &mut self,
        role: Role,
        clock: &mut K,
        bank: &mut Vec<K::Position>,
        space: &mut Space<'_>,
    ) -> Attempt<&mut H> {
        if self.pending.is_none() {
            let (slot, fresh) = self.intern(bank.len(), space)?;
            let id = self.cells.get(slot).id;
            if fresh {
                if bank.len() == bank.capacity() {
                    let size = bank.len().checked_mul(2).ok_or(Error::Overflow)?.max(4);
                    space.grow(bank, size).ok_or(Refusal::Capacity)?;
                }
                bank.push(K::Position::default());
            }
            let head = clock.expose(bank, id, role)?;
            if K::inspect(&head) != (id, false) {
                return Err(Error::Invariant.into());
            }
            *self.pending = Some(Pending { slot, head });
        }
        Ok(&mut self.pending.as_mut().ok_or(Error::Stale)?.head)
    }
    fn action(self, ready: bool, clock: &mut impl Kernel<Head = H>) -> Attempt<Move<'a>> {
        if !ready {
            return Ok(Move(None));
        }
        let slot = self.pending.take().ok_or(Error::Stale)?.slot;
        let cell = self.cells.edit(slot);
        if cell.deliveries == u32::MAX {
            return Err(Error::Overflow.into());
        }
        clock.grant(cell.deliveries)?;
        Ok(Move(Some(cell)))
    }
}

pub(super) struct Book<K: Kernel> {
    clock: K,
    positions: Vec<K::Position>,
    lanes: [Lane<K::Head>; 2],
    ties: u64,
    free: u64,
}
pub(super) type Batch = Book<clock::Clock>;
pub(super) type Saturated = Book<saturated::Clock>;
type Common = ([u64; 4], [u64; 3]);

impl<K: Kernel> Book<K> {
    fn start(
        (f, r): (usize, usize),
        space: &mut Space<'_>,
        build: impl FnOnce(u32, u32) -> Checked<K>,
    ) -> Attempt<Self> {
        let width = u32::try_from(f.max(r)).map_err(|_| Error::Bounds)?;
        let clock = build(width, SERVICE_TICKS)?;
        Ok(Self {
            clock,
            positions: Vec::new(),
            lanes: [Lane::new(f, space)?, Lane::new(r, space)?],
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
        let mut left = forward.request::<K>(roots.0, keys[0])?;
        let mut right = reverse.request::<K>(roots.1, keys[1])?;
        let clock = &mut self.clock;
        let bank = &mut self.positions;
        let f = left.head(Role::Forward, clock, bank, space)?;
        let r = right.head(Role::Reverse, clock, bank, space)?;
        let event = clock.advance(bank, f, r)?;
        let a = K::inspect(f).1;
        let b = K::inspect(r).1;
        let mask = u8::from(a) | (u8::from(b) << 1);
        if mask == 0 || event.deliveries != mask {
            return Err(Error::Invariant.into());
        }
        // Both counters are bounded by the kernels' checked step totals.
        self.ties += u64::from(mask == 3);
        self.free += u64::from(event.ticks == 0);
        Ok([left.action(a, clock)?, right.action(b, clock)?])
    }
    pub(super) fn close(self, space: &mut Space<'_>) -> Attempt<K::Receipt> {
        let cells = self.positions.len() as u64;
        let bytes = (self.positions.capacity() * size_of::<K::Position>()) as u64
            + self.lanes.iter().map(Lane::bytes).sum::<u64>();
        let totals = [self.ties, self.free, cells, bytes];
        let report = self.clock.receipt(totals);
        space.release(self, bytes);
        Ok(report?)
    }
}

impl Batch {
    pub(super) fn new(counts: (usize, usize), space: &mut Space<'_>) -> Attempt<Self> {
        Self::start(counts, space, clock::Clock::new)
    }
}

impl Saturated {
    pub(super) fn new(
        counts: (usize, usize),
        limit: Plateau,
        space: &mut Space<'_>,
    ) -> Attempt<Self> {
        // A narrower plateau changes the assumed price only. Allocate
        // all roots and allow every live root to visit the same position.
        Self::start(counts, space, |cap, ticks| {
            saturated::Clock::new(limit.width(cap), ticks)
        })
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
        // Changing the parked reverse key is stale input. Validate it
        // before charging the forward side for a third copy.
        let mixed = batch.bid((0, 0), [key, key], &mut space).err().unwrap();
        assert_eq!(mixed, Refusal::Clock(Error::Stale));
        let refusal = batch
            .bid((0, 0), [key, (TermId(12), UNBOUND)], &mut space)
            .err()
            .unwrap();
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

#[cfg(test)]
mod graph_test;

#[cfg(test)]
mod pressure;
