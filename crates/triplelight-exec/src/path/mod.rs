//! SPARQL 1.1 property paths (§9, §18.4) evaluated on term IDs.
//!
//! Multiplicity follows the spec: a fixed-length path (a link, `^`, `/`, `|`, `!`) is the same as the triple patterns
//! it abbreviates, so duplicates through different intermediate nodes are kept; `*`, `+` and `?` are evaluated as the
//! set of nodes reachable from each start node, so they never repeat a pair. A zero-length path (`*`, `?`) matches a
//! bound endpoint to itself even if that term is not in the graph, and with both endpoints unbound it matches every
//! subject and object of the graph to itself.
//!
//! For one fixed endpoint a single walk over a link or a bounded choice of directed links can use the
//! ordered index directly. The discovery queue doubles as the answer and its increasing prefix doubles
//! as a membership index (see `frontier`). Repeated bindings and more complex paths retain the general
//! evaluator, which can amortize a CSR build.
//!
//! # CSR adjacency (`Options::csr_paths`)
//!
//! `p+` / `p*` over a single predicate, possibly reversed (`^p+`, `(^p)*`, `^(p+)`), the common shape
//! (`subOrganizationOf+`, WDBench), can run over a compressed sparse row array of `p`'s edges instead of one index
//! seek per visited node. The array is built from one PSO scan of `p` over the active graph and kept in `Ctx::csr`
//! for the rest of the query, keyed by (predicate, direction, active graph), so a path used in several places (or
//! under many bindings) is built once.
//!
//! * Nodes are the distinct subjects and objects of `p`, sorted by ID and numbered densely by binary search, so
//!   dense order is ID order. `offsets` / `targets` are `u32`. Each direction holds 4 bytes per edge plus 4 bytes
//!   per node of offsets; the node table (8 bytes per node) is shared by both directions. Building peaks at about
//!   20 bytes per edge (the scanned objects, their sorted copy, the mapped targets). Only the direction a closure
//!   needs is built; the other is the transpose of a cached one, without another scan, if one is cached.
//! * Caps: `CsrLimits::max_edges` (50M edges of `p`) and a per-query budget (`budget_bytes`, 2 GiB, estimated at
//!   16 bytes per edge for a scan build and 8 for a transpose). Over either, the closure keeps today's seeks.
//! * A closure from one bound endpoint builds the array only once the seeks spent on that (predicate, direction,
//!   graph) in this query reach `edges / seek_divisor` (1/32): a lookup that reaches a handful of nodes stays a
//!   handful of seeks. All-pairs closures (both endpoints unbound) build it immediately.
//!
//! Order is the same as the seek BFS, row for row. That BFS emits, level by level, the first occurrence of each
//! unseen node in the concatenated `step` lists of the previous level, and a node's `step` over a link is an index
//! range (SPO `[x, p]` forward, POS `[p, x]` backward), so its neighbours come in ascending ID order. Dense order is
//! ID order, and the forward targets of a subject are its PSO row's objects in scan order (ascending); the reverse
//! targets are filled by a counting sort over ascending sources. So each node's CSR neighbour list is its `step`
//! list. Marking a node when it is pushed instead of when it is popped emits the same sequence: every node of level
//! L is pushed while level L - 1 is expanded, before any level L node is expanded, so the set a push is checked
//! against is the set the pop would have been checked against. The output is the queue itself. All-pairs keeps
//! today's start order (`+`: nodes with an outgoing step, in the order `all_pairs` of the step lists them, i.e. ID
//! order forward and (first source, ID) backward; `*`: `graph_nodes()`), runs the starts in parallel with one
//! reused bitset per rayon job, and concatenates in start order.
//!
//! Follow-up, not done here: condensing strongly connected components (one closure per component, shared by every
//! member) for all-pairs over cyclic predicates.
mod choice;
mod cycles;
mod frontier;
mod links;
mod product;
mod source;
mod star;

use links::Links;

use crate::limits::{Reservation, over_budget};
use super::{storage_failure, Ctx, Row, UNBOUND};
use crate::model::{Perm, TermId};
use crate::storage::Snapshot;
use crate::sparql::PropertyPathExpression as Ppe;
use crate::sparql::{GraphPattern, TermPattern};
use crate::pattern::Slot;
use crate::{phase, plan_trace};
use crate::id_hash::{FastMap, FastSet};
use std::sync::Arc;

/// A path with its IRIs resolved to IDs (`None` = not in the store, so that link never matches).
enum P {
    Link(Option<TermId>),
    Rev(Box<P>),
    Seq(Box<P>, Box<P>),
    Alt(Box<P>, Box<P>),
    Star(Box<P>),
    Plus(Box<P>),
    Opt(Box<P>),
    /// `!(p1|…|pn)` in the forward direction; the parser turns inverse members into `^!(…)`.
    Neg(Vec<Option<TermId>>),
}

impl P {
    /// Whether a match can be obtained without taking a graph edge.
    fn nullable(&self) -> bool {
        match self {
            Self::Link(_) | Self::Neg(_) => false,
            Self::Star(_) | Self::Opt(_) => true,
            Self::Plus(q) | Self::Rev(q) => q.nullable(),
            Self::Seq(a, b) => a.nullable() && b.nullable(),
            Self::Alt(a, b) => a.nullable() || b.nullable(),
        }
    }
}

/// A term in the syntax anchors even a zero-length match outside the
/// graph. A binding in an incoming row only restricts the path's result.
#[derive(Clone, Copy)]
enum Endpoint {
    Term(TermId),
    Column(usize),
}

impl Endpoint {
    fn value(self, row: &Row) -> Option<TermId> {
        match self {
            Self::Term(id) => Some(id),
            Self::Column(i) => (row[i] != UNBOUND).then_some(row[i]),
        }
    }

    fn bind(self, row: &mut Row, id: TermId) -> bool {
        if let Self::Column(i) = self {
            // Both endpoints can denote the same variable.
            if row[i] != UNBOUND && row[i] != id { return false }
            row[i] = id;
        }
        true
    }
}

impl<'ctx, S: Snapshot + ?Sized> Ctx<'ctx, S> {
    fn resolve_path(&self, p: &Ppe) -> P {
        match p {
            Ppe::NamedNode(n) => P::Link(self.lookup(&n.clone().into())),
            Ppe::Reverse(q) => P::Rev(Box::new(self.resolve_path(q))),
            Ppe::Sequence(a, b) => P::Seq(Box::new(self.resolve_path(a)), Box::new(self.resolve_path(b))),
            Ppe::Alternative(a, b) => P::Alt(Box::new(self.resolve_path(a)), Box::new(self.resolve_path(b))),
            Ppe::ZeroOrMore(q) => P::Star(Box::new(self.resolve_path(q))),
            Ppe::OneOrMore(q) => P::Plus(Box::new(self.resolve_path(q))),
            Ppe::ZeroOrOne(q) => P::Opt(Box::new(self.resolve_path(q))),
            Ppe::NegatedPropertySet(ns) => P::Neg(ns.iter().map(|n| self.lookup(&n.clone().into())).collect()),
        }
    }

    /// Calls `f` for every triple matching `prefix` in `perm` (columns in that permutation's key order).
    pub(super) fn scan_each(&self, perm: Perm, prefix: &[TermId], mut f: impl FnMut(TermId, TermId, TermId)) {
        on_data!(self, |g| for batch in g.scan(perm, prefix) {
            self.check();
            let b = batch.unwrap_or_else(|e| storage_failure(e));
            for i in 0..b.len() { f(b.cols[0][i], b.cols[1][i], b.cols[2][i]) }
        })
    }

    /// The CSR of `p` traversed forward (`rev = false`) or backward over the active graph, or `None` to keep the
    /// seeks (`CsrCache::lookup`; `eager`: an all-pairs closure, which builds without waiting for seeks to add up).
    fn csr(&self, p: TermId, rev: bool, eager: bool) -> Option<Arc<Csr>> {
        // A budgeted walk uses charged seek queues. The query-local CSR
        // and parallel pair buffers have their own independent policy.
        if self.budget.is_some() { return None }
        // Exact: for a FROM union `count` is a merged scan; the cache asks for it once per key.
        self.csr.borrow_mut().lookup(CsrKey::new(p, rev, self.graph_token()), || self.count(Perm::Pso, &[p]), eager, || self.build_csr(p))
    }

    /// Records `n` seeks spent by a seek-based closure over `p` in direction `rev` (see `csr`).
    fn note_seeks(&self, p: TermId, rev: bool, n: u64) {
        self.csr.borrow_mut().note_seeks(CsrKey::new(p, rev, self.graph_token()), n)
    }

    /// Forward CSR of `p`'s edges in the active graph, from one PSO scan (rows sorted by subject, then object).
    fn build_csr(&self, p: TermId) -> Csr {
        let mut subjects: Vec<(TermId, u32)> = Vec::new(); // distinct subjects with their out-degree, ascending
        let mut objects: Vec<TermId> = Vec::new();
        self.scan_each(Perm::Pso, &[p], |_, s, o| {
            if subjects.last().is_some_and(|&(last, _)| last == s) { subjects.last_mut().unwrap().1 += 1 } else { subjects.push((s, 1)) }
            objects.push(o);
        });
        let mut nodes: Vec<TermId> = Vec::with_capacity(objects.len() + subjects.len());
        nodes.extend_from_slice(&objects);
        nodes.extend(subjects.iter().map(|&(s, _)| s));
        nodes.sort_unstable();
        nodes.dedup();
        nodes.shrink_to_fit();
        let dense = |t: TermId| nodes.binary_search(&t).expect("every edge endpoint is a node") as u32;
        let targets: Vec<u32> = objects.iter().map(|&o| dense(o)).collect();
        drop(objects);
        let mut offsets = vec![0u32; nodes.len() + 1];
        for &(s, n) in &subjects { offsets[dense(s) as usize + 1] = n }
        prefix_sum(&mut offsets);
        Csr { nodes: nodes.into(), offsets, targets }
    }

    fn is_graph_node(&self, x: TermId) -> bool {
        let n = |perm, x| on_data!(self, |g| g.count(perm, &[x])).unwrap_or_else(|e| storage_failure(e));
        n(Perm::Spo, x) > 0 || n(Perm::Osp, x) > 0
    }

    fn endpoint(&self, tp: &TermPattern) -> Option<Endpoint> {
        Some(match tp {
            TermPattern::Variable(v) => Endpoint::Column(self.var(v)),
            TermPattern::BlankNode(b) => Endpoint::Column(self.vars[&format!("_:b{}", b.as_str())]),
            TermPattern::NamedNode(n) => Endpoint::Term(self.intern(&n.clone().into())),
            TermPattern::Literal(l) => Endpoint::Term(self.intern(&l.clone().into())),
            // A non-ground triple pattern is a hidden variable until
            // unify_path_endpoints. An invalid ground term has no matches.
            #[cfg(feature = "rdf-12")]
            TermPattern::Triple(t) => match crate::triple_term::hidden_var(t) {
                Some(h) => Endpoint::Column(self.vars[&h]),
                None => Endpoint::Term(self.intern(&crate::triple_term::ground_term(t)?)),
            },
        })
    }

