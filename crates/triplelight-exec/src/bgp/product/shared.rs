//! Necessary supports for each binding of the current active graph.
//! A successful lookup never establishes a join. A missing successor can
//! rule one out, even when the projected variable is part of a cycle.
use super::{Bgp, MAX_PATTERNS, Slot, Snapshot, TermId, Trace, UNBOUND};

mod mandatory;

#[cfg(test)]
mod capture;

const SEEK_LIMIT: usize = 32;
const ROW_LIMIT: usize = 32;
type Pattern = [Slot; 3];
type Mask = u16;

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Reuse {
    Exact,
    Minimal,
}

/// Each endpoint variable maps to the patterns where it occurs. The fixed
/// predicate restriction leaves at most two endpoint variables per atom.
struct Uses {
    entries: [(usize, Mask); 2 * MAX_PATTERNS],
    len: usize,
}

impl Uses {
    fn compile(pats: &[Pattern]) -> Option<Self> {
        if !(2..=MAX_PATTERNS).contains(&pats.len()) {
            return None;
        }
        let mut uses = Self {
            entries: [(0, 0); 2 * MAX_PATTERNS],
            len: 0,
        };
        for (i, p) in pats.iter().enumerate() {
            if !matches!(p[1], Slot::Const(Some(_)))
                || p[0] == p[2]
                || p.contains(&Slot::Const(None))
            {
                return None;
            }
            for endpoint in [p[0], p[2]] {
                let Slot::Var(v) = endpoint else { continue };
                if let Some((_, bits)) = uses.entries[..uses.len]
                    .iter_mut()
                    .find(|(slot, _)| *slot == v)
                {
                    *bits |= 1 << i;
                } else {
                    uses.entries[uses.len] = (v, 1 << i);
                    uses.len += 1;
                }
            }
        }
        Some(uses)
    }

    fn disconnected(pats: &[Pattern]) -> Option<Self> {
        if pats.len() < 3 {
            return None;
        }
        let uses = Self::compile(pats)?;
        let mut active: Mask = 1;
        loop {
            let previous = active;
            for &(_, bits) in &uses.entries[..uses.len] {
                if bits & active != 0 {
                    active |= bits;
                }
            }
            if active == previous {
                break;
            }
        }
        (active.count_ones() as usize != pats.len()).then_some(uses)
    }

    /// A less constrained seed is mandatory too. Its eventual emptiness
    /// certificate covers every stricter seed. Equal projections choose
    /// their earliest representative to avoid circular justification.
    fn covered(&self, policy: Reuse, rows: &[TermId], index: usize, row: &[TermId]) -> bool {
        let candidates = match policy {
            Reuse::Exact => &rows[..index * row.len()],
            Reuse::Minimal => rows,
        };
        'candidate: for (j, other) in candidates.chunks_exact(row.len()).enumerate() {
            if j == index {
                continue;
            }
            let mut strict = false;
            for &(v, _) in &self.entries[..self.len] {
                if other[v] != row[v] {
                    if policy == Reuse::Exact || other[v] != UNBOUND {
                        continue 'candidate;
                    }
                    strict = true;
                }
            }
            if strict || j < index {
                return true;
            }
        }
        false
    }

    fn shared<'a>(&'a self, row: &'a [TermId]) -> impl Iterator<Item = (usize, Mask)> + 'a {
        self.entries[..self.len]
            .iter()
            .copied()
            .filter(|&(v, mask)| mask.count_ones() > 1 && row[v] == UNBOUND)
    }
}

struct Work {
    limit: usize,
    seeks: usize,
    reused: usize,
}

impl Default for Work {
    fn default() -> Self {
        Self {
            limit: SEEK_LIMIT,
            seeks: 0,
            reused: 0,
        }
    }
}

#[derive(Debug, PartialEq, Eq)]
enum Stop {
    Empty,
    Budget,
}

