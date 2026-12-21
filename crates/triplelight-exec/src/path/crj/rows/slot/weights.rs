//! A sign at a chunk boundary also reveals its weight when we preserve
//! the occurrence head. All other unmeasured labels weigh at least one.
use super::WeightRule;

#[derive(Default)]
pub(super) struct Weights {
    labels: [usize; 2],
    pending: [usize; 2],
    lower: [usize; 2],
}

impl Weights {
    pub(super) fn label(&mut self, yes: bool, known: Option<usize>) {
        let side = usize::from(yes);
        self.labels[side] += 1;
        self.lower[side] += known.unwrap_or(1);
        self.pending[side] += usize::from(known.is_none());
    }

    pub(super) fn weigh_positives(&self) -> bool {
        self.pending[1] <= self.pending[0]
    }

    pub(super) fn reveal(&mut self, yes: bool, actual: usize) {
        let side = usize::from(yes);
        self.pending[side] -= 1;
        self.lower[side] += actual - 1;
    }

    /// Return whether to mark negatives. Ties always mark positives.
    /// The score uses u64 for three accesses per occurrence plus a
    /// label-head load, even when a usize holds only one ordinal.
    pub(super) fn choose(&self, n: usize, rule: WeightRule) -> Option<(bool, [usize; 2])> {
        let score = |side: usize, count: usize| {
            if rule == WeightRule::Anchored {
                count as u64
            } else {
                3 * count as u64 + self.labels[side] as u64
            }
        };
        let [no, yes] = self.lower;
        if self.pending.contains(&0) {
            let yes = if self.pending[1] == 0 { yes } else { n - no };
            return Some((score(1, yes) > score(0, n - yes), [n - yes, yes]));
        }
        if rule != WeightRule::Certified {
            return None;
        }
        // Both signs have unweighed labels. Giving all spare mass to
        // the candidate side is its worst feasible completion.
        if score(1, n - no) <= score(0, no) {
            Some((false, self.lower))
        } else if score(0, n - yes) < score(1, yes) {
            Some((true, self.lower))
        } else {
            None
        }
    }
}
