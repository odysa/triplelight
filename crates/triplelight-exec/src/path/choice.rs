//! A bag of single-step alternatives needs no intermediate pair array.
//! Emit each arm in PSO order, swapping columns for an inverse arm.
//! A unary suffix can restrict either column without merging witnesses.
use super::{Ctx, Demand, Endpoint, FastSet, GraphPattern, Links, P, Perm, Reservation, Row};
use super::{Snapshot, TermId, Walk, first_edges, over_budget, plan_trace, storage_failure, UNBOUND};

struct Keys<'a> {
    subject: bool,
    ids: Vec<TermId>,
    set: FastSet<TermId>,
    _live: Option<Reservation<'a>>,
}

impl<'a> Keys<'a> {
    fn collect<G: Snapshot + ?Sized>(
        graph: &G, rows: u64, subject: bool, anchor: TermId, tail: Walk,
        budget: Option<&'a crate::MemoryBudget>, check: &impl Fn(),
    ) -> Option<Self> {
        let mut cap = (rows / 16).min(1 << 18);
        if let Some(b) = budget { cap = cap.min(b.available() / 128) }
        if cap < 4 { return None }
        let (ids, set) = tail.reachable(graph, anchor, Demand::Complete(cap as usize), check)?;
        // Keys, set and at most one ordered-merge cursor per key.
        let live = budget.map(|b| b.try_charge(ids.len() as u64 * 64).unwrap_or_else(|e| over_budget(e)));
        Some(Self { subject, ids, set, _live: live })
    }

    /// A sparse subject restriction gives concatenated ordered runs.
    /// For object restrictions merge the runs by their original (s, o).
    /// Decline small arms where scanning costs less than one seek per key.
    fn probe<G: Snapshot + ?Sized>(
        &mut self, graph: &G, p: TermId, inverse: bool, check: &impl Fn(),
        push: &mut impl FnMut(TermId, TermId),
    ) -> bool {
        if self.ids.is_empty() { return true }
        if self.ids.len() as u64 * 64 > count(graph, p) { return false }
        first_edges(graph, p, &mut self.ids, self.subject ^ inverse, check, |s, o| {
            push(s, o);
            false
        });
        true
    }

    fn matches(&self, inverse: bool, s: TermId, o: TermId) -> bool {
        self.set.contains(if self.subject ^ inverse { &s } else { &o })
    }
}

fn count<G: Snapshot + ?Sized>(graph: &G, predicate: TermId) -> u64 {
    graph.count(Perm::Pso, &[predicate]).unwrap_or_else(|e| storage_failure(e))
}

impl Links {
    /// Each arm contributes its ordered bag, even for repeated links.
    fn emit<G: Snapshot + ?Sized>(
        &self, graph: &G, mut filter: Option<Keys<'_>>, check: impl Fn(),
        mut emit: impl FnMut(TermId, TermId),
    ) {
        for &(p, inverse) in self.arms() {
            let mut push = |s, o| if inverse { emit(o, s) } else { emit(s, o) };
            if let Some(keys) = &mut filter && keys.probe(graph, p, inverse, &check, &mut push) {
                continue;
            }
            for batch in graph.scan(Perm::Pso, &[p]) {
                check();
                let batch = batch.unwrap_or_else(|e| storage_failure(e));
                for (&s, &o) in batch.cols[1].iter().zip(&batch.cols[2]) {
                    if filter.as_ref().is_none_or(|keys| keys.matches(inverse, s, o)) { push(s, o) }
                }
            }
        }
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(super) fn choice_rows(
        &self, subject: Endpoint, path: &P, object: Endpoint, row: &Row, suffix: Option<&GraphPattern>,
    ) -> Option<Vec<Row>> {
        let (Endpoint::Column(s), Endpoint::Column(o)) = (subject, object) else { return None };
        if s == o || row[s] != UNBOUND || row[o] != UNBOUND { return None }
        let links = Links::alternatives(path)?;
        let trace = plan_trace::enabled().then(|| plan_trace::Trace::new(&[], 1));
        let mut out = self.list(self.row_bytes());
        on_data!(self, |g| {
            let filter = if let Some(right) = suffix {
                let (subject, (anchor, tail)) = if let Some(suffix) = self.suffix(right, o) {
                    (false, suffix)
                } else {
                    (true, self.suffix(right, s)?)
                };
                let rows = links.arms().iter().fold(0u64, |n, &(p, _)| n.saturating_add(count(g, p)));
                Some(Keys::collect(g, rows, subject, anchor, tail, self.budget, &|| self.check())?)
            } else { None };
            links.emit(g, filter, || self.check(), |x, y| {
                if out.len().is_multiple_of(4096) { self.check() }
                let mut next = row.clone();
                next[s] = x;
                next[o] = y;
                out.push(next);
            });
        });
        self.check();
        if let Some(tr) = trace {
            tr.finish(if suffix.is_some() { "path-choice-join" } else { "path-choice" }, out.len())
        }
        Some(out.values)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::bgp::sorted_probe_tests::Triples;

    #[test]
    fn sparse_merge_and_full_scan_keep_the_same_order_through_max_id() {
        for n in [15, 180] {
            let mut triples: Vec<_> = (1..=n).map(|x| [x, 7, if x % 3 == 0 { u64::MAX } else { 2 }]).collect();
            triples.extend([[u64::MAX,7,2], [u64::MAX,7,u64::MAX], [3,9,2], [4,9,u64::MAX]]);
            triples.sort_unstable();
            let graph = Triples::new(&triples);
            let p = || P::Link(Some(TermId(7)));
            let q = P::Link(Some(TermId(9)));
            let rev = P::Rev(Box::new(P::Alt(Box::new(p()), Box::new(q))));
            let alt = P::Alt(Box::new(rev), Box::new(P::Alt(Box::new(p()), Box::new(p()))));
            let links = Links::alternatives(&alt).unwrap();
            for subject in [true, false] {
                let ids = vec![TermId(u64::MAX), TermId(2)];
                let keys = Keys { subject, set: ids.iter().copied().collect(), ids, _live: None };
                let mut expected = Vec::new();
                for (predicate, reverse) in [(7,true), (9,true), (7,false), (7,false)] {
                    for &[x,p,y] in &triples {
                        let (s,o) = if reverse { (y,x) } else { (x,y) };
                        if predicate == p && [u64::MAX,2].contains(&if subject { s } else { o }) {
                            expected.push((TermId(s), TermId(o)));
                        }
                    }
                }
                let mut got = Vec::new();
                links.emit(&graph, Some(keys), || {}, |s,o| got.push((s,o)));
                assert_eq!(got, expected, "n={n}, subject={subject}");
            }
        }
    }
}
