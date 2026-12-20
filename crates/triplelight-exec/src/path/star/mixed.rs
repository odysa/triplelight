//! Probe a path-restricted component before allocating a Cartesian
//! product. An empty component annihilates even a complex independent
//! join. A nonempty component can be crossed with a single interval when
//! the unfiltered order keeps the two factors contiguous.
use super::{Ctx, GraphPattern, Pair, PathBuffer, Row, Slot, Snapshot, Spoke, Star, TermId};
use super::{TriplePattern, opt, pattern, plan_trace, storage_failure};
use crate::bgp::choose_perm;

struct Component {
    center: usize,
    key: usize,
    selected: usize,
    members: Vec<usize>,
    spokes: Vec<Spoke>,
    counts: Vec<u64>,
    minimum: u64,
    predicate: TermId,
    partner: Option<usize>,
}

impl Component {
    fn compile<S: Snapshot + ?Sized>(g: &S, pats: &[[Slot; 3]], key: usize) -> Option<Self> {
        let slot = Slot::Var(key);
        let i = pats.iter().position(|p| p.contains(&slot))?;
        let [Slot::Var(center), Slot::Const(Some(predicate)), tail] = pats[i] else { return None };
        if tail != slot || key == center { return None }
        let (members, others): (Vec<_>, Vec<_>) = (0..pats.len()).partition(|&j| pats[j].contains(&Slot::Var(center)));
        if others.is_empty() { return None }
        let parts: Vec<_> = members.iter().map(|&j| pats[j]).collect();
        if parts.len() > 1 && pattern::star_center(&parts) != Some(center) { return None }
        // No star variable may occur in the other factor. Its own
        // repeated variables are harmless for an emptiness proof only.
        if others.iter().any(|&j| pats[j].iter().any(|v| {
            matches!(v, Slot::Var(_)) && parts.iter().any(|p| p.contains(v))
        })) { return None }
        let partner = match others.as_slice() {
            [j] if parts.len() > 1 && matches!(pats[*j][1], Slot::Const(Some(_)))
                && pats[*j][0] != pats[*j][2] && pats[*j].iter().any(|s| matches!(s, Slot::Var(_))) => Some(*j),
            _ => None,
        };
        let selected = members.iter().position(|&j| j == i)?;
        let spokes: Vec<_> = parts.iter().map(|&p| Spoke::compile(p, center)).collect::<Option<_>>()?;
        let counts: Vec<_> = spokes.iter().map(|s| {
            let (perm, prefix, n) = s.centers();
            g.count(perm, &prefix[..n]).unwrap_or_else(|e| storage_failure(e))
        }).collect();
        let minimum = *counts.iter().min()?;
        if minimum < 256 { return None }
        Some(Self { center, key, selected, members, spokes, counts, minimum, predicate, partner })
    }

    /// Within each center the spokes are independent. Count the exact
    /// number of surviving rows without reading any of their leaf runs.
    fn matches<S: Snapshot + ?Sized>(&self, g: &S, pairs: &[Pair], check: impl Fn()) -> Option<u64> {
        let mut probes: Vec<_> = self.spokes.iter().map(|s| g.probe(s.order)).collect();
        let mut work = (self.minimum / 8).min(1 << 18);
        let mut total = 0u64;
        for group in pairs.chunk_by(|a, b| a.0 == b.0) {
            check();
            let c = group[0].0;
            let mut size = group.len() as u64;
            for (i, s) in self.spokes.iter().enumerate() {
                if i == self.selected { continue }
                work = work.checked_sub(1)?;
                let n = match s.leaf {
                    Slot::Var(_) => probes[i].count(&[s.p, c]),
                    Slot::Const(Some(x)) => probes[i].count(&[s.p, c, x]),
                    Slot::Const(None) => unreachable!(),
                }.unwrap_or_else(|e| storage_failure(e));
                size = size.saturating_mul(n);
                if size == 0 { break }
            }
            total = total.saturating_add(size);
            if total != 0 && self.partner.is_none() { return None }
        }
        Some(total)
    }

