//! Propagate a batch of endpoint supports through a closure. For each
//! supported key, expand its incident edge once and replay the matching
//! seed bits. A pair's internal path witnesses never multiply its result.
//! Distinct intermediate bindings still own separate solution occurrences.
mod frontier;

use super::factors::axis;
use crate::{
    Ctx, Row, UNBOUND,
    model::{Perm, TermId},
    path::{Endpoint, Walk},
    pattern::Slot,
    plan_trace,
    sparql::{GraphPattern, TermPattern, TriplePattern},
    storage::Snapshot,
    triple_term_free,
};
use std::sync::OnceLock;

fn batch_size(bridge: bool) -> Option<usize> {
    static SUP: OnceLock<Option<usize>> = OnceLock::new();
    static BRIDGE: OnceLock<Option<usize>> = OnceLock::new();
    let (mode, name) = if bridge {
        (&BRIDGE, "TL_CRJ_BRIDGE")
    } else {
        (&SUP, "TL_CRJ_SUPPORT")
    };
    *mode.get_or_init(|| match std::env::var(name).as_deref() {
        Ok("scalar") => Some(1),
        Ok("bits") => Some(64),
        _ => None,
    })
}

struct Arm {
    key: usize,
    leaf: usize,
    edge: TermId,
    order: Perm,
}