    /// A BGP can test the key as soon as a scan produces it. Its flat
    /// buffers already have their own reservations.
    fn membership_test<'a>(
        &'a self, subject: &TermPattern, path: &Ppe, object: &TermPattern,
    ) -> Option<(usize, impl FnMut(TermId) -> bool + 'a)> {
        #[cfg(feature = "rdf-12")]
        if matches!(subject, TermPattern::Triple(_)) || matches!(object, TermPattern::Triple(_)) { return None }
        self.bound_predicate(self.endpoint(subject)?, &self.resolve_path(path), self.endpoint(object)?, 0)
    }

    /// Compile one operator-local unary test. Reversing the link handles
    /// a fixed subject and an incoming object. Identity-only requests do
    /// not allocate proof state or reserve their input a second time.
    fn bound_predicate<'a>(
        &'a self, s: Endpoint, p: &P, o: Endpoint, input_bytes: u64,
    ) -> Option<(usize, impl FnMut(TermId) -> bool + 'a + use<'a, 'ctx, S>)> {
        let (key, target, mut reverse) = match (s, o) {
            (Endpoint::Column(k), Endpoint::Term(x)) => (k, x, false),
            (Endpoint::Term(x), Endpoint::Column(k)) => (k, x, true),
            _ => return None,
        };
        let mut path = p;
        while let P::Rev(q) = path { reverse = !reverse; path = q; }
        let (P::Star(q) | P::Plus(q)) = path else { return None };
        let links = Links::compile(q, reverse)?;
        let zero = matches!(path, P::Star(_));
        let mut state = None;
        let mut n = 0usize;
        Some((key, move |x| {
            if n.is_multiple_of(4096) { self.check() }
            n += 1;
            if zero && x == target { return true }
            let (search, _) = state.get_or_insert_with(|| {
                let input = if input_bytes == 0 { None } else { self.reserve(input_bytes) };
                let memory = self.reserve(4 * Membership::NODE_BYTES);
                (on_data!(self, |g| Membership::new(g, links, target, zero, memory)), input)
            });
            search.reaches(x, || self.check())
        }))
    }

    fn filter_reachable(&self, s: Endpoint, p: &P, o: Endpoint, rows: &mut Vec<Row>) -> bool {
        let spare = (rows.capacity() - rows.len()) as u64 * size_of::<Row>() as u64;
        let bytes = (rows.len() as u64).saturating_mul(self.row_bytes()).saturating_add(spare);
        let Some((key, mut test)) = self.bound_predicate(s, p, o, bytes) else { return false };
        for (i, row) in rows.iter().enumerate() {
            if i.is_multiple_of(4096) { self.check() }
            if row[key] == UNBOUND { return false }
        }
        rows.retain(|row| test(row[key]));
        self.check();
        true
    }

    pub(super) fn eval_path(&self, subject: &TermPattern, path: &Ppe, object: &TermPattern, input: Vec<Row>) -> Vec<Row> {
        if input.is_empty() { return input }
        let (Some(s), Some(o)) = (self.endpoint(subject), self.endpoint(object)) else {
            return Vec::new();
        };
        let p = self.resolve_path(path);
        let mut input = input;
        let out = if self.filter_reachable(s, &p, o, &mut input) {
            input
        } else {
            self.expand_path(s, &p, o, input)
        };
        #[cfg(feature = "rdf-12")]
        let out = {
            let mut rows = out;
            self.unify_path_endpoints([subject, object], &mut rows);
            rows
        };
        out
    }
}

/// Charge growth before allocation. If doubling would overshoot the limit,
/// the last allocation may use just the remaining whole items. A slot for
/// a materialized binding includes the row's separately allocated IDs.
struct PathBuffer<'a, T> {
    values: Vec<T>,
    charge: Option<Reservation<'a>>,
    unit: u64,
}

/// Read-only indexing cannot bypass the growth reservation.
impl<T> std::ops::Deref for PathBuffer<'_, T> {
    type Target = [T];
    fn deref(&self) -> &Self::Target { &self.values }
}

impl<T> PathBuffer<'_, T> {
    #[inline]
    fn push(&mut self, x: T) {
        if self.values.len() == self.values.capacity() && self.charge.is_some() {
            self.grow();
        }
        self.values.push(x);
    }

    #[cold]
    fn grow(&mut self) {
        let charge = self.charge.as_mut().unwrap();
        let n = self.values.len();
        let mut capacity = n.saturating_mul(2).max(4);
        if let Err(e) = charge.try_resize((capacity as u64).saturating_mul(self.unit)) {
            let more = e.available / self.unit;
            if more == 0 { over_budget(e) }
            capacity = n + more as usize;
            charge.try_resize(capacity as u64 * self.unit).unwrap_or_else(|e| over_budget(e));
        }
        self.values.reserve_exact(capacity - n);
    }

    fn extend(&mut self, items: impl IntoIterator<Item = T>) {
        if self.charge.is_none() { self.values.extend(items) }
        else { for x in items { self.push(x) } }
    }
}

type Pair = (TermId, TermId);
type Bindings = (Option<TermId>, Option<TermId>);

impl<'a, S: Snapshot + ?Sized> Ctx<'a, S> {
    fn list<T>(&self, unit: u64) -> PathBuffer<'a, T> {
        PathBuffer { values: Vec::new(), charge: self.reserve(0), unit }
    }

    fn terms(&self) -> PathBuffer<'a, TermId> { self.list(size_of::<TermId>() as u64) }

    /// Nodes reached by one traversal, retaining every sequence witness.
    fn step(&self, p: &P, rev: bool, x: TermId, out: &mut PathBuffer<'a, TermId>) {
        match p {
            P::Link(None) => {}
            P::Link(Some(id)) => {
                if rev { self.scan_each(Perm::Pos, &[*id, x], |_, _, s| out.push(s)) }
                else { self.scan_each(Perm::Spo, &[x, *id], |_, _, o| out.push(o)) }
            }
            P::Rev(q) => self.step(q, !rev, x, out),
            P::Seq(a, b) => {
                let (first, second) = if rev { (b, a) } else { (a, b) };
                let mut mid = self.terms();
                self.step(first, rev, x, &mut mid);
                for &y in &mid.values { self.step(second, rev, y, out) }
            }
            P::Alt(a, b) => { self.step(a, rev, x, out); self.step(b, rev, x, out) }
            P::Neg(ns) => {
                let excluded: FastSet<TermId> = ns.iter().flatten().copied().collect();
                if rev { self.scan_each(Perm::Osp, &[x], |_, s, pr| if !excluded.contains(&pr) { out.push(s) }) }
                else { self.scan_each(Perm::Spo, &[x], |_, pr, o| if !excluded.contains(&pr) { out.push(o) }) }
            }
            P::Star(q) | P::Plus(q) | P::Opt(q) => {
                let reached = self.closure(p, q, rev, x);
                out.extend(reached.values.iter().copied());
            }
        }
    }

    /// The discovery order is itself the BFS queue. Only one adjacency
    /// list is live, even when a whole layer repeats the same successors.
    fn closure(&self, p: &P, q: &P, rev: bool, x: TermId) -> PathBuffer<'a, TermId> {
        let zero = matches!(p, P::Star(_) | P::Opt(_));
        let link = if matches!(p, P::Star(_) | P::Plus(_)) { simple_link(q, rev) } else { None };
        let mut order = self.list(32); // ID and the corresponding hash-set entry
        if let Some((id, dir)) = link && let Some(c) = self.csr(id, dir, false) {
            order.values = self.csr.borrow_mut().closure(&c, x, zero);
            return order;
        }
        let mut seen = FastSet::default();
        if zero { seen.insert(x); order.push(x); }
        let mut next = self.terms();
        let mut head = order.values.len();
        let mut node = x;
        loop {
            self.check();
            next.values.clear();
            self.step(q, rev, node, &mut next);
            for &y in &next.values {
                if seen.insert(y) { order.push(y) }
            }
            if matches!(p, P::Opt(_)) { break }
            // A cycle in '+' emits x, but x has already been expanded.
            if order.values.get(head) == Some(&x) { head += 1; }
            let Some(&y) = order.values.get(head) else { break };
            head += 1;
            node = y;
        }
        if let Some((id, dir)) = link { self.note_seeks(id, dir, order.values.len() as u64 + 1) }
        order
    }

    /// Every pair in the same order and with the same multiplicities as step.
    fn all_pairs(&self, p: &P, out: &mut PathBuffer<'a, Pair>) {
        match p {
            P::Link(None) => {}
            P::Link(Some(id)) => self.scan_each(Perm::Pso, &[*id], |_, s, o| out.push((s, o))),
            P::Rev(q) => {
                // Only swap this arm of an alternative.
                let start = out.values.len();
                self.all_pairs(q, out);
                for (left, right) in &mut out.values[start..] { std::mem::swap(left, right); }
            }
            P::Seq(a, b) => {
                let mut first = self.list(size_of::<Pair>() as u64);
                self.all_pairs(a, &mut first);
                let mut memo = FastMap::default();
                for (i, &(x, y)) in first.values.iter().enumerate() {
                    if i.is_multiple_of(4096) { self.check() }
                    if self.budget.is_some() && !memo.contains_key(&y) { memo.clear() }
                    let ends = memo.entry(y).or_insert_with(|| {
                        let mut v = self.terms();
                        self.step(b, false, y, &mut v);
                        v
                    });
                    out.extend(ends.values.iter().map(|&z| (x, z)));
                }
            }
            P::Alt(a, b) => { self.all_pairs(a, out); self.all_pairs(b, out) }
            P::Neg(ns) => {
                let excluded: FastSet<TermId> = ns.iter().flatten().copied().collect();
                self.scan_each(Perm::Spo, &[], |s, pr, o| if !excluded.contains(&pr) { out.push((s, o)) })
            }
            P::Plus(q) => {
                if let Some((c, dir)) = simple_link(q, false).and_then(|(id, dir)| Some((self.csr(id, dir, true)?, dir))) {
                    c.all_pairs(&c.plus_starts(dir), false, &mut out.values);
                    return;
                }
                let mut starts = self.list(32);
                {
                    let mut first = self.list(size_of::<Pair>() as u64);
                    self.all_pairs(q, &mut first);
                    let mut seen = FastSet::default();
                    for &(s, _) in &first.values { if seen.insert(s) { starts.push(s) } }
                }
                for &x in &starts.values {
                    let ends = self.closure(p, q, false, x);
                    out.extend(ends.values.iter().map(|&z| (x, z)))
                }
            }
            P::Star(q) | P::Opt(q) => {
                let csr = match p { P::Star(_) => simple_link(q, false).and_then(|(id, dir)| self.csr(id, dir, true)), _ => None };
                let starts = self.graph_nodes(out.values.capacity() - out.values.len());
                if let Some(c) = csr { c.all_pairs(&starts.values, true, &mut out.values); return }
                for &x in &starts.values {
                    let ends = self.closure(p, q, false, x);
                    out.extend(ends.values.iter().map(|&z| (x, z)))
                }
            }
        }
    }

    /// Every subject in ascending order, then non-subject objects in ascending
    /// order. An unanchored '*' or '?' must emit at least one pair per node.
    /// Under a budget visit sorted keys incrementally, testing that lower
    /// bound while reading the domain, before traversing any closures.
    fn graph_nodes(&self, pair_slots: usize) -> PathBuffer<'a, TermId> {
        let mut nodes = self.terms();
        if self.budget.is_none() {
            let (subjects, objects) = on_data!(self, |g| rayon::join(|| g.first_keys(Perm::Spo), || g.first_keys(Perm::Osp)));
            nodes.values = subjects.unwrap_or_else(|e| storage_failure(e));
            let subjects = nodes.values.len();
            let mut i = 0;
            for o in objects.unwrap_or_else(|e| storage_failure(e)) {
                while i < subjects && nodes.values[i] < o { i += 1 }
                if i == subjects || nodes.values[i] != o { nodes.push(o) }
            }
            return nodes;
        }
        for perm in [Perm::Spo, Perm::Osp] {
            let subjects = nodes.values.len();
            let mut previous = None;
            let mut i = 0;
            self.scan_each(perm, &[], |x, _, _| {
                if previous == Some(x) { return }
                previous = Some(x);
                while i < subjects && nodes.values[i] < x { i += 1 }
                if i == subjects || nodes.values[i] != x {
                    nodes.push(x);
                    self.fits(nodes.values.len().saturating_sub(pair_slots) as u64 * size_of::<Pair>() as u64);
                }
            });
        }
        nodes
    }

    fn pairs(&self, p: &P, key: Bindings) -> PathBuffer<'a, Pair> {
        let mut pairs = self.list(size_of::<Pair>() as u64);
        let mut v = self.terms();
        match key {
            (Some(x), right) => {
                self.step(p, false, x, &mut v);
                pairs.extend(v.values.iter().filter(|&&z| right.is_none_or(|y| y == z)).map(|&z| (x, z)));
            }
            (None, Some(y)) => {
                self.step(p, true, y, &mut v);
                pairs.extend(v.values.iter().map(|&z| (z, y)));
            }
            (None, None) => self.all_pairs(p, &mut pairs),
        }
        pairs
    }

    fn expand_path(&self, s: Endpoint, p: &P, o: Endpoint, input: Vec<Row>) -> Vec<Row> {
        // Only two variable endpoints restrict the zero-length identity
        // relation to nodes(G). Every nonempty walk witnesses membership.
        let nodes_only = matches!((s, o), (Endpoint::Column(_), Endpoint::Column(_))) && p.nullable();
        let _input = self.reserve(input.len() as u64 * self.row_bytes());
        if let (Endpoint::Column(a), Endpoint::Column(b)) = (s, o)
            && a == b && input.len() == 1 && input[0][a] == UNBOUND
            && let Some(rows) = self.diagonal(p, &input[0], a)
        {
            return rows;
        }
        if input.len() == 1 && let Some((slot, walk)) = frontier::Expansion::compile(s, p, o)
            && input[0][slot] == UNBOUND
        {
            let order = self.frontier(&walk);
            let mut out = self.list(self.row_bytes());
            for (i, &x) in order.iter().enumerate() {
                if i.is_multiple_of(4096) { self.check() }
                let mut row = input[0].clone();
                row[slot] = x;
                out.push(row);
            }
            return out.values;
        }
        if input.len() == 1 && let Some(rows) = self.choice_rows(s, p, o, &input[0], None) {
            return rows;
        }
        let mut out = self.list(self.row_bytes());
        let mut memo = FastMap::default();
        for (n, row) in input.into_iter().enumerate() {
            if n.is_multiple_of(4096) { self.check() }
            let key = (s.value(&row), o.value(&row));
            // A budgeted walk retains just the last key, including a
            // disconnected right side replayed for every incoming binding.
            if self.budget.is_some() && !memo.contains_key(&key) { memo.clear() }
            let pairs = memo.entry(key).or_insert_with(|| {
                if nodes_only && let Some(x) = key.0.or(key.1)
                    && (key.0.is_none() || key.1.is_none() || key.0 == key.1)
                    && !self.is_graph_node(x)
                {
                    return self.list(size_of::<Pair>() as u64);
                }
                self.pairs(p, key)
            });
            for (i, &(a, b)) in pairs.values.iter().enumerate() {
                if i.is_multiple_of(4096) { self.check() }
                let mut r = row.clone();
                if s.bind(&mut r, a) && o.bind(&mut r, b) { out.push(r) }
            }
        }
        out.values
    }
}

