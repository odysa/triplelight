//! Batched negative-support scan. Every vertex is already discovered.
//! A shared seek skips only an interval excluded by one fixed posting.
use super::{Search, Spoke, Star, frontier::Queue};
use crate::limits::component::Step;
use crate::model::Perm;
use crate::{ComponentFlow as Mode, ComponentOutcome as Stop, Reservation, TermId, UNBOUND};
use std::cmp::Reverse;

mod lanes;
use lanes::{Copied, Cursor, Owners, Window};

pub(super) fn walk(
    search: &mut Search<'_>,
    rule: &Star<TermId>,
    queue: &mut Queue<'_>,
    leading: TermId,
    width: usize,
    mode: Mode,
) -> Result<bool, Stop> {
    if search.meter.window() {
        Batch::new(search, leading, width, mode, Window::default())?.scan(search, rule, queue)
    } else {
        Batch::new(search, leading, width, mode, Copied)?.scan(search, rule, queue)
    }
}

struct Batch<'a, S: Owners> {
    leading: TermId,
    mode: Mode,
    owners: S,
    cursors: Vec<Cursor<S::Saved>>,
    _charge: Reservation<'a>,
}

impl<'a, S: Owners> Batch<'a, S> {
    fn new(
        search: &mut Search<'a>,
        leading: TermId,
        width: usize,
        mode: Mode,
        owners: S,
    ) -> Result<Self, Stop> {
        // Width is 1..=16 and the zero-vertex case was rejected before
        // entering the walk. Keep this grant live across all queue growth.
        let width = width.min(search.meter.vertex_limit());
        let bytes = (width * size_of::<Cursor<S::Saved>>()) as u64;
        let grant = search
            .budget
            .try_charge(bytes)
            .map_err(|_| Stop::Workspace)?;
        let mut cursors = Vec::new();
        cursors
            .try_reserve_exact(width)
            .map_err(|_| Stop::Workspace)?;
        if cursors.capacity() != width {
            return Err(Stop::Workspace);
        }
        search.meter.allocated_flow(bytes);
        Ok(Self {
            leading,
            mode,
            owners,
            cursors,
            _charge: grant,
        })
    }

    fn scan(
        &mut self,
        search: &mut Search<'_>,
        rule: &Star<TermId>,
        queue: &mut Queue<'_>,
    ) -> Result<bool, Stop> {
        loop {
            self.owners
                .gather(queue, &mut search.meter, &mut self.cursors);
            if self.cursors.is_empty() {
                return Ok(false);
            }
            if self.witness(search, rule, queue)? {
                return Ok(true);
            }
            for (i, cursor) in self.cursors.iter().enumerate() {
                let vertex = self.owners.vertex(queue, &mut search.meter, i, cursor);
                search.expand(rule.closure, vertex, queue)?;
            }
        }
    }

    fn move_heads(
        &mut self,
        search: &mut Search<'_>,
        queue: &Queue<'_>,
        from: TermId,
        minimum: TermId,
    ) -> Result<bool, Stop> {
        let mut multiple = false;
        for (i, cursor) in self.cursors.iter_mut().enumerate() {
            if from != UNBOUND {
                if cursor.head == UNBOUND || cursor.head >= from {
                    continue;
                }
                // The minimum itself moves on every finite step.
                multiple |= cursor.head != minimum;
            }
            let vertex = self.owners.vertex(queue, &mut search.meter, i, cursor);
            cursor.head = search
                .seek(Step::Leading, Perm::Pos, [self.leading, vertex], from)?
                .unwrap_or(UNBOUND);
        }
        Ok(multiple)
    }

    fn witness(
        &mut self,
        search: &mut Search<'_>,
        rule: &Star<TermId>,
        queue: &Queue<'_>,
    ) -> Result<bool, Stop> {
        search.meter.batch();
        self.move_heads(search, queue, UNBOUND, UNBOUND)?;
        let mut probes = Probes::new(rule, self.cursors.len());
        // Only the cursor movement knows whether a step consumed more
        // than one distinct key. Its evidence expires at the next step.
        let mut eligible = None;
        while let Some(center) = self
            .cursors
            .iter()
            .map(|c| c.head)
            .filter(|&c| c != UNBOUND)
            .min()
        {
            let decision = probes.expose(search, center, &mut self.mode, eligible)?;
            match decision {
                Gap::Infinite => return Ok(false),
                Gap::Jump(y, Reverse(winner)) => {
                    eligible = self.move_heads(search, queue, y, center)?.then_some(winner);
                }
                Gap::Hit | Gap::Reject => {
                    if decision == Gap::Hit && search.supports(rule, center, true)? {
                        return Ok(true);
                    }
                    let Some(next) = center.0.checked_add(1) else {
                        break;
                    };
                    self.move_heads(search, queue, TermId(next), center)?;
                    eligible = None;
                }
            }
        }
        Ok(false)
    }
}

