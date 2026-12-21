//! Variable elimination for a fixed-predicate relation. Once one variable is
//! bound, the connected components left after removing it are independent.
//! Add weights over the values of a variable and multiply them over components.
//! Edges back to *any* ancestor remain equality tests, including in a cycle.
use crate::{
    Interrupt, MemoryBudget, Reservation, UNBOUND,
    model::{Perm, TermId},
    opt::stats::{Degree, Stats},
    pattern::Slot,
    plan_trace::Trace,
    storage::{PrefixProfile, Probe, Snapshot},
    storage_failure,
};

// A bit refers to a query slot, including hidden blank-node witnesses. Limit
// recursion and planner work before entering this module.
pub(super) const MAX_SLOTS: usize = u64::BITS as usize;

fn bits(mut set: u64) -> impl Iterator<Item = usize> {
    std::iter::from_fn(move || {
        if set == 0 {
            return None;
        }
        let next = set.trailing_zeros() as usize;
        set &= set - 1;
        Some(next)
    })
}

fn mask(slot: Slot) -> u64 {
    match slot {
        Slot::Var(v) => 1 << v,
        Slot::Const(_) => 0,
    }
}

struct Atom {
    vars: u64,
    subject: Slot,
    predicate: Option<TermId>,
    object: Slot,
}

pub(super) struct Relation {
    vars: u64,
    atoms: Vec<Atom>,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Position {
    Enumerate,
    Bound,
    Descendant,
}

impl Relation {
    pub(super) fn new(patterns: impl Iterator<Item = [Slot; 3]>) -> Option<Self> {
        let mut vars = 0;
        let mut atoms = Vec::new();
        for [subject, predicate, object] in patterns {
            let Slot::Const(predicate) = predicate else {
                return None;
            };
            let endpoints = mask(subject) | mask(object);
            if endpoints == 0 || subject == object {
                return None;
            }
            atoms.push(Atom {
                vars: endpoints,
                subject,
                predicate,
                object,
            });
            vars |= endpoints;
        }
        (vars != 0).then_some(Self { vars, atoms })
    }

    pub(super) fn variables(&self) -> u64 {
        self.vars
    }

    /// A star has one common variable and only private witnesses. Feed the
    /// directory entry used for each outer prefix to the cost model, with
    /// a flag for edges whose witnesses can multiply the root multiplicity.
    pub(super) fn star_profiles(
        &self,
        root: usize,
        graph: &(impl Snapshot + ?Sized),
        mut visit: impl FnMut(bool, Option<PrefixProfile>),
    ) -> Option<()> {
        let mut used = 0;
        for a in &self.atoms {
            let witness = a.vars & !(1 << root);
            if witness == a.vars || witness & used != 0 {
                return None;
            }
            used |= witness;
            let p = a.predicate?;
            let subject = a.subject == Slot::Var(root);
            let other = if subject { a.object } else { a.subject };
            let profile = match other {
                Slot::Const(None) => return None,
                Slot::Const(Some(c)) if subject => graph.prefix_profile(Perm::Pos, &[p, c]),
                Slot::Const(Some(c)) => graph.prefix_profile(Perm::Spo, &[c, p]),
                Slot::Var(_) if subject => graph.prefix_profile(Perm::Pso, &[p]),
                Slot::Var(_) => graph.prefix_profile(Perm::Pos, &[p]),
            };
            visit(witness != 0, profile);
        }
        Some(())
    }

    /// Once star eligibility is known, a directional count of distinct
    /// subjects or objects can refine a predicate-only root estimate.
    /// Do not mix that population with a fixed neighbor's restricted roots.
    pub(super) fn root_degrees(&self, root: usize, stats: &Stats) -> Option<Vec<Degree>> {
        if self.atoms.iter().any(|a| a.vars.count_ones() != 2) {
            return None;
        }
        self.atoms
            .iter()
            .map(|a| stats.predicate_degree(a.predicate?, a.object == Slot::Var(root)))
            .collect()
    }

    /// Pick a cut vertex with many incident constraints. Always prefer
    /// variables adjacent to the already bound prefix inside a component.
    pub(super) fn root(&self, region: u64) -> usize {
        bits(region)
            .max_by_key(|&slot| {
                let incident = self.atoms.iter().filter(|a| a.vars & (1 << slot) != 0);
                let mut edges = 0;
                let mut bound = 0;
                for a in incident {
                    edges += 1;
                    bound += usize::from(a.vars & !region != 0);
                }
                (bound, edges)
            })
            .expect("nonempty component")
    }

    fn component(&self, seed: usize, allowed: u64) -> u64 {
        let mut reached = 1u64 << seed;
        loop {
            let before = reached;
            for a in &self.atoms {
                if a.vars & reached != 0 {
                    reached |= a.vars & allowed;
                }
            }
            if reached == before {
                return reached;
            }
        }
    }

