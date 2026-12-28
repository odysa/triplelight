//! A finite path from a bound center to a constant contributes a weight,
//! with no new columns. Read the inverse image once, sharing common suffixes.
//! Probe ordinary spokes only at surviving centers. A unary closure tests
//! membership, but every complete binding keeps its finite-path weight.
use super::anchor::posting;
use crate::{
    Ctx, Row, UNBOUND,
    model::{Perm, TermId},
    path::{Endpoint, P, PathBuffer, Walk, oriented, physical::Scope},
    pattern::Slot,
    plan_trace,
    sparql::{GraphPattern, TriplePattern},
    storage::{Probe, Snapshot},
    storage_failure,
};

// Bound syntax, distributed words and distinct trie states independently.
// Duplicate words occupy separate terminal slots even when their walks share
// every edge. Overflow declines the expression as a whole.
const STATES: usize = 32;
const WORDS: usize = 16;

#[derive(Clone, Copy, Default)]
struct Ends {
    slots: [usize; WORDS],
    len: usize,
}

impl Ends {
    fn push(&mut self, state: usize) -> Option<()> {
        *self.slots.get_mut(self.len)? = state;
        self.len += 1;
        Some(())
    }

    fn iter(&self) -> impl Iterator<Item = usize> + '_ {
        self.slots[..self.len].iter().copied()
    }
}

#[derive(Clone, Copy)]
struct Step {
    parent: usize,
    predicate: TermId,
    reverse: bool,
    copies: usize,
}

struct Trie {
    steps: [Step; STATES],
    len: usize,
    visits: u8,
}

impl Trie {
    fn compile(path: &P, reverse: bool) -> Option<Self> {
        if !matches!(oriented(path, reverse).0, P::Alt(..)) {
            return None;
        }
        let mut trie = Self {
            steps: [Step {
                parent: 0,
                predicate: UNBOUND,
                reverse: false,
                copies: 0,
            }; STATES],
            len: 1,
            visits: 64,
        };
        let mut root = Ends::default();
        root.push(0)?;
        for end in trie.append(path, reverse, root)?.iter() {
            trie.steps[end].copies += 1;
        }
        Some(trie)
    }

    fn append(&mut self, path: &P, reverse: bool, from: Ends) -> Option<Ends> {
        self.visits = self.visits.checked_sub(1)?;
        let (path, reverse) = oriented(path, reverse);
        match path {
            P::Link(None) => Some(Ends::default()),
            P::Link(Some(id)) => {
                let mut next = Ends::default();
                for parent in from.iter() {
                    let prior = self.steps[..self.len].iter().position(|s| {
                        s.parent == parent && s.predicate == *id && s.reverse == reverse
                    });
                    let index = if let Some(i) = prior {
                        i
                    } else {
                        let i = self.len;
                        *self.steps.get_mut(i)? = Step {
                            parent,
                            predicate: *id,
                            reverse,
                            copies: 0,
                        };
                        self.len += 1;
                        i
                    };
                    next.push(index)?;
                }
                Some(next)
            }
            P::Alt(a, b) => {
                let mut left = self.append(a, reverse, from)?;
                for i in self.append(b, reverse, from)?.iter() {
                    left.push(i)?;
                }
                Some(left)
            }
            P::Seq(a, b) => {
                let (first, second) = if reverse { (b, a) } else { (a, b) };
                let mid = self.append(first, reverse, from)?;
                self.append(second, reverse, mid)
            }
            _ => None,
        }
    }

    // A state contains the weighted image of its parent. Coalescing is
    // local to a state. A cycle reaching x at two depths contributes twice.
    fn preimage<'a, S: Snapshot + ?Sized>(
        &self,
        scope: &Scope<'a, S>,
        target: TermId,
        work: &mut usize,
    ) -> Option<PathBuffer<'a, Hit>> {
        let buffer = || scope.list::<Hit>(size_of::<Hit>() as u64);
        let mut frontiers: [Option<PathBuffer<'a, Hit>>; STATES] = std::array::from_fn(|_| None);
        let mut root = buffer();
        root.stage(|| (target, 1))?;
        frontiers[0] = Some(root);
        let mut matches = buffer();
        let mut forward = scope.graph.probe(Perm::Pso);
        let mut backward = scope.graph.probe(Perm::Pos);
        for i in 1..self.len {
            scope.check();
            let step = self.steps[i];
            let probe = if step.reverse {
                &mut *backward
            } else {
                &mut *forward
            };
            let mut next = buffer();
            for &(x, weight) in frontiers[step.parent].as_ref()?.iter() {
                posting(scope, probe, [step.predicate, x], work, |y| {
                    next.stage(|| (y, weight))
                })?;
            }
            let later = &self.steps[i + 1..self.len];
            if !later.iter().any(|s| s.parent == step.parent) {
                frontiers[step.parent] = None;
            }
            coalesce(&mut next, || scope.check())?;
            if step.copies > 0 {
                for (j, &(x, weight)) in next.iter().enumerate() {
                    if j.is_multiple_of(4096) {
                        scope.check()
                    }
                    let copies = weight.checked_mul(step.copies)?;
                    matches.stage(|| (x, copies))?;
                }
            }
            if later.iter().any(|s| s.parent == i) {
                frontiers[i] = Some(next);
            }
        }
        coalesce(&mut matches, || scope.check())?;
        Some(matches)
    }
}

