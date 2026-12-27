//! Pair service under a common price that stops increasing at a known width.
//!
//! The width limits the price, never the number of exposed copies. Each role
//! has its own position IDs. Use one Head per occurrence in a retained FIFO
//! cursor. Never replace a live slot, refund an abandoned copy or transfer a
//! head between attempts. A successful bid grants only the selected deliveries.
//! Even a saturated position may still need its first physical posting read.
//!
//! The graph adapter owns the bank and all posting values. Only reachable
//! prefixes enter the comparison. Every feasible comparator must buy at least
//! one of the selected copies on every positive service interval.

use super::basis::{BOTH, Basis, Checked, Error, Event, NONE, Phase, Role, add, fresh_scope};
use super::overlap::{Endpoint, Overlap};
use std::num::NonZeroU64;

const MAX_TICKS: u32 = 1 << 16;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Stats {
    pub positions: u32,
    pub exposures: u64,
    pub deliveries: u64,
    pub steps: u64,
    pub drains: u64,
    pub activations: u64,
    pub saturations: u64,
    /// Positions reaching saturation at the first delivery on that key.
    pub saturated_first: u64,
    /// Includes the delivery that saturates a position.
    pub saturated_deliveries: u64,
    pub clipped_splits: u64,
    pub overlaps: u64,
    pub overlap_ticks: u64,
    pub claimed_ticks: u64,
    pub zero_steps: u64,
    /// A parked head may have received work before a zero-tick delivery.
    pub zero_service_deliveries: u64,
    /// Elapsed on either head. Combined service is twice this.
    pub virtual_ticks: u128,
}

// The same balance counts down to the drain, then activation, then
// saturation. Incoming unclaimed weight becomes F at activation.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
#[repr(C)]
struct Cell {
    scope: u64,
    id: u32,
    remaining: u32,
    overlap: Overlap,
    role: Role,
    phase: Phase,
    clipped: bool,
    delivered: bool,
}

/// Append Position::default() for each fresh ID. Stable ordinals survive
/// allocation growth. An active parent stays addressable after saturation.
#[derive(Debug, Default)]
#[repr(transparent)]
pub struct Position(Cell);

// Preserve the reserve share until the first positive private payment.
// Thereafter only the remaining personal debt matters. The tag and the
// completion sentinel lie outside both numeric ranges.
const PRIVATE: u32 = 1 << 31;
const DONE: u32 = u32::MAX;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[repr(C)]
struct CopyState {
    scope: NonZeroU64,
    id: u32,
    local: u32,
}

#[derive(Debug)]
#[repr(transparent)]
pub struct Head(CopyState);

impl Head {
    pub fn id(&self) -> u32 {
        self.0.id
    }

    pub fn done(&self) -> bool {
        self.0.local == DONE
    }
}

/// Cache the full personal target and the no-claim extension. Only
/// split contributions and partial claims need another quotient.
#[derive(Debug)]
struct Grid {
    basis: Basis,
    activation: u32,
    full: u32,
    unclaimed: u32,
}

impl Grid {
    fn new(width: u32, ticks: u32) -> Checked<Self> {
        if ticks > MAX_TICKS {
            return Err(Error::Configuration);
        }
        let basis = Basis::new(width, ticks)?;
        let activation = u32::try_from(basis.activation()?).map_err(|_| Error::Overflow)?;
        let full = u32::try_from(basis.up(u64::from(ticks))?).map_err(|_| Error::Overflow)?;
        let mut grid = Self {
            basis,
            activation,
            full,
            unclaimed: 0,
        };
        grid.unclaimed = grid.extension(0)?;
        Ok(grid)
    }

    // After spending A = ceil(rQ) - Q, take exactly T(F) - A more ticks,
    // where T(F) = ceil(((m-1)Q + F)/r) - F. This is in [0, Q-F].
    // Rounding can give zero even for a partial claim.
    fn extension(&self, claim: u32) -> Checked<u32> {
        let extra = self
            .basis
            .ceiling(claim)?
            .checked_sub(u64::from(self.activation))
            .ok_or(Error::Invariant)?;
        u32::try_from(extra).map_err(|_| Error::Overflow)
    }

    fn beyond_price(&self, previous: u32) -> bool {
        previous >= self.basis.width()
    }

    fn unit(&self) -> u32 {
        self.basis.ticks()
    }

