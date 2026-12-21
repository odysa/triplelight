//! The sign index consumes one high word per complete chunk. A row
//! mask consumes one more per chunk, including any final partial chunk.
//! Both operations must read the old cell to preserve the chain head.
use super::WeightRule;

impl WeightRule {
    pub(super) fn uses_masks(self) -> bool {
        matches!(
            self,
            Self::MaskPrice
                | Self::MaskCertified
                | Self::MaskPrefix
                | Self::MaskBudget
                | Self::MaskInterleave
                | Self::MaskGroups
                | Self::MaskEager
        )
    }

    /// Prepay selected positive loads during the sign scan. For e
    /// eager probes and h hidden labels, even the larger possible
    /// fallback costs only floor((h+e)/2) probes in total.
    pub(super) fn eager(self, n: usize, d: usize) -> usize {
        if self != Self::MaskEager {
            return 0;
        }
        let words = (d / 32) as u64;
        let hidden = (d - d / 32 - d.div_ceil(32)) as u64;
        let base = d as u64 + 2 * (n as u64).div_ceil(32);
        let available = 114 * base / 565 - 4 * words;
        (2 * available + 1).saturating_sub(hidden).min(hidden) as usize
    }

    pub(super) fn certifies(self) -> bool {
        matches!(
            self,
            Self::Certified
                | Self::MaskCertified
                | Self::MaskPrefix
                | Self::MaskBudget
                | Self::MaskInterleave
                | Self::MaskGroups
                | Self::MaskEager
        )
    }
}

/// A limited trial pays for both words and individual weights. In an
/// interleaved pass the regular scan already pays for each word, so
/// only extra probes consume the protected prefix.
struct Pass {
    positive: bool,
    remaining: u64,
    protect: usize,
}

impl Pass {
    fn block(&mut self, signs: u32, hidden: u32, whole_groups: bool) -> [(usize, u32); 2] {
        let wanted = if self.positive { signs } else { !signs };
        let selected = hidden & wanted;
        let mut extra = 0;
        if self.protect != 0 {
            let available = hidden & !wanted;
            let count = available.count_ones() as usize;
            if count <= self.protect {
                self.protect -= count;
                extra = available;
            } else {
                // The earliest unprotected label is already in this
                // word. Probing only part of it cannot move the worst
                // regret witness to a later word.
                if !whole_groups {
                    let mut rest = available;
                    for _ in 0..self.protect {
                        rest &= rest - 1;
                    }
                    extra = available ^ rest;
                }
                self.protect = 0;
            }
        }
        [
            (usize::from(!self.positive), extra),
            (usize::from(self.positive), selected),
        ]
    }
}

#[derive(Default)]
pub(super) struct Weights {
    labels: [usize; 2],
    pending: [usize; 2],
    lower: [usize; 2],
    masks: [usize; 2],
}

impl Weights {
    pub(super) fn label(&mut self, yes: bool, known: Option<usize>) {
        let side = usize::from(yes);
        self.labels[side] += 1;
        self.lower[side] += known.unwrap_or(1);
        self.pending[side] += usize::from(known.is_none());
    }

    pub(super) fn mask(&mut self, yes: bool, weight: usize) {
        self.masks[usize::from(yes)] += 1;
        self.label(yes, Some(weight));
    }

    fn score(&self, side: usize, mass: usize) -> u64 {
        3 * mass as u64 + self.labels[side] as u64
    }

    /// Unseen labels can all take one sign. The opposite lower score is
    /// tight. If the sides tie, the positive chains must be selected.
    pub(super) fn prefix(&self, n: usize, labels: usize) -> Option<(bool, [usize; 2])> {
        let total = labels as u64 + 3 * n as u64;
        if 2 * self.score(0, self.lower[0]) >= total {
            Some((false, self.lower))
        } else if 2 * self.score(1, self.lower[1]) > total {
            Some((true, self.lower))
        } else {
            None
        }
    }

