//! Bounded traversal with batched seed masks. The two consumers differ
//! only in when they discharge the incidence at a supported vertex.
//! Neither the marks nor SPARQL evaluation state cross this boundary.
use crate::{
    id_hash::IdMap,
    model::{Perm, TermId},
    path::Walk,
    storage::Snapshot,
    storage_failure,
};
use std::collections::VecDeque;

#[derive(Default)]
struct Mark {
    // For plus the initial bit has permission to expand, but is only
    // an answer after an edge brings it back to its starting vertex.
    reached: u64,
    sent: u64,
    pending: u64,
}

impl Mark {
    /// A positive-length return can change membership even after the
    /// seed has been expanded. Only a new expansion queues this vertex.
    fn arrive(&mut self, bits: u64, hit: bool) -> bool {
        if hit {
            self.reached |= bits;
        }
        let was_idle = self.pending == 0;
        self.pending |= bits & !self.sent;
        was_idle && self.pending != 0
    }

    fn dispatch(&mut self) -> u64 {
        let delta = std::mem::take(&mut self.pending);
        debug_assert_ne!(delta, 0);
        debug_assert_eq!(self.sent & delta, 0);
        self.sent |= delta;
        delta
    }

    fn witnesses<'a>(&self, seeds: &'a [TermId]) -> impl Iterator<Item = TermId> + use<'a> {
        let mut bits = self.reached;
        std::iter::from_fn(move || {
            if bits == 0 {
                return None;
            }
            let seed = seeds[bits.trailing_zeros() as usize];
            bits &= bits - 1;
            Some(seed)
        })
    }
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
        if self.marks.entry(key).or_default().arrive(bits, hit) {
            self.todo.push_back(key);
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
            let delta = self.marks.get_mut(&next)?.dispatch();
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
                for seed in mark.witnesses(seeds) {
                    if self.outputs.is_multiple_of(4096) {
                        check()
                    }

                    emit(seed, mid, value);
                    self.outputs += 1;
                }
            })
            .unwrap_or_else(|e| storage_failure(e));
        }
        Some(())
    }

    fn report(&self, channel: &str, width: usize, seeds: usize, complete: bool) {
        use std::io::Write;
        let Some(file) = std::env::var_os(channel) else {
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
    fn new(limit: usize) -> Self {
        Self {
            limit,
            remaining: 1 << 24,
            ..Self::default()
        }
    }
    fn selected(&self) -> Vec<TermId> {
        let mut ids = Vec::with_capacity(self.marks.len());
        ids.extend(
            self.marks
                .iter()
                .filter_map(|(&id, m)| (m.reached != 0).then_some(id)),
        );
        ids.sort_unstable();
        ids
    }
    fn expand<S: Snapshot + ?Sized>(
        &mut self,
        graph: &S,
        seeds: &[TermId],
        legs: [(Perm, TermId); 2],
        guard: &[TermId],
        steps: &mut usize,
        check: impl Fn(),
        mut emit: impl FnMut([TermId; 4]),
    ) -> Option<()> {
        for (&key, mark) in &self.marks {
            if mark.reached == 0 {
                continue;
            }
            check();
            self.probes += 1;
            *steps = steps.checked_sub(1)?;
            for a in graph.scan(legs[0].0, &[legs[0].1, key]) {
                let a = a.unwrap_or_else(|e| storage_failure(e));
                *steps = steps.checked_sub(2 * a.len())?;
                self.events += a.len();
                for &center in &a.cols[2] {
                    check();
                    self.probes += 1;
                    for b in graph.scan(legs[1].0, &[legs[1].1, center]) {
                        check();
                        let b = b.unwrap_or_else(|e| storage_failure(e));
                        *steps = steps.checked_sub(b.len())?;
                        self.events += b.len();
                        for &leaf in &b.cols[2] {
                            if guard.binary_search(&leaf).is_err() {
                                continue;
                            }

                            for seed in mark.witnesses(seeds) {
                                if self.outputs.is_multiple_of(4096) {
                                    check()
                                }

                                emit([seed, key, center, leaf]);
                                self.outputs += 1;
                            }
                        }
                    }
                }
            }
        }
        Some(())
    }
}

/// Scan one incident edge per supported key, replaying the seed word.
pub(super) fn incident<S: Snapshot + ?Sized>(
    graph: &S,
    (limit, width): (usize, usize),
    seeds: &[TermId],
    walk: &Walk,
    edge: (Perm, TermId),
    check: impl Fn(),
    mut emit: impl FnMut(TermId, TermId, TermId),
) -> Option<()> {
    let mut state = Supports::new(limit);
    let complete = seeds
        .chunks(width)
        .try_for_each(|chunk| state.extend(graph, walk, chunk, edge, &check, &mut emit));
    state.report("TL_CRJ_SUPPORT_LOG", width, seeds.len(), complete.is_some());
    complete
}

/// Freeze each guard as a sorted projection. The same bounded traversal
/// then serves the next guard or batch. One work cap covers all walks.
pub(super) fn through<S: Snapshot + ?Sized>(
    graph: &S,
    (limit, width): (usize, usize),
    ends: [(TermId, Walk); 2],
    middle: Walk,
    legs: [(Perm, TermId); 2],
    check: impl Fn(),
    mut emit: impl FnMut([TermId; 4]),
) -> Option<()> {
    let mut work = Supports::new(limit);
    let mut count = 0;
    let done = (|| {
        work.propagate(graph, &[ends[0].0], &ends[0].1, &check)?;
        let seeds = work.selected();
        count = seeds.len();
        if seeds.is_empty() {
            return Some(());
        }
        work.propagate(graph, &[ends[1].0], &ends[1].1, &check)?;
        let guard = work.selected();
        if guard.is_empty() {
            return Some(());
        }
        let mut steps = 1usize << 24;
        for chunk in seeds.chunks(width) {
            work.propagate(graph, chunk, &middle, &check)?;
            work.expand(graph, chunk, legs, &guard, &mut steps, &check, &mut emit)?;
        }
        Some(())
    })();
    work.report("TL_CRJ_BRIDGE_LOG", width, count, done.is_some());
    done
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
    fn return_after_dispatch_is_an_answer_but_never_a_second_expansion() {
        let mut mark = Mark::default();
        assert!(mark.arrive(1, false));
        assert!(!mark.arrive(2, true));
        assert_eq!(mark.dispatch(), 3);
        assert!(!mark.arrive(1, true));
        assert_eq!(
            mark.witnesses(&[TermId(4), TermId(5)]).collect::<Vec<_>>(),
            [TermId(4), TermId(5)]
        );
        assert!(mark.arrive(7, true));
        assert_eq!(mark.dispatch(), 4);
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
