//! Batched negative-support scan. Every vertex is already discovered.
//! A shared seek skips only an interval excluded by one fixed posting.
use super::{Search, Spoke, Star, frontier::Queue};
use crate::limits::component::Step;
use crate::model::Perm;
use crate::{ComponentFlow as Mode, ComponentOutcome as Stop, Reservation, TermId, UNBOUND};
use std::cmp::Reverse;

struct Cursor {
    vertex: TermId,
    // Valid storage IDs are nonzero. UNBOUND therefore marks exhaustion
    // without reserving a real ID at the top of the domain.
    head: TermId,
}

pub(super) struct Batch<'a> {
    leading: TermId,
    mode: Mode,
    cursors: Vec<Cursor>,
    _charge: Reservation<'a>,
}

impl<'a> Batch<'a> {
    pub(super) fn new(
        search: &mut Search<'a>,
        leading: TermId,
        width: usize,
        mode: Mode,
    ) -> Result<Self, Stop> {
        // Width is 1..=16 and the zero-vertex case was rejected before
        // entering the walk. Keep this grant live across all queue growth.
        let width = width.min(search.meter.vertex_limit());
        let bytes = (width * size_of::<Cursor>()) as u64;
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
            cursors,
            _charge: grant,
        })
    }

    pub(super) fn gather(&mut self, first: TermId, queue: &mut Queue<'_>) {
        self.cursors.clear();
        self.cursors.push(Cursor {
            vertex: first,
            head: UNBOUND,
        });
        while self.cursors.len() < self.cursors.capacity() {
            let Some(vertex) = queue.pop() else { break };
            self.cursors.push(Cursor {
                vertex,
                head: UNBOUND,
            });
        }
    }

    pub(super) fn vertices(&self) -> impl Iterator<Item = TermId> + '_ {
        self.cursors.iter().map(|cursor| cursor.vertex)
    }

    fn move_heads(
        &mut self,
        search: &mut Search<'_>,
        from: TermId,
        minimum: TermId,
    ) -> Result<bool, Stop> {
        let mut multiple = false;
        for cursor in &mut self.cursors {
            if from != UNBOUND {
                if cursor.head == UNBOUND || cursor.head >= from {
                    continue;
                }
                // The minimum itself moves on every finite step.
                multiple |= cursor.head != minimum;
            }
            cursor.head = search
                .seek(
                    Step::Leading,
                    Perm::Pos,
                    [self.leading, cursor.vertex],
                    from,
                )?
                .unwrap_or(UNBOUND);
        }
        Ok(multiple)
    }

    pub(super) fn witness(
        &mut self,
        search: &mut Search<'_>,
        rule: &Star<TermId>,
    ) -> Result<bool, Stop> {
        search.meter.batch();
        self.move_heads(search, UNBOUND, UNBOUND)?;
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
                    eligible = self.move_heads(search, y, center)?.then_some(winner);
                }
                Gap::Hit | Gap::Reject => {
                    if decision == Gap::Hit && search.supports(rule, center, true)? {
                        return Ok(true);
                    }
                    let Some(next) = center.0.checked_add(1) else {
                        break;
                    };
                    self.move_heads(search, TermId(next), center)?;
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
