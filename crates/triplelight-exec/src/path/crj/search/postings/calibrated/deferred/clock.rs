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

use std::sync::atomic::{AtomicU64, Ordering::Relaxed};

const NONE: u32 = u32::MAX;
const MIN_TICKS: u32 = 64;
// At or above this complementary mass the individual credit bound absorbs one
// rounding tick. For a smaller mass give that copy zero adjusted mass.
const MIN_MASS: u32 = 7;
const FORWARD: u8 = 1;
const REVERSE: u8 = 2;
const BOTH: u8 = FORWARD | REVERSE;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Error {
    Configuration,
    Bounds,
    Stale,
    Role,
    CopyLimit,
    Delivered,
    Overflow,
    Invariant,
}

type Checked<T> = Result<T, Error>;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
#[repr(u8)]
pub enum Role {
    #[default]
    Forward,
    Reverse,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
#[repr(u8)]
enum Phase {
    #[default]
    Reserve,
    Private,
    Active,
}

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

/// Masks use bit 0 for forward and bit 1 for reverse. For advance, activations
/// cover all transitions, and reserves reports the initial phases.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Event {
    pub ticks: u32,
    pub steps: u8,
    pub reserves: u8,
    pub activations: u8,
    pub deliveries: u8,
}

fn add(counter: &mut u64, amount: u64) -> Checked<()> {
    *counter = counter.checked_add(amount).ok_or(Error::Overflow)?;
    Ok(())
}

