//! Bottom-up factoring in subject order. A parent takes just the labels
//! shared by both children. Residuals belong to their respective children.
mod plan;
mod runs;
pub(super) mod stride;
use crate::contract::Triple;
use plan::Partition;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Shape {
    /// Matched label dictionary and incidence navigation, one rule per subject.
    Flat,
    /// Recursively divide each interval at its midpoint.
    Balanced,
    /// Optimize ordered subtrees of at most 32 subjects exactly.
    Local,
    /// Exact maximal consecutive label runs. Their spans may cross.
    Runs,
}

type Label = [u64; 2];

struct Rule {
    from: usize,
    end: usize,
    labels: Vec<Label>,
}

impl Rule {
    fn save(self, out: &mut Vec<Self>) {
        if !self.labels.is_empty() {
            out.push(self)
        }
    }
    fn merge(left: Self, right: Self, out: &mut Vec<Self>) -> Self {
        let mut parent = Self {
            from: left.from,
            end: right.end,
            labels: Vec::new(),
        };
        let mut a = left.labels.into_iter().peekable();
        let mut b = right.labels.into_iter().peekable();
        let mut l = Self {
            from: left.from,
            end: left.end,
            labels: Vec::new(),
        };
        let mut r = Self {
            from: right.from,
            end: right.end,
            labels: Vec::new(),
        };
        while let (Some(x), Some(y)) = (a.peek(), b.peek()) {
            match x.cmp(y) {
                std::cmp::Ordering::Less => l.labels.push(a.next().unwrap()),
                std::cmp::Ordering::Greater => r.labels.push(b.next().unwrap()),
                std::cmp::Ordering::Equal => {
                    parent.labels.push(a.next().unwrap());
                    b.next();
                }
            }
        }
        l.labels.extend(a);
        r.labels.extend(b);
        l.save(out);
        r.save(out);
        parent
    }
}

fn factor(
    rows: &[Triple],
    bounds: &[usize],
    from: usize,
    end: usize,
    rules: &mut Vec<Rule>,
    optimize: bool,
    partition: Option<&Partition>,
) -> Rule {
    if end == from + 1 {
        let mut labels = Vec::with_capacity(bounds[end] - bounds[from]);
        for &[_, p, o] in &rows[bounds[from]..bounds[end]] {
            let key = [p, o];
            if labels.last() != Some(&key) {
                labels.push(key)
            }
        }
        return Rule { from, end, labels };
    }
    if optimize && end - from <= plan::LIMIT {
        let local = Partition::compute(rows, &bounds[from..=end], from);
        return factor(rows, bounds, from, end, rules, false, local.as_ref());
    }
    let mid = partition.map_or_else(|| from + (end - from) / 2, |tree| tree.split(from, end));
    let left = factor(rows, bounds, from, mid, rules, optimize, partition);
    let right = factor(rows, bounds, mid, end, rules, optimize, partition);
    Rule::merge(left, right, rules)
}

