//! Bounded virtual service for two currently selected, opposite-role heads.
//!
//! The caller owns the stable position arena and key map, one Head per pending
//! cursor, and all graph reads. A position ID includes its role. Reuse a Head
//! after parking, recomputing its quote even if it previously quoted zero.
//! Pass only an unresolved pair, consume every delivery in the returned mask,
//! and discard the entire attempt on error. Never refund service or reset a
//! live arena. No posting reply is available from virtual service alone.
//!
//! The proof assumes both private occurrences are known before purchase and
//! every feasible comparator buys at least one of the selected pair. The cap
//! includes abandoned copies. Clipping and cumulative quotes are part of the
//! bounded rule, even when all durations are exactly representable.

use super::basis::{BOTH, Basis, Checked, Error, Event, NONE, Phase, Role, add, fresh_scope};
use super::overlap::{Endpoint, Overlap};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Stats {
    pub positions: u32,
    pub exposures: u64,
    pub deliveries: u64,
    pub steps: u64,
    pub drains: u64,
    pub activations: u64,
    /// Counts drained reserves split nontrivially with a share above Q - 7.
    pub clipped_splits: u64,
    pub overlaps: u64,
    pub overlap_ticks: u64,
    pub claimed_ticks: u64,
    pub zero_steps: u64,
    pub zero_service_deliveries: u64,
    /// Elapsed on either head. Combined service is twice this.
    pub virtual_ticks: u128,
}

#[derive(Clone, Copy, Debug, Default)]
#[repr(C)]
struct Cell {
    scope: u64,
    // Reserve remaining before depletion, delivered mass afterwards.
    supply: u64,
    paid: u64,
    closed: u64,
    id: u32,
    seen: u32,
    overlap: Overlap,
    role: Role,
    phase: Phase,
    clipped: bool,
    won: bool,
}

#[derive(Clone, Copy, Debug, Default)]
#[repr(C)]
struct CopyState {
    scope: u64,
    id: u32,
    share: u32,
    private: u32,
    done: bool,
}

/// Opaque, non-clone slots. Append Position::default() on first exposure.
#[derive(Debug, Default)]
#[repr(transparent)]
pub struct Position(Cell);

/// Live occurrences cannot be copied. Dropping a parked occurrence never
/// reclaims its share, payment or place in the cap.
#[derive(Debug)]
#[repr(transparent)]
pub struct Head(CopyState);

impl Head {
    pub fn id(&self) -> u32 {
        self.0.id
    }

    pub fn done(&self) -> bool {
        self.0.done
    }
}

#[derive(Debug)]
struct Grid {
    basis: Basis,
    threshold: u64,
}

impl Grid {
    fn new(cap: u32, ticks: u32) -> Checked<Self> {
        let basis = Basis::new(cap, ticks)?;
        Ok(Self {
            threshold: basis.activation()?,
            basis,
        })
    }