impl<'a, S: Snapshot + ?Sized> Ctx<'a, S> {
    /// A single projected endpoint is already a flat ID column in
    /// discovery order. Leave aliases, hidden terms and modifiers to
    /// normal projection. The identity can be a query-local scratch ID.
    pub(super) fn try_path_ids(&self, pattern: &GraphPattern) -> Option<crate::IdSolutions> {
        let GraphPattern::Project { inner, variables } = pattern else { return None };
        let [projected] = variables.as_slice() else { return None };
        let GraphPattern::Path { subject, path, object } = inner.as_ref() else { return None };
        use TermPattern::{Literal, NamedNode, Variable};
        match (subject, object) {
            (Variable(v), NamedNode(_) | Literal(_)) | (NamedNode(_) | Literal(_), Variable(v)) if v == projected => {}
            _ => return None,
        }
        self.check();
        let (_, walk) = frontier::Expansion::compile(self.endpoint(subject)?, &self.resolve_path(path), self.endpoint(object)?)?;
        let project = plan_trace::operator(pattern, 1);
        let path = plan_trace::operator(inner, 1);
        let ids = self.frontier(&walk);
        let rows = ids.len();
        path.finish(rows);
        let scratch = self.collect_scratch(&ids);
        project.finish(rows);
        Some(crate::IdSolutions { vars: variables.clone(), ids: ids.values, rows, scratch })
    }

    fn frontier(&self, walk: &frontier::Expansion) -> PathBuffer<'a, TermId> {
        let trace = plan_trace::enabled().then(|| plan_trace::Trace::new(&[], 1));
        let order = on_data!(self, |g| walk.walk(g, self.terms(), self.reserve(0), || self.check()));
        if let Some(t) = trace { t.finish("path-frontier", order.len()) }
        order
    }

    fn diagonal(&self, path: &P, input: &Row, slot: usize) -> Option<Vec<Row>> {
        // An outer inverse swaps equal columns. Inside a closure an
        // inverse changes the order of first occurrences, even for '+'.
        let (path, _) = oriented(path, false);
        let trace = plan_trace::enabled().then(|| plan_trace::Trace::new(&[], 1));
        let (ids, strategy) = match path {
            P::Star(_) | P::Opt(_) => (self.graph_nodes(0), "path-identity"),
            P::Plus(step) => {
                let (P::Link(predicate), reverse) = oriented(step, false) else { return None };
                let ids = match predicate {
                    Some(p) => self.cycle_ids(*p, reverse)?,
                    None => self.terms(),
                };
                (ids, "path-cycles")
            }
            _ => return None,
        };
        let mut out = self.list(self.row_bytes());
        for (i, &x) in ids.values.iter().enumerate() {
            if i.is_multiple_of(4096) { self.check() }
            let mut row = input.clone();
            row[slot] = x;
            out.push(row);
        }
        if let Some(t) = trace { t.finish(strategy, out.values.len()) }
        Some(out.values)
    }

    fn cycle_ids(&self, p: TermId, reverse: bool) -> Option<PathBuffer<'a, TermId>> {
        let mut ids = self.terms();
        let (mut forward, mut backward) = on_data!(self, |g| (g.probe(Perm::Pso), g.probe(Perm::Pos)));
        let mut target = UNBOUND;
        while let Some(x) = forward.seek(&[p], target).unwrap_or_else(|e| storage_failure(e)) {
            self.check();
            let Some(y) = backward.seek(&[p], x).unwrap_or_else(|e| storage_failure(e)) else { break };
            if y == x {
                ids.push(x);
                let Some(next) = x.0.checked_add(1) else { break };
                target = TermId(next);
            } else { target = y }
        }

        cycles::retain(&mut ids.values, p, &mut *forward, self.budget, || self.check())?;
        self.check();
        if reverse {
            // Inverse '+' starts appear by the first PSO edge containing
            // that object, including predecessors outside the intersection.
            let mut order = self.list(size_of::<(TermId, TermId)>() as u64);
            for &x in &ids.values {
                self.check();
                let first = backward.seek(&[p, x], UNBOUND).unwrap_or_else(|e| storage_failure(e))
                    .expect("object of this predicate");
                order.push((first, x));
            }
            let mut compares = 0usize;
            order.values.sort_unstable_by_key(|&k| {
                compares += 1;
                if compares.is_multiple_of(4096) { self.check() }
                k
            });
            for (i, &(_, id)) in order.values.iter().enumerate() {
                if i.is_multiple_of(4096) { self.check() }
                ids.values[i] = id;
            }
        }
        Some(ids)
    }
}

/// `q` as one predicate link after peeling `^`s, with the direction a traversal in direction `rev` takes over it.
fn simple_link(q: &P, rev: bool) -> Option<(TermId, bool)> {
    let (P::Link(Some(id)), reverse) = oriented(q, rev) else { return None };
    Some((*id, reverse))
}

fn oriented(mut p: &P, mut reverse: bool) -> (&P, bool) {
    while let P::Rev(inner) = p { p = inner; reverse = !reverse }
    (p, reverse)
}

/// A semijoin needs all keys or a fallback. A slice can stop on discovery.
enum Demand {
    Complete(usize),
    First(usize),
}

/// A simple closure, oriented from the anchor.
struct Walk {
    predicate: Option<TermId>,
    reverse: bool,
    zero: bool,
    once: bool,
}

impl Walk {
    fn from_path(p: &P, reverse: bool) -> Option<Self> {
        let (p, reverse) = oriented(p, reverse);
        let q = match p {
            P::Star(q) | P::Plus(q) | P::Opt(q) => q,
            _ => return None,
        };
        let (P::Link(predicate), reverse) = oriented(q, reverse) else { return None };
        Some(Self { predicate: *predicate, reverse, zero: !matches!(p, P::Plus(_)), once: matches!(p, P::Opt(_)) })
    }