    /// Reconstruct the original order, including which factor was first.
    /// A greedy plan penalizes every disconnected arm by a million. If
    /// one arm might interleave the factors, leave it to the normal join.
    fn plan<'a, S: Snapshot + ?Sized>(
        self, g: &S, order: Option<Vec<usize>>, n: u64, check: impl Fn(),
        output: impl FnOnce() -> (Row, PathBuffer<'a, Row>),
    ) -> Option<(Star<'a>, bool)> {
        let partner = self.partner?;
        let (order, first) = if let Some(order) = order {
            let first = order[0] == partner;
            // A singleton leaves every prefix in its original order,
            // even if the planner inserts it between star arms.
            if n != 1 && !first && order.last() != Some(&partner) { return None }
            let indices: Vec<_> = order.into_iter().filter(|&i| i != partner)
                .map(|i| self.members.iter().position(|&j| j == i)).collect::<Option<_>>()?;
            if !self.spokes[indices[0]].starts_with_center() { return None }
            (indices, first)
        } else {
            let first = self.counts.iter().zip(&self.members).all(|(&m, &i)| {
                (n as f64, partner) < (m as f64, i)
            });
            if first {
                // The first star arm is also disconnected in this case.
                // Confirm that scaling the counts preserves the first tie.
                let best = |scale: f64| (0..self.counts.len()).min_by(|&a, &b| {
                    (self.counts[a] as f64 * scale).total_cmp(&(self.counts[b] as f64 * scale))
                });
                if best(1.0) != best(1e6) { return None }
            } else if self.counts.iter().any(|&m| m as f64 >= n as f64 * 1e6) { return None }
            let order = Star::prefix_order(g, &self.spokes, &self.counts, (self.minimum / 64).min(4096), check)?;
            if order.is_empty() { return None }
            (order, first)
        };
        let (row, out) = output();
        let Self { center, key, selected, spokes, .. } = self;
        Some((Star { center, key, selected, spokes, order, row, out }, first))
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(in crate::path) fn path_mixed(
        &self, patterns: &[TriplePattern], input: &[Row], key: usize, right: &GraphPattern,
    ) -> Option<Vec<Row>> {
        if self.force_wide_tables || !(3..=opt::planner::MAX_RUNTIME_DP_PATTERNS).contains(&patterns.len()) { return None }
        let pats: Vec<_> = patterns.iter().map(|p| self.slots(p)).collect();
        if pats.iter().any(|p| p.contains(&Slot::Const(None))) { return None }
        let part = on_data!(self, |g| Component::compile(g, &pats, key))?;
        let (anchor, walk) = self.suffix(right, key)?;
        let mut trace = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, 1));
        let mut pairs = self.center_edges(part.predicate, anchor, walk, part.minimum)?;
        let check = || self.check();
        let hits = on_data!(self, |g| part.matches(g, &pairs, check))?;
        if let Some(tr) = &mut trace { tr.note("accepted", hits) }
        if hits == 0 {
            if let Some(tr) = trace { tr.finish("path-factor-empty", 0) }
            return Some(Vec::new());
        }
        let interval = pats[part.partner?];
        let (perm, prefix, len) = choose_perm(&interval.map(|s| match s { Slot::Const(x) => x, _ => None }));
        let n = self.count(perm, &prefix[..len]);
        if n == 0 { return Some(Vec::new()) }
        self.fits(hits.saturating_mul(n).saturating_mul(self.row_bytes()));
        let order = self.planned_order(&pats, input, &Default::default());
        let (star, first) = on_data!(self, |g| part.plan(g, order, n, check, || (input[0].clone(), self.list(self.row_bytes()))))?;
        let (rows, _) = on_data!(self, |g| star.run(g, &mut pairs.values, None, |_, _| true, || self.terms(), |_| check()));
        drop(pairs);
        debug_assert_eq!(rows.len() as u64, hits);
        let out = self.attach_interval(&interval, n, rows, first)?;
        check();
        if let Some(mut tr) = trace {
            tr.note("outer", if first { "interval" } else { "star" });
            tr.finish("path-factor", out.len());
        }
        Some(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{UNBOUND, bgp::sorted_probe_tests::Triples};

    #[test]
    fn only_a_singleton_can_move_out_of_the_middle_of_a_planned_star() {
        let constant = |id| Slot::Const(Some(TermId(id)));
        let pats = [
            [Slot::Var(0), constant(1), Slot::Var(1)],
            [Slot::Var(3), constant(2), constant(4)],
            [Slot::Var(0), constant(3), Slot::Var(2)],
        ];
        for count in [1, 2] {
            let mut triples: Vec<_> = (1..=256).flat_map(|i| [[i, 1, 5], [i, 3, 6]]).collect();
            triples.extend((1..=count).map(|i| [i, 2, 4]));
            let graph = Triples::new(&triples);
            let accepts = |order| {
                let part = Component::compile(&graph, &pats, 1).unwrap();
                part.plan(&graph, Some(order), count, || {}, || {
                    (vec![UNBOUND; 4], PathBuffer { values: Vec::new(), charge: None, unit: 56 })
                }).is_some()
            };
            assert_eq!(accepts(vec![0, 1, 2]), count == 1);
            assert!(accepts(vec![1, 0, 2]));
            assert!(accepts(vec![0, 2, 1]));
        }
    }
}
