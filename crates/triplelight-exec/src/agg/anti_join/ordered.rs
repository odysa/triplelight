//! An optional ordered reduction for a single hub and one witness IRI.
//! Membership is shared by every contribution from that hub. The values
//! themselves must be added one at a time, including repeated witnesses.
//! The ordinary aggregate remains the fallback if the source order is
//! unavailable or operands change type.
use super::{
    AggKind, AntiJoinPlan, Ctx, IdMap, Num, Perm, Row, Snapshot, TermId, TermPattern, expr,
    storage_failure,
};
use crate::Reservation;

struct Event {
    source: [u64; 2],
    hub: TermId,
    amount: f32,
}

pub(super) struct Ordered<'a> {
    witness: usize,
    events: Vec<Event>,
    bound: f64,
    _held: Option<Reservation<'a>>,
}

impl<'a> Ordered<'a> {
    pub(super) fn new<S: Snapshot + ?Sized>(
        ctx: &Ctx<'a, S>,
        plan: &AntiJoinPlan<'_>,
        groups: usize,
        rows: usize,
    ) -> Option<Self> {
        if !(1..=64).contains(&groups)
            || rows == 0
            || ctx
                .snap
                .iri_source_order(&mut [])
                .unwrap_or_else(|e| storage_failure(e))
                .is_none()
        {
            return None;
        }
        let mut witness = None;
        for pattern in plan.right_pats {
            if let TermPattern::Variable(v) = &pattern.subject {
                let col = ctx.var(v);
                if col != plan.k_col && witness.replace(col).is_some_and(|prior| prior != col) {
                    return None;
                }
            }
        }
        let witness = witness?;
        let bytes = size_of::<Event>() + 2 * size_of::<(TermId, u64)>();
        let cost = (rows as u64)
            .saturating_mul(bytes as u64)
            .saturating_add(4096);
        let held = ctx.budget.map(|b| b.try_charge(cost)).transpose().ok()?;
        Some(Self {
            witness,
            events: Vec::with_capacity(rows),
            bound: 0.0,
            _held: held,
        })
    }

    pub(super) fn push(&mut self, hub: TermId, row: &[TermId], value: Option<Num>) -> bool {
        let Some(Num::Flt(x)) = value else {
            return false;
        };
        let amount = x as f32;
        if !amount.is_finite() {
            return false;
        }
        self.bound += if amount.fract() == 0.0 {
            x.abs()
        } else {
            f64::INFINITY
        };
        self.events.push(Event {
            source: [hub.0, row[self.witness].0],
            hub,
            amount,
        });
        true
    }

    pub(super) fn finish<S: Snapshot + ?Sized>(
        mut self,
        ctx: &Ctx<'_, S>,
        plan: &AntiJoinPlan<'_>,
        pred: Option<TermId>,
        groups: &[TermId],
    ) -> Option<Vec<Row>> {
        // A subset of integral terms whose total absolute value fits the
        // exact integer range of binary32 is invariant under regrouping.
        if self.bound <= (1u64 << 24) as f64 && self.events.len() <= 1 << 24 {
            return None;
        }
        let mut terms = Vec::with_capacity(2 * self.events.len());
        for event in &self.events {
            terms.extend(event.source.map(|id| (TermId(id), 0)));
        }
        terms.sort_unstable();
        terms.dedup();
        ctx.snap
            .iri_source_order(&mut terms)
            .unwrap_or_else(|e| storage_failure(e))?;
        for (i, event) in self.events.iter_mut().enumerate() {
            if i.is_multiple_of(4096) {
                ctx.check();
            }
            for id in &mut event.source {
                *id = terms[terms.binary_search_by_key(&TermId(*id), |t| t.0).ok()?].1;
            }
        }
        // Every rank must denote one IRI. A malformed source directory
        // must not allow a hub's membership to stand in for another hub.
        terms.sort_unstable_by_key(|t| t.1);
        if terms.windows(2).any(|t| t[0].1 == t[1].1) {
            return None;
        }
        self.events.sort_unstable_by_key(|e| e.source);
        // Multiple bindings at the same witness are safe only for identical
        // contributions. Physical BGP order can change across compaction.
        if self.events.windows(2).any(|pair| {
            pair[0].source == pair[1].source && pair[0].amount.to_bits() != pair[1].amount.to_bits()
        }) {
            return None;
        }

        // A hub-major probe returns all groups for a hub in a single scan.
        // Resolve membership before proceeding to the next hub. No excluded
        // list is ever merged against a differently ordered list of keys.
        let reverse = match plan.perm {
            Perm::Pos => Perm::Pso,
            Perm::Pso => Perm::Pos,
            _ => return None,
        };
        let mut probe = ctx.snap.probe(reverse);
        let bits: IdMap<u64> = groups
            .iter()
            .enumerate()
            .map(|(i, &g)| (g, 1u64 << i))
            .collect();
        let active = u64::MAX >> (64 - groups.len());
        let mut sums = [0.0f32; 64];
        let mut counts = [0i64; 64];
        for block in self.events.chunk_by(|a, b| a.source[0] == b.source[0]) {
            ctx.check();
            let key = block[0].hub;
            let mut mask = 0;
            if let Some(p) = pred {
                super::super::visit(probe.as_mut(), &[p, key], |g| {
                    mask |= bits.get(&g).copied().unwrap_or(0);
                });
            }
            if plan.negated {
                mask ^= active;
            }
            while mask != 0 {
                let j = mask.trailing_zeros() as usize;
                mask &= mask - 1;
                counts[j] += block.len() as i64;
                for batch in block.chunks(4096) {
                    if batch.len() == 4096 {
                        ctx.check();
                    }
                    for event in batch {
                        sums[j] += event.amount;
                    }
                }
            }
        }
        let mut rows = Vec::with_capacity(groups.len());
        for (i, &group) in groups.iter().enumerate() {
            if counts[i] == 0 {
                continue;
            }
            let mut row = ctx.empty_row();
            row[plan.key_col] = group;
            let sum = Num::Flt(f64::from(sums[i]));
            let n = match plan.kind {
                AggKind::Sum => sum,
                AggKind::Avg => expr::num_op('/', sum, Num::Int(counts[i]))?,
                _ => return None,
            };
            row[plan.out_col] = ctx.intern(&n.term());
            rows.push(row);
        }
        Some(rows)
    }
}
