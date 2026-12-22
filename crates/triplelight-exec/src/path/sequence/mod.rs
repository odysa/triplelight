//! Sequence operators retain private link witnesses until projection.
//! They execute against a single active snapshot and return no rows
//! to the evaluator until every speculative allocation has succeeded.
mod chain;
mod closed;
mod diagnostics;
mod open;
mod unary;
mod anchors;
pub(super) mod witness;

use super::{
    Ctx, Demand, Endpoint, GraphPattern, Ppe, Row, Snapshot, UNBOUND, Walk,
    physical::Scope, plan_trace,
};
#[cfg(feature = "rdf-12")]
use super::TermPattern;
use witness::{Witness, Witnesses};

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Plan one nullable prefix with a live suffix. The fixed and open
    /// endpoint cases share witness discovery and ordered replay.
    pub(crate) fn path_witnesses(&self, left: &GraphPattern, right: &GraphPattern, input: &[Row]) -> Option<Vec<Row>> {
        if let Some(rows) = self.try_open_rows(left, right, input) { return Some(rows) }
        let (producer, prefix) = match left {
            GraphPattern::Join { left, right } => {
                let GraphPattern::Bgp { patterns } = left.as_ref() else { return None };
                (Some(patterns.as_slice()), right.as_ref())
            }
            _ => (None, left),
        };
        let GraphPattern::Path { subject, path, object } = prefix else { return None };
        if input.len() != 1 || input[0].iter().any(|&x| x != UNBOUND) { return None }
        #[cfg(feature = "rdf-12")]
        if matches!(subject, TermPattern::Triple(_)) || matches!(object, TermPattern::Triple(_)) { return None }
        let (Endpoint::Column(a), Endpoint::Column(b)) = (self.endpoint(subject)?, self.endpoint(object)?) else { return None };
        // With two free endpoints enumerate subjects first, then object-only
        // starts. A bound source can drive either direction in producer order.
        if a == b || !matches!(path, Ppe::ZeroOrMore(_) | Ppe::ZeroOrOne(_)) { return None }
        let (s, k, (anchor, tail)) = if let Some(suffix) = self.suffix(right, b) {
            (a, b, suffix)
        } else if producer.is_some() {
            (b, a, self.suffix(right, a)?)
        } else { return None };
        let walk = Walk::from_path(&self.resolve_path(path), s == b)?;
        let mut trace = plan_trace::enabled().then(|| plan_trace::Trace::new(&[], 1));
        let cap = if let Some(patterns) = producer {
            self.source_limit(patterns, s, k)?
        } else {
            self.budget.map_or(1 << 20, |b| (b.available() / 384).min(1 << 20) as usize)
        };
        if cap == 0 { return None }
        // A constant anchors a nullable suffix even outside the graph,
        // but the middle column of the prefix must be a graph node.
        if tail.zero && !self.is_graph_node(anchor) { return Some(Vec::new()) }
        let check = || self.check();
        on_data!(self, |g| {
            let (_, keys) = tail.reachable(g, anchor, Demand::Complete(cap), check)?;
            let info = Witnesses::propagate(&walk, g, keys, cap, check)?;
            let mut out = self.list(self.row_bytes());
            if let Some(patterns) = producer {
                self.replay_sources(patterns, s, g, &walk, info, |input, key| {
                    let mut row = input.to_vec();
                    row[k] = key;
                    out.push(row);
                })?;
                if let Some(tr) = trace { tr.finish("path-sources", out.len()); }
            } else {
                info.pairs(g, &walk, self.budget, check, trace.as_mut(), |x, witness| {
                    let bind = |key| {
                        let mut row = self.empty_row();
                        row[s] = x;
                        row[k] = key;
                        row
                    };
                    match witness {
                        Witness::Key(key) => out.push(bind(key)),
                        Witness::Earlier(span) => for i in span {
                            if i.is_multiple_of(4096) { check() }
                            out.push(bind(out.values[i][k]));
                        }
                    }
                })?;
                if let Some(tr) = trace { tr.finish("path-witnesses", out.len()); }
            }
            Some(out.values)
        })
    }
}
