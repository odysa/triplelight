//! Rank grouped count pairs before allocating full-width solution rows.
//! Only pure numeric projections are eligible. A repeated pair of counts
//! always produces the same projected value, including expression errors.
use super::{Expression, OrderExpression, TermId, UNBOUND};
use crate::expr::{
    NumExpr,
    order::{RankedColumn, order, ranked_top},
};
use crate::id_hash::FastMap;
use std::collections::HashMap;
use triplelight_rdf::Term;

/// If HAVING reads the key, its decision cannot be shared by other
/// groups with the same counts. The numeric score remains shareable.
pub(super) enum Having<F> {
    PerPair(F),
    PerGroup(F),
}

enum Source {
    // The group term may break ties between equal scores.
    Score(Option<usize>),
    // A key-only order never needs a losing group's score.
    Group(usize),
}

pub(super) struct Ranking<'a> {
    expression: &'a Expression,
    output: usize,
    inputs: Vec<usize>,
    source: Source,
    desc: Vec<bool>,
    top: usize,
}

impl<'a> Ranking<'a> {
    pub(super) fn new(
        vars: &HashMap<String, usize>,
        keys: &[OrderExpression],
        (expression, output): (&'a Expression, usize),
        top: usize,
    ) -> Option<Self> {
        if !(1..=512).contains(&top) || !(1..=2).contains(&keys.len()) {
            return None;
        }
        fn expr(key: &OrderExpression) -> &Expression {
            match key {
                OrderExpression::Asc(e) | OrderExpression::Desc(e) => e,
            }
        }
        // This whitelist excludes EXISTS, nondeterminism and extensions.
        NumExpr::compile_value(expression, vars)?;
        let inputs = crate::expr_vars(expression)
            .iter()
            .map(|v| vars.get(v).copied())
            .collect::<Option<Vec<_>>>()?;
        let secondary = match keys.get(1).map(expr) {
            Some(Expression::Variable(v)) => Some(*vars.get(v.as_str())?),
            Some(_) => return None,
            None => None,
        };
        let source = match expr(&keys[0]) {
            e if e == expression => Source::Score(secondary),
            Expression::Variable(v) => {
                let col = *vars.get(v.as_str())?;
                if col == output {
                    Source::Score(secondary)
                } else if secondary.is_none() {
                    Source::Group(col)
                } else {
                    return None;
                }
            }
            _ => return None,
        };
        let desc = keys
            .iter()
            .map(|k| matches!(k, OrderExpression::Desc(_)))
            .collect();
        Some(Self {
            expression,
            output,
            inputs,
            source,
            desc,
            top,
        })
    }

    pub(super) fn accepts(&self, key: usize, left: &[usize], right: &[usize]) -> bool {
        !self.inputs.is_empty()
            && self
                .inputs
                .iter()
                .all(|i| left.contains(i) || right.contains(i))
            && match self.source {
                Source::Group(col) => col == key,
                Source::Score(second) => second.is_none_or(|s| s == key),
            }
    }

    /// Common pairs share one evaluation and one copy of both counts.
    /// Past the memo limit we still keep a separate tuple for each miss.
    /// Key IDs need no decoding at all unless the comparator asks for them.
    pub(super) fn select(
        &self,
        dict: &(impl crate::storage::Dictionary + ?Sized),
        pairs: impl Iterator<Item = (TermId, u64, u64)>,
        mut score: impl FnMut(&Expression, u64, u64) -> TermId,
        resolve: impl Fn(TermId) -> Term,
        mut check: impl FnMut(),
        having: Having<impl FnMut(TermId, u64, u64) -> bool>,
    ) -> Vec<(TermId, u64, u64, usize, TermId)> {
        let (per_group, mut accepts) = match having {
            Having::PerPair(f) => (false, f),
            Having::PerGroup(f) => (true, f),
        };
        if let Source::Group(_) = self.source {
            let mut groups = Vec::with_capacity(pairs.size_hint().1.unwrap_or(0).min(1 << 16));
            for (i, tuple) in pairs.enumerate() {
                if i.is_multiple_of(4096) {
                    check();
                }
                if accepts(tuple.0, tuple.1, tuple.2) {
                    groups.push(tuple);
                }
            }
            let prefix = ranked_top(
                groups.len(),
                &self.desc,
                self.top,
                dict,
                |i, _| groups[i].0,
                |id| Some(resolve(id)),
                &mut check,
            )
            .unwrap_or_else(|| {
                order(groups.len(), &self.desc, Some(self.top), |i, _| {
                    if i.is_multiple_of(4096) {
                        check();
                    }
                    Some(resolve(groups[i].0))
                })
            });
            return prefix
                .into_iter()
                .map(|i| {
                    let (key, l, r) = groups[i];
                    (key, l, r, self.output, score(self.expression, l, r))
                })
                .collect();
        }
        // Dispatch once, keeping the per-group test out of the hot
        // loop for count-only HAVING (and the no-filter case).
        let score = |l, r| score(self.expression, l, r);
        let Scored { groups, scores } = if per_group {
            score_groups::<true>(pairs, score, &mut check, accepts)
        } else {
            score_groups::<false>(pairs, score, &mut check, accepts)
        };
        let decode = |id| (id != UNBOUND).then(|| resolve(id));
        let id = |i: usize, k: usize| {
            if k == 0 {
                scores[groups[i].1].2
            } else {
                groups[i].0
            }
        };
        let prefix = RankedColumn::from_slots(
            scores.iter().map(|&(_, _, value)| value),
            groups.iter().map(|&(_, slot)| slot),
            self.top,
            &mut check,
        )
        .and_then(|column| column.select(&self.desc, dict, |i| groups[i].0, decode, &mut check))
        // Many different count pairs can still have very few scores.
        .or_else(|| {
            ranked_top(
                groups.len(),
                &self.desc,
                self.top,
                dict,
                id,
                decode,
                &mut check,
            )
        })
        .unwrap_or_else(|| {
            order(groups.len(), &self.desc, Some(self.top), |i, k| {
                if i.is_multiple_of(4096) {
                    check();
                }
                decode(id(i, k))
            })
        });
        prefix
            .into_iter()
            .map(|i| {
                let (key, slot) = groups[i];
                let (l, r, value) = scores[slot];
                (key, l, r, self.output, value)
            })
            .collect()
    }
}

struct Scored {
    groups: Vec<(TermId, usize)>,
    scores: Vec<(u64, u64, TermId)>,
}

fn score_groups<const BY_KEY: bool>(
    pairs: impl Iterator<Item = (TermId, u64, u64)>,
    mut score: impl FnMut(u64, u64) -> TermId,
    mut check: impl FnMut(),
    mut accepts: impl FnMut(TermId, u64, u64) -> bool,
) -> Scored {
    // Only count-only tests may cache a rejection for the pair.
    // An unbound score on an accepted group stays eligible.
    // Reserve a small square of the 4096 entries for exact direct
    // addressing. Sparse or large counts still use full-width keys.
    const SIDE: usize = 16;
    let mut small = [[None; SIDE]; SIDE];
    let mut memo: FastMap<(u64, u64), Option<usize>> = FastMap::default();
    let mut scores = Vec::new();
    // Dense groups have a tight upper bound. Limit speculative space
    // for sparse or almost-disjoint inputs to two MiB on 64-bit hosts.
    let mut groups = Vec::with_capacity(pairs.size_hint().1.unwrap_or(0).min(1 << 17));
    for (i, (key, l, r)) in pairs.enumerate() {
        if i.is_multiple_of(4096) {
            check();
        }
        if BY_KEY && !accepts(key, l, r) {
            continue;
        }
        let mut evaluate = || {
            (BY_KEY || accepts(key, l, r)).then(|| {
                let next = scores.len();
                scores.push((l, r, score(l, r)));
                next
            })
        };
        let code = if (l | r) < SIDE as u64 {
            *small[l as usize][r as usize].get_or_insert_with(evaluate)
        } else if let Some(&slot) = memo.get(&(l, r)) {
            slot
        } else {
            let slot = evaluate();
            if memo.len() < 4096 - SIDE * SIDE {
                memo.insert((l, r), slot);
            }
            slot
        };
        if let Some(code) = code {
            groups.push((key, code));
        }
    }
    Scored { groups, scores }
}