    fn due(&self, cell: &Cell, head: &CopyState) -> Checked<u32> {
        if cell.phase == Phase::Reserve {
            return u32::try_from(cell.supply).map_err(|_| Error::Invariant);
        }
        let f = if cell.phase == Phase::Active {
            u64::from(cell.overlap.amount())
        } else {
            0
        };
        // The next delivery must cover the cumulative adjusted mass of
        // deliveries so far plus this copy. A claim F reduces the required
        // payment to ceil((mass + F) / sqrt(cap)) - F.
        let mass = u64::from(self.basis.mass(cell.clipped, head.share)?);
        let z = cell
            .supply
            .checked_add(mass)
            .and_then(|v| v.checked_add(f))
            .ok_or(Error::Overflow)?;
        let paid = cell
            .closed
            .checked_add(u64::from(head.private))
            .and_then(|v| v.checked_add(f))
            .ok_or(Error::Overflow)?;
        // A discount can exceed the current unpaid amount. Saturate only here.
        let mut remaining = self.basis.up(z)?.saturating_sub(paid);
        if cell.phase == Phase::Private {
            let until = self
                .threshold
                .checked_sub(cell.paid)
                .ok_or(Error::Invariant)?;
            remaining = remaining.min(until);
        }
        u32::try_from(remaining).map_err(|_| Error::Invariant)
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
    // Incoming credit is provisional until this position activates.
    // Publish the decision and its statistics before either head delivers.
    fn activate(&mut self, won: bool, counts: &mut Stats) -> Checked<()> {
        if self.won || self.phase != Phase::Private {
            return Err(Error::Invariant);
        }
        self.won = won;
        self.phase = Phase::Active;
        add(&mut counts.activations, 1)?;
        add(&mut counts.claimed_ticks, u64::from(self.overlap.amount()))
    }

    fn admit(&mut self, role: Role, cap: u32) -> Checked<()> {
        if self.role != role {
            return Err(Error::Role);
        }
        if self.seen >= cap {
            return Err(Error::CopyLimit);
        }
        self.seen += 1;
        Ok(())
    }

    fn pay(
        &mut self,
        grid: &Grid,
        copy: &mut CopyState,
        dt: u32,
        counts: &mut Stats,
    ) -> Checked<()> {
        if self.phase == Phase::Reserve {
            self.supply = self
                .supply
                .checked_sub(u64::from(dt))
                .ok_or(Error::Invariant)?;
            copy.share = copy.share.checked_add(dt).ok_or(Error::Overflow)?;
            self.clipped |= grid.basis.heavy(copy.share);
            if self.supply == 0 {
                self.phase = Phase::Private;
                add(&mut counts.drains, 1)?;
                if self.clipped && copy.share < grid.basis.ticks() {
                    add(&mut counts.clipped_splits, 1)?;
                }
            }
        } else {
            copy.private = copy.private.checked_add(dt).ok_or(Error::Overflow)?;
            add(&mut self.paid, u64::from(dt))?;
        }
        if u64::from(copy.share) + u64::from(copy.private) > u64::from(grid.basis.ticks()) {
            return Err(Error::Invariant);
        }
        Ok(())
    }

    fn deliver(&mut self, grid: &Grid, copy: &mut CopyState, counts: &mut Stats) -> Checked<()> {
        let mass = grid.basis.mass(self.clipped, copy.share)?;
        add(&mut self.supply, u64::from(mass))?;
        add(&mut self.closed, u64::from(copy.private))?;
        if self.closed > self.paid
            || self.supply > u64::from(grid.basis.width() - 1) * u64::from(grid.basis.ticks())
        {
            return Err(Error::Invariant);
        }
        add(&mut counts.deliveries, 1)?;
        if copy.share == 0 && copy.private == 0 {
            add(&mut counts.zero_service_deliveries, 1)?;
        }
        copy.done = true;
        Ok(())
    }
}

/// One clock per independent attempt. Owns only arithmetic state and counters.
#[derive(Debug)]
pub struct Clock {
    grid: Grid,
    scope: u64,
    counts: Stats,
}

impl Clock {
    /// Require at least two possible copies and 64 ticks per reserve.
    pub fn new(cap: u32, ticks: u32) -> Checked<Self> {
        Ok(Self {
            grid: Grid::new(cap, ticks)?,
            scope: fresh_scope()?.get(),
            counts: Stats::default(),
        })
    }

    pub fn stats(&self) -> Stats {
        self.counts
    }

