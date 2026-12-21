//! Bottom-up factoring in subject order. A parent takes just the labels
//! shared by both children. Residuals belong to their respective children.
use crate::contract::Triple;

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
    let mid = from + (end - from) / 2;
    let left = factor(rows, bounds, from, mid, rules);
    let right = factor(rows, bounds, mid, end, rules);
    Rule::merge(left, right, rules)
}

/// A production owns a sorted set of labels on one half-open subject range.
/// The emitter guarantees parent-before-child interval order. It has no
/// knowledge of the eventual packed image or either navigation direction.
pub(super) type Production = (std::ops::Range<usize>, Vec<[u64; 2]>);
pub(super) fn factorize(rows: &[Triple]) -> (Vec<u64>, impl Iterator<Item = Production>) {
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
    if !subjects.is_empty() {
        factor(rows, &bounds, 0, subjects.len(), &mut rules).save(&mut rules);
    }
    rules.sort_unstable_by_key(|r| (r.from, std::cmp::Reverse(r.end)));
    (
        subjects,
        rules
            .into_iter()
            .map(|rule| (rule.from..rule.end, rule.labels)),
    )
}
