//! A fixed predicate followed by a unary reachability test filters edges
//! without changing their multiplicity. A simple SELECT can consume those
//! edges directly. Other joins and slices use the same ordered access path.
use super::{Ctx, Demand, Endpoint, GraphPattern, Pair, PathBuffer, Perm, Row, Slot, Snapshot, TermId, Walk};
use super::{first_edges, phase, plan_trace, storage_failure};
use crate::sparql::TriplePattern;
use crate::IdSolutions;

struct Edge<'a> {
    patterns: &'a [TriplePattern],
    s: usize,
    p: TermId,
    o: usize,
    key: usize,
    anchor: TermId,
    walk: Walk,
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    fn edge<'p>(&self, left: &'p GraphPattern, right: &GraphPattern) -> Option<Edge<'p>> {
        let GraphPattern::Path { subject, path, object } = right else { return None };
        let GraphPattern::Bgp { patterns } = left else { return None };
        let [edge] = patterns.as_slice() else { return None };
        #[cfg(feature = "rdf-12")]
        if crate::triple_term::has_triple_term(edge)
            || matches!(subject, super::TermPattern::Triple(_))
            || matches!(object, super::TermPattern::Triple(_)) { return None }
        let [Slot::Var(s), Slot::Const(Some(p)), Slot::Var(o)] = self.slots(edge) else { return None };
        let (key, anchor, backwards) = match (self.endpoint(subject)?, self.endpoint(object)?) {
            (Endpoint::Column(k), Endpoint::Term(x)) => (k, x, true),
            (Endpoint::Term(x), Endpoint::Column(k)) => (k, x, false),
            _ => return None,
        };
        if s == o || (key != s && key != o) { return None }
        let walk = Walk::from_path(&self.resolve_path(path), backwards)?;
        Some(Edge { patterns, s, p, o, key, anchor, walk })
    }

    pub(super) fn edge_rows(
        &self, left: &GraphPattern, right: &GraphPattern, need: Option<usize>,
    ) -> Option<Vec<Row>> {
        let edge = self.edge(left, right)?;
        let (s, o) = (edge.s, edge.o);
        self.read_edge(&edge, need, 0, self.list(self.row_bytes()), |a, b| {
            let mut row = self.empty_row();
            row[s] = a;
            row[o] = b;
            row
        }, |row| (row[s], row[o]))
    }

    /// Projection can hide either endpoint, including a sequence's fresh
    /// variable. Keep a hidden column only if it affects visible order.
    pub(super) fn edge_ids(&self, pattern: &GraphPattern) -> Option<IdSolutions> {
        let GraphPattern::Project { inner, variables } = pattern else { return None };
        let GraphPattern::Join { left, right } = inner.as_ref() else { return None };
        if self.vars.len() != 2 || !(1..=2).contains(&variables.len()) { return None }
        let edge = self.edge(left, right)?;
        let GraphPattern::Path { subject, path, object } = right.as_ref() else { return None };
        // A broad reverse walk falls back to the ordinary flat producer's
        // unary predicate. It supports + and * over a known link. Leave
        // other paths to the ordinary caller without speculating twice.
        if edge.walk.once || edge.walk.predicate.is_none() { return None }
        let first = self.var(&variables[0]);
        if variables.len() == 2 && self.var(&variables[1]) == first { return None }
        self.check();
        let project = plan_trace::operator(pattern, 1);
        let join = plan_trace::operator(inner, 1);
        let width = variables.len();
        let ids = if width == 1 && (first == edge.s || edge.key == edge.s) {
            // When only subjects survive, sorting by subject suffices,
            // including ties. Subject probes and PSO scans never reorder.
            self.read_edge(&edge, None, width, self.terms(),
                |s, o| if first == edge.s { s } else { o }, |x| (*x, *x))
        } else {
            // Object probes visit a run per qualifying object. Keep both
            // IDs until ordered by subject even if only objects are visible.
            self.read_edge(&edge, None, width, self.list(16), |s, o| [s, o], |&[s, o]| (s, o))
                .map(|pairs| self.project_pairs(pairs.into_flattened(), usize::from(first == edge.o), width))
        };
        let ids = if let Some(ids) = ids { ids } else {
            let (key, test) = self.membership_test(subject, path, object)?;
            let flat = self.select_bgp_keys(edge.patterns, key, test);
            self.project_pairs(flat, first, width)
        };
        let rows = ids.len() / width;
        join.finish(rows);
        self.check();
        let scratch = self.collect_scratch(&ids);
        project.finish(rows);
        Some(IdSolutions { vars: variables.to_vec(), ids, rows, scratch })
    }

    fn project_pairs(&self, mut ids: Vec<TermId>, first: usize, width: usize) -> Vec<TermId> {
        if width == 1 {
            let rows = ids.len() / 2;
            for i in 0..rows {
                if i.is_multiple_of(4096) { self.check() }
                ids[i] = ids[2 * i + first];
            }
            ids.truncate(rows);
        } else if first == 1 {
            for (i, pair) in ids.as_chunks_mut::<2>().0.iter_mut().enumerate() {
                if i.is_multiple_of(4096) { self.check() }
                pair.swap(0, 1);
            }
        }
        ids
    }

    fn read_edge<T>(
        &self, edge: &Edge<'_>, need: Option<usize>, width: usize, mut out: PathBuffer<'_, T>,
        project: impl Fn(TermId, TermId) -> T, order: impl Fn(&T) -> Pair,
    ) -> Option<Vec<T>> {
        let Edge { patterns, s, o, key, p, ref walk, anchor } = *edge;
        let tr = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, 1));
        let rows = self.count(Perm::Pso, &[p]);
        // Bound speculative seeks, and leave space for the output. At
        // most 64 bytes per reached ID for the queue and hash set.
        let mut limit = (rows / 16).min(1 << 18);
        if let Some(b) = self.budget { limit = limit.min(b.available() / 128) }
        if limit < 4 { return None }
        let mut work = self.reserve(64 * limit);
        let (mut keys, seen) = on_data!(self, |g| walk.reachable(g, anchor, Demand::Complete(limit as usize), || self.check()))?;
        Self::resize(&mut work, 64 * keys.len() as u64);
        let mut partial = need.is_some();
        let probe = if keys.len() as u64 * 64 <= rows {
            if key == s {
                true
            } else {
                // Object probes require a sort back into PSO order.
                // Count the matches first so a single high-degree key
                // cannot force a sort of most of the first relation.
                let cap = (rows / 8).min(1 << 18);
                let mut index = on_data!(self, |g| g.probe(Perm::Pos));
                let mut matches = 0;
                let fits = keys.iter().all(|&x| {
                    self.check();
                    let n = index.count(&[p, x]).unwrap_or_else(|e| storage_failure(e));
                    if n > cap - matches { return false }
                    matches += n;
                    true
                });
                // If all qualifying rows are needed, whole runs and one
                // sort cost less than advancing one cursor per output.
                partial = need.is_some_and(|n| matches > n as u64);
                fits
            }
        } else { false };
        let out = phase::bgp(|| {
            let mut push = |a, b| {
                if out.len().is_multiple_of(4096) { self.check() }
                out.push_with(|| project(a, b));
                Some(out.len()) == need
            };
            if probe && partial {
                on_data!(self, |g| first_edges(g, p, &mut keys, key == s, || self.check(), push));
            } else if probe {
                keys.sort_unstable();
                let perm = if key == s { Perm::Pso } else { Perm::Pos };
                let mut index = on_data!(self, |g| g.probe(perm));
                for &x in &keys {
                    self.check();
                    index.visit(&[p, x], &mut |y| { if key == s { push(x, y); } else { push(y, x); } })
                        .unwrap_or_else(|e| storage_failure(e));
                }
                if key == o && keys.len() > 1 {
                    // Counting key extractions has a measurable cost in
                    // a sort. A caller without an interrupt needs no poll.
                    if self.interrupt.is_none() {
                        out.values.sort_unstable_by_key(order);
                    } else {
                        let mut n = 0usize;
                        out.values.sort_unstable_by_key(|row| {
                            if n.is_multiple_of(4096) { self.check() }
                            n += 1;
                            order(row)
                        });
                    }
                }
            } else {
                on_data!(self, |g| 'scan: for batch in g.scan(Perm::Pso, &[p]) {
                    self.check();
                    let batch = batch.unwrap_or_else(|e| storage_failure(e));
                    for (&a, &b) in batch.cols[1].iter().zip(&batch.cols[2]) {
                        if seen.contains(if key == s { &a } else { &b }) && push(a, b) { break 'scan }
                    }
                });
            }
            out.values
        });
        self.check();
        if let Some(mut tr) = tr {
            tr.note("edges", rows);
            if width > 0 {
                tr.note("edge_ids", width);
                tr.note("edge_bytes", size_of::<T>());
            }
            tr.note("keys", keys.len());
            if let Some(n) = need {
                tr.note("first", n);
                if probe && partial && key == o { tr.note("merge", 1) }
            }
            tr.finish(if probe { "path-probe" } else { "path-scan" }, out.len());
        }
        Some(out)
    }
}