type Hit = (TermId, usize);

fn coalesce(hits: &mut PathBuffer<'_, Hit>, check: impl Fn()) -> Option<()> {
    let mut comparisons = 0usize;
    hits.values.sort_unstable_by(|a, b| {
        if comparisons.is_multiple_of(4096) {
            check()
        }
        comparisons += 1;
        a.0.cmp(&b.0)
    });
    let mut used = 0usize;
    for i in 0..hits.len() {
        if i.is_multiple_of(4096) {
            check()
        }
        let (key, n) = hits[i];
        if used != 0 && hits[used - 1].0 == key {
            let prior = &mut hits.values[used - 1].1;
            *prior = prior.checked_add(n)?;
        } else {
            hits.values[used] = (key, n);
            used += 1;
        }
    }
    hits.values.truncate(used);
    Some(())
}

#[derive(Clone, Copy)]
struct Spoke {
    predicate: TermId,
    leaf: usize,
}

struct Star {
    center: usize,
    spokes: [Spoke; 3],
    len: usize,
}

/// This closure needs membership only, never discovery order. For a
/// positive walk the start can be an answer via a cycle, but it has
/// already been expanded. Keep work on rejected neighbors visible too.
fn members<S: Snapshot + ?Sized>(
    scope: &Scope<'_, S>,
    walk: Walk,
    start: TermId,
    limit: usize,
) -> Option<crate::id_hash::FastSet<TermId>> {
    scope.check();
    let mut keys = crate::id_hash::FastSet::default();
    if walk.zero {
        if limit == 0 {
            return None;
        }
        keys.insert(start);
    }
    let Some(predicate) = walk.predicate else {
        return Some(keys);
    };
    let mut pending = vec![start];
    let mut probe = scope
        .graph
        .probe(if walk.reverse { Perm::Pos } else { Perm::Pso });
    // Price all logical successors, including end markers. Allow eight
    // edges per key on average plus room for at most limit + 1 ends.
    let mut work = limit.checked_mul(9)?.checked_add(1)?;
    let mut cursor = 0;
    while let Some(&source) = pending.get(cursor) {
        cursor += 1;
        posting(
            scope,
            &mut *probe,
            [predicate, source],
            &mut work,
            |value| {
                if keys.len() == limit {
                    return keys.contains(&value).then_some(());
                }
                if keys.insert(value) && value != start && !walk.once {
                    pending.push(value);
                }
                Some(())
            },
        )?;
    }
    scope.check();
    Some(keys)
}

impl Star {
    fn read(center: usize, patterns: impl Iterator<Item = [Slot; 3]>) -> Option<Self> {
        let mut star = Self {
            center,
            spokes: [Spoke {
                predicate: UNBOUND,
                leaf: 0,
            }; 3],
            len: 0,
        };
        for pat in patterns {
            let [Slot::Var(x), Slot::Const(Some(predicate)), Slot::Var(leaf)] = pat else {
                return None;
            };
            if x != center || leaf == center || star.spokes().iter().any(|s| s.leaf == leaf) {
                return None;
            }
            *star.spokes.get_mut(star.len)? = Spoke { predicate, leaf };
            star.len += 1;
        }
        (star.len > 0).then_some(star)
    }

    fn spokes(&self) -> &[Spoke] {
        &self.spokes[..self.len]
    }