    /// The queue is also the discovered nodes in BFS order. For `+` the
    /// anchor enters it only via a cycle. Each edge, including duplicates
    /// of already discovered targets, counts against the work bound.
    fn reachable<S: Snapshot + ?Sized>(
        &self, graph: &S, start: TermId, demand: Demand, check: impl Fn(),
    ) -> Option<(Vec<TermId>, FastSet<TermId>)> {
        let mut queue = Vec::new();
        let mut seen = FastSet::default();
        if self.zero {
            queue.push(start);
            seen.insert(start);
        }
        let Some(predicate) = self.predicate else { return Some((queue, seen)) };
        let mut next = queue.len();
        let mut source = start;
        let (limit, mut edges) = match demand {
            Demand::Complete(cap) => (cap, 8 * cap),
            Demand::First(n) => (n, usize::MAX),
        };
        if matches!(demand, Demand::First(_)) && next == limit { return Some((queue, seen)) }
        let perm = if self.reverse { Perm::Pos } else { Perm::Pso };
        loop {
            if next.is_multiple_of(256) { check() }
            for batch in graph.scan(perm, &[predicate, source]) {
                check();
                let batch = batch.unwrap_or_else(|e| storage_failure(e));
                edges = edges.checked_sub(batch.len())?;
                for &y in &batch.cols[2] {
                    if seen.insert(y) {
                        if queue.len() == limit { return None }
                        queue.push(y);
                        if matches!(demand, Demand::First(_)) && queue.len() == limit { return Some((queue, seen)) }
                    }
                }
            }
            if self.once || next == queue.len() { break }
            source = queue[next];
            next += 1;
        }
        Some((queue, seen))
    }

    /// Stream start IDs in exactly the order of all_pairs. Every start
    /// has a result, so the set of starts remembered never exceeds k.
    fn starts<S: Snapshot + ?Sized>(&self, graph: &S, check: impl Fn(), mut visit: impl FnMut(TermId) -> bool) {
        let mut seen = FastSet::default();
        if self.zero {
            // First subjects by ID, then objects that were not subjects.
            for perm in [Perm::Spo, Perm::Osp] {
                let mut probe = graph.probe(perm);
                let mut target = UNBOUND;
                while let Some(x) = probe.seek(&[], target).unwrap_or_else(|e| storage_failure(e)) {
                    check();
                    if seen.insert(x) && !visit(x) { return }
                    let Some(t) = x.0.checked_add(1) else { break };
                    target = TermId(t);
                }
            }
        } else if let Some(predicate) = self.predicate {
            // For an inverse link the *first occurrence* of each object
            // in PSO determines its position, not the POS order.
            for batch in graph.scan(Perm::Pso, &[predicate]) {
                check();
                let batch = batch.unwrap_or_else(|e| storage_failure(e));
                for &x in &batch.cols[if self.reverse { 2 } else { 1 }] {
                    if seen.insert(x) && !visit(x) { return }
                }
            }
        }
    }
}

/// Reverse propagation summarizes the set of matching middle terms of
/// ?s :p*/:q* :anchor. Keep a single witness ID until two distinct ones
/// meet. A vertex changes label at most twice, even in a cycle. A second
/// route to the *same* witness never creates another solution.
struct Mark {
    // Absent from the map means no witness. None here means several.
    witness: Option<TermId>,
    // A non-key with exactly one live successor can share all its
    // successor's results in order. Keys and forks represent themselves.
    successor: TermId,
}

struct Witnesses {
    labels: FastMap<TermId, Mark>,
    keys: FastSet<TermId>,
    remaining: usize,
}

impl Walk {
    /// A traversal and its inverse must use exactly the same edges. Bound
    /// the work even for a dense prefix with very few distinct vertices.
    fn visit<S: Snapshot + ?Sized>(
        &self, graph: &S, x: TermId, backwards: bool, remaining: &mut usize, check: &impl Fn(),
        mut visit: impl FnMut(TermId) -> Option<()>,
    ) -> Option<()> {
        let Some(p) = self.predicate else { return Some(()) };
        let order = if self.reverse ^ backwards { Perm::Pos } else { Perm::Pso };
        for batch in graph.scan(order, &[p, x]) {
            check();
            let batch = batch.unwrap_or_else(|e| storage_failure(e));
            *remaining = remaining.checked_sub(batch.len())?;
            for &y in &batch.cols[2] { visit(y)? }
        }
        Some(())
    }

}

impl Witnesses {
    fn workspace(&self) -> u64 { self.labels.len() as u64 * 256 }

    fn propagate<S: Snapshot + ?Sized>(
        walk: &Walk, graph: &S, keys: FastSet<TermId>, cap: usize, check: impl Fn(),
    ) -> Option<Witnesses> {
        let mut labels: FastMap<_, _> = keys.iter()
            .map(|&x| (x, Mark { witness: Some(x), successor: UNBOUND })).collect();
        let mut queue: Vec<_> = keys.iter().map(|&x| (x, Some(x))).collect();
        let mut head = 0;
        let mut remaining = 16 * cap;
        while head < queue.len() {
            check();
            let (x, label) = queue[head];
            head += 1;
            walk.visit(graph, x, true, &mut remaining, &check, |y| {
                let next = if let Some(old) = labels.get_mut(&y) {
                    // A second edge can preserve the witness but change
                    // breadth-first order if this vertex later becomes
                    // ambiguous. Invalidate the shortcut even in that case.
                    if old.successor != x { old.successor = UNBOUND; }
                    if old.witness.is_none() || old.witness == label { return Some(()) }
                    old.witness = None;
                    None
                } else {
                    if labels.len() == cap { return None }
                    labels.insert(y, Mark { witness: label, successor: x });
                    label
                };
                if !walk.once { queue.push((y, next)); }
                Some(())
            })?;
        }
        Some(Witnesses { labels, keys, remaining })
    }
}

/// A repeated group references earlier emitted pairs in output order.
/// The traversal never owns evaluator rows or duplicates a list of keys.
enum Witness {
    Key(TermId),
    Earlier(std::ops::Range<usize>),
}

impl Witnesses {
    /// Reserve the source list and replay workspace before ordering the
    /// sources. The caller discards the prefix if the edge allowance runs out.
    fn pairs<S: Snapshot + ?Sized>(
        mut self, graph: &S, walk: &Walk, budget: Option<&crate::MemoryBudget>, check: impl Fn(),
        trace: Option<&mut plan_trace::Trace>, mut emit: impl FnMut(TermId, Witness),
    ) -> Option<()> {
        let bytes = self.workspace();
        let _work = budget.map(|b| b.try_charge(bytes).unwrap_or_else(|e| over_budget(e)));
        let mut spans: FastMap<TermId, std::ops::Range<usize>> = FastMap::default();
        let mut count = 0;
        for x in self.starts(graph, walk.reverse, &check, trace) {
            check();
            let root = self.representative(x, &check);
            if let Some(span) = spans.get(&root) {
                count += span.len();
                emit(x, Witness::Earlier(span.clone()));
            } else {
                let start = count;
                self.emit(graph, walk, root, &check, |key| {
                    count += 1;
                    emit(x, Witness::Key(key));
                })?;
                if count - start > 1 { spans.insert(root, start..count); }
            }
        }
        Some(())
    }

    /// Recover the original graph-domain order without building either
    /// global key list. Every propagated vertex already has a graph edge.
    fn starts<S: Snapshot + ?Sized>(
        &self, graph: &S, reverse: bool, check: impl Fn(), trace: Option<&mut plan_trace::Trace>,
    ) -> Vec<TermId> {
        if let Some(tr) = trace {
            tr.note("sources", self.labels.len());
            tr.note("ambiguous", self.labels.values().filter(|v| v.witness.is_none()).count());
        }
        let mut ids: Vec<_> = self.labels.keys().copied().collect();
        ids.sort_unstable();
        let mut probe = graph.probe(Perm::Spo);
        let mut objects = Vec::new();
        ids.retain(|x| {
            if !reverse && !self.keys.contains(x) { return true }
            check();
            if probe.count(&[*x]).unwrap_or_else(|e| storage_failure(e)) > 0 { return true }
            objects.push(*x);
            false
        });
        ids.extend(objects);
        ids
    }

    /// Every link skips a non-key with a single live successor. The
    /// first key or fork therefore has the identical ordered answer.
    /// Links point to earlier discoveries and cannot form a cycle.
    /// Path halving bounds work on long chains across many sources.
    fn representative(&mut self, mut x: TermId, check: impl Fn()) -> TermId {
        if self.labels[&x].witness.is_some() { return x }
        loop {
            let next = self.labels[&x].successor;
            if next == UNBOUND { return x }
            let skip = self.labels[&next].successor;
            if skip == UNBOUND { return next }
            check();
            self.labels.get_mut(&x).unwrap().successor = skip;
            x = skip;
        }
    }

