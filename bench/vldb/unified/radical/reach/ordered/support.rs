//! Equal sets of covering heads imply equal outgoing stars. Equal
//! owner sets of (p,o) imply equal incoming neighborhoods. Retain only
//! consecutive demand occurrences with exactly identical signatures.
use super::{Budget, Endpoint, Failure};
use crate::contract::Work;
use std::ops::Range;

struct Class {
    start: usize,
    weight: u128,
    heads: Range<usize>,
}

#[derive(Default)]
pub(super) struct Demand {
    occurrences: Vec<Endpoint>,
    classes: Vec<Class>,
    heads: Vec<usize>,
}

impl Demand {
    pub fn group(
        input: &[Endpoint],
        mut signature: impl FnMut(u64, &mut dyn FnMut(usize) -> bool, &mut Work),
        budget: &mut Budget,
        w: &mut Work,
    ) -> Result<Self, Failure> {
        let mut view = Self::default();
        for &item in input {
            if item.1 > 0 {
                budget.push(&mut view.occurrences, item)?;
            }
        }
        view.occurrences.sort_unstable();
        w.sorted += view.occurrences.len() as u64;
        let mut first = 0;
        for equal in view.occurrences.chunk_by(|a, b| a.0 == b.0) {
            let begin = view.heads.len();
            let mut result = Ok(());
            signature(
                equal[0].0,
                &mut |h| {
                    result = budget.push(&mut view.heads, h);
                    result.is_ok()
                },
                w,
            );
            result?;
            let heads = begin..view.heads.len();
            if heads.len() > 1 {
                view.heads[heads.clone()].sort_unstable();
                w.sorted += heads.len() as u64;
            }
            let weight: u128 = equal.iter().map(|x| u128::from(x.1)).sum();
            match view.classes.last_mut() {
                Some(prev) if view.heads[heads.clone()] == view.heads[prev.heads.clone()] => {
                    prev.weight += weight;
                    view.heads.truncate(begin);
                }
                _ => budget.push(
                    &mut view.classes,
                    Class {
                        start: first,
                        weight,
                        heads,
                    },
                )?,
            }
            first += equal.len();
        }
        Ok(view)
    }

    pub fn len(&self) -> usize {
        self.classes.len()
    }
    pub fn heads(&self, i: usize) -> &[usize] {
        &self.heads[self.classes[i].heads.clone()]
    }
    pub fn block(&self, i: usize) -> (Range<usize>, u128) {
        let start = self.classes[i].start;
        let end = self
            .classes
            .get(i + 1)
            .map_or(self.occurrences.len(), |x| x.start);
        (start..end, self.classes[i].weight)
    }
    pub fn take(self) -> Vec<Endpoint> {
        self.occurrences
    }
}

/// Invert only requested target classes. An unreachable empty signature
/// cannot force a search to continue once all live classes have answers.
pub(super) struct Targets {
    index: Vec<(usize, usize)>,
    active: usize,
}

impl Targets {
    pub fn new(demand: &Demand, budget: &mut Budget, w: &mut Work) -> Result<Self, Failure> {
        let mut index = Vec::new();
        let mut active = 0;
        for i in 0..demand.len() {
            let owners = demand.heads(i);
            if !owners.is_empty() {
                active += 1;
            }
            for &h in owners {
                budget.push(&mut index, (h, i))?;
            }
        }
        index.sort_unstable();
        w.sorted += index.len() as u64;
        Ok(Self { index, active })
    }
    pub fn active(&self) -> usize {
        self.active
    }
    pub fn at(&self, h: usize) -> impl Iterator<Item = usize> + '_ {
        let i = self.index.partition_point(|row| row.0 < h);
        self.index[i..]
            .iter()
            .take_while(move |row| row.0 == h)
            .map(|row| row.1)
    }
}

#[test]
fn admission_widths_cover_group_headers() {
    assert!(std::mem::size_of::<Class>() <= 64);
    println!("class={}", std::mem::size_of::<Class>());
}