    // Replay the BGP plan before testing any candidate. Every
    // spoke is PSO ordered. For three spokes only one subsequent choice
    // needs a sample, the first *unfiltered* center on the driver.
    fn order<S: Snapshot + ?Sized>(
        &mut self,
        scope: &Scope<'_, S>,
        planned: Option<&[usize]>,
    ) -> Option<u64> {
        let count = |perm, prefix: &[TermId]| {
            scope
                .graph
                .count(perm, prefix)
                .unwrap_or_else(|e| storage_failure(e))
        };
        let mut first = 0;
        let mut smallest = u64::MAX;
        for (i, spoke) in self.spokes().iter().enumerate() {
            let n = count(Perm::Pso, &[spoke.predicate]);
            if i == 0 || (n as f64) < smallest as f64 {
                smallest = n;
                first = i;
            }
        }
        // The planner can change a later spoke even if the driver agrees
        // with greedy. Keep the minimum count only for the work allowance.
        if let Some(order) = planned {
            let original = self.spokes;
            debug_assert_eq!(order.len(), self.len);
            for (i, &pattern) in order.iter().enumerate() {
                self.spokes[i] = original[pattern];
            }
            return Some(smallest);
        }
        self.spokes[..=first].rotate_right(1);
        if self.len == 3 && smallest != 0 {
            let x = scope
                .graph
                .seek(Perm::Pso, &[self.spokes[0].predicate], TermId(1))
                .unwrap_or_else(|e| storage_failure(e))?;
            let cost = |i: usize| count(Perm::Spo, &[x, self.spokes[i].predicate]) as f64;
            if cost(2) < cost(1) {
                self.spokes.swap(1, 2);
            }
        }
        Some(smallest)
    }