    // Validate the running share before it can affect any other copy's price.
    fn add_share(&self, head: &mut CopyState, dt: u32) -> Checked<bool> {
        let share = head.local.checked_add(dt).ok_or(Error::Overflow)?;
        if share > self.unit() {
            return Err(Error::Invariant);
        }
        head.local = share;
        Ok(self.basis.heavy(share))
    }

    fn until_saturation(&self, claim: u32) -> Checked<u32> {
        if claim == 0 {
            Ok(self.unclaimed)
        } else if claim == self.unit() {
            Ok(0)
        } else {
            self.extension(claim)
        }
    }

    fn personal(&self, clipped: bool, local: u32) -> Checked<u32> {
        if local & PRIVATE != 0 {
            return Ok(local & !PRIVATE);
        }
        if local == 0 {
            return Ok(self.full);
        }
        let mass = self.basis.mass(clipped, local)?;
        match mass {
            0 => Ok(0),
            q if q == self.basis.ticks() => Ok(self.full),
            _ => u32::try_from(self.basis.up(u64::from(mass))?).map_err(|_| Error::Overflow),
        }
    }
}

impl Endpoint for Cell {
    fn position(&self) -> (u32, Role, Phase) {
        (self.id, self.role, self.phase)
    }
    fn account(&mut self) -> &mut Overlap {
        &mut self.overlap
    }
}

impl Cell {
    fn saturated(&self) -> bool {
        self.phase == Phase::Active && self.remaining == 0
    }

    // This is the personal target before applying the global position
    // balance. Depletion and activation may both precede a delivery.
    fn target(&self, grid: &Grid, head: CopyState) -> Checked<u32> {
        if self.phase == Phase::Reserve || self.saturated() {
            return Ok(self.remaining);
        }
        grid.personal(self.clipped, head.local)
    }

    // Return whether the copy itself has completed. Saturation can select
    // a delivery independently, including on the very first purchase.
    fn pay(
        &mut self,
        grid: &Grid,
        head: &mut CopyState,
        target: u32,
        dt: u32,
        stats: &mut Stats,
    ) -> Checked<bool> {
        self.remaining = self.remaining.checked_sub(dt).ok_or(Error::Invariant)?;
        if self.phase == Phase::Reserve {
            let heavy = grid.add_share(head, dt)?;
            self.clipped |= heavy;
            if self.remaining != 0 {
                return Ok(false);
            }
            self.phase = Phase::Private;
            self.remaining = grid.activation;
            add(&mut stats.drains, 1)?;
            if self.clipped && head.local < grid.unit() {
                add(&mut stats.clipped_splits, 1)?;
            }
            return Ok(heavy);
        }
        // Keep an untouched zero-share head distinguishable for accounting.
        if dt != 0 {
            let left = target.checked_sub(dt).ok_or(Error::Invariant)?;
            head.local = PRIVATE | left;
        }
        Ok(target == dt)
    }

    // An activation changes the meaning of the position balance.
    // Account for the entire claim before either endpoint can deliver.
    fn activate(&mut self, grid: &Grid, stats: &mut Stats) -> Checked<()> {
        let claim = self.overlap.amount();
        self.remaining = grid.until_saturation(claim)?;
        self.phase = Phase::Active;
        add(&mut stats.activations, 1)?;
        add(&mut stats.claimed_ticks, u64::from(claim))
    }

    fn deliver(&mut self, head: &mut CopyState, stats: &mut Stats) -> Checked<()> {
        if self.saturated() {
            add(&mut stats.saturated_deliveries, 1)?;
            if !self.delivered {
                add(&mut stats.saturated_first, 1)?;
            }
        }
        if head.local == 0 {
            add(&mut stats.zero_service_deliveries, 1)?;
        }
        add(&mut stats.deliveries, 1)?;
        head.local = DONE;
        self.delivered = true;
        Ok(())
    }
}

// All arithmetic proceeds on private copies, including the complete chain
// of events in one bid. At most one external parent per side can lose credit.
// The deferred updates target opposite roles and cannot alias one another.
struct Turn {
    cells: [Cell; 2],
    heads: [CopyState; 2],
    parents: [Option<Cell>; 2],
    stats: Stats,
}