    pub(super) fn connected(&self) -> bool {
        self.component(self.vars.trailing_zeros() as usize, self.vars) == self.vars
    }

    /// Exactly two disjoint connected components, with one specified root
    /// in each. A third disconnected witness would also multiply the bag.
    pub(super) fn independent(&self, [first, second]: [usize; 2]) -> bool {
        if first >= MAX_SLOTS
            || second >= MAX_SLOTS
            || self.vars & (1 << first) == 0
            || self.vars & (1 << second) == 0
        {
            return false;
        }
        let left = self.component(first, self.vars);
        left & (1 << second) == 0 && left | self.component(second, self.vars) == self.vars
    }

    pub(super) fn roots(&self) -> Option<[usize; 2]> {
        let left = self.component(self.vars.trailing_zeros() as usize, self.vars);
        let right = self.vars ^ left;
        if right == 0 {
            return None;
        }
        let roots = [self.root(left), self.root(right)];
        self.independent(roots).then_some(roots)
    }

    pub(super) fn enumerate<'a>(
        &self,
        graph: &'a (impl Snapshot + ?Sized),
        root: usize,
        budget: Option<&'a MemoryBudget>,
    ) -> Program<'a> {
        let region = self.component(root, self.vars);
        self.build(graph, root, region, Position::Enumerate, budget)
    }

    /// An OPTIONAL arm is already connected and receives the shared
    /// variable from its left input. The compiled program tests just
    /// that binding, never a later key.
    pub(super) fn bound<'a>(
        &self,
        graph: &'a (impl Snapshot + ?Sized),
        root: usize,
        budget: Option<&'a MemoryBudget>,
    ) -> Program<'a> {
        self.build(graph, root, self.vars, Position::Bound, budget)
    }

    fn build<'a>(
        &self,
        graph: &'a (impl Snapshot + ?Sized),
        slot: usize,
        region: u64,
        position: Position,
        budget: Option<&'a MemoryBudget>,
    ) -> Program<'a> {
        let remaining = region ^ (1 << slot);
        let mut lanes = Vec::new();
        let mut seed = None;
        // A supplied root with one private edge already has to issue
        // a degree count. That count subsumes its own membership test.
        // Keep the sparse seed for longer unguarded arms, where it can
        // reject an expensive branch before enumerating descendants.
        let seed_root = match position {
            Position::Enumerate => true,
            Position::Bound => self.atoms.len() > 1,
            Position::Descendant => false,
        };
        let needs_seed = seed_root && !self.atoms.iter().any(|a| a.vars == (1 << slot));
        for atom in self.atoms.iter().filter(|a| a.vars & (1 << slot) != 0) {
            let Some(p) = atom.predicate else {
                return Program::empty(slot);
            };
            let subject = atom.subject == Slot::Var(slot);
            let other = if subject { atom.object } else { atom.subject };
            let (perm, key, source) = match other {
                Slot::Const(None) => return Program::empty(slot),
                Slot::Const(Some(c)) if subject => (Perm::Pos, [p, c], None),
                Slot::Const(Some(c)) => (Perm::Spo, [c, p], None),
                Slot::Var(v) if remaining & (1 << v) != 0 => {
                    // With no constant or bound neighbor, enumerate distinct
                    // values of this variable on the sparsest incident edge.
                    if needs_seed {
                        let perm = if subject { Perm::Pso } else { Perm::Pos };
                        let n = graph
                            .count(perm, &[p])
                            .unwrap_or_else(|e| storage_failure(e));
                        if seed.is_none_or(|(best, _, _)| n < best) {
                            seed = Some((n, perm, p));
                        }
                    }
                    continue;
                }
                Slot::Var(v) => (
                    if subject { Perm::Pos } else { Perm::Pso },
                    [p, UNBOUND],
                    Some(v),
                ),
            };
            lanes.push(Lane {
                perm,
                key,
                source,
                probe: graph.probe(perm),
            });
        }

        let prefix_len = if needs_seed {
            let (_, perm, p) = seed.expect("a free root has an incident edge");
            lanes.push(Lane {
                perm,
                key: [p, UNBOUND],
                source: None,
                probe: graph.probe(perm),
            });
            1
        } else {
            2
        };
        let mut children = Vec::new();
        let mut free = remaining;
        while free != 0 {
            let part = self.component(free.trailing_zeros() as usize, free);
            children.push(self.build(graph, self.root(part), part, Position::Descendant, budget));
            free ^= part;
        }

        // Only the product below the current binding can be reused. Even
        // with a single incoming edge, a deeper edge to an ancestor makes
        // this product depend on more than the current key.
        let independent = !self
            .atoms
            .iter()
            .any(|a| a.vars & remaining != 0 && a.vars & !region != 0);
        let memo = if position == Position::Descendant && !children.is_empty() && independent {
            Memo::new(budget)
        } else {
            None
        };
        Program {
            slot,
            lanes,
            prefix_len,
            children,
            memo,
        }
    }
}

