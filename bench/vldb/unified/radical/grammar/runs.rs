//! Extract one token per maximal run of a label, across all predicates.
//! Equal ranges share a registration, even if other ranges cross them.
use super::{Label, Rule};
use crate::contract::Triple;
use std::cmp::Reverse;

pub(super) fn maximal(rows: &[Triple], bounds: &[usize]) -> Vec<Rule> {
    let mut active: Vec<(Label, usize)> = Vec::new();
    let mut finished = Vec::new();
    for (at, region) in bounds.windows(2).enumerate() {
        let mut prior = std::mem::take(&mut active).into_iter().peekable();
        let mut advance = |(key, begin)| finished.push((begin, Reverse(at), key));
        for &[_, p, o] in &rows[region[0]..region[1]] {
            let key = [p, o];
            if active.last().is_some_and(|&(k, _)| k == key) {
                continue;
            }
            while prior.peek().is_some_and(|&(k, _)| k < key) {
                advance(prior.next().unwrap());
            }
            let begin = prior.next_if(|&(k, _)| k == key).map_or(at, |(_, i)| i);
            active.push((key, begin));
        }
        prior.for_each(advance);
    }
    let stop = bounds.len() - 1;
    finished.extend(
        active
            .into_iter()
            .map(|(key, begin)| (begin, Reverse(stop), key)),
    );
    finished.sort_unstable();
    let mut result = Vec::new();
    for group in finished.chunk_by(|a, b| (a.0, a.1) == (b.0, b.1)) {
        let (from, Reverse(end), _) = group[0];
        result.push(Rule {
            from,
            end,
            labels: group.iter().map(|item| item.2).collect(),
        });
    }
    result
}