impl Turn {
    fn new(bank: &[Position], clock: &Clock, forward: &Head, reverse: &Head) -> Checked<Self> {
        let cells = [clock.current(bank, forward)?, clock.current(bank, reverse)?];
        if cells[0].role != Role::Forward || cells[1].role != Role::Reverse {
            return Err(Error::Role);
        }
        Ok(Self {
            cells,
            heads: [forward.0, reverse.0],
            parents: [None; 2],
            stats: clock.stats(),
        })
    }

    fn step(&mut self, bank: &[Position], clock: &Clock) -> Checked<Event> {
        let grid = &clock.grid;
        let targets = [
            self.cells[0].target(grid, self.heads[0])?,
            self.cells[1].target(grid, self.heads[1])?,
        ];
        let dt = targets[0]
            .min(targets[1])
            .min(self.cells[0].remaining)
            .min(self.cells[1].remaining);
        let mut event = Event {
            ticks: dt,
            steps: 1,
            ..Event::default()
        };
        for (side, target) in targets.into_iter().enumerate() {
            let cell = &mut self.cells[side];
            if cell.phase == Phase::Reserve {
                event.reserves |= 1 << side;
            }
            if cell.pay(grid, &mut self.heads[side], target, dt, &mut self.stats)? {
                event.deliveries |= 1 << side;
            }
        }
        if event.reserves == BOTH {
            Overlap::link(&mut self.cells, dt, grid.unit())?;
            add(&mut self.stats.overlaps, 1)?;
            add(&mut self.stats.overlap_ticks, u64::from(dt))?;
        }
        // Both claims precede either delivery, including a threshold tie.
        for side in 0..2 {
            let cell = &self.cells[side];
            if cell.phase == Phase::Private && cell.remaining == 0 {
                let (_, parent) = Overlap::claim(&mut self.cells, side, grid.unit(), |id| {
                    clock.cell(bank, id)
                })?;
                self.parents[side] = parent;
                self.cells[side].activate(grid, &mut self.stats)?;
                event.activations |= 1 << side;
            }
        }
        for (side, cell) in self.cells.iter_mut().enumerate() {
            if cell.saturated() {
                // Previously saturated heads always force dt = 0.
                if dt != 0 {
                    add(&mut self.stats.saturations, 1)?;
                }
                event.deliveries |= 1 << side;
            }
            if event.deliveries & (1 << side) != 0 {
                cell.deliver(&mut self.heads[side], &mut self.stats)?;
            }
        }
        if (dt == 0 && event.deliveries == 0) || self.stats.claimed_ticks > self.stats.overlap_ticks
        {
            return Err(Error::Invariant);
        }
        add(&mut self.stats.steps, 1)?;
        add(&mut self.stats.zero_steps, u64::from(dt == 0))?;
        self.stats.virtual_ticks = self
            .stats
            .virtual_ticks
            .checked_add(u128::from(dt))
            .ok_or(Error::Overflow)?;
        Ok(event)
    }

    fn commit(
        self,
        bank: &mut [Position],
        clock: &mut Clock,
        forward: &mut Head,
        reverse: &mut Head,
    ) {
        // All ordinals were checked against this same bank before staging.
        for cell in self.parents.into_iter().flatten().chain(self.cells) {
            bank[cell.id as usize].0 = cell;
        }
        forward.0 = self.heads[0];
        reverse.0 = self.heads[1];
        clock.counts = self.stats;
    }
}

/// One independent pricing attempt. The same common price must apply to
/// every position. It must be constant after the configured width.
#[derive(Debug)]
pub struct Clock {
    grid: Grid,
    scope: NonZeroU64,
    counts: Stats,
    // Granted by the graph adapter. A zero-duration delivery can still
    // fall inside the priced prefix. A head delivered beyond it can
    // already have received service on an earlier bid.
    excess: u64,
}

impl Clock {
    /// Width is at least two. The compact layout admits 64 through 65,536
    /// ticks per reserve and every u32 width in that range of resolutions.
    pub fn new(width: u32, ticks: u32) -> Checked<Self> {
        Ok(Self {
            grid: Grid::new(width, ticks)?,
            scope: fresh_scope()?,
            counts: Stats::default(),
            excess: 0,
        })
    }

    pub fn stats(&self) -> Stats {
        self.counts
    }