impl<S: Snapshot + ?Sized> Bgp<'_, S> {
    pub(super) fn shared_empty(
        &self,
        pats: &[Pattern],
        rows: &[TermId],
        trace: Option<&mut Trace>,
        policy: Reuse,
    ) -> bool {
        let Some(uses) = Uses::disconnected(pats) else {
            return false;
        };
        if self.w == 0
            || rows.is_empty()
            || !rows.len().is_multiple_of(self.w)
            || rows.len() / self.w > ROW_LIMIT
        {
            return false;
        }
        let mut work = Work::default();
        let empty = rows.chunks_exact(self.w).enumerate().all(|(index, row)| {
            if uses.covered(policy, rows, index, row) {
                work.reused += 1;
                return true;
            }
            matches!(
                self.check_supports(pats, &uses, row, &mut work),
                Err(Stop::Empty)
            )
        });
        if let Some(tr) = trace {
            tr.note("support_seeks", work.seeks);
            let key = match policy {
                Reuse::Exact => "support_reuses",
                Reuse::Minimal => "support_dominated",
            };
            tr.note(key, work.reused);
        }
        empty
    }

    fn check_supports(
        &self,
        pats: &[Pattern],
        uses: &Uses,
        row: &[TermId],
        work: &mut Work,
    ) -> Result<(), Stop> {
        self.check_isolated(pats, row, uses, work)?;
        for axis in uses.shared(row) {
            self.least_support(pats, row, axis, TermId(0), None, work)?;
        }
        Ok(())
    }

    fn check_isolated(
        &self,
        pats: &[Pattern],
        row: &[TermId],
        uses: &Uses,
        work: &mut Work,
    ) -> Result<(), Stop> {
        // Test isolated factors once. Seek rather than count because a
        // merged FROM graph can need a full union scan to count a prefix.
        let covered = uses.shared(row).fold(0, |seen, (_, bits)| seen | bits);
        for (i, p) in pats.iter().enumerate() {
            if covered & (1 << i) == 0 {
                self.support(p, row, false, TermId(0), work)?;
            }
        }
        Ok(())
    }

    /// The first value common to all incident projections at or above
    /// the lower bound. Substituting an opposite endpoint tightens the
    /// same successor test to that endpoint's neighbor list.
    fn least_support(
        &self,
        pats: &[Pattern],
        row: &[TermId],
        (slot, mask): (usize, Mask),
        mut lower: TermId,
        fixed: Option<(usize, TermId)>,
        work: &mut Work,
    ) -> Result<TermId, Stop> {
        debug_assert_ne!(mask, 0);
        let mut equal = 0;
        loop {
            for (i, mut pattern) in pats.iter().copied().enumerate() {
                if mask & (1 << i) == 0 {
                    continue;
                }
                let object = pattern[2] == Slot::Var(slot);
                if let Some((other, id)) = fixed {
                    let end = if object { 0 } else { 2 };
                    if pattern[end] == Slot::Var(other) {
                        pattern[end] = Slot::Const(Some(id));
                    }
                }
                let value = self.support(&pattern, row, object, lower, work)?;
                if value != lower {
                    lower = value;
                    equal = 0;
                }
                // An entire cycle of equal successors has checked every
                // list at this candidate, including the one that raised it.
                equal += 1;
                if equal == mask.count_ones() {
                    return Ok(lower);
                }
            }
        }
    }

    fn support(
        &self,
        p: &Pattern,
        row: &[TermId],
        object: bool,
        lower: TermId,
        work: &mut Work,
    ) -> Result<TermId, Stop> {
        if work.seeks == work.limit {
            return Err(Stop::Budget);
        }
        self.check();
        work.seeks += 1;
        self.projected_successor(p, row, object, lower)
            .ok_or(Stop::Empty)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::bgp::sorted_probe_tests::Triples;
    use Slot::{Const, Var};

    const W: usize = 7;
    type Row = [TermId; W];

    fn plan(snap: &Triples) -> Bgp<'_, Triples> {
        Bgp {
            snap,
            w: W,
            ranges: None,
            sorted_probe: false,
            interrupt: None,
            budget: None,
        }
    }

    fn fixed(n: u64) -> Slot {
        Const(Some(TermId(n)))
    }

    fn extendable(graph: &[[u64; 3]], pats: &[Pattern], row: Row) -> bool {
        let Some((p, rest)) = pats.split_first() else {
            return true;
        };
        graph.iter().any(|triple| {
            let mut next = row;
            for (slot, value) in p.iter().zip(triple.map(TermId)) {
                match *slot {
                    Var(v) if next[v] == UNBOUND => next[v] = value,
                    Var(v) if next[v] == value => (),
                    Const(Some(c)) if c == value => (),
                    _ => return false,
                }
            }
            extendable(graph, rest, next)
        })
    }

    #[test]
    fn independent_join_oracle_over_three_binary_relations() {
        let mut misses = 0;
        let mut hits = 0;
        // All subsets of the 12 possible triples over two keys and three labels.
        for bits in 0..4096 {
            let mut graph = vec![[8, 40, 9]];
            for i in 0..12 {
                if bits & (1 << i) != 0 {
                    graph.push([1 + i / 2 % 2, 10 + i / 4, 1 + i % 2]);
                }
            }
            let snapshot = Triples::new(&graph);
            let bgp = plan(&snapshot);
            for cycle in [false, true] {
                let pats = [
                    [Var(0), fixed(10), Var(1)],
                    [Var(if cycle { 1 } else { 0 }), fixed(11), Var(2)],
                    [Var(if cycle { 2 } else { 3 }), fixed(12), Var(0)],
                    [Var(4), fixed(40), Var(5)],
                ];
                let free = [UNBOUND; W];
                let mut partial = free;
                partial[bits as usize % 6] = TermId(1);
                let mut ground = free;
                ground[0] = TermId(2);
                ground[1] = TermId(1);
                for seed in [free, partial, ground] {
                    let live = extendable(&graph, &pats, seed);
                    let empty = bgp.shared_empty(&pats, &seed, None, Reuse::Exact);
                    assert_eq!(empty, bgp.shared_empty(&pats, &seed, None, Reuse::Minimal));
                    assert!(!empty || !live, "{bits} {cycle} {seed:?}");
                    if !cycle {
                        assert_eq!(empty, !live, "small star, bits={bits}, seed={seed:?}");
                    }
                    hits += usize::from(empty);
                    misses += usize::from(!empty && !live);
                }
                let batch = [partial, ground, free].concat();
                let exact = bgp.shared_empty(&pats, &batch, None, Reuse::Exact);
                let minimal = bgp.shared_empty(&pats, &batch, None, Reuse::Minimal);
                assert!(!exact || minimal);
                assert_eq!(minimal, bgp.shared_empty(&pats, &free, None, Reuse::Exact));
                if minimal {
                    assert!(!extendable(&graph, &pats, free));
                }
            }
        }
        assert!(hits > 0);
        assert!(
            misses > 0,
            "overlapping projections cannot disprove every empty cycle"
        );
    }

    #[test]
    fn distinct_inputs_share_a_budget_and_only_proofs_are_reused() {
        let snapshot = Triples::new(&[[1, 10, 7], [7, 20, 1], [8, 30, 9]]);
        let bgp = plan(&snapshot);
        let pats = [
            [Var(0), fixed(10), Var(1)],
            [Var(2), fixed(20), Var(0)],
            [Var(3), fixed(30), Var(4)],
        ];
        let mut dead = [UNBOUND; W];
        dead[1] = TermId(6); // A greater value exists but it is not an equality match.
        dead[0] = TermId(1);
        let copies: Vec<_> = (0..ROW_LIMIT)
            .flat_map(|i| {
                let mut row = dead;
                row[6] = TermId(100 + i as u64);
                row
            })
            .collect();
        assert!(bgp.shared_empty(&pats, &copies, None, Reuse::Exact));
        let free = [UNBOUND; W];
        assert!(!bgp.shared_empty(&pats, &[dead, free, dead].concat(), None, Reuse::Exact));
        assert!(!bgp.shared_empty(&pats, &[dead; ROW_LIMIT + 1].concat(), None, Reuse::Exact));
        let distinct: Vec<_> = (0..ROW_LIMIT)
            .flat_map(|i| {
                let mut row = free;
                row[0] = TermId(1);
                row[2] = TermId(100 + i as u64);
                row
            })
            .collect();
        assert!(!bgp.shared_empty(&pats, &distinct, None, Reuse::Exact));
        assert!(bgp.shared_empty(&pats, &distinct[..W * 16], None, Reuse::Exact));
    }

    #[test]
    fn a_later_wildcard_may_cover_an_earlier_class_but_not_another_binding() {
        let snapshot = Triples::new(&[[1, 10, 7], [7, 20, 1], [8, 30, 9]]);
        let bgp = plan(&snapshot);
        let pats = [
            [Var(0), fixed(10), Var(1)],
            [Var(2), fixed(20), Var(0)],
            [Var(3), fixed(30), Var(4)],
        ];
        let mut dead = [UNBOUND; W];
        dead[0] = TermId(1);
        dead[2] = TermId(42);
        let mut batch: Vec<_> = (0..ROW_LIMIT - 2)
            .flat_map(|i| {
                let mut row = dead;
                row[4] = TermId(100 + i as u64);
                row
            })
            .collect();
        batch.extend(dead);
        batch.extend(dead);
        let before = batch.clone();
        assert!(!bgp.shared_empty(&pats, &batch, None, Reuse::Exact));
        assert!(bgp.shared_empty(&pats, &batch, None, Reuse::Minimal));
        assert_eq!(before, batch);
        let uses = Uses::disconnected(&pats).unwrap();
        let survivors: Vec<_> = batch
            .as_chunks::<W>()
            .0
            .iter()
            .enumerate()
            .filter(|(i, row)| !uses.covered(Reuse::Minimal, &batch, *i, *row))
            .map(|(i, _)| i)
            .collect();
        assert_eq!(survivors, [ROW_LIMIT - 2]);
        // The final live seed is incomparable with the sole dead representative.
        batch[(ROW_LIMIT - 1) * W + 2] = TermId(7);
        assert!(!bgp.shared_empty(&pats, &batch, None, Reuse::Minimal));
        batch.extend(dead);
        assert!(!bgp.shared_empty(&pats, &batch, None, Reuse::Minimal));
    }

    #[test]
    fn exhaustion_on_the_last_seek_is_a_proof_but_a_near_miss_is_unknown() {
        let pats = [
            [Var(0), fixed(10), Var(1)],
            [Var(2), fixed(20), Var(0)],
            [Var(3), fixed(30), Var(4)],
        ];
        let uses = Uses::disconnected(&pats).unwrap();
        for n in [30, 31, 32, 33] {
            let mut graph = vec![[8, 30, 9]];
            graph.extend((1..=n).map(|i| if i % 2 == 1 { [i, 10, 7] } else { [7, 20, i] }));
            let snap = Triples::new(&graph);
            let mut work = Work::default();
            let outcome = plan(&snap).check_supports(&pats, &uses, &[UNBOUND; W], &mut work);
            assert_eq!(work.seeks, SEEK_LIMIT);
            assert_eq!(matches!(outcome, Err(Stop::Empty)), n == 30);
            assert_eq!(matches!(outcome, Err(Stop::Budget)), n > 30);
        }
    }

    #[test]
    fn connected_patterns_and_unfixed_predicates_are_out_of_scope() {
        let link = [Var(0), fixed(10), Var(1)];
        let adjacent = [Var(1), fixed(20), Var(2)];
        assert!(Uses::disconnected(&[link, adjacent, [Var(2), fixed(30), Var(3)]]).is_none());
        assert!(Uses::disconnected(&[link, adjacent, [Var(4), Var(3), Var(5)]]).is_none());
        assert!(Uses::disconnected(&[link, adjacent, [Var(4), fixed(30), Var(4)]]).is_none());
        assert!(Uses::disconnected(&[link; MAX_PATTERNS + 1]).is_none());
        let mut max = [link; MAX_PATTERNS];
        max[MAX_PATTERNS - 1] = [Var(3), fixed(30), Var(4)];
        assert!(Uses::disconnected(&max).is_some());
    }
}
