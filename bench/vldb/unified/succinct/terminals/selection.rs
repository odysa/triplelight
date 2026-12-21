//! Frequency-ranked whole-object admission under a support-sensitive byte cap.
use super::super::distinct;
use super::{members::Form, Pair, MAX_ROWS};
use crate::contract::Triple;
use std::collections::{BTreeMap, HashMap};

const CANDIDATES: usize = 4096;
pub(super) const SIGNED_ROWS: usize = 4096;

#[derive(Clone, Copy)]
pub(super) enum Policy {
    Dense,
    Signed,
    Priced,
}

/// Misra–Gries nominates a bounded set. Recount survivors exactly and
/// include only frequencies strictly above the guaranteed threshold.
fn frequent(input: &[Triple], budget: usize) -> (usize, Vec<u64>) {
    let mut counts = HashMap::with_capacity(CANDIDATES);
    let mut n = 0;
    for [_, _, o] in distinct(input, &[]) {
        n += 1;
        if let Some(c) = counts.get_mut(&o) {
            *c += 1;
        } else if counts.len() < CANDIDATES {
            counts.insert(o, 1usize);
        } else {
            counts.retain(|_, v| {
                *v -= 1;
                *v > 0
            });
        }
    }
    for c in counts.values_mut() {
        *c = 0;
    }
    for [_, _, o] in distinct(input, &[]) {
        if let Some(c) = counts.get_mut(&o) {
            *c += 1;
        }
    }
    let floor = (n / (CANDIDATES + 1) + 1).max(64);
    let mut ranked: Vec<_> = counts.into_iter().filter(|&(_, c)| c >= floor).collect();
    ranked.sort_unstable_by_key(|&(o, c)| (std::cmp::Reverse(c), o));
    (n, ranked.into_iter().take(budget).map(|x| x.0).collect())
}

/// Reuse the sort needed for the residual object's local alphabet.
/// Distinct SPO edges appear exactly once before this pass. The threshold
/// leaves at most CANDIDATES survivors, independent of the input size.
fn frequencies(sorted: &[u64], budget: usize) -> (usize, Vec<u64>) {
    let n = sorted.len();
    let floor = (n / (CANDIDATES + 1) + 1).max(64);
    let mut ranked: Vec<_> = sorted
        .chunk_by(|a, b| a == b)
        .filter(|group| group.len() >= floor)
        .map(|group| (std::cmp::Reverse(group.len()), group[0]))
        .collect();
    ranked.sort_unstable();
    (n, ranked.into_iter().take(budget).map(|k| k.1).collect())
}

impl Policy {
    pub(super) fn configured() -> Self {
        match std::env::var("TL_SUCCINCT_SLICES").as_deref() {
            Ok("signed") => Self::Signed,
            Ok("priced") => Self::Priced,
            _ => Self::Dense,
        }
    }

    pub(super) fn signed(self) -> bool {
        !matches!(self, Self::Dense)
    }

    fn fits(self, rows: &[(Pair, usize)], support: usize, n: usize) -> bool {
        let words = if matches!(self, Self::Priced) {
            rows.iter().fold(0usize, |total, &(_, degree)| {
                // Charge tags, packed words and dense samples, in addition
                // to bounding the number of unique PO descriptors.
                total.saturating_add(1 + Form::best(support, degree).0)
            })
        } else {
            rows.len().saturating_mul(support.div_ceil(64))
        };
        words <= n / 8
    }

    /// For prefix j the support is the number of subjects whose earliest
    /// selected incidence has rank below j. Per-object predicate keys only
    /// grow. Once a prefix overflows the row cap no suffix can be admitted.
    pub(super) fn choose(
        self,
        input: &[Triple],
        budget: usize,
        sorted: Option<&[u64]>,
    ) -> (Vec<(Pair, usize)>, usize) {
        let cap = budget.min(if matches!(self, Self::Priced) {
            SIGNED_ROWS
        } else {
            MAX_ROWS
        });
        let (n, labels) = match sorted {
            Some(objects) => frequencies(objects, cap),
            None => frequent(input, cap),
        };
        let mut live = labels.len();
        if live == 0 {
            return (Vec::new(), 0);
        }
        let ranked: HashMap<_, _> = labels.iter().enumerate().map(|(i, &o)| (o, i)).collect();
        let mut predicates = vec![BTreeMap::new(); live];
        let mut first = vec![0; live + 1];
        let mut count = 0;
        for group in input.chunk_by(|x, y| x[0] == y[0]) {
            let mut rank = live;
            for [_, p, o] in distinct(group, &[]) {
                let Some(&j) = ranked.get(&o) else { continue };
                if j >= live {
                    continue;
                }
                rank = rank.min(j);
                let degree = predicates[j].entry(p).or_insert(0usize);
                count += (*degree == 0) as usize;
                *degree += 1;
                while count > cap {
                    live -= 1;
                    count -= predicates[live].len();
                    predicates[live].clear();
                }
            }
            first[rank] += 1usize;
        }

        let mut rows = Vec::with_capacity(count);
        let mut prefixes = Vec::with_capacity(live);
        let mut support = 0;
        for (j, &o) in labels[..live].iter().enumerate() {
            support += first[j];
            rows.extend(predicates[j].iter().map(|(&p, &degree)| ([o, p], degree)));
            prefixes.push((rows.len(), support));
        }
        // For each fixed row the positive count is constant. Its number
        // of exclusions, lane width and dense size all grow monotonically.
        let feasible = prefixes.partition_point(|&(end, u)| self.fits(&rows[..end], u, n));
        if feasible == 0 {
            return (Vec::new(), 0);
        }
        let (end, support) = prefixes[feasible - 1];
        rows.truncate(end);
        rows.sort_unstable();
        (rows, support)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;

    #[test]
    fn priced_prefix_matches_explicit_candidates_under_delayed_key_overflow() {
        let mut rows = Vec::new();
        for s in 0..911 {
            for o in 0..23 {
                if (s * 7 + o * 19) % 63 > o {
                    let p = if o == 0 && s > 850 { s } else { o % 3 };
                    rows.extend([[s, p, o]; 2]);
                }
            }
        }
        rows.sort_unstable();
        let mut triples = rows.clone();
        triples.dedup();
        let mut objects: Vec<_> = triples.iter().map(|x| x[2]).collect();
        objects.sort_unstable();
        let (n, labels) = frequencies(&objects, 4096);
        for cap in [1, 3, 8, 16, 24, 32, 64, 128, 256] {
            for policy in [Policy::Dense, Policy::Signed, Policy::Priced] {
                let mut best = (Vec::new(), 0);
                let mut support = BTreeSet::new();
                let mut counts = BTreeMap::new();
                for label in &labels {
                    for &[s, p, o] in &triples {
                        if o == *label {
                            support.insert(s);
                            *counts.entry([o, p]).or_insert(0) += 1;
                        }
                    }
                    let keys: Vec<_> = counts.iter().map(|(&key, &d)| (key, d)).collect();
                    if keys.len() <= cap && policy.fits(&keys, support.len(), n) {
                        best = (keys, support.len());
                    }
                }
                assert_eq!(policy.choose(&rows, cap, Some(&objects)), best);
                assert_eq!(policy.choose(&rows, cap, None), best);
            }
        }
    }
}