/// A production owns a sorted set of labels on one half-open subject range.
/// The emitter guarantees start order, longest span first at ties. It has no
/// knowledge of the eventual packed image or either navigation direction.
pub(super) type Production = (std::ops::Range<usize>, Vec<[u64; 2]>);
pub(super) fn factorize(
    rows: &[Triple],
    shape: Shape,
) -> (Vec<u64>, impl Iterator<Item = Production>) {
    let mut subjects = Vec::new();
    let mut bounds = Vec::new();
    for (i, &[s, _, _]) in rows.iter().enumerate() {
        if subjects.last() != Some(&s) {
            subjects.push(s);
            bounds.push(i);
        }
    }
    bounds.push(rows.len());
    let mut rules = Vec::new();
    if shape == Shape::Runs {
        rules = runs::maximal(rows, &bounds);
    } else if shape == Shape::Flat {
        for i in 0..subjects.len() {
            factor(rows, &bounds, i, i + 1, &mut rules, false, None).save(&mut rules);
        }
    } else if !subjects.is_empty() {
        factor(
            rows,
            &bounds,
            0,
            subjects.len(),
            &mut rules,
            shape == Shape::Local,
            None,
        )
        .save(&mut rules);
    }
    if shape != Shape::Runs {
        rules.sort_unstable_by_key(|r| (r.from, std::cmp::Reverse(r.end)));
    }
    (
        subjects,
        rules
            .into_iter()
            .map(|rule| (rule.from..rule.end, rule.labels)),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    type Cost = (usize, usize, usize);

    fn score(input: &[Triple], shape: Shape) -> Cost {
        let (_, rules) = factorize(input, shape);
        rules.fold((0, 0, 0), |(tokens, heads, area), (range, labels)| {
            (tokens + labels.len(), heads + 1, area + range.len())
        })
    }

    // Enumerate all possible binary splits. Compute owned sets directly
    // from leaf bitsets without the run algorithm or the savings identity.
    fn brute(stars: &[u8], inherited: u8) -> Cost {
        let common = stars.iter().fold(u8::MAX, |v, x| v & x);
        let own = (common & !inherited).count_ones() as usize;
        let active = usize::from(own > 0);
        let sub = (1..stars.len())
            .map(|split| {
                let (t, h, a) = brute(&stars[..split], common);
                let (u, j, b) = brute(&stars[split..], common);
                (t + u, h + j, a + b)
            })
            .min()
            .unwrap_or_default();
        (sub.0 + own, sub.1 + active, sub.2 + active * stars.len())
    }

    #[test]
    fn exact_objective_on_every_four_subject_three_label_graph_with_live_subjects() {
        let mut improved = [0; 3];
        for graph in 0..7usize.pow(4) {
            let stars = [0, 1, 2, 3].map(|i| ((graph / 7usize.pow(i)) % 7 + 1) as u8);
            let mut rows = Vec::new();
            for (i, set) in stars.iter().enumerate() {
                for k in 0..3 {
                    if set & (1 << k) != 0 {
                        let row = [i as u64, k, u64::MAX];
                        rows.extend([row, row]);
                    }
                }
            }
            let best = score(&rows, Shape::Local);
            let balanced = score(&rows, Shape::Balanced);
            assert_eq!(best, brute(&stars, 0), "{stars:?}");
            assert!(best <= balanced);
            if best.0 < balanced.0 {
                improved[0] += 1
            } else if best.1 < balanced.1 {
                improved[1] += 1
            } else if best.2 < balanced.2 {
                improved[2] += 1
            }
        }
        assert_eq!(improved, [834, 108, 0]);
    }

    #[test]
    fn tied_token_and_head_counts_prefer_shorter_active_paths() {
        // For these labels two trees both attain five tokens in four
        // nonempty productions. Their active path sums are seven and eight.
        let mut rows = Vec::new();
        let stars = [1u8, 1, 3, 7, 6];
        for (i, set) in stars.iter().enumerate() {
            for k in 0..3 {
                if set & (1 << k) != 0 {
                    rows.push([i as u64, k, 0]);
                }
            }
        }
        assert_eq!(brute(&stars, 0), (5, 4, 7));
        assert_eq!(score(&rows, Shape::Local), (5, 4, 7));
    }

    #[test]
    fn alternating_repetition_is_a_lower_bound_for_every_ordered_tree() {
        let rows: Vec<_> = (0..4097)
            .flat_map(|s| (0..7).map(move |p| [s, p, s % 2]))
            .collect();
        for shape in [Shape::Flat, Shape::Balanced, Shape::Local, Shape::Runs] {
            assert_eq!(score(&rows, shape), (rows.len(), 4097, 4097))
        }
    }

    #[test]
    fn all_prefixes_and_suffixes_have_logarithmic_gap() {
        for m in 1..=10 {
            let n = 1usize << m;
            let rows: Vec<_> = (0..n)
                .flat_map(|s| (1..n).map(move |k| [s as u64, k as u64, u64::from(s >= k)]))
                .collect();
            assert_eq!(score(&rows, Shape::Runs).0, 2 * (n - 1));
            for shape in [Shape::Balanced, Shape::Local] {
                assert_eq!(score(&rows, shape).0, n * m);
            }
        }
    }

    #[test]
    fn minimum_interval_counts_from_independent_transition_oracle() {
        for graph in 0..7usize.pow(4) {
            let stars = [0, 1, 2, 3].map(|i| ((graph / 7usize.pow(i)) % 7 + 1) as u8);
            let mut rows = Vec::new();
            let mut previous = 0u8;
            let mut transitions = 0;
            for (i, &set) in stars.iter().enumerate() {
                transitions += (set & !previous).count_ones() as usize;
                previous = set;
                for k in 0..3 {
                    if set & (1 << k) != 0 {
                        let row = [i as u64, k, u64::MAX];
                        rows.extend([row, row]);
                    }
                }
            }
            assert_eq!(score(&rows, Shape::Runs).0, transitions);
            assert!(transitions <= brute(&stars, 0).0);
        }
    }
}