/// Maximum over a group. In a tie, the smaller posting index wins.
/// A scalar rejection has no successor evidence beyond the current key.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
enum Gap {
    Hit,
    Reject,
    Jump(TermId, Reverse<usize>),
    Infinite,
}

struct Probes<'a> {
    fixed: &'a [Option<Spoke<TermId>>],
    owners: usize,
    offset: usize,
}

impl<'a> Probes<'a> {
    fn new(rule: &'a Star<TermId>, owners: usize) -> Self {
        // Preparation puts all fixed postings first on a sequence.
        let count = rule
            .spokes
            .iter()
            .flatten()
            .take_while(|s| s.fixed.is_some())
            .count();
        Self {
            fixed: &rule.spokes[..count],
            owners,
            offset: 0,
        }
    }

    fn one(
        &self,
        search: &mut Search<'_>,
        center: TermId,
        index: usize,
        scalar: bool,
    ) -> Result<Gap, Stop> {
        let spoke = self.fixed[index].as_ref().expect("prepared fixed spoke");
        if scalar {
            return Ok(if search.contains(spoke, center)? {
                Gap::Hit
            } else {
                Gap::Reject
            });
        }
        let target = spoke.fixed.expect("fixed endpoint");
        Ok(match search.fixed_end(spoke, target, center)? {
            None => Gap::Infinite,
            Some(y) if y > center => Gap::Jump(y, Reverse(index)),
            _ => Gap::Hit,
        })
    }

    fn expose(
        &mut self,
        search: &mut Search<'_>,
        center: TermId,
        mode: &mut Mode,
        eligible: Option<usize>,
    ) -> Result<Gap, Stop> {
        let k = self.fixed.len();
        if k == 0 {
            return Ok(Gap::Hit);
        }
        let width = match mode {
            Mode::Scalar { width } | Mode::Aligned { width } => (*width).clamp(1, k),
            Mode::Omit | Mode::Calibrated { .. } => {
                return self.conditional(search, center, mode, eligible);
            }
        };
        let start = self.offset;
        loop {
            let mut best = Gap::Hit;
            let stop = (self.offset + width).min(k);
            for i in self.offset..stop {
                best =
                    best.max(self.one(search, center, i, matches!(mode, Mode::Scalar { .. }))?);
            }
            self.offset = if stop == k { 0 } else { stop };
            if best != Gap::Hit || self.offset == start {
                return Ok(best);
            }
        }
    }

    fn conditional(
        &self,
        search: &mut Search<'_>,
        center: TermId,
        mode: &mut Mode,
        eligible: Option<usize>,
    ) -> Result<Gap, Stop> {
        let mut best = Gap::Hit;
        let k = self.fixed.len();
        for i in 0..k {
            if eligible != Some(i) {
                best = best.max(self.one(search, center, i, false)?);
            }
        }
        if let Some(r) = eligible {
            if best != Gap::Hit && omit(mode, self.owners, k) {
                search.meter.omit();
            } else {
                best = best.max(self.one(search, center, r, false)?);
            }
        }
        Ok(best)
    }
}

/// Deterministic diagnostic stream, separate from independent-coin
/// expectations. Exact answers and work limits hold on every coin path.
fn omit(mode: &mut Mode, n: usize, k: usize) -> bool {
    let Mode::Calibrated { seed } = mode else {
        return matches!(mode, Mode::Omit);
    };
    let (numerator, denominator) = if n == 2 {
        (1, 2)
    } else if k == 2 {
        (1, 3)
    } else {
        (k, 2 * k + 3)
    };
    *seed = seed
        .wrapping_mul(6364136223846793005)
        .wrapping_add(1442695040888963407);
    (u128::from(*seed) * denominator as u128) < ((numerator as u128) << 64)
}
