//! Propagate a batch of endpoint supports through a closure. For each
//! supported key, expand its incident edge once and replay the matching
//! seed bits. A pair's internal path witnesses never multiply its result.
//! Distinct intermediate bindings still own separate solution occurrences.
use super::factors::axis;
use crate::{
    Ctx, Row,
    id_hash::IdMap,
    model::{Perm, TermId},
    path::{Endpoint, Walk},
    pattern::Slot,
    sparql::{GraphPattern, TermPattern, TriplePattern},
    storage::Snapshot,
    storage_failure,
};
use std::{collections::VecDeque, sync::OnceLock};

fn width() -> Option<usize> {
    static MODE: OnceLock<Option<usize>> = OnceLock::new();
    *MODE.get_or_init(|| match std::env::var("TL_CRJ_SUPPORT").as_deref() {
        Ok("scalar") => Some(1),
        Ok("bits") => Some(64),
        _ => None,
    })
}

#[derive(Default)]
struct Mark {
    // For plus the initial bit has permission to expand, but is only
    // an answer after an edge brings it back to its starting vertex.
    reached: u64,
    sent: u64,
    pending: u64,
}

#[derive(Default)]
struct Supports {
    marks: IdMap<Mark>,
    todo: VecDeque<TermId>,
    limit: usize,
    remaining: usize,
    events: usize,
    lists: usize,
    probes: usize,
    outputs: usize,
}

impl Supports {
    fn add(&mut self, key: TermId, bits: u64, hit: bool) -> Option<()> {
        if self.marks.len() == self.limit && !self.marks.contains_key(&key) {
            return None;
        }
        let mark = self.marks.entry(key).or_default();
        if hit {
            mark.reached |= bits;
        }
        let delta = bits & !mark.sent;
        if delta != 0 {
            if mark.pending == 0 {
                self.todo.push_back(key);
            }
            mark.pending |= delta;
        }
        Some(())
    }

    fn propagate<S: Snapshot + ?Sized>(
        &mut self,
        graph: &S,
        seeds: &[TermId],
        walk: &Walk,
        check: impl Fn(),
    ) -> Option<()> {
        self.marks.clear();
        for (i, &seed) in seeds.iter().enumerate() {
            self.add(seed, 1 << i, walk.zero)?;
        }
        let perm = if walk.reverse { Perm::Pos } else { Perm::Pso };
        while let Some(next) = self.todo.pop_front() {
            check();
            let mark = self.marks.get_mut(&next)?;
            let delta = std::mem::take(&mut mark.pending);
            mark.sent |= delta;
            let Some(p) = walk.predicate else { continue };
            self.lists += 1;
            self.remaining = self.remaining.checked_sub(1)?;
            for batch in graph.scan(perm, &[p, next]) {
                check();
                let batch = batch.unwrap_or_else(|e| storage_failure(e));
                self.remaining = self.remaining.checked_sub(batch.len())?;
                self.events += batch.len();
                for &node in &batch.cols[2] {
                    self.add(node, delta, true)?;
                }
            }
        }
        Some(())
    }

    fn report(&self, width: usize, seeds: usize, complete: bool) {
        use std::io::Write;
        let Some(file) = std::env::var_os("TL_CRJ_SUPPORT_LOG") else {
            return;
        };
        if let Ok(mut out) = std::fs::OpenOptions::new()
            .append(true)
            .create(true)
            .open(file)
        {
            let line = format!(
                r#"{{"v":1,"width":{width},"seeds":{seeds},"edges":{},"lists":{},"probes":{},"output":{},"complete":{complete}}}"#,
                self.events, self.lists, self.probes, self.outputs
            );
            let _ = writeln!(out, "{line}");
        }
    }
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
        let width = width()?;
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
        let mut state = Supports {
            limit,
            remaining: 1 << 24,
            ..Supports::default()
        };
        let mut out = self.list(self.row_bytes());
        let mut row = input.clone();
        let complete = on_data!(self, |g| {
            let mut edge = g.probe(arm.order);
            let mut result = Some(());
            for chunk in seeds.chunks(width) {
                if state.propagate(g, chunk, &walk, || self.check()).is_none() {
                    result = None;
                    break;
                }
                for (&mid, mark) in &state.marks {
                    if mark.reached == 0 {
                        continue;
                    }
                    self.check();
                    state.probes += 1;
                    row[arm.key] = mid;
                    edge.visit(&[arm.edge, mid], &mut |value| {
                        row[arm.leaf] = value;
                        let mut bits = mark.reached;
                        while bits != 0 {
                            if state.outputs.is_multiple_of(4096) {
                                self.check()
                            }
                            row[seed] = chunk[bits.trailing_zeros() as usize];
                            bits &= bits - 1;
                            out.push_with(|| row.clone());
                            state.outputs += 1;
                        }
                    })
                    .unwrap_or_else(|e| storage_failure(e));
                }
            }
            result
        });
        state.report(width, seeds.len(), complete.is_some());
        complete?;
        drop(state);
        drop(_space);
        if !out.values.is_empty() && patterns.len() > 2 {
            let rest = patterns
                .iter()
                .enumerate()
                .find(|(i, _)| *i != seed_index && *i != arm_index)?
                .1;
            return Some(self.eval_bgp(std::slice::from_ref(rest), out.values));
        }
        Some(out.values)
    }
}