    /// A source with one possible witness needs no forward search. For
    /// several witnesses, replay BFS only through vertices that can reach
    /// a key. Removing a dead branch cannot change the discovery order of
    /// any surviving vertex.
    fn emit<S: Snapshot + ?Sized>(
        &mut self, graph: &S, walk: &Walk, start: TermId, check: impl Fn(), mut emit: impl FnMut(TermId),
    ) -> Option<()> {
        if let Some(key) = self.labels[&start].witness {
            emit(key);
            return Some(());
        }
        let mut seen = FastSet::default();
        let mut queue = vec![start];
        seen.insert(start);
        if self.keys.contains(&start) { emit(start); }
        let mut head = 0;
        while head < queue.len() {
            check();
            let x = queue[head];
            head += 1;
            walk.visit(graph, x, false, &mut self.remaining, &check, |y| {
                if self.labels.contains_key(&y) && seen.insert(y) {
                    if self.keys.contains(&y) { emit(y); }
                    if !walk.once { queue.push(y); }
                }
                Some(())
            })?;
        }
        Some(())
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Resolve a one-column suffix as an oriented walk from its constant.
    /// The right relation must supply at most one binding per key.
    fn suffix(&self, pattern: &GraphPattern, key: usize) -> Option<(TermId, Walk)> {
        match pattern {
            GraphPattern::Path { subject, path, object } => {
                #[cfg(feature = "rdf-12")]
                if matches!(subject, TermPattern::Triple(_)) || matches!(object, TermPattern::Triple(_)) { return None }
                let (anchor, reverse) = match (self.endpoint(subject)?, self.endpoint(object)?) {
                    (Endpoint::Column(k), Endpoint::Term(x)) if k == key => (x, true),
                    (Endpoint::Term(x), Endpoint::Column(k)) if k == key => (x, false),
                    _ => return None,
                };
                Some((anchor, Walk::from_path(&self.resolve_path(path), reverse)?))
            }
            GraphPattern::Bgp { patterns } => {
                let [edge] = patterns.as_slice() else { return None };
                #[cfg(feature = "rdf-12")]
                if crate::triple_term::has_triple_term(edge) { return None }
                let (anchor, predicate, reverse) = match self.slots(edge) {
                    [Slot::Var(k), Slot::Const(p), Slot::Const(Some(x))] if k == key => (x, p, true),
                    [Slot::Const(Some(x)), Slot::Const(p), Slot::Var(k)] if k == key => (x, p, false),
                    _ => return None,
                };
                Some((anchor, Walk { predicate, reverse, once: true, zero: false }))
            }
            _ => None,
        }
    }

    pub(super) fn path_witnesses(&self, left: &GraphPattern, right: &GraphPattern, input: &[Row]) -> Option<Vec<Row>> {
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

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Short LIMIT / OFFSET without materializing the complete closure,
    /// graph domain or CSR. For two unbound ends, an outer inverse swaps
    /// output columns while an inner inverse changes the traversal.
    pub(super) fn first_path(
        &self, subject: &TermPattern, p: &Ppe, object: &TermPattern, need: usize,
    ) -> Option<Vec<Row>> {
        if need == 0 { return Some(Vec::new()) }
        if need > 4096 { return None }
        #[cfg(feature = "rdf-12")]
        if matches!(subject, TermPattern::Triple(_)) || matches!(object, TermPattern::Triple(_)) { return None }
        let (s, o) = (self.endpoint(subject)?, self.endpoint(object)?);
        let p = self.resolve_path(p);
        let (anchor, swap, equal, walk) = match (s, o) {
            (Endpoint::Term(x), Endpoint::Column(_)) => (Some(x), false, false, Walk::from_path(&p, false)?),
            (Endpoint::Column(_), Endpoint::Term(x)) => (Some(x), true, false, Walk::from_path(&p, true)?),
            (Endpoint::Column(a), Endpoint::Column(b)) => {
                let (path, swap) = oriented(&p, false);
                let walk = Walk::from_path(path, false)?;
                if a == b && !walk.zero { return None }
                (None, swap, a == b, walk)
            }
            _ => return None,
        };
        let tr = plan_trace::enabled().then(|| plan_trace::Trace::new(&[], 1));
        let mut out = Vec::new();
        on_data!(self, |g| {
            let mut visit = |x| {
                let ends = if equal { vec![x] } else {
                    let demand = Demand::First(need - out.len());
                    walk.reachable(g, x, demand, || self.check()).expect("prefix never requests fallback").0
                };
                for y in ends {
                    let mut row = self.empty_row();
                    let (a, b) = if swap { (y, x) } else { (x, y) };
                    if s.bind(&mut row, a) && o.bind(&mut row, b) { out.push(row) }
                }
                out.len() < need
            };
            if let Some(x) = anchor { visit(x); } else { walk.starts(g, || self.check(), visit) }
        });
        self.fits(out.len() as u64 * self.row_bytes());
        if let Some(tr) = tr { tr.finish("path-first-k", out.len()) }
        Some(out)
    }

    /// A path has no expressions reading outer bindings, so it is always
    /// safe to pass the left rows into it. When the bounded walk declines,
    /// run that ordinary join directly to avoid repeating the speculation.
    pub(super) fn first_path_join(
        &self, left: &GraphPattern, right: &GraphPattern, input: &[Row], need: usize,
    ) -> Option<Vec<Row>> {
        if need > 4096 || !matches!(right, GraphPattern::Path { .. })
            || !matches!(left, GraphPattern::Bgp { patterns } if patterns.len() == 1) { return None }
        if need == 0 { return Some(Vec::new()) }
        Some(self.try_path_semijoin(left, right, input, Some(need)).unwrap_or_else(|| {
            let mut rows = self.eval(right, self.eval(left, input.to_vec()));
            rows.truncate(need);
            rows
        }))
    }

    /// Share an anchored closure across a join. For example, `?x :a/:b* :c`
    /// is a join on a fresh blank node. Each :a edge has exactly one witness
    /// or none, even if the walk has cycles or several routes to :c. Two :a
    /// objects for the same ?x are still two edges and produce two rows.
    ///
    /// Speculation is bounded. A small first relation may have few distinct
    /// keys and a very large reverse neighbourhood. If the walk exceeds its
    /// allowance, discard it and leave the forward evaluation untouched.
    pub(super) fn try_path_semijoin(
        &self, left: &GraphPattern, right: &GraphPattern, input: &[Row], need: Option<usize>,
    ) -> Option<Vec<Row>> {
        if need.is_none() && let GraphPattern::Path { subject, path, object } = left {
            if !matches!(path, Ppe::Alternative(..) | Ppe::Reverse(_))
                || input.len() != 1 || input[0].iter().any(|&x| x != UNBOUND)
            { return None }
            #[cfg(feature = "rdf-12")]
            if matches!(subject, TermPattern::Triple(_)) || matches!(object, TermPattern::Triple(_)) { return None }
            return self.choice_rows(self.endpoint(subject)?, &self.resolve_path(path), self.endpoint(object)?, &input[0], Some(right));
        }
        let GraphPattern::Path { subject, path, object } = right else { return None };
        let GraphPattern::Bgp { patterns } = left else { return None };
        let [edge] = patterns.as_slice() else { return None };
        if input.len() != 1 || input[0].iter().any(|&x| x != UNBOUND) { return None }
        #[cfg(feature = "rdf-12")]
        if crate::triple_term::has_triple_term(edge)
            || matches!(subject, TermPattern::Triple(_))
            || matches!(object, TermPattern::Triple(_)) { return None }
        let [Slot::Var(s), Slot::Const(Some(p)), Slot::Var(o)] = self.slots(edge) else { return None };
        let (key, anchor, backwards) = match (self.endpoint(subject)?, self.endpoint(object)?) {
            (Endpoint::Column(k), Endpoint::Term(x)) => (k, x, true),
            (Endpoint::Term(x), Endpoint::Column(k)) => (k, x, false),
            _ => return None,
        };
        if s == o || (key != s && key != o) { return None }
        let walk = Walk::from_path(&self.resolve_path(path), backwards)?;
        let tr = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, 1));
        let rows = self.count(Perm::Pso, &[p]);
        // Bound speculative seeks, and leave space for the output. At
        // most 64 bytes per reached ID for the queue and hash set.
        let mut limit = (rows / 16).min(1 << 18);
        if let Some(b) = self.budget { limit = limit.min(b.available() / 128) }
        if limit < 4 { return None }
        let (mut keys, seen) = on_data!(self, |g| walk.reachable(g, anchor, Demand::Complete(limit as usize), || self.check()))?;
        let _charge = self.reserve(64 * keys.len() as u64);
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
            let mut out = Vec::new();
            let mut push = |a, b| {
                if out.len().is_multiple_of(4096) {
                    self.check();
                    self.fits((out.len() as u64 + 1) * self.row_bytes());
                }
                let mut row = self.empty_row();
                row[s] = a;
                row[o] = b;
                out.push(row);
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
                if key == o { out.sort_unstable_by_key(|row| (row[s], row[o])) }
            } else {
                on_data!(self, |g| 'scan: for batch in g.scan(Perm::Pso, &[p]) {
                    self.check();
                    let batch = batch.unwrap_or_else(|e| storage_failure(e));
                    for (&a, &b) in batch.cols[1].iter().zip(&batch.cols[2]) {
                        if seen.contains(if key == s { &a } else { &b }) && push(a, b) { break 'scan }
                    }
                });
            }
            out
        });
        self.fits(out.len() as u64 * self.row_bytes());
        if let Some(mut tr) = tr {
            tr.note("edges", rows);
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

/// Prefix of a sparse semijoin in PSO order. Subject keys concatenate.
/// Object keys are sorted runs of subjects, so merge their heads by
/// (subject, object). A subject reached through two keys still occurs twice.
fn first_edges<S: Snapshot + ?Sized>(
    graph: &S, p: TermId, keys: &mut [TermId], subjects: bool,
    check: impl Fn(), mut full: impl FnMut(TermId, TermId) -> bool,
) {
    if subjects {
        keys.sort_unstable();
        for &x in keys.iter() {
            check();
            for batch in graph.scan(Perm::Pso, &[p, x]) {
                let batch = batch.unwrap_or_else(|e| storage_failure(e));
                for &y in &batch.cols[2] {
                    if full(x, y) { return }
                }
            }
        }
        return;
    }
    use std::cmp::Reverse;
    let mut index = graph.probe(Perm::Pos);
    let mut heads = std::collections::BinaryHeap::with_capacity(keys.len());
    let mut next = |object, target| {
        check();
        let s = index.seek(&[p, object], target).unwrap_or_else(|e| storage_failure(e))?;
        Some(Reverse((s, object)))
    };
    for &o in keys.iter() {
        if let Some(head) = next(o, UNBOUND) { heads.push(head) }
    }
    while let Some(Reverse((s, o))) = heads.pop() {
        if full(s, o) { return }
        if let Some(t) = s.0.checked_add(1)
            && let Some(head) = next(o, TermId(t))
        { heads.push(head) }
    }
}

/// Limits on CSR adjacencies (module docs). Tests lower them.
#[derive(Clone, Copy)]
pub(crate) struct CsrLimits {
    /// Most edges of one predicate to build an adjacency for.
    pub max_edges: u64,
    /// Estimated bytes of all adjacencies one query may build.
    pub budget_bytes: u64,
    /// A bound-endpoint closure builds once its predicate's seeks in this query reach `edges / seek_divisor`.
    pub seek_divisor: u64,
}
impl Default for CsrLimits {
    fn default() -> Self { CsrLimits { max_edges: 50_000_000, budget_bytes: 2 << 30, seek_divisor: 32 } }
}

/// An adjacency's identity within a query: predicate, direction (`rev`: backward) and active graph
/// (`Ctx::graph_token`).
#[derive(Clone, Copy, PartialEq, Eq, Hash)]
pub(crate) struct CsrKey { p: TermId, rev: bool, graph: usize }
impl CsrKey {
    fn new(p: TermId, rev: bool, graph: usize) -> Self { CsrKey { p, rev, graph } }
    /// The same predicate and graph traversed the other way.
    fn reversed(self) -> Self { CsrKey { rev: !self.rev, ..self } }
}

enum CsrSlot {
    /// Not built yet: seeks spent so far by bound-endpoint closures, and the predicate's edge count.
    Seeks { done: u64, edges: u64 },
    Built(Arc<Csr>),
    /// Over a cap: always seek.
    Off,
}

/// `Ctx::csr`: the query's CSR adjacencies and the whole policy for them: whether to use one at all
/// (`Options::csr_paths`), when to build it (eagerly, or once seeks add up), the caps and the per-query budget, and
/// reusing a cached direction's transpose. Also keeps the visited bitset bound-endpoint closures share (all-zero
/// between closures).
pub(crate) struct CsrCache {
    enabled: bool,
    limits: CsrLimits,
    slots: FastMap<CsrKey, CsrSlot>,
    /// Estimated bytes of the adjacencies built so far, against `limits.budget_bytes`.
    bytes: u64,
    seen: Vec<u64>,
}
impl CsrCache {
    /// `enabled = false` (`--ablate=csrpaths`): `lookup` always answers `None`, so every closure seeks.
    pub(crate) fn new(enabled: bool, limits: CsrLimits) -> Self {
        CsrCache { enabled, limits, slots: FastMap::default(), bytes: 0, seen: Vec::new() }
    }

    /// The adjacency for `key`, or `None` to keep the seeks: disabled, over a cap, or (`eager = false`) the seeks
    /// recorded for `key` in this query (`note_seeks`) still below `edges / seek_divisor`. `edges` counts the
    /// predicate's edges and is asked once per key. `forward` scans the predicate into its forward adjacency; it is
    /// called only when the other direction is not cached (otherwise the answer is that one's transpose).
    fn lookup(&mut self, key: CsrKey, edges: impl FnOnce() -> u64, eager: bool, forward: impl FnOnce() -> Csr) -> Option<Arc<Csr>> {
        if !self.enabled { return None }
        let known = match self.slots.get(&key) {
            Some(CsrSlot::Built(c)) => return Some(c.clone()),
            Some(CsrSlot::Off) => return None,
            Some(&CsrSlot::Seeks { done, edges }) => Some((done, edges)),
            None => None,
        };
        let (done, edges) = known.unwrap_or_else(|| {
            let edges = edges();
            self.slots.insert(key, CsrSlot::Seeks { done: 0, edges });
            (0, edges)
        });
        if !eager && done < edges / self.limits.seek_divisor { return None }
        let other = match self.slots.get(&key.reversed()) { Some(CsrSlot::Built(c)) => Some(c.clone()), _ => None };
        let cost = edges.saturating_mul(if other.is_some() { 8 } else { 16 });
        if edges > self.limits.max_edges || self.bytes.saturating_add(cost) > self.limits.budget_bytes {
            self.slots.insert(key, CsrSlot::Off);
            return None;
        }
        let c = Arc::new(match other {
            Some(o) => o.transpose(),
            None => { let f = forward(); if key.rev { f.transpose() } else { f } }
        });
        self.bytes += cost;
        self.slots.insert(key, CsrSlot::Built(c.clone()));
        Some(c)
    }

    /// Records `n` seeks a seek-based closure spent on `key`, toward `lookup`'s build threshold.
    fn note_seeks(&mut self, key: CsrKey, n: u64) {
        if let Some(CsrSlot::Seeks { done, .. }) = self.slots.get_mut(&key) { *done += n }
    }

    /// The closure from `x` over `c` in discovery order (`Csr::ends`), on the shared bitset.
    fn closure(&mut self, c: &Csr, x: TermId, zero: bool) -> Vec<TermId> {
        let words = c.bitset_words();
        if self.seen.len() < words { self.seen.resize(words, 0) }
        let mut out = Vec::new();
        c.ends(x, zero, &mut self.seen[..words], &mut Vec::new(), |z| out.push(z));
        out
    }

    /// `"seeks"`, `"built"`, `"off"`, or `"none"` before the first lookup of `key`.
    #[cfg(test)]
    fn state(&self, key: CsrKey) -> &'static str {
        match self.slots.get(&key) {
            None => "none",
            Some(CsrSlot::Seeks { .. }) => "seeks",
            Some(CsrSlot::Built(_)) => "built",
            Some(CsrSlot::Off) => "off",
        }
    }
}