// No per-step synchronization. A separate scope detects stale external slots
// and parked heads from another attempt, even when the caller recycles IDs.
fn fresh_scope() -> Checked<u64> {
    static NEXT: AtomicU64 = AtomicU64::new(0);
    let mut current = NEXT.load(Relaxed);
    loop {
        let next = current.checked_add(1).ok_or(Error::Overflow)?;
        match NEXT.compare_exchange_weak(current, next, Relaxed, Relaxed) {
            Ok(_) => return Ok(next),
            Err(observed) => current = observed,
        }
    }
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
    parent: u32,
    outgoing: u32,
    // Unclaimed child weight before activation, claimed total afterwards.
    credit: u32,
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

/// A checked exact ceiling for each nonnegative z <= nQ. Compute the sole
/// square root and division at construction, with no floating point.
#[derive(Debug)]
struct Grid {
    cap: u32,
    ticks: u32,
    reciprocal: u64,
    threshold: u64,
}

impl Grid {
    fn new(cap: u32, ticks: u32) -> Checked<Self> {
        if cap < 2 || ticks < MIN_TICKS {
            return Err(Error::Configuration);
        }
        let scale = (u128::MAX / u128::from(cap)).isqrt() + 1;
        let mut p = Self {
            cap,
            ticks,
            reciprocal: u64::try_from(scale).map_err(|_| Error::Overflow)?,
            threshold: 0,
        };
        let z = u64::from(cap) * u64::from(ticks);
        p.threshold = p
            .up(z)?
            .checked_sub(u64::from(ticks))
            .ok_or(Error::Invariant)?;
        Ok(p)
    }

    fn up(&self, z: u64) -> Checked<u64> {
        if z > u64::from(self.cap) * u64::from(self.ticks) {
            return Err(Error::Bounds);
        }
        let z = u128::from(z);
        let a = (z * u128::from(self.reciprocal)) >> 64;
        // ceil(2^64/sqrt(n)) overestimates by less than one in the product.
        // a*sqrt(n) <= nQ + sqrt(n) <= n(Q+1) < 2^64.
        let below = u128::from(self.cap) * a * a < z * z;
        u64::try_from(a + u128::from(below)).map_err(|_| Error::Overflow)
    }

    fn mass(&self, cell: &Cell, head: &CopyState) -> Checked<u32> {
        if cell.clipped {
            return Ok(if head.share > self.ticks - MIN_MASS {
                0
            } else {
                self.ticks
            });
        }
        self.ticks.checked_sub(head.share).ok_or(Error::Invariant)
    }

    fn due(&self, cell: &Cell, head: &CopyState) -> Checked<u32> {
        if cell.phase == Phase::Reserve {
            return u32::try_from(cell.supply).map_err(|_| Error::Invariant);
        }
        let f = if cell.phase == Phase::Active {
            u64::from(cell.credit)
        } else {
            0
        };
        // The next delivery must cover the cumulative adjusted mass of
        // deliveries so far plus this copy. A claim F reduces the required
        // payment to ceil((mass + F) / sqrt(cap)) - F.
        let mass = u64::from(self.mass(cell, head)?);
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
        let mut remaining = self.up(z)?.saturating_sub(paid);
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

impl Cell {
    // A positive reserve-reserve interval always drains one endpoint. That endpoint
    // gets its only outgoing edge. On exact ties the forward endpoint is the child.
    fn link(pair: &mut [Self; 2], dt: u32, q: u32, counts: &mut Stats) -> Checked<()> {
        let child = usize::from(pair[0].phase == Phase::Reserve);
        let parent = 1 - child;
        if dt == 0 || pair[child].phase != Phase::Private || pair[child].parent != NONE {
            return Err(Error::Invariant);
        }
        pair[child].parent = pair[parent].id;
        pair[child].outgoing = dt;
        let incoming = pair[parent].credit.checked_add(dt).ok_or(Error::Overflow)?;
        if incoming > q {
            return Err(Error::Invariant);
        }
        pair[parent].credit = incoming;
        add(&mut counts.overlaps, 1)?;
        add(&mut counts.overlap_ticks, u64::from(dt))
    }

    // Transfer one outgoing weight only when its parent has not yet activated.
    // The other head may be the parent and activate in this very step. Otherwise
    // stage a single external credit update and apply it only on success.
    fn activate(
        clock: &Clock,
        positions: &[Position],
        pair: &mut [Self; 2],
        side: usize,
    ) -> Checked<Option<Self>> {
        let mut c = pair[side];
        let mut update = None;
        if c.won {
            return Err(Error::Invariant);
        }
        if c.parent != NONE {
            let local = pair[1 - side].id == c.parent;
            let parent = if local {
                &pair[1 - side]
            } else {
                clock.cell(positions, c.parent)?
            };
            if parent.role == c.role {
                return Err(Error::Invariant);
            }
            if parent.phase != Phase::Active {
                let balance = parent
                    .credit
                    .checked_sub(c.outgoing)
                    .ok_or(Error::Invariant)?;
                c.credit = c.credit.checked_add(c.outgoing).ok_or(Error::Overflow)?;
                c.won = true;
                if local {
                    pair[1 - side].credit = balance;
                } else {
                    update = Some(Self {
                        credit: balance,
                        ..*parent
                    });
                }
            }
        }
        if c.credit > clock.grid.ticks {
            return Err(Error::Invariant);
        }
        c.phase = Phase::Active;
        pair[side] = c;
        Ok(update)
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
            self.clipped |= copy.share > grid.ticks - MIN_MASS;
            if self.supply == 0 {
                self.phase = Phase::Private;
                add(&mut counts.drains, 1)?;
                if self.clipped && copy.share < grid.ticks {
                    add(&mut counts.clipped_splits, 1)?;
                }
            }
        } else {
            copy.private = copy.private.checked_add(dt).ok_or(Error::Overflow)?;
            add(&mut self.paid, u64::from(dt))?;
        }
        if u64::from(copy.share) + u64::from(copy.private) > u64::from(grid.ticks) {
            return Err(Error::Invariant);
        }
        Ok(())
    }

    fn deliver(&mut self, grid: &Grid, copy: &mut CopyState, counts: &mut Stats) -> Checked<()> {
        let mass = grid.mass(self, copy)?;
        add(&mut self.supply, u64::from(mass))?;
        add(&mut self.closed, u64::from(copy.private))?;
        if self.closed > self.paid || self.supply > u64::from(grid.cap - 1) * u64::from(grid.ticks)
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
            scope: fresh_scope()?,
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

    /// New IDs form a dense prefix starting at zero. The bank may grow or move.
    /// Existing IDs and their slots must remain stable for the entire attempt.
    pub fn expose(&mut self, positions: &mut [Position], id: u32, role: Role) -> Checked<Head> {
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
                supply: u64::from(self.grid.ticks),
                parent: NONE,
                ..Cell::default()
            }
        } else {
            *self.cell(positions, id)?
        };
        c.admit(role, self.grid.cap)?;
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
            Cell::link(&mut pair, dt, self.grid.ticks, &mut counts)?;
        }
        let mut parents = [None; 2];
        // Declare every claim in role order before *either* delivery.
        for (i, update) in parents.iter_mut().enumerate() {
            if pair[i].phase == Phase::Private && pair[i].paid == self.grid.threshold {
                *update = Cell::activate(self, positions, &mut pair, i)?;
                e.activations |= 1 << i;
                add(&mut counts.activations, 1)?;
                add(&mut counts.claimed_ticks, u64::from(pair[i].credit))?;
            }
        }
        for i in 0..2 {
            // Only a drain or activation changes the target on this side.
            if quotes[i] != dt {
                continue;
            }
            let new_target = (e.reserves | e.activations) & (1 << i) != 0;
            let sole_owner = heads[i].share == self.grid.ticks;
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

    /// Advance the selected pair through at most two drains, two activations
    /// and one final delivery event. Abort the entire attempt on any error.
    pub fn advance(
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