impl Arm {
    fn resolve(pattern: &[Slot; 3], key: usize, seed: usize) -> Option<Self> {
        let [Slot::Var(s), Slot::Const(Some(edge)), Slot::Var(o)] = *pattern else {
            return None;
        };
        if s == o || s == seed || o == seed {
            return None;
        }
        let (leaf, order) = if s == key {
            (o, Perm::Pso)
        } else if o == key {
            (s, Perm::Pos)
        } else {
            return None;
        };
        Some(Self {
            key,
            leaf,
            edge,
            order,
        })
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(super) fn pull_support(
        &self,
        patterns: &[TriplePattern],
        first: Option<&GraphPattern>,
        last: &GraphPattern,
        input: &Row,
    ) -> Option<Vec<Row>> {
        let width = batch_size(false)?;
        if !(2..=3).contains(&patterns.len()) {
            return None;
        }
        let GraphPattern::Path {
            subject,
            path,
            object,
        } = first.unwrap_or(last)
        else {
            return None;
        };
        let endpoint = |t: &TermPattern| {
            if !matches!(t, TermPattern::Variable(_) | TermPattern::BlankNode(_)) {
                return None;
            }
            match self.endpoint(t)? {
                Endpoint::Column(c) => Some(c),
                _ => None,
            }
        };
        let (s, t) = (endpoint(subject)?, endpoint(object)?);
        if s == t {
            return None;
        }
        let (seed_index, (seed, perm, prefix)) =
            patterns.iter().enumerate().find_map(|(i, p)| {
                let a = axis(&self.slots(p))?;
                (a.0 == s || a.0 == t).then_some((i, a))
            })?;
        let key = if s == seed { t } else { s };
        let (arm_index, arm) = patterns
            .iter()
            .enumerate()
            .find_map(|(i, p)| Some((i, Arm::resolve(&self.slots(p), key, seed)?)))?;
        let walk = Walk::from_path(&self.resolve_path(path), t == seed)?;
        if walk.once {
            return None;
        }
        let n = self.count(perm, &prefix);
        let available = self.budget.map_or(u64::MAX, |b| b.available());
        if n > (1 << 20) || n.saturating_mul(16) > available / 4 {
            return None;
        }
        let _seed_charge = self.reserve(8 * n);
        let mut seeds = self.read_axis(perm, prefix, n as usize)?;
        if first.is_some() {
            let GraphPattern::Path {
                subject,
                path,
                object,
            } = last
            else {
                return None;
            };
            let (slot, mut accept) = self.membership_test(subject, path, object)?;
            if slot != seed {
                return None;
            }
            seeds.retain(|&x| accept(x));
        }
        // One map entry and one queued key per active vertex, including
        // capacity rounding and overlap during a hash table resize.
        let limit = (available / (8 * 192)).min(1 << 17) as usize;
        let _space = self.reserve(limit as u64 * 192);
        let mut out = self.list(self.row_bytes());
        let mut row = input.clone();
        on_data!(self, |g| frontier::incident(
            g,
            (limit, width),
            &seeds,
            &walk,
            (arm.order, arm.edge),
            || self.check(),
            |target, middle, leaf| {
                row[seed] = target;
                row[arm.key] = middle;
                row[arm.leaf] = leaf;
                out.push_with(|| row.clone());
            },
        ))?;
        drop(_space);
        // Release the staged output charge before the ordinary BGP joins
        // take ownership and account for the input rows themselves.
        drop(seeds);
        drop(_seed_charge);
        let rows = out.values;
        drop(out.charge);
        if !rows.is_empty() && patterns.len() > 2 {
            let rest = patterns
                .iter()
                .enumerate()
                .find(|(i, _)| *i != seed_index && *i != arm_index)?
                .1;
            return Some(self.eval_bgp(std::slice::from_ref(rest), rows));
        }
        Some(rows)
    }
}
struct Chain {
    seed: usize,
    first: (TermId, Walk),
    middle: Walk,
    near: Arm,
    far: Arm,
    last: (TermId, Walk),
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    fn connect_legs(
        &self,
        [anchor, link, guard]: [&GraphPattern; 3],
        edges: &[[Slot; 3]; 2],
    ) -> Option<Chain> {
        let GraphPattern::Path {
            subject,
            path,
            object,
        } = link
        else {
            return None;
        };
        let column = |t: &TermPattern| {
            if !matches!(t, TermPattern::Variable(_) | TermPattern::BlankNode(_)) {
                return None;
            }
            let Endpoint::Column(i) = self.endpoint(t)? else {
                return None;
            };
            Some(i)
        };
        let (left, right) = (column(subject)?, column(object)?);
        if left == right {
            return None;
        }
        let (seed, key, first) = if let Some(first) = self.suffix(anchor, left) {
            (left, right, first)
        } else {
            (right, left, self.suffix(anchor, right)?)
        };
        let middle = Walk::from_path(&self.resolve_path(path), seed == right)?;
        if first.1.once || middle.once {
            return None;
        }
        for i in 0..2 {
            let Some(near) = Arm::resolve(&edges[i], key, seed) else {
                continue;
            };
            let Some(far) = Arm::resolve(&edges[1 - i], near.leaf, seed) else {
                continue;
            };
            if far.leaf == key {
                continue;
            }
            let Some(last) = self.suffix(guard, far.leaf) else {
                continue;
            };
            if !last.1.once {
                return Some(Chain {
                    seed,
                    first,
                    middle,
                    near,
                    far,
                    last,
                });
            }
        }
        None
    }
    pub(super) fn anchored_chain(
        &self,
        bgp: &GraphPattern,
        paths: [&GraphPattern; 3],
        input: &[Row],
    ) -> Option<Vec<Row>> {
        let width = batch_size(true)?;
        let GraphPattern::Bgp { patterns } = bgp else {
            return None;
        };
        let [a, b] = patterns.as_slice() else {
            return None;
        };
        if input.len() != 1
            || input[0].iter().any(|&x| x != UNBOUND)
            || self.force_wide_tables
            || !triple_term_free(patterns)
            || !paths.iter().all(|p| matches!(p, GraphPattern::Path { .. }))
        {
            return None;
        }
        let edges = [self.slots(a), self.slots(b)];
        let chain = [
            [0, 1, 2],
            [2, 1, 0],
            [0, 2, 1],
            [1, 2, 0],
            [1, 0, 2],
            [2, 0, 1],
        ]
        .into_iter()
        .find_map(|order| self.connect_legs(order.map(|i| paths[i]), &edges))?;
        let mut row = input[0].clone();
        let mut output = self.list(self.row_bytes());
        let trace = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, 1));
        // One table of marks plus two sorted projections of term IDs.
        let available = self.budget.map_or(u64::MAX, |b| b.available());
        let limit = (available / (4 * 208)).min(1 << 17) as usize;
        if limit == 0 {
            return None;
        }
        let _space = self.reserve(limit as u64 * 208);
        on_data!(self, |g| chain.run(
            g,
            (limit, width),
            || self.check(),
            &mut row,
            |row| output.push_with(|| row.clone())
        ))?;
        if let Some(mut tr) = trace {
            tr.note("width", width);
            tr.finish("anchored-chain", output.len());
        }
        Some(output.values)
    }
}

impl Chain {
    /// Compile slots only once for the projection at the join boundary.
    /// The traversal cannot see the context or choose an algebraic plan.
    fn run<S: Snapshot + ?Sized>(
        self,
        graph: &S,
        limits: (usize, usize),
        check: impl Fn(),
        row: &mut Row,
        mut emit: impl FnMut(&Row),
    ) -> Option<()> {
        let slots = [self.seed, self.near.key, self.near.leaf, self.far.leaf];
        let legs = [self.near, self.far].map(|arm| (arm.order, arm.edge));
        frontier::through(
            graph,
            limits,
            [self.first, self.last],
            self.middle,
            legs,
            check,
            |ids| {
                for (slot, value) in slots.into_iter().zip(ids) {
                    row[slot] = value;
                }
                emit(row);
            },
        )
    }
}
