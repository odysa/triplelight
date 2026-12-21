//! Bottom-up factoring in subject order. A parent takes just the labels
//! shared by both children. Residuals belong to their respective children.
use super::{Column, Relation};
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

pub(super) fn build(rows: &[Triple]) -> Relation {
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
    assemble(&subjects, rules)
}

/// The label-major incidence is canonical. Its transpose is measured as
/// redundant information even though it contains only label numbers.
fn assemble(subjects: &[u64], rules: Vec<Rule>) -> Relation {
    let mut total = 0;
    let mut path: Vec<(usize, usize)> = Vec::new();
    let mut starts = Vec::new();
    let mut lengths = Vec::new();
    let mut parents = Vec::new();
    let mut offsets = vec![0];
    let mut tokens = Vec::new();
    for (id, rule) in rules.into_iter().enumerate() {
        let Rule { from, end, labels } = rule;
        while path.last().is_some_and(|&(_, e)| e <= from) {
            path.pop();
        }
        parents.push(path.last().map_or(0, |&(parent, _)| (id - parent) as u64));
        path.push((id, end));
        starts.push(from as u64);
        lengths.push((end - from) as u64);
        total += (end - from) as u64 * labels.len() as u64;
        tokens.extend(labels.into_iter().map(|x| (x, id)));
        offsets.push(tokens.len() as u64);
    }
    if lengths.iter().all(|&n| n == 1) {
        starts.clear();
        lengths.clear();
        parents.clear();
    }
    let by_subject = Column::increasing(&offsets);
    tokens.sort_unstable();
    let mut owners = Vec::with_capacity(tokens.len());
    let mut inverse = vec![0; tokens.len()];
    let mut labels = Vec::new();
    let mut p = Vec::new();
    let mut o = Vec::new();
    for ([a, b], id) in tokens {
        if p.last() != Some(&a) || o.last() != Some(&b) {
            labels.push(owners.len() as u64);
            p.push(a);
            o.push(b);
        }
        owners.push(id as u64);
        inverse[offsets[id] as usize] = (p.len() - 1) as u64;
        offsets[id] += 1;
    }
    labels.push(owners.len() as u64);
    let mut reversed = (0..p.len() as u64).collect::<Vec<_>>();
    reversed.sort_unstable_by_key(|&i| (o[i as usize], p[i as usize]));
    Relation {
        total,
        subjects: Column::increasing(subjects),
        starts: Column::new(&starts),
        lengths: Column::new(&lengths),
        parents: Column::new(&parents),
        p: Column::new(&p),
        o: Column::new(&o),
        by_label: Column::increasing(&labels),
        owners: Column::new(&owners),
        by_subject,
        inverse: Column::new(&inverse),
        reversed: Column::new(&reversed),
    }
}
