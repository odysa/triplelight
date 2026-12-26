//! Opt-in terminal grouped counts over a strict comparison.
//! The complete mandatory arms share just one guaranteed bound slot.
mod grouped;
mod split;

use crate::{
    Ctx, Expression, GraphPattern, Reservation, Snapshot, TermId, TriplePattern, Variable,
    storage_failure, triple_term_free,
};
use split::{MAX_ATOMS, Source};
use triplelight_rdf::{TermRef, vocab::xsd};

type Role = (TermId, TermId);
type Edge = (TermId, u32);

fn bytes<T>(n: usize) -> Option<u64> {
    let size = n.checked_mul(size_of::<T>())?;
    if size > isize::MAX as usize {
        return None;
    }
    size.try_into().ok()
}

struct Ranked<'a> {
    left: Vec<Edge>,
    right: Vec<Edge>,
    ids: Vec<TermId>,
    hold: Option<Reservation<'a>>,
}

// After a terminal reduction the answer keeps only the label dictionary.
struct Labels<'a> {
    ids: Vec<TermId>,
    _hold: Option<Reservation<'a>>,
}

struct Comparison<'q> {
    patterns: &'q [TriplePattern],
    low: &'q Variable,
    high: &'q Variable,
}

impl<'q> Comparison<'q> {
    fn partner(&self, group: &Variable) -> Option<(bool, &'q Variable)> {
        if group == self.low {
            Some((false, self.high))
        } else if group == self.high {
            Some((true, self.low))
        } else {
            None
        }
    }

    fn read(node: &'q GraphPattern) -> Option<Self> {
        let GraphPattern::Filter { expr, inner } = node else {
            return None;
        };
        let GraphPattern::Bgp { patterns } = inner.as_ref() else {
            return None;
        };
        if !(2..=MAX_ATOMS).contains(&patterns.len()) || !triple_term_free(patterns) {
            return None;
        }
        let (a, b) = match expr {
            Expression::Less(a, b) | Expression::Greater(b, a) => (a, b),
            _ => return None,
        };
        let (Expression::Variable(a), Expression::Variable(b)) = (a.as_ref(), b.as_ref()) else {
            return None;
        };

        (a != b).then_some(Self {
            patterns,
            low: a,
            high: b,
        })
    }
}

impl<'a, S: Snapshot + ?Sized> Ctx<'a, S> {
    // Hold the outgoing arrays for the entire consumer lifetime. Labels are
    // decoded once per unique ID. Keep all byte charges until ranking ends.
    fn ranked_roles(&self, left: &[Role], right: &[Role], reverse: bool) -> Option<Ranked<'a>> {
        let n = left.len().checked_add(right.len())?;
        let hold = self.reserve(bytes::<Edge>(n)?.checked_add(bytes::<TermId>(n)?)?);
        let _raw = self.reserve(bytes::<TermId>(n)?);
        let mut keys = Vec::with_capacity(n);
        for (i, &(_, id)) in left.iter().chain(right).enumerate() {
            if i.is_multiple_of(4096) {
                self.check()
            }
            keys.push(id);
        }
        let mut calls = 0usize;
        let mut tick = || {
            if calls.is_multiple_of(4096) {
                self.check()
            }
            calls = calls.wrapping_add(1);
        };
        keys.sort_unstable_by(|a, b| {
            tick();
            a.cmp(b)
        });
        keys.dedup_by(|a, b| {
            tick();
            a == b
        });
        let count = u32::try_from(keys.len()).ok()?;
        let _labels = self.reserve(bytes::<Option<Box<str>>>(keys.len())?);
        let mut text = self.reserve(0);
        let mut total = 0u64;
        let mut labels = vec![None; keys.len()];
        for (chunk, items) in keys.chunks(1024).zip(labels.chunks_mut(1024)) {
            self.check();
            let mut valid = true;
            self.snap
                .with_terms(chunk, &mut |i, t| {
                    let TermRef::Literal(l) = t else {
                        valid = false;
                        return;
                    };
                    if l.datatype() != xsd::STRING
                        || l.language().is_some()
                        || i >= items.len()
                        || items[i].is_some()
                    {
                        valid = false;
                        return;
                    }
                    let Some(next) = total.checked_add(l.value().len() as u64) else {
                        valid = false;
                        return;
                    };
                    Self::resize(&mut text, next);
                    total = next;
                    items[i] = Some(Box::<str>::from(l.value()));
                })
                .unwrap_or_else(|e| storage_failure(e));
            if !valid || items.iter().any(Option::is_none) {
                return None;
            }
        }
        let _ord = self.reserve(bytes::<[u32; 2]>(keys.len())?);
        let mut order: Vec<u32> = (0..count).collect();
        order.sort_unstable_by(|&a, &b| {
            tick();
            let order = labels[a as usize].cmp(&labels[b as usize]);
            if reverse { order.reverse() } else { order }
        });
        let mut rank = vec![0u32; keys.len()];
        let mut ids = Vec::with_capacity(keys.len());
        for (at, &src) in order.iter().enumerate() {
            tick();
            let j = src as usize;
            if at > 0 && labels[order[at - 1] as usize] == labels[j] {
                return None;
            }
            rank[j] = at as u32;
            ids.push(keys[j]);
        }
        let mut convert = |rows: &[Role]| -> Option<Vec<Edge>> {
            let mut result = Vec::with_capacity(rows.len());
            for &(s, k) in rows {
                tick();
                result.push((s, rank[keys.binary_search(&k).ok()?]));
            }
            Some(result)
        };
        Some(Ranked {
            hold,
            left: convert(left)?,
            right: convert(right)?,
            ids,
        })
    }

    // A terminal fold loses access to the ranked incidence lists on return.
    // Free both lists before shrinking the lease or allocating result IDs.
    fn reduce_ranked<T>(
        mut ranked: Ranked<'a>,
        fold: impl FnOnce(&mut [Edge], &mut [Edge], usize) -> Option<T>,
    ) -> Option<(Labels<'a>, T)> {
        let value = fold(&mut ranked.left, &mut ranked.right, ranked.ids.len())?;
        drop((ranked.left, ranked.right));
        Self::resize(&mut ranked.hold, bytes::<TermId>(ranked.ids.capacity())?);
        Some((
            Labels {
                ids: ranked.ids,
                _hold: ranked.hold,
            },
            value,
        ))
    }
}