    fn cell(&self, bank: &[Position], id: u32) -> Checked<Cell> {
        let cell = bank.get(id as usize).ok_or(Error::Bounds)?.0;
        if cell.scope != self.scope.get() || cell.id != id || id >= self.counts.positions {
            return Err(Error::Stale);
        }
        Ok(cell)
    }

    fn current(&self, bank: &[Position], head: &Head) -> Checked<Cell> {
        if head.0.scope != self.scope {
            return Err(Error::Stale);
        }
        if head.done() {
            return Err(Error::Delivered);
        }
        self.cell(bank, head.id())
    }

    fn run<const SINGLE: bool>(
        &mut self,
        bank: &mut [Position],
        forward: &mut Head,
        reverse: &mut Head,
    ) -> Checked<Event> {
        let mut turn = Turn::new(bank, self, forward, reverse)?;
        let mut total = Event::default();
        // At most two drains, two activations and one final delivery.
        for _ in 0..5 {
            let event = turn.step(bank, self)?;
            total.ticks = total
                .ticks
                .checked_add(event.ticks)
                .ok_or(Error::Overflow)?;
            if total.ticks > self.grid.unit() {
                return Err(Error::Invariant);
            }
            total.steps += 1;
            total.reserves |= event.reserves;
            total.activations |= event.activations;
            total.deliveries = event.deliveries;
            if SINGLE || total.deliveries != 0 {
                turn.commit(bank, self, forward, reverse);
                return Ok(total);
            }
        }
        Err(Error::Invariant)
    }

    // The graph adapter commits complete bids. Single transition access
    // keeps the independent replay and fault tests precise.
    #[cfg(test)]
    pub fn step(
        &mut self,
        bank: &mut [Position],
        forward: &mut Head,
        reverse: &mut Head,
    ) -> Checked<Event> {
        self.run::<true>(bank, forward, reverse)
    }

    #[cfg(test)]
    pub fn quote(&self, bank: &[Position], head: &Head) -> Checked<u32> {
        let cell = self.current(bank, head)?;
        Ok(cell.target(&self.grid, head.0)?.min(cell.remaining))
    }
}

impl super::Kernel for Clock {
    type Position = Position;
    type Head = Head;
    type Receipt = (super::Common, [u64; 5]);

    fn grant(&mut self, previous: u32) -> Checked<()> {
        if self.grid.beyond_price(previous) {
            add(&mut self.excess, 1)?;
        }
        Ok(())
    }

    fn receipt(&self, usage: [u64; 4]) -> Checked<Self::Receipt> {
        let s = self.stats();
        let ticks = u64::try_from(s.virtual_ticks).map_err(|_| Error::Overflow)?;
        let bill = (usage, [s.activations, s.steps, ticks]);
        Ok((
            bill,
            [
                s.saturations,
                s.saturated_first,
                s.saturated_deliveries,
                s.zero_service_deliveries,
                self.excess,
            ],
        ))
    }

    fn inspect(head: &Head) -> (u32, bool) {
        (head.id(), head.done())
    }

    /// New IDs extend a dense prefix starting at zero. Every existing key
    /// can accept another copy, even when its global price is saturated.
    fn expose(&mut self, bank: &mut [Position], id: u32, role: Role) -> Checked<Head> {
        if id == NONE || id > self.counts.positions {
            return Err(Error::Bounds);
        }
        let fresh = id == self.counts.positions;
        if fresh {
            if bank.get(id as usize).ok_or(Error::Bounds)?.0.scope != 0 {
                return Err(Error::Stale);
            }
        } else if self.cell(bank, id)?.role != role {
            return Err(Error::Role);
        }
        add(&mut self.counts.exposures, 1)?;
        if fresh {
            // The next ordinal fits because id != NONE.
            self.counts.positions += 1;
            bank[id as usize].0 = Cell {
                scope: self.scope.get(),
                id,
                remaining: self.grid.unit(),
                role,
                ..Cell::default()
            };
        }
        Ok(Head(CopyState {
            scope: self.scope,
            id,
            local: 0,
        }))
    }

    /// Advance one unresolved pair through its first delivery. An error
    /// leaves both heads, the entire bank and all counters untouched.
    fn advance(
        &mut self,
        bank: &mut [Position],
        forward: &mut Head,
        reverse: &mut Head,
    ) -> Checked<Event> {
        self.run::<false>(bank, forward, reverse)
    }
}

#[cfg(test)]
#[path = "saturated_tests.rs"]
mod tests;
