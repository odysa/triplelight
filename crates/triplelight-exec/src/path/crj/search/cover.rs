//! Explicit-demand controls. Hopcroft–Karp supplies a maximum matching
//! and the final alternating reachability labels give a König cover.
//! The graph contains roles, not RDF edges. A single bit per distinct
//! pair survives planning. Traversals start only after the graph dies.
use super::super::Verdict;
use super::{END, Meter, Mode, Pair, Proof, Record, Searches, Space, Table, TermId};

struct Left {
    key: TermId,
    first: u32,
    last: u32,
    next: u32,
    matched: u32, // demand ordinal
    layer: u32,
}

impl Record for Left {
    type Key = TermId;
    fn key(&self) -> TermId { self.key }
}

struct Right {
    key: TermId,
    mate: u32, // left role
}

impl Record for Right {
    type Key = TermId;
    fn key(&self) -> TermId { self.key }
}

#[derive(Clone, Copy)]
struct Demand {
    left: u32,
    right: u32,
    next: u32,
}

struct Graph {
    left: Table<Left>,
    right: Table<Right>,
    edges: Vec<Demand>,
    // A BFS queue and a stack of pending augmenting path edges never
    // coexist. Neither can contain more than one entry per left role.
    work: Vec<u32>,
    probes: u64,
    passes: u64,
}

impl Graph {
    fn build(table: &Table<Verdict>, transpose: bool, space: &mut Space<'_>) -> Option<Self> {
        // END must exceed every attainable finite BFS distance.
        if table.len() >= END as usize { return None }
        let mut graph = Self {
            left: Table::new(), right: Table::new(), edges: Vec::new(),
            work: Vec::new(), probes: 0, passes: 0,
        };
        space.grow(&mut graph.edges, table.len())?;
        for i in 0..table.len() as u32 {
            if i.is_multiple_of(4096) { space.check() }
            let (s, t) = table.demand(i);
            let (x, y) = if transpose { (t, s) } else { (s, t) };
            let (left, _) = graph.left.intern(Left {
                key: x, first: END, last: END, next: END, matched: END, layer: END,
            }, space)?;
            let (right, _) = graph.right.intern(Right { key: y, mate: END }, space)?;
            graph.edges.push(Demand { left, right, next: END });
            // Count all distinct roles, but keep free identities and
            // absent predicates out of the matching and cover.
            if table.answer(i).is_some() { continue }
            let row = graph.left.edit(left);
            if row.last == END { row.first = i } else { graph.edges[row.last as usize].next = i }
            row.last = i;
        }
        space.grow(&mut graph.work, graph.left.len())?;
        Some(graph)
    }

    fn inspect(&mut self, edge: u32, space: &Space<'_>) -> Demand {
        self.probes += 1;
        if self.probes.is_multiple_of(4096) { space.check() }
        self.edges[edge as usize]
    }

    /// Number of left-to-right hops on a shortest augmenting path.
    /// The last unsuccessful BFS preserves the full reachable set.
    fn layers(&mut self, space: &Space<'_>) -> u32 {
        self.passes += 1;
        self.work.clear();
        for i in 0..self.left.len() as u32 {
            if i.is_multiple_of(4096) { space.check() }
            let row = self.left.edit(i);
            row.next = row.first;
            row.layer = END;
            if row.matched == END {
                row.layer = 0;
                self.work.push(i);
            }
        }
        let mut shortest = END;
        let mut cursor = 0;
        while cursor < self.work.len() {
            if cursor.is_multiple_of(4096) { space.check() }
            let row = self.left.get(self.work[cursor]);
            cursor += 1;
            if row.layer >= shortest { break }
            let depth = row.layer + 1;
            let mut edge = row.first;
            while edge != END {
                let demand = self.inspect(edge, space);
                let mate = self.right.get(demand.right).mate;
                if mate == END {
                    shortest = depth;
                } else if self.left.get(mate).layer == END {
                    self.left.edit(mate).layer = depth;
                    self.work.push(mate);
                }
                edge = demand.next;
            }
        }
        shortest
    }

