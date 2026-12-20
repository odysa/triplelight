//! Propagate a batch of endpoint supports through a closure. For each
//! supported key, expand its incident edge once and replay the matching
//! seed bits. A pair's internal path witnesses never multiply its result.
//! Distinct intermediate bindings still own separate solution occurrences.
mod bridge;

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

    /// Deliver one occurrence per (seed, reached vertex, incident leaf).
    /// A support mask has to be complete before its leaf list is opened.
    /// Batch-local marks and queue storage are reused on the next call.
    fn extend<S: Snapshot + ?Sized>(
        &mut self,
        graph: &S,
        walk: &Walk,
        seeds: &[TermId],
        (order, predicate): (Perm, TermId),
        check: impl Fn(),
        mut emit: impl FnMut(TermId, TermId, TermId),
    ) -> Option<()> {
        self.propagate(graph, seeds, walk, &check)?;
        let mut edge = graph.probe(order);
        for (&mid, mark) in &self.marks {
            if mark.reached == 0 {
                continue;
            }
            check();
            self.probes += 1;
            edge.visit(&[predicate, mid], &mut |value| {
                let mut bits = mark.reached;
                while bits != 0 {
                    if self.outputs.is_multiple_of(4096) {
                        check()
                    }
                    let seed = seeds[bits.trailing_zeros() as usize];
                    bits &= bits - 1;
                    emit(seed, mid, value);
                    self.outputs += 1;
                }
            })
            .unwrap_or_else(|e| storage_failure(e));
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
        let complete = on_data!(self, |g| seeds.chunks(width).try_for_each(|chunk| {
            state.extend(
                g,
                &walk,
                chunk,
                (arm.order, arm.edge),
                || self.check(),
                |target, middle, leaf| {
                    row[seed] = target;
                    row[arm.key] = middle;
                    row[arm.leaf] = leaf;
                    out.push_with(|| row.clone());
                },
            )
        }));
        state.report(width, seeds.len(), complete.is_some());
        complete?;
        drop(state);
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::bgp::sorted_probe_tests::Triples;

    fn state(limit: usize) -> Supports {
        Supports {
            limit,
            remaining: 1 << 16,
            ..Supports::default()
        }
    }

    fn walk(reverse: bool, zero: bool) -> Walk {
        Walk {
            predicate: Some(TermId(8)),
            reverse,
            zero,
            once: false,
        }
    }

    #[test]
    fn batched_support_preserves_all_reachability_bits_and_never_adds_work() {
        let seeds = [TermId(1), TermId(2), TermId(3)];
        for mask in 0..512 {
            let mut edges = Vec::new();
            let mut closure = [0u8; 3];
            for (i, row) in closure.iter_mut().enumerate() {
                for j in 0..3 {
                    if mask & (1 << (3 * i + j)) != 0 {
                        edges.push([i as u64 + 1, 8, j as u64 + 1]);
                        *row |= 1 << j;
                    }
                }
            }
            for k in 0..3 {
                let reach = closure[k];
                for row in &mut closure {
                    if *row & (1 << k) != 0 {
                        *row |= reach;
                    }
                }
            }
            let g = Triples::new(&edges);
            for reverse in [false, true] {
                for zero in [false, true] {
                    let w = walk(reverse, zero);
                    let mut group = state(3);
                    group.propagate(&g, &seeds, &w, || {}).unwrap();
                    let mut scalar = state(3);
                    for (i, seed) in seeds.iter().enumerate() {
                        scalar
                            .propagate(&g, std::slice::from_ref(seed), &w, || {})
                            .unwrap();
                        for (j, key) in seeds.iter().enumerate() {
                            let (a, b) = if reverse { (j, i) } else { (i, j) };
                            let expected = zero && a == b || closure[a] & (1 << b) != 0;
                            assert_eq!(group.marks[key].reached & (1 << i) != 0, expected);
                            assert_eq!(
                                scalar.marks.get(key).is_some_and(|m| m.reached != 0),
                                expected
                            );
                        }
                    }
                    assert!(group.events <= scalar.events && group.lists <= scalar.lists);
                }
            }
        }
    }

    #[test]
    fn high_bit_and_exhaustion_guards() {
        let seeds: Vec<_> = (1..=64).map(TermId).collect();
        let mut edges: Vec<_> = (1..=64).map(|i| [i, 8, 65]).collect();
        edges.extend([[65, 8, 66], [66, 8, 65]]);
        let g = Triples::new(&edges);
        let w = walk(false, false);
        let mut group = state(66);
        group.propagate(&g, &seeds, &w, || {}).unwrap();
        assert_eq!(group.marks[&TermId(65)].reached, u64::MAX);
        assert_eq!(group.marks[&TermId(66)].reached, u64::MAX);
        assert_eq!((group.lists, group.events), (66, 66));
        assert!(state(65).propagate(&g, &seeds, &w, || {}).is_none());
        let mut short = state(66);
        short.remaining = 131;
        assert!(short.propagate(&g, &seeds, &w, || {}).is_none());
    }
}