    /// A pass pays for each complete sign word loaded and weight read.
    /// Keep the earlier inspection order when its worst cost fits. When
    /// it does not, reserve a complete scan of the smaller class before
    /// trying a prefix of the old order. Both passes share observations.
    fn passes(&self, n: usize, rule: WeightRule) -> impl Iterator<Item = Pass> + use<> {
        let smaller = self.pending[1] <= self.pending[0];
        let mut first = None;
        let mut last = Pass {
            positive: smaller,
            remaining: u64::MAX,
            protect: 0,
        };
        if matches!(
            rule,
            WeightRule::MaskBudget | WeightRule::MaskInterleave | WeightRule::MaskGroups
        ) {
            let old = self.pending[1] + self.masks[1] <= self.pending[0] + self.masks[0];
            if old != smaller {
                let d = (self.labels[0] + self.labels[1]) as u64;
                let minimum = self
                    .score(0, self.lower[0])
                    .min(self.score(1, self.lower[1]));
                let base = d + 2 * (n as u64).div_ceil(32) + minimum;
                // Three accesses per completed sign word and one for
                // the fallback scan are already committed.
                let available = 114 * base / 565 - 4 * (d / 32);
                if self.pending[usize::from(old)] as u64 <= available {
                    last.positive = old;
                } else {
                    let room = available - self.pending[usize::from(smaller)] as u64;
                    if matches!(rule, WeightRule::MaskInterleave | WeightRule::MaskGroups) {
                        last.protect = room as usize;
                    } else if room != 0 {
                        first = Some(Pass {
                            positive: old,
                            remaining: room,
                            protect: 0,
                        });
                    }
                }
            }
        }
        first.into_iter().chain([last])
    }

    /// Read only the sign words and weights needed for this decision.
    /// A threshold crossing can only be caused by the current side.
    /// Precompute each side's first decisive integer mass once.
    pub(super) fn weigh(
        &mut self,
        n: usize,
        rule: WeightRule,
        partial: u32,
        known_until: usize,
        high: impl Fn(usize) -> u32,
        poll: impl Fn(),
    ) -> [usize; 2] {
        let certified = rule.certifies();
        if certified && self.choose(n, rule).is_some() {
            return [0, 0];
        }
        let labels = self.labels[0] + self.labels[1];
        let total = labels as u64 + 3 * n as u64;
        let threshold = [
            (total - 2 * self.labels[0] as u64).div_ceil(6) as usize,
            ((total - 2 * self.labels[1] as u64) / 6 + 1) as usize,
        ];
        let mut reads = 0;
        let mut words = 0;
        'pass: for mut pass in self.passes(n, rule) {
            for c in 0..labels.div_ceil(32) {
                if c.is_multiple_of(128) {
                    poll();
                }
                let start = 32 * c;
                let skip = if pass.positive {
                    known_until.saturating_sub(start)
                } else {
                    0
                };
                if skip >= 32 {
                    continue;
                }
                let count = (labels - start).min(32);
                if pass.remaining <= u64::from(count == 32) {
                    continue 'pass;
                }
                let signs = if count == 32 {
                    pass.remaining -= 1;
                    words += 1;
                    high(start + 31)
                } else {
                    partial
                };
                // Mask and sign-word positions hold no weight after
                // their writes. Skip positives observed speculatively.
                let hidden = (u32::MAX >> (32 - count.min(31))) & !u32::from(rule.uses_masks());
                for (side, mut todo) in pass.block(
                    signs,
                    hidden & (u32::MAX << skip),
                    rule == WeightRule::MaskGroups,
                ) {
                    while todo != 0 {
                        if pass.remaining == 0 {
                            continue 'pass;
                        }
                        let id = start + todo.trailing_zeros() as usize;
                        self.pending[side] -= 1;
                        self.lower[side] += high(id) as usize - 1;
                        pass.remaining -= 1;
                        reads += 1;
                        if certified
                            && (self.pending[side] == 0 || self.lower[side] >= threshold[side])
                        {
                            break 'pass;
                        }
                        todo &= todo - 1;
                    }
                }
            }
        }
        [reads, words]
    }

    /// With every sign known, one fully measured class also determines
    /// the mass on the other side. Otherwise both extreme allocations of
    /// excess multiplicity are still feasible.
    pub(super) fn choose(&self, n: usize, rule: WeightRule) -> Option<(bool, [usize; 2])> {
        let [no, yes] = self.lower;
        if self.pending.contains(&0) {
            let yes = if self.pending[1] == 0 { yes } else { n - no };
            let flip = if rule == WeightRule::Anchored {
                yes > n - yes
            } else {
                self.score(1, yes) > self.score(0, n - yes)
            };
            return Some((flip, [n - yes, yes]));
        }
        if rule.certifies() {
            self.prefix(n, self.labels[0] + self.labels[1])
        } else {
            None
        }
    }
}