    /// Iterative layered search. Retire both failed rows and rows
    /// along an augmentation until the next BFS. Each adjacency cursor
    /// moves monotonically even if several roots can reach that row.
    fn augment(&mut self, mut row: u32, shortest: u32, space: &Space<'_>) -> bool {
        self.work.clear();
        loop {
            let current = self.left.get(row);
            let edge = current.next;
            if edge == END {
                self.left.edit(row).layer = END;
                let Some(prev) = self.work.pop() else { return false };
                row = self.edges[prev as usize].left;
                if self.work.len().is_multiple_of(4096) { space.check() }
                continue
            }
            let depth = current.layer + 1;
            let demand = self.inspect(edge, space);
            self.left.edit(row).next = demand.next;
            let mate = self.right.get(demand.right).mate;
            if mate == END && depth == shortest {
                self.work.push(edge);
                while let Some(i) = self.work.pop() {
                    if self.work.len().is_multiple_of(4096) { space.check() }
                    let d = self.edges[i as usize];
                    let row = self.left.edit(d.left);
                    row.matched = i;
                    row.layer = END;
                    self.right.edit(d.right).mate = d.left;
                }
                return true
            }
            if mate != END && depth < shortest && self.left.get(mate).layer == depth {
                self.work.push(edge);
                row = mate;
            }
        }
    }

    fn solve(&mut self, space: &Space<'_>) -> Option<usize> {
        let mut size = 0;
        loop {
            let shortest = self.layers(space);
            if shortest == END { return Some(size) }
            let before = size;
            for i in 0..self.left.len() as u32 {
                if i.is_multiple_of(4096) { space.check() }
                if self.left.get(i).layer == 0 && self.augment(i, shortest, space) { size += 1 }
            }
            if size == before { return None }
        }
    }

    /// Every demand with a reachable left endpoint leads to a
    /// reachable right endpoint. Select the left role on all other
    /// demands, including ties where both roles are in the cover.
    fn mark(&self, i: u32, mode: Mode) -> bool {
        let left = self.left.get(self.edges[i as usize].left);
        match mode {
            Mode::Cover { reverse } => (left.layer != END) ^ reverse,
            Mode::Matched => left.matched == i,
            _ => unreachable!(),
        }
    }

    fn plan(table: &Table<Verdict>, mode: Mode, meter: &mut Meter, space: &mut Space<'_>) -> Option<Vec<u64>> {
        let started = meter.begin();
        let mut flags = Vec::new();
        let words = table.len().div_ceil(64);
        space.grow(&mut flags, words)?;
        flags.resize(words, 0);
        let transpose = matches!(mode, Mode::Cover { reverse: true });
        space.scratch(|scratch| {
            let mut graph = Self::build(table, transpose, scratch)?;
            let size = graph.solve(scratch)?;
            for i in 0..table.len() {
                if i.is_multiple_of(4096) { scratch.check() }
                if graph.mark(i as u32, mode) { flags[i / 64] |= 1 << (i % 64) }
            }
            let mut roles = [graph.left.len(), graph.right.len()];
            if transpose { roles.swap(0, 1) }
            meter.matching(roles, size, graph.probes, graph.passes, started);
            Some(())
        })?;
        Some(flags)
    }
}