struct Lane<'a> {
    perm: Perm,
    key: [TermId; 2],
    source: Option<usize>,
    probe: Box<dyn Probe + 'a>,
}

/// A bounded table of partial factors. Eviction can only cause a fresh
/// exact computation. Each slot compares the entire dictionary ID.
struct Memo<'a> {
    entries: Vec<(TermId, u128)>,
    _charge: Option<Reservation<'a>>,
}

impl<'a> Memo<'a> {
    fn new(budget: Option<&'a MemoryBudget>) -> Option<Self> {
        const ENTRIES: usize = 256;
        let bytes = (ENTRIES * size_of::<(TermId, u128)>()) as u64;
        let charge = budget.map(|b| b.try_charge(bytes)).transpose().ok()?;
        let mut entries = Vec::new();
        entries.try_reserve_exact(ENTRIES).ok()?;
        if entries.capacity() != ENTRIES {
            return None;
        }
        entries.resize(ENTRIES, (UNBOUND, 0));
        Some(Self {
            entries,
            _charge: charge,
        })
    }

    fn entry(&mut self, id: TermId) -> &mut (TermId, u128) {
        let index = (id.0 as usize) % self.entries.len();
        &mut self.entries[index]
    }
}

/// Arithmetic is in the natural numbers truncated at u128::MAX. The final
/// consumers require u64 or i64, so no overlarge surviving value can be
/// mistaken for an exact result. Zero still annihilates every partial product.
pub(super) struct Program<'a> {
    slot: usize,
    lanes: Vec<Lane<'a>>,
    prefix_len: usize,
    children: Vec<Program<'a>>,
    memo: Option<Memo<'a>>,
}

pub(super) struct Evaluation<'a> {
    interrupt: Option<&'a Interrupt>,
    binding: [TermId; MAX_SLOTS],
    candidates: u64,
    seeks: u64,
    counts: u64,
    hits: u64,
    tail_intersections: u64,
    tail_keys: u64,
    cursor_fallbacks: u64,
}

impl<'a> Evaluation<'a> {
    pub(super) fn new(interrupt: Option<&'a Interrupt>) -> Self {
        Self {
            interrupt,
            binding: [UNBOUND; MAX_SLOTS],
            candidates: 0,
            seeks: 0,
            counts: 0,
            hits: 0,
            tail_intersections: 0,
            tail_keys: 0,
            cursor_fallbacks: 0,
        }
    }

    pub(super) fn report(&self, trace: &mut Trace) {
        trace.note("candidate_keys", self.candidates);
        trace.note("factor_seeks", self.seeks);
        trace.note("degree_probes", self.counts);
        trace.note("factor_cache_hits", self.hits);
        trace.note("tail_intersections", self.tail_intersections);
        trace.note("tail_keys", self.tail_keys);
        trace.note("cursor_fallbacks", self.cursor_fallbacks);
    }

    pub(super) fn poll(&self) {
        if let Some(i) = self.interrupt {
            i.check();
        }
    }
}

impl Program<'_> {
    fn empty(slot: usize) -> Self {
        Self {
            slot,
            lanes: Vec::new(),
            prefix_len: 0,
            children: Vec::new(),
            memo: None,
        }
    }
}