/// Compressed sparse row adjacency of one predicate in one direction: node `d`'s neighbours are
/// `targets[offsets[d]..offsets[d + 1]]`, ascending. Dense node numbers index `nodes`, which is sorted by ID.
pub(crate) struct Csr {
    nodes: Arc<[TermId]>,
    offsets: Vec<u32>,
    targets: Vec<u32>,
}

impl Csr {
    fn dense(&self, x: TermId) -> Option<u32> { self.nodes.binary_search(&x).ok().map(|i| i as u32) }

    /// Words of a visited bitset over the nodes.
    fn bitset_words(&self) -> usize { self.nodes.len().div_ceil(64) }

    /// Calls `emit` for the closure from `x` in discovery order (`closure_into`); `x` need not be a node: then it
    /// is its own only end for `*` and has none for `+`.
    fn ends(&self, x: TermId, zero: bool, seen: &mut [u64], queue: &mut Vec<u32>, mut emit: impl FnMut(TermId)) {
        match self.dense(x) {
            None => if zero { emit(x) },
            Some(d) => { self.closure_into(d, zero, seen, queue); for &z in queue.iter() { emit(self.nodes[z as usize]) } }
        }
    }

    fn nbrs(&self, d: u32) -> &[u32] { &self.targets[self.offsets[d as usize] as usize..self.offsets[d as usize + 1] as usize] }

    /// The same edges in the other direction; each node's new neighbours (its sources) come out ascending.
    fn transpose(&self) -> Csr {
        let n = self.nodes.len();
        let mut offsets = vec![0u32; n + 1];
        for &t in &self.targets { offsets[t as usize + 1] += 1 }
        prefix_sum(&mut offsets);
        let mut fill = offsets[..n].to_vec();
        let mut targets = vec![0u32; self.targets.len()];
        for s in 0..n as u32 {
            for &t in self.nbrs(s) {
                let f = &mut fill[t as usize];
                targets[*f as usize] = s;
                *f += 1;
            }
        }
        Csr { nodes: self.nodes.clone(), offsets, targets }
    }

    /// Fills `queue` with the closure from `x` in the seek BFS's discovery order (module docs): `x` first if `zero`
    /// (`*`), else `x` only if a cycle returns to it (`+`). `seen` must be all-zero and is left all-zero.
    fn closure_into(&self, x: u32, zero: bool, seen: &mut [u64], queue: &mut Vec<u32>) {
        fn mark(seen: &mut [u64], d: u32) -> bool {
            let (w, b) = ((d >> 6) as usize, 1u64 << (d & 63));
            let new = seen[w] & b == 0;
            seen[w] |= b;
            new
        }
        queue.clear();
        if zero { mark(seen, x); queue.push(x) }
        for &y in self.nbrs(x) { if mark(seen, y) { queue.push(y) } }
        let mut head = usize::from(zero);
        while head < queue.len() {
            let y = queue[head];
            head += 1;
            for &z in self.nbrs(y) { if mark(seen, z) { queue.push(z) } }
        }
        for &d in queue.iter() { seen[(d >> 6) as usize] &= !(1u64 << (d & 63)) }
    }

    /// Start nodes of an all-pairs `+` in the order `all_pairs` of the step would list them first: by ID for a
    /// forward link (PSO subjects); backward, a node first appears as the object of its smallest source, so by
    /// (smallest source, ID).
    fn plus_starts(&self, rev: bool) -> Vec<TermId> {
        let mut v: Vec<u32> = (0..self.nodes.len() as u32).filter(|&d| !self.nbrs(d).is_empty()).collect();
        if rev { v.sort_unstable_by_key(|&d| (self.nbrs(d)[0], d)) }
        v.into_iter().map(|d| self.nodes[d as usize]).collect()
    }

    /// (start, end) for every start in order, its closure in discovery order; starts run in parallel.
    fn all_pairs(&self, starts: &[TermId], zero: bool, out: &mut Vec<(TermId, TermId)>) {
        use rayon::prelude::*;
        let words = self.bitset_words();
        let parts: Vec<Vec<(TermId, TermId)>> = starts.par_iter().with_min_len(64)
            .map_init(|| (vec![0u64; words], Vec::new()), |(seen, queue), &x| {
                let mut v = Vec::new();
                self.ends(x, zero, seen, queue, |z| v.push((x, z)));
                v
            })
            .collect();
        out.reserve(parts.iter().map(Vec::len).sum());
        for part in parts { out.extend(part) }
    }
}

/// In place: element `k` becomes the sum of elements `0..=k` (counts at `d + 1` become offsets).
fn prefix_sum(v: &mut [u32]) {
    let mut acc = 0;
    for x in v { acc += *x; *x = acc }
}

/// A fixed-endpoint closure over already bound rows is an existence test.
/// A forward DFS and a reverse search take turns, one neighbor each.
/// They share one verdict per node for this operator and active graph.
///
/// Each forward node is opened at most once over *all* source bindings.
/// A witness proves every open DFS node: tree ancestors reach the current
/// vertex, and each suspended component still on Tarjan's stack has a
/// back path to one such ancestor. A component popped normally instead
/// has exhausted all exits without finding a witness. Conversely, once
/// the reverse queue empties, its discovered set is the exact answer.
#[derive(Clone, Copy)]
enum Verdict {
    Active(usize),
    No,
    Yes,
    /// A successful node also discovered (and queued) in reverse.
    Reverse,
}

struct Frame {
    last: TermId,
    index: usize,
    low: usize,
}

impl Frame {
    /// The target can be a direct witness even inside a redundant run.
    fn skip_through(&mut self, mut through: u64, target: TermId) {
        if self.last < target { through = through.min(target.0 - 1); }
        self.last = TermId(through);
    }
}

struct Membership<'a> {
    links: Links,
    target: TermId,
    forward: Box<dyn crate::storage::Probe + 'a>,
    backward: Box<dyn crate::storage::Probe + 'a>,
    verdicts: FastMap<TermId, Verdict>,
    active: Vec<TermId>,
    path: Vec<Frame>,
    queue: std::collections::VecDeque<TermId>,
    last: TermId,
    memory: Option<crate::Reservation<'a>>,
}

impl<'a> Membership<'a> {
    // Map entry, open frame, active stack and reverse frontier with
    // headroom for hash load and geometric growth.
    const NODE_BYTES: u64 = 192;

    fn new<S: Snapshot + ?Sized>(
        g: &'a S, links: Links, target: TermId, zero: bool, memory: Option<crate::Reservation<'a>>,
    ) -> Self {
        let mut search = Self {
            links, target, forward: g.probe(Perm::Pso), backward: g.probe(Perm::Pos),
            verdicts: FastMap::default(), active: Vec::new(), path: Vec::new(),
            queue: std::collections::VecDeque::new(), last: UNBOUND, memory,
        };
        search.room();
        search.queue.push_back(target);
        // For '+' the target is a possible *source* only via a cycle.
        if zero { search.verdicts.insert(target, Verdict::Reverse); }
        search
    }

    /// Reserve before inserting a new vertex. The reverse seed can
    /// occupy a frontier position without a corresponding '+' verdict.
    fn room(&mut self) {
        if let Some(memory) = &mut self.memory {
            let bytes = Self::NODE_BYTES.saturating_mul((self.verdicts.len() as u64 + 2).max(4));
            if bytes > memory.bytes() {
                memory.try_resize(bytes).unwrap_or_else(|e| crate::limits::over_budget(e));
            }
        }
    }

    fn open(&mut self, node: TermId) {
        self.room();
        let low = self.active.len();
        self.verdicts.insert(node, Verdict::Active(low));
        self.active.push(node);
        self.path.push(Frame { last: UNBOUND, index: low, low });
    }