impl Searches<'_> {
    /// Open only the assigned cursor. Even a free proof from an
    /// unassigned endpoint would change this one-sided control.
    pub(in crate::path::crj) fn covered(&mut self, pair: Pair, reverse: bool, meter: &mut Meter, space: &mut Space<'_>) -> Option<Proof> {
        let p = self.p?;
        let (side, root, goal, yes) = if reverse {
            (&mut self.reverse, pair.1, pair.0, Proof::Reverse)
        } else {
            (&mut self.forward, pair.0, pair.1, Proof::Forward)
        };
        let id = side.open(root, false, space)?;
        if side.has(id, goal) { return Some(yes) }
        while !side.exhausted(id) {
            meter.round(space);
            if side.step(id, p, pair, reverse, meter, space)? == Some(goal) { return Some(yes) }
        }
        Some(Proof::Exhaust)
    }

    pub(super) fn schedule_matching(
        &mut self, table: &mut Table<Verdict>, mode: Mode, meter: &mut Meter, space: &mut Space<'_>,
    ) -> Option<()> {
        for i in 0..table.len() as u32 {
            if i.is_multiple_of(4096) { space.check() }
            let pair = table.demand(i);
            if let Some(proof) = self.trivial(pair, meter) {
                meter.decide(pair, proof, space)?;
                table.commit(i, proof.yes());
            }
        }
        let flags = Graph::plan(table, mode, meter, space)?;
        let matched = mode == Mode::Matched;
        for pass in 0..=usize::from(matched) {
            for i in 0..table.len() {
                if i.is_multiple_of(4096) { space.check() }
                if table.answer(i as u32).is_some() { continue }
                let flag = flags[i / 64] & (1 << (i % 64)) != 0;
                let pair = table.demand(i as u32);
                let proof = if matched {
                    // Stable partition. Paired rounds and meeting
                    // certificates are identical to the ordinary arm.
                    if pass == 0 && !flag { continue }
                    self.resolve(pair, Mode::Meeting, None, None, meter, space)?
                } else {
                    self.covered(pair, flag, meter, space)?
                };
                meter.decide(pair, proof, space)?;
                table.commit(i as u32, proof.yes());
            }
        }
        Some(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn demand(table: &mut Table<Verdict>, x: u64, y: u64, space: &mut Space<'_>) {
        let pair = (TermId(x + 1), TermId(y + 1));
        assert!(table.intern(Verdict { pair, yes: None }, space).unwrap().1);
    }

    #[test]
    fn exhaustive_bipartite_demands_agree_with_enumerated_extreme_minimum_covers() {
        for mask in 0..512 {
            let mut space = Space::new(None, 0, None).unwrap();
            let mut rows = Table::new();
            for k in [0, 2, 3, 1, 7, 8, 6, 4, 5] {
                if mask & (1 << k) != 0 { demand(&mut rows, k / 3, k % 3, &mut space) }
            }
            let pairs = (0..rows.len() as u32).map(|i| {
                let (TermId(a), TermId(b)) = rows.demand(i);
                (1u32 << (a - 1), 1u32 << (b + 2))
            });
            for reverse in [false, true] {
                let other = if reverse { 7 } else { 56 };
                let best = (0..64u32)
                    .filter(|&roles| pairs.clone().all(|(a, b)| roles & (a | b) != 0))
                    .min_by_key(|&roles| (roles.count_ones(), (roles & other).count_ones())).unwrap();
                let mut graph = Graph::build(&rows, reverse, &mut space).unwrap();
                let size = graph.solve(&space).unwrap();
                assert_eq!(size, best.count_ones() as usize);
                let mut matching = 0;
                let mut covered = 0;
                for (i, (a, b)) in pairs.clone().enumerate() {
                    if graph.mark(i as u32, Mode::Matched) {
                        assert_eq!(matching & (a | b), 0);
                        matching |= a | b;
                    }
                    let backward = graph.mark(i as u32, Mode::Cover { reverse });
                    assert_eq!(backward, (best & a == 0) || (reverse && best & b != 0));
                    covered |= if backward { b } else { a };
                }
                assert_eq!(covered, best);
                assert_eq!(matching.count_ones() as usize, 2 * size);
            }
        }
    }

    #[test]
    fn a_long_alternating_path_uses_charged_iterative_search() {
        let n = 8192;
        let mut space = Space::new(None, 0, None).unwrap();
        let mut rows = Table::new();
        for i in 0..n - 1 {
            demand(&mut rows, i, i, &mut space);
            demand(&mut rows, i, i + 1, &mut space);
        }
        demand(&mut rows, n - 1, 0, &mut space);
        let mut graph = Graph::build(&rows, false, &mut space).unwrap();
        assert_eq!(graph.solve(&space), Some(n as usize));
        assert_eq!(graph.passes, 3);
        for i in 0..rows.len() as u32 {
            assert_eq!(graph.mark(i, Mode::Matched), i % 2 == 1 || i as usize == rows.len() - 1);
        }
    }
}