impl Evaluation<'_> {
    fn bind(&self, node: &mut Program<'_>) {
        for lane in &mut node.lanes {
            if let Some(slot) = lane.source {
                lane.key[1] = self.binding[slot];
            }
        }
    }

    fn seek(&mut self, lane: &mut Lane<'_>, prefix_len: usize, lower: TermId) -> Option<TermId> {
        if self.seeks.is_multiple_of(1024) {
            self.poll();
        }
        self.seeks += 1;
        let found = lane
            .probe
            .seek(&lane.key[..prefix_len], lower)
            .unwrap_or_else(|e| storage_failure(e))?;
        if found < lower {
            storage_failure(std::io::Error::other("non-monotone factor seek"));
        }
        Some(found)
    }

    /// Each next key is a common value of all incident bound prefixes.
    /// Restart from the first lane when a seek raises the common lower bound.
    fn next(&mut self, node: &mut Program<'_>, mut lower: TermId) -> Option<TermId> {
        if node.lanes.is_empty() {
            return None;
        }
        let mut used = 0;
        while used < node.lanes.len() {
            let found = self.seek(&mut node.lanes[used], node.prefix_len, lower)?;
            if found > lower && used != 0 {
                used = 0;
            } else {
                used += 1;
            }
            lower = found;
        }
        Some(lower)
    }

    fn sum(&mut self, node: &mut Program<'_>) -> u128 {
        if node.children.is_empty() && node.lanes.len() == 1 {
            self.bind(node);
            let lane = &mut node.lanes[0];
            if self.counts.is_multiple_of(1024) {
                self.poll();
            }
            self.counts += 1;
            return u128::from(
                lane.probe
                    .count(&lane.key)
                    .unwrap_or_else(|e| storage_failure(e)),
            );
        }
        let mut sum = 0u128;
        self.visit(node, &mut |_, _, n| {
            sum = sum.saturating_add(n);
            Some(())
        })
        .expect("scalar accumulation cannot refuse");
        sum
    }

    fn weight(&mut self, node: &mut Program<'_>, key: TermId) -> u128 {
        self.binding[node.slot] = key;
        if let Some(memo) = &mut node.memo {
            let (stored, weight) = *memo.entry(key);
            if stored == key {
                self.hits += 1;
                return weight;
            }
        }
        let mut weight = 1u128;
        for child in &mut node.children {
            weight = weight.saturating_mul(self.sum(child));
            if weight == 0 {
                break;
            }
        }
        if let Some(memo) = &mut node.memo {
            *memo.entry(key) = (key, weight);
        }
        weight
    }

    /// An independent OPTIONAL arm is evaluated at the mandatory key. A
    /// missing key has zero witnesses, handled by the left join consumer.
    pub(super) fn at(&mut self, node: &mut Program<'_>, key: TermId) -> u128 {
        if node.prefix_len == 0 {
            return 0;
        }
        // Testing a supplied ID is a membership query. Do not chase a
        // later common ID after a miss. With one unguarded private
        // edge its degree proves absence without an extra seed probe.
        for lane in &mut node.lanes {
            if self.seek(lane, node.prefix_len, key) != Some(key) {
                return 0;
            }
        }
        self.weight(node, key)
    }

    /// Only the outermost static predicates are submitted as a single
    /// intersection. The reader can refuse before the first key. The
    /// callback feeds the same product evaluator as the cursor path, and
    /// stores speculative entries only until the whole read has succeeded.
    pub(super) fn roots(
        &mut self,
        graph: &(impl Snapshot + ?Sized),
        node: &mut Program<'_>,
        emit: &mut dyn FnMut(&mut Self, TermId, u128) -> Option<()>,
    ) -> Option<()> {
        if node.prefix_len == 2
            && node.lanes.len() <= 8
            && node.lanes.iter().all(|lane| lane.source.is_none())
        {
            let lists: Vec<_> = node
                .lanes
                .iter()
                .map(|lane| (lane.perm, lane.key))
                .collect();
            let interrupt = self.interrupt;
            let check = || {
                if let Some(i) = interrupt {
                    i.check()
                }
            };
            let mut accepted = Some(());
            let mut delivered = 0u64;
            let mut previous = UNBOUND;
            let mut visit = |key| {
                if key <= previous {
                    storage_failure(std::io::Error::other("non-monotone tail intersection"));
                }
                previous = key;
                if delivered.is_multiple_of(1024) {
                    check();
                }
                delivered += 1;
                if accepted.is_some() {
                    accepted = self.extend(node, key, emit);
                }
            };
            match crate::bgp::planned_intersection(graph, &lists, &[], &check, Some(&mut visit))
                .unwrap_or_else(|e| storage_failure(e))
            {
                Some(n) if n == delivered => {
                    self.tail_intersections += 1;
                    self.tail_keys += n;
                    return accepted;
                }
                None if delivered == 0 => self.cursor_fallbacks += 1,
                _ => storage_failure(std::io::Error::other("inconsistent tail intersection")),
            }
        }
        self.visit(node, emit)
    }

    fn extend(
        &mut self,
        node: &mut Program<'_>,
        key: TermId,
        emit: &mut dyn FnMut(&mut Self, TermId, u128) -> Option<()>,
    ) -> Option<()> {
        self.candidates += 1;
        let weight = self.weight(node, key);
        if weight != 0 {
            emit(self, key, weight)?;
        }
        Some(())
    }

    fn visit(
        &mut self,
        node: &mut Program<'_>,
        emit: &mut dyn FnMut(&mut Self, TermId, u128) -> Option<()>,
    ) -> Option<()> {
        self.bind(node);
        let mut lower = TermId(1);
        while let Some(key) = self.next(node, lower) {
            self.extend(node, key, emit)?;
            let Some(n) = key.0.checked_add(1) else { break };
            lower = TermId(n);
        }
        Some(())
    }
}