    fn resolve(&mut self, start: usize, verdict: Verdict, check: &impl Fn()) {
        for (i, node) in self.active.drain(start..).enumerate() {
            if i != 0 && i.is_multiple_of(4096) { check() }
            let state = self.verdicts.get_mut(&node).unwrap();
            if !matches!(state, Verdict::Reverse) { *state = verdict }
        }
    }

    /// A reverse hit can prove an ancestor without proving an active
    /// descendant. Return the hit's discovery index. Forward search can
    /// use it when the current vertex is an ancestor of the hit.
    fn reverse_step(&mut self) -> Option<usize> {
        let x = self.queue[0];
        let Some(y) = self.links.next(&mut *self.backward, &mut *self.forward, x, &mut self.last) else {
            self.queue.pop_front();
            self.last = UNBOUND;
            return None;
        };
        let hit = match self.verdicts.get(&y) {
            Some(Verdict::Reverse) => return None,
            Some(Verdict::Active(i)) => Some(*i),
            Some(Verdict::Yes) => None,
            Some(Verdict::No) => unreachable!("a completed negative component cannot reach the target"),
            None => { self.room(); None }
        };
        self.verdicts.insert(y, Verdict::Reverse);
        if y != self.target { self.queue.push_back(y); }
        hit
    }

    fn reaches(&mut self, source: TermId, check: impl Fn()) -> bool {
        if let Some(v) = self.verdicts.get(&source) {
            return matches!(v, Verdict::Yes | Verdict::Reverse);
        }
        if self.queue.is_empty() { return false }
        check();
        self.open(source);
        let (mut lo, mut hi) = (source.0, source.0);
        let mut proven = 0usize;
        let mut steps = 0usize;
        let check_mask = self.links.check_mask();
        loop {
            steps += 1;
            if steps & check_mask == 0 { check() }
            if let Some(index) = self.reverse_step() { proven = proven.max(index + 1); }
            if self.queue.is_empty() {
                // Unmarked vertices have no route to the target. Keep
                // exact reverse marks even on the interrupted DFS stack.
                self.resolve(0, Verdict::No, &check);
                self.path.clear();
                return matches!(self.verdicts[&source], Verdict::Reverse);
            }
            let frame = self.path.last_mut().unwrap();
            if frame.index < proven {
                self.resolve(0, Verdict::Yes, &check);
                self.path.clear();
                return true;
            }
            let x = self.active[frame.index];
            // A frame at lowlink zero already reaches the root, which
            // reaches every active vertex. If the unique active IDs fill
            // an interval, its internal edges cannot add a witness or
            // lower this lowlink. Stale extrema after pops only prevent
            // the cardinality equality. No IDs are inferred from order.
            if frame.low == 0 && hi - lo == self.active.len() as u64 - 1
                && frame.last.0 >= lo - 1 && frame.last.0 < hi
            {
                frame.skip_through(hi, self.target);
            }
            let Some(y) = self.links.next(&mut *self.forward, &mut *self.backward, x, &mut frame.last) else {
                let closed = self.path.pop().unwrap();
                if closed.last == UNBOUND && let Some(parent) = self.path.last_mut()
                    && let Some(next) = x.0.checked_add(1)
                {
                    // Only skip sinks proven across every oriented arm.
                    // The target itself needs no further edge.
                    let source = self.links.seek(&mut *self.forward, &mut *self.backward, None, TermId(next));
                    parent.skip_through(source.map_or(u64::MAX, |id| id.0 - 1), self.target);
                }
                if closed.index == closed.low {
                    self.resolve(closed.index, Verdict::No, &check);
                } else {
                    let parent = self.path.last_mut().unwrap();
                    parent.low = parent.low.min(closed.low);
                }
                if self.path.is_empty() { return false }
                continue;
            };
            // The nonempty edge into the target also proves '+' when
            // searching from the target itself.
            let state = self.verdicts.get(&y);
            if y == self.target || matches!(state, Some(Verdict::Yes | Verdict::Reverse)) {
                self.resolve(0, Verdict::Yes, &check);
                self.path.clear();
                return true;
            }
            match state {
                Some(Verdict::Active(i)) => frame.low = frame.low.min(*i),
                Some(_) => {}
                None => {
                    lo = lo.min(y.0);
                    hi = hi.max(y.0);
                    self.open(y);
                }
            }
        }
    }
}

#[cfg(test)]
mod csr_tests {
    use super::*;
    use crate::bgp::sorted_probe_tests::Triples;

    const P1: u64 = 1000;
    const P2: u64 = 1001;
    /// An ID in no triple (a constant written in the query that is not in the graph).
    const ABSENT: u64 = 9999;