    fn cell<'a>(&self, positions: &'a [Position], id: u32) -> Checked<&'a Cell> {
        let c = &positions.get(id as usize).ok_or(Error::Bounds)?.0;
        if c.scope != self.scope || c.id != id || id >= self.counts.positions {
            return Err(Error::Stale);
        }
        Ok(c)
    }

    /// Distance to the next event. A zero quote is provisional until selected.
    pub fn quote(&self, positions: &[Position], head: &Head) -> Checked<u32> {
        if head.0.scope != self.scope {
            return Err(Error::Stale);
        }
        if head.done() {
            return Err(Error::Delivered);
        }
        self.grid.due(self.cell(positions, head.id())?, &head.0)
    }

    /// One joint event. A failed step leaves both heads, the bank and counts intact.
    /// Resume the same pair after a step without delivery.
    pub fn step(
        &mut self,
        positions: &mut [Position],
        forward: &mut Head,
        reverse: &mut Head,
    ) -> Checked<Event> {
        let quotes = [
            self.quote(positions, forward)?,
            self.quote(positions, reverse)?,
        ];
        let mut heads = [forward.0, reverse.0];
        let mut pair = [
            positions[forward.id() as usize].0,
            positions[reverse.id() as usize].0,
        ];
        if pair[0].role != Role::Forward || pair[1].role != Role::Reverse {
            return Err(Error::Role);
        }
        let dt = quotes[0].min(quotes[1]);
        let mut e = Event {
            ticks: dt,
            steps: 1,
            ..Event::default()
        };
        let mut counts = self.stats();
        for i in 0..2 {
            if pair[i].phase == Phase::Reserve {
                e.reserves |= 1 << i;
            }
            pair[i].pay(&self.grid, &mut heads[i], dt, &mut counts)?;
        }
        if e.reserves == BOTH {
            Overlap::link(&mut pair, dt, self.grid.basis.ticks())?;
            add(&mut counts.overlaps, 1)?;
            add(&mut counts.overlap_ticks, u64::from(dt))?;
        }
        let mut parents = [None; 2];
        // Declare every claim in role order before *either* delivery.
        for (i, update) in parents.iter_mut().enumerate() {
            if pair[i].phase == Phase::Private && pair[i].paid == self.grid.threshold {
                let (won, parent) = Overlap::claim(&mut pair, i, self.grid.basis.ticks(), |id| {
                    self.cell(positions, id).copied()
                })?;
                pair[i].activate(won, &mut counts)?;
                *update = parent;
                e.activations |= 1 << i;
            }
        }
        for i in 0..2 {
            // Only a drain or activation changes the target on this side.
            if quotes[i] != dt {
                continue;
            }
            let new_target = (e.reserves | e.activations) & (1 << i) != 0;
            let sole_owner = heads[i].share == self.grid.basis.ticks();
            if sole_owner || !new_target || self.grid.due(&pair[i], &heads[i])? == 0 {
                pair[i].deliver(&self.grid, &mut heads[i], &mut counts)?;
                e.deliveries |= 1 << i;
            }
        }
        if (dt == 0 && e.deliveries == 0) || counts.claimed_ticks > counts.overlap_ticks {
            return Err(Error::Invariant);
        }
        add(&mut counts.steps, 1)?;
        add(&mut counts.zero_steps, u64::from(dt == 0))?;
        counts.virtual_ticks = counts
            .virtual_ticks
            .checked_add(u128::from(dt))
            .ok_or(Error::Overflow)?;
        // External parent updates concern opposite roles and cannot alias.
        for parent in parents.into_iter().flatten() {
            positions[parent.id as usize].0 = parent;
        }
        for c in pair {
            positions[c.id as usize].0 = c;
        }
        forward.0 = heads[0];
        reverse.0 = heads[1];
        self.counts = counts;
        Ok(e)
    }
}

impl super::Kernel for Clock {
    type Position = Position;
    type Head = Head;
    type Receipt = super::Common;

    fn receipt(&self, usage: [u64; 4]) -> Checked<Self::Receipt> {
        let s = self.stats();
        let ticks = u64::try_from(s.virtual_ticks).map_err(|_| Error::Overflow)?;
        let bill = (usage, [s.activations, s.steps, ticks]);
        Ok(bill)
    }

    fn inspect(head: &Head) -> (u32, bool) {
        (head.id(), head.done())
    }

    /// New IDs form a dense prefix starting at zero. The bank may grow or move.
    /// Existing IDs and their slots must remain stable for the entire attempt.
    fn expose(&mut self, positions: &mut [Position], id: u32, role: Role) -> Checked<Head> {
        if id == NONE || id > self.counts.positions {
            return Err(Error::Bounds);
        }
        let fresh = id == self.counts.positions;
        let mut c = if fresh {
            if positions.get(id as usize).ok_or(Error::Bounds)?.0.scope != 0 {
                return Err(Error::Stale);
            }
            Cell {
                id,
                role,
                scope: self.scope,
                supply: u64::from(self.grid.basis.ticks()),
                ..Cell::default()
            }
        } else {
            *self.cell(positions, id)?
        };
        c.admit(role, self.grid.basis.width())?;
        add(&mut self.counts.exposures, 1)?;
        if fresh {
            // id != NONE and positions == id.
            self.counts.positions += 1;
        }
        positions[id as usize].0 = c;
        Ok(Head(CopyState {
            scope: self.scope,
            id,
            ..CopyState::default()
        }))
    }

    /// Advance the selected pair through at most two drains, two activations
    /// and one final delivery event. Abort the entire attempt on any error.
    fn advance(
        &mut self,
        positions: &mut [Position],
        forward: &mut Head,
        reverse: &mut Head,
    ) -> Checked<Event> {
        let mut total = Event::default();
        for _ in 0..5 {
            let step = self.step(positions, forward, reverse)?;
            total.ticks = total.ticks.checked_add(step.ticks).ok_or(Error::Overflow)?;
            total.steps += 1;
            total.reserves |= step.reserves;
            total.activations |= step.activations;
            if step.deliveries != 0 {
                total.deliveries = step.deliveries;
                return Ok(total);
            }
        }
        Err(Error::Invariant)
    }
}

#[cfg(test)]
#[path = "clock_tests.rs"]
mod tests;