    fn rows<S: Snapshot + ?Sized>(
        &self,
        scope: &Scope<'_, S>,
        template: &Row,
        hits: &[Hit],
        mut keep: impl FnMut(usize, TermId) -> bool,
        work: &mut usize,
    ) -> Option<Vec<Row>> {
        let row_bytes = size_of::<Row>() + std::mem::size_of_val(template.as_slice());
        let max_rows = (1 << 18).min((64 << 20) / row_bytes);
        let mut out = scope.list::<Row>(row_bytes as u64);
        let mut values: [PathBuffer<'_, TermId>; 3] =
            std::array::from_fn(|_| scope.list(size_of::<TermId>() as u64));
        let mut probes: [Box<dyn Probe + '_>; 3] =
            std::array::from_fn(|_| scope.graph.probe(Perm::Pso));
        'center: for &(x, weight) in hits {
            scope.check();
            if !keep(self.center, x) {
                continue;
            }
            let mut count = weight;
            for (i, spoke) in self.spokes().iter().enumerate() {
                let ids = &mut values[i];
                ids.values.clear();
                posting(scope, &mut *probes[i], [spoke.predicate, x], work, |y| {
                    if keep(spoke.leaf, y) {
                        ids.stage(|| y)?
                    }
                    Some(())
                })?;
                if ids.is_empty() {
                    continue 'center;
                }
                count = count.checked_mul(ids.len())?;
            }
            let total = out.len().checked_add(count)?;
            if total > max_rows {
                return None;
            }
            // A path witness is innermost, independent even of a spoke
            // bearing the same predicate as the first step of that path.
            for i in 0..count {
                if i.is_multiple_of(4096) {
                    scope.check()
                }
                out.stage_bounded(max_rows, || {
                    let mut row = template.clone();
                    row[self.center] = x;
                    let mut rank = i / weight;
                    for j in (0..self.len).rev() {
                        row[self.spokes[j].leaf] = values[j][rank % values[j].len()];
                        rank /= values[j].len();
                    }
                    row
                })?;
            }
        }
        scope.check();
        Some(out.values)
    }

    fn execute<S: Snapshot + ?Sized>(
        mut self,
        scope: &Scope<'_, S>,
        template: &Row,
        trie: &Trie,
        target: TermId,
        closure: Option<(usize, TermId, Walk)>,
        planned: Option<&[usize]>,
        mut trace: Option<&mut plan_trace::Trace>,
    ) -> Option<Vec<Row>> {
        scope.check();
        if let Some((key, _, _)) = &closure
            && *key != self.center
            && !self.spokes().iter().any(|s| s.leaf == *key)
        {
            return None;
        }
        let rows = self.order(scope, planned)?;
        if rows == 0 {
            return Some(Vec::new());
        }
        // Bound speculative reads relative to the cheapest unfiltered
        // spoke, with a small allowance for tiny graphs and a hard ceiling.
        let cap = (rows / 16).clamp(32, 1 << 18) as usize;
        let mut work = cap * 8;
        let hits = trie.preimage(scope, target, &mut work)?;
        if let Some(tr) = trace.as_mut() {
            tr.note("power_states", trie.len - 1);
            tr.note("power_steps", cap * 8 - work);
            tr.note("power_centers", hits.len());
            let mut witnesses = 0u128;
            for batch in hits.chunks(4096) {
                scope.check();
                witnesses += batch.iter().map(|&(_, n)| n as u128).sum::<u128>();
            }
            tr.note("power_witnesses", witnesses);
        }
        if hits.is_empty() {
            return Some(Vec::new());
        }
        // Reserve the queue and set for the complete unary closure. If
        // either bound is exceeded, drop the entire speculative result.
        let _charge;
        let selection = if let Some((key, start, walk)) = closure {
            let limit = scope
                .budget
                .map_or(cap, |b| (b.available() / 128).min(cap as u64) as usize);
            if limit < 4 {
                return None;
            }
            _charge = scope
                .budget
                .map(|b| b.try_charge(limit as u64 * 64))
                .transpose()
                .ok()?;
            let set = members(scope, walk, start, limit)?;
            if let Some(tr) = trace.as_mut() {
                tr.note("closure_keys", set.len());
            }
            Some((key, set))
        } else {
            None
        };
        let keep = |slot, id| {
            selection
                .as_ref()
                .is_none_or(|(k, set)| *k != slot || set.contains(&id))
        };
        let before = work;
        let out = self.rows(scope, template, &hits, keep, &mut work)?;
        if let Some(tr) = trace {
            tr.note("spoke_steps", before - work);
        }
        Some(out)
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    fn anchored_expression(&self, pattern: &GraphPattern) -> Option<(usize, TermId, P, bool)> {
        let GraphPattern::Path {
            subject,
            path,
            object,
        } = pattern
        else {
            return None;
        };
        #[cfg(feature = "rdf-12")]
        if matches!(subject, crate::sparql::TermPattern::Triple(_))
            || matches!(object, crate::sparql::TermPattern::Triple(_))
        {
            return None;
        }
        let (key, target, reverse) = match (self.endpoint(subject)?, self.endpoint(object)?) {
            (Endpoint::Column(k), Endpoint::Term(t)) => (k, t, true),
            (Endpoint::Term(t), Endpoint::Column(k)) => (k, t, false),
            _ => return None,
        };
        Some((key, target, self.resolve_path(path), reverse))
    }

    // The caller has checked a singleton empty input and triple-term-free
    // BGP. With only variable leaves and no pushed filters the automatic
    // wide-table path has no interval. Explicit wide and dataset views decline.
    pub(super) fn power_anchor(
        &self,
        patterns: &[TriplePattern],
        paths: [Option<&GraphPattern>; 2],
        input: &[Row],
    ) -> Option<Vec<Row>> {
        if patterns.len() > 3 || self.data.get().is_some() {
            return None;
        }
        let candidate = paths[0]?;
        if !matches!(
            candidate,
            GraphPattern::Path {
                path: crate::path::Ppe::Alternative(..) | crate::path::Ppe::Reverse(_),
                ..
            }
        ) {
            return None;
        }
        let mut trace = None;
        let rows = self.path_attempt(|| {
            let (key, target, path, reverse) = self.anchored_expression(candidate)?;
            let trie = Trie::compile(&path, reverse)?;
            let slots = patterns.iter().map(|t| self.slots(t)).collect::<Vec<_>>();
            let star = Star::read(key, slots.iter().copied())?;
            let closure = if let Some(pattern) = paths[1] {
                let (key, target, path, reverse) = self.anchored_expression(pattern)?;
                Some((key, target, Walk::from_path(&path, reverse)?))
            } else {
                None
            };
            let planned = self.planned_order(&slots, input, &Default::default());
            trace = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, 1));
            if let (Some(t), Some(order)) = (trace.as_mut(), planned.as_deref()) {
                t.planned(order, None);
            }
            let scope = Scope {
                graph: self.snap,
                budget: self.budget,
                interrupt: self.interrupt,
            };
            star.execute(
                &scope,
                &input[0],
                &trie,
                target,
                closure,
                planned.as_deref(),
                trace.as_mut(),
            )
        });
        if let Some(tr) = trace {
            match &rows {
                Some(v) => tr.finish("path-power", v.len()),
                None => tr.finish("path-power-decline", 0),
            }
        }
        rows
    }
}

#[cfg(test)]
mod tests;