    /// Independent Warshall oracle for every directed graph on three
    /// nodes, both directions, every source order and all four targets
    /// (including one term outside the graph).
    #[test]
    fn membership_matches_every_three_node_graph() {
        for bits in 0usize..512 {
            let mut triples = Vec::new();
            let mut reachable = [[false; 4]; 4];
            for (i, row) in reachable[..3].iter_mut().enumerate() {
                for (j, slot) in row[..3].iter_mut().enumerate() {
                    if bits & (1 << (3 * i + j)) != 0 {
                        *slot = true;
                        triples.push([i as u64 + 1, P1, j as u64 + 1]);
                    }
                }
            }
            for k in 0..3 {
                for i in 0..3 {
                    for j in 0..3 {
                        reachable[i][j] |= reachable[i][k] && reachable[k][j];
                    }
                }
            }
            let snap = Triples::new(&triples);
            for reverse in [false, true] {
                for zero in [false, true] {
                    for target in 0..4 {
                        for order in [[0,1,2], [0,2,1], [1,0,2], [1,2,0], [2,0,1], [2,1,0]] {
                            let id = |i: usize| TermId(i as u64 + 1);
                            let mut search = Membership::new(&snap, Links::compile(&link(P1), reverse).unwrap(), id(target), zero, None);
                            for from in order.into_iter().chain([3,2,0,1]) {
                                let expected = (zero && from == target)
                                    || if reverse { reachable[target][from] } else { reachable[from][target] };
                                assert_eq!(search.reaches(id(from), || {}), expected,
                                    "{bits:b} reverse={reverse} zero={zero} {order:?} {from}->{target}");
                            }
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn reverse_hit_does_not_certify_a_dead_descendant() {
        // While 5 explores 2, reverse search from 10 discovers 5. The
        // tree edge 5 -> 2 gives no proof in the opposite direction.
        let graph = Triples::new(&[[1,P1,10], [5,P1,2], [5,P1,10], [2,P1,3], [3,P1,2]]);
        let mut search = Membership::new(&graph, Links::compile(&link(P1), false).unwrap(), TermId(10), false, None);
        for (id, yes) in [(5,true), (2,false), (3,false), (1,true), (10,false)] {
            assert_eq!(search.reaches(TermId(id), || {}), yes, "{id}");
        }
    }

    use std::cell::Cell;

    fn metered<'a>(graph: &'a Triples, reverse: bool, target: u64, calls: &'a Cell<usize>) -> Membership<'a> {
        use crate::storage::{Probe, StorageError};
        struct Meter<'a>(Box<dyn Probe + 'a>, &'a Cell<usize>);
        impl Probe for Meter<'_> {
            fn count(&mut self, prefix: &[TermId]) -> Result<u64, StorageError> { self.0.count(prefix) }
            fn seek(&mut self, prefix: &[TermId], from: TermId) -> Result<Option<TermId>, StorageError> {
                self.1.set(self.1.get() + 1);
                self.0.seek(prefix, from)
            }
        }
        let mut search = Membership::new(graph, Links::compile(&link(P1), reverse).unwrap(), TermId(target), false, None);
        search.forward = Box::new(Meter(search.forward, calls));
        search.backward = Box::new(Meter(search.backward, calls));
        search
    }

    #[test]
    fn a_sink_interval_can_contain_a_direct_witness_or_end_before_an_indirect_one() {
        for direct in [false, true] {
            for via in [false, true] {
                let mut edges: Vec<_> = (100..1124).filter(|&id| direct || id != 900).map(|id| [5000,P1,id]).collect();
                edges.extend((1..65).map(|id| [id,P1,900]));
                if via { edges.push([1001,P1,900]); }
                for reverse in [false, true] {
                    if reverse { for edge in &mut edges { edge.swap(0, 2) } }
                    let graph = Triples::new(&edges);
                    let calls = Cell::new(0usize);
                    let mut search = metered(&graph, reverse, 900, &calls);
                    assert_eq!(search.reaches(TermId(5000), || {}), direct || via);
                    assert!(calls.get() <= 16, "{}", calls.get());
                }
            }
        }
    }

    #[test]
    fn dense_active_interval_skips_internal_edges_without_losing_an_exit() {
        for exit in [false, true] {
            let mut edges: Vec<_> = (100..132).flat_map(|x| (100..132).map(move |y| [x,P1,y])).collect();
            edges.extend((2000..2512).map(|s| [s,P1,5000]));
            if exit { edges.push([131,P1,5000]); }
            let graph = Triples::new(&edges);
            let calls = Cell::new(0usize);
            let mut search = metered(&graph, false, 5000, &calls);
            for x in 100..132 {
                assert_eq!(search.reaches(TermId(x), || {}), exit);
            }
            // One back edge, one tree edge and one end marker per vertex,
            // plus the reverse work. Neither side exhausts its adjacency.
            assert!(calls.get() <= 32 * 6, "{}", calls.get());
        }
    }

    #[test]
    fn shared_suffix_and_dead_cycle_are_not_walked_per_source() {
        const TARGET: u64 = 5000;
        for positive in [false, true] {
            let mut edges: Vec<_> = (100..148).map(|s| [s,P1,1]).collect();
            edges.extend((1..32).map(|s| [s,P1,s + 1]));
            edges.push([32,P1,if positive { TARGET } else { 1 }]);
            // A full reverse traversal must read 512 unrelated incoming
            // edges. Forward DFS per distinct source takes >= 48 * 33.
            edges.extend((2000..2512).map(|s| [s,P1,TARGET]));
            let graph = Triples::new(&edges);
            let calls = Cell::new(0usize);
            let mut search = metered(&graph, false, TARGET, &calls);
            for id in 100..148 { assert_eq!(search.reaches(TermId(id), || {}), positive) }
            // At most one edge and an end marker for each of the 80
            // forward vertices, plus at most as many reverse probes.
            let before = calls.get();
            assert!(before <= 320, "{before}");
            for id in (100..148).rev() { assert_eq!(search.reaches(TermId(id), || {}), positive) }
            assert_eq!(calls.get(), before);
        }
    }

    #[test]
    fn membership_matches_seek_bfs_on_larger_interlocking_components() {
        for seed in [13, 210, 0xdcea_2173] {
            let mut edges = graph(seed);
            edges.extend([[2, P1, u64::MAX], [u64::MAX, P1, 200]]);
            let snap = Triples::new(&edges);
            let c = ctx(&snap, false, CsrLimits::default());
            for reverse in [false, true] {
                for zero in [false, true] {
                    let p = if zero { P::Star(Box::new(link(P1))) } else { P::Plus(Box::new(link(P1))) };
                    for target in [1, 24, 200, u64::MAX] {
                        let mut search = Membership::new(&snap, Links::compile(&link(P1), reverse).unwrap(), TermId(target), zero, None);
                        for x in (1..=60).rev().chain([200, 210, u64::MAX, ABSENT, 1, 24]) {
                            let mut ends = c.terms();
                            c.step(&p, reverse, TermId(x), &mut ends);
                            assert_eq!(search.reaches(TermId(x), || {}), ends.values.contains(&TermId(target)),
                                "seed={seed} reverse={reverse} zero={zero} {x}->{target}");
                        }
                    }
                }
            }
        }
    }

    /// Random graph over nodes 1..=60 with two predicates: cycles, self-loops, nodes 200..=209 only as objects, and
    /// nodes that occur only under the other predicate.
    fn graph(seed: u64) -> Vec<[u64; 3]> {
        let mut rng = seed;
        let mut next = |m: u64| { rng ^= rng << 13; rng ^= rng >> 7; rng ^= rng << 17; rng % m };
        let mut t = Vec::new();
        for _ in 0..150 { t.push([1 + next(60), P1 + next(2), 1 + next(60)]) }
        for x in 1..=8 { t.push([x, P1, x]) } // self-loops
        for x in 10..20 { t.push([x, P1, x + 1]) }
        t.push([20, P1, 10]); // a ring
        for x in 200..210 { t.push([1 + next(60), P1, x]) } // sinks
        for x in 300..305 { t.push([x, P2, 1 + next(60)]) } // nodes only under P2
        t
    }

    #[test]
    fn indexed_frontier_matches_full_bfs_in_exact_arm_order() {
        let mut edges = graph(0x13ca_09e2);
        edges.extend([[u64::MAX, P1, 2], [2, P1, u64::MAX]]);
        // Dense interval, one late exit and a run of sinks.
        for i in 500..532 {
            edges.extend((500..532).map(|j| [i,P1,j]));
        }
        edges.extend((700..956).map(|i| [531,P1,i]));
        edges.push([903,P2,21]);
        let snap = Triples::new(&edges);
        let c = ctx(&snap, false, eager());
        let alt = || P::Alt(Box::new(link(P1)), Box::new(P::Rev(Box::new(link(P2)))));
        for p in [
            P::Plus(Box::new(link(P1))), P::Star(Box::new(link(P1))),
            P::Star(Box::new(alt())), P::Plus(Box::new(alt())),
            P::Opt(Box::new(alt())), P::Rev(Box::new(P::Plus(Box::new(alt())))),
        ] {
            for x in [1, 21, 60, 200, 301, 500, 516, 531, 702, 903, ABSENT, u64::MAX] {
                for reverse in [false, true] {
                    let term = Endpoint::Term(TermId(x));
                    let key = Endpoint::Column(0);
                    let (s, o) = if reverse { (key, term) } else { (term, key) };
                    let (_, walk) = frontier::Expansion::compile(s, &p, o).unwrap();
                    let mut reference = c.terms();
                    c.step(&p, reverse, TermId(x), &mut reference);
                    assert_eq!(c.frontier(&walk).values, reference.values, "{x} {reverse}");
                }
            }
        }
    }

    fn link(p: u64) -> P { P::Link(Some(TermId(p))) }
    fn paths() -> Vec<(&'static str, P)> {
        vec![
            ("p+", P::Plus(Box::new(link(P1)))),
            ("p*", P::Star(Box::new(link(P1)))),
            ("(^p)+", P::Plus(Box::new(P::Rev(Box::new(link(P1)))))),
            ("(^p)*", P::Star(Box::new(P::Rev(Box::new(link(P1)))))),
            ("^(p+)", P::Rev(Box::new(P::Plus(Box::new(link(P1)))))),
            ("q+", P::Plus(Box::new(link(P2)))),
            ("(^^q)*", P::Star(Box::new(P::Rev(Box::new(P::Rev(Box::new(link(P2)))))))),
        ]
    }

    /// Every answer shape of `path` (all pairs; each node and an absent ID as subject and as object), in order.
    fn answers(ctx: &Ctx<'_, Triples>, path: &P) -> Vec<Vec<(TermId, TermId)>> {
        let mut out = Vec::new();
        out.push(ctx.pairs(path, (None, None)).values);
        for x in (1..=60).chain(200..210).chain(300..305).chain([ABSENT]).map(TermId) {
            out.push(ctx.pairs(path, (Some(x), None)).values);
            out.push(ctx.pairs(path, (None, Some(x))).values.into_iter().map(|(z, y)| (y, z)).collect());
        }
        out
    }

    fn ctx(snap: &Triples, csr: bool, limits: CsrLimits) -> Ctx<'_, Triples> {
        let query = triplelight_sparql::Query::Ask {
            dataset: None,
            pattern: triplelight_sparql::GraphPattern::Bgp { patterns: Vec::new() },
            base_iri: None,
        };
        let opts = crate::Options { csr_paths: csr, range_pushdown: false, ..crate::Options::default() };
        let views = Box::leak(Box::new(crate::views::Views::new(None, snap, None, None, &[]).unwrap()));
        Ctx::for_query(snap, None, views, Vec::new(), &query, &opts, crate::udf::QueryExtensions::default(), limits)
    }

    /// Build at the first closure, so every bound-endpoint closure runs on the CSR.
    fn eager() -> CsrLimits { CsrLimits { seek_divisor: u64::MAX, ..CsrLimits::default() } }

    fn state(c: &Ctx<'_, Triples>, p: u64, rev: bool) -> &'static str { c.csr.borrow().state(CsrKey::new(TermId(p), rev, 0)) }
    fn built(c: &Ctx<'_, Triples>, p: u64, rev: bool) -> bool { state(c, p, rev) == "built" }

    #[test]
    fn witness_propagation_and_replay_match_every_three_node_graph() {
        for bits in 0..512 {
            let mut triples: Vec<_> = (0..9).filter(|&i| bits & (1 << i) != 0)
                .map(|i| [1 + i / 3, P1, 1 + i % 3]).collect();
            // Include all three nodes even if the tested predicate is empty.
            triples.extend([[1, P2, 2], [1, P2, 3]]);
            let snap = Triples::new(&triples);
            let c = ctx(&snap, false, eager());
            for reverse in [false, true] {
                for once in [false, true] {
                    let q = if reverse { P::Rev(Box::new(link(P1))) } else { link(P1) };
                    let p = if once { P::Opt(Box::new(q)) } else { P::Star(Box::new(q)) };
                    let walk = Walk::from_path(&p, false).unwrap();
                    let pairs = c.pairs(&p, (None, None));
                    for subset in 0..8 {
                        let keys: FastSet<_> = (1..=3).filter(|x| subset & (1 << (x - 1)) != 0).map(TermId).collect();
                        let expected: Vec<_> = pairs.values.iter().copied().filter(|(_, y)| keys.contains(y)).collect();
                        let proof = Witnesses::propagate(&walk, &snap, keys, 64, || {}).unwrap();
                        let mut got: Vec<(TermId, TermId)> = Vec::new();
                        proof.pairs(&snap, &walk, None, || {}, None, |x, witness| match witness {
                            Witness::Key(y) => got.push((x, y)),
                            Witness::Earlier(span) => for i in span { got.push((x, got[i].1)); },
                        }).unwrap();
                        assert_eq!(got, expected, "bits={bits} reverse={reverse} once={once} keys={subset}");
                    }
                }
            }
        }
    }

    #[test]
    fn csr_closures_match_seeks_in_order() {
        for seed in [0x2545_f491_4f6c_dd1du64, 0x9e37_79b9_7f4a_7c15, 0xdead_beef_cafe_f00d, 7] {
            let snap = Triples::new(&graph(seed));
            for (name, path) in paths() {
                let off = ctx(&snap, false, CsrLimits::default());
                // Eager limits, then the default ones (seeks first, the CSR once they add up).
                for limits in [eager(), CsrLimits::default()] {
                    let on = ctx(&snap, true, limits);
                    assert_eq!(answers(&on, &path), answers(&off, &path), "{name} seed {seed:#x}");
                }
            }
            let on = ctx(&snap, true, eager());
            answers(&on, &paths()[0].1);
            assert!(built(&on, P1, false) && built(&on, P1, true), "both directions of p+ ran on the CSR");
            let off = ctx(&snap, false, eager());
            answers(&off, &paths()[0].1);
            assert!(state(&off, P1, false) == "none" && state(&off, P1, true) == "none", "off never builds");
        }
    }

    #[test]
    fn csr_falls_back_to_seeks_over_the_caps() {
        let snap = Triples::new(&graph(3));
        let edges = snap.count(Perm::Pso, &[TermId(P1)]).unwrap();
        let small_cap = CsrLimits { max_edges: edges - 1, ..eager() };
        let small_budget = CsrLimits { budget_bytes: 16 * edges - 1, ..eager() };
        for limits in [small_cap, small_budget] {
            for (name, path) in paths() {
                let on = ctx(&snap, true, limits);
                let off = ctx(&snap, false, CsrLimits::default());
                assert_eq!(answers(&on, &path), answers(&off, &path), "{name}");
            }
            let on = ctx(&snap, true, limits);
            answers(&on, &paths()[0].1);
            assert_eq!(state(&on, P1, false), "off", "over the cap: seeks");
            assert!(!built(&on, P1, true));
        }
        // At the cap it builds.
        let on = ctx(&snap, true, CsrLimits { max_edges: edges, ..eager() });
        answers(&on, &paths()[0].1);
        assert!(built(&on, P1, false));
    }

    #[test]
    fn transpose_and_starts() {
        // 1 -> {3, 5}, 2 -> {3}, 5 -> {1}: backward, 3 first appears (as the object of 1) before 5, and 1 last.
        let snap = Triples::new(&[[1, P1, 5], [1, P1, 3], [2, P1, 3], [5, P1, 1]]);
        let c = ctx(&snap, true, eager());
        let f = c.build_csr(TermId(P1));
        let ids = |v: Vec<TermId>| v.into_iter().map(|t| t.0).collect::<Vec<_>>();
        assert_eq!(ids(f.plus_starts(false)), [1, 2, 5]);
        assert_eq!(ids(f.transpose().plus_starts(true)), [3, 5, 1]);
        let r = f.transpose();
        let back = |x: u64| r.nbrs(r.dense(TermId(x)).unwrap()).iter().map(|&d| r.nodes[d as usize].0).collect::<Vec<_>>();
        assert_eq!(back(3), [1, 2]);
        assert_eq!(back(1), [5]);
        assert!(back(2).is_empty());
    }
}
