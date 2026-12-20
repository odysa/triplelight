//! Oriented predicate alternatives. Inside a closure the first occurrence
//! of each directed arm suffices. A separate alternative before a closure
//! keeps every occurrence, including equal arms and overlapping edges.
use super::{P, TermId, UNBOUND, oriented, storage_failure};
use crate::storage::Probe;

// Each successor costs at most one seek per arm. Keep the inline plan
// small and leave wide disjunctions to the ordinary scan-based traversal.
pub(super) const MAX_ARMS: usize = 8;

#[derive(Clone, Copy)]
pub(super) struct Links {
    arms: [(TermId, bool); MAX_ARMS],
    len: usize,
}

impl Links {
    pub(super) fn compile(step: &P, reverse: bool) -> Option<Self> {
        Self::collect(step, reverse, false)
    }

    pub(super) fn alternatives(path: &P) -> Option<Self> {
        let (step, reverse) = oriented(path, false);
        if !matches!(step, P::Alt(..)) { return None }
        Self::collect(step, reverse, true)
    }

    fn collect(step: &P, reverse: bool, bag: bool) -> Option<Self> {
        let mut set = Self { arms: [(UNBOUND, false); MAX_ARMS], len: 0 };
        set.add(step, reverse, bag)?;
        // An empty set of known links is a supported step. Its
        // nullable closure can still match by identity.
        (set.len != 0 || !bag).then_some(set)
    }

    fn add(&mut self, step: &P, reverse: bool, bag: bool) -> Option<()> {
        let (step, reverse) = oriented(step, reverse);
        match step {
            P::Link(None) => {}
            P::Link(Some(id)) => {
                let key = (*id, reverse);
                if bag || !self.arms[..self.len].contains(&key) {
                    *self.arms.get_mut(self.len)? = key;
                    self.len += 1;
                }
            }
            P::Alt(a, b) => { self.add(a, reverse, bag)?; self.add(b, reverse, bag)?; }
            _ => return None,
        }
        Some(())
    }

    /// Directed links in expression order for emitting traversals.
    pub(super) fn arms(&self) -> &[(TermId, bool)] { &self.arms[..self.len] }

    /// Bound seeks between cancellation checks even for several arms.
    pub(super) fn check_mask(&self) -> usize { 2048 / self.len.next_power_of_two() - 1 }

    /// Swapping the probes reverses every link. Reading the minimum
    /// across the arms makes duplicate edges and overlapping ranges
    /// indistinguishable from a single sorted index.
    pub(super) fn seek<'a>(
        &self, forward: &'a mut dyn Probe, backward: &'a mut dyn Probe, node: Option<TermId>, from: TermId,
    ) -> Option<TermId> {
        let mut next = None;
        for &(p, reversed) in self.arms() {
            let probe = if reversed { &mut *backward } else { &mut *forward };
            let hit = match node {
                Some(x) => probe.seek(&[p, x], from),
                None => probe.seek(&[p], from),
            }.unwrap_or_else(|e| storage_failure(e));
            if let Some(y) = hit {
                if y == from { return Some(y) }
                next = Some(next.map_or(y, |x: TermId| x.min(y)));
            }
        }
        next
    }

    pub(super) fn next<'a>(
        &self, forward: &'a mut dyn Probe, backward: &'a mut dyn Probe, node: TermId, last: &mut TermId,
    ) -> Option<TermId> {
        let from = TermId(last.0.checked_add(1)?);
        *last = self.seek(forward, backward, Some(node), from)?;
        Some(*last)
    }
}

#[cfg(test)]
mod tests {
    use super::super::Membership;
    use super::*;
    use crate::bgp::sorted_probe_tests::Triples;

    fn arm(predicate: u64, inverse: bool) -> P {
        let p = P::Link(Some(TermId(predicate)));
        if inverse { P::Rev(Box::new(p)) } else { p }
    }

    fn either(a: P, b: P) -> P { P::Alt(Box::new(a), Box::new(b)) }

    #[test]
    fn every_pair_of_two_vertex_graphs_matches_their_oriented_union() {
        for bits in 0..256 {
            let edges: Vec<_> = (0..8).filter(|i| bits & (1 << i) != 0)
                .map(|i| [1 + i / 2 % 2, 10 + i / 4, 1 + i % 2]).collect();
            let graph = Triples::new(&edges);
            for reverse in [[false,false], [false,true], [true,false], [true,true]] {
                let mut reach = [[false; 2]; 2];
                for &[x,p,y] in &edges {
                    let (a,b) = if reverse[p as usize - 10] { (y,x) } else { (x,y) };
                    reach[a as usize - 1][b as usize - 1] = true;
                }
                if reach[0][1] && reach[1][0] { reach[0][0] = true; reach[1][1] = true }
                let step = either(arm(10, reverse[0]), either(arm(11, reverse[1]), arm(10, reverse[0])));
                let links = Links::compile(&step, false).unwrap();
                for target in 0..2 {
                    for zero in [false, true] {
                        let mut search = Membership::new(&graph, links, TermId(target + 1), zero, None);
                        for x in [1,0,0,1] {
                            let yes = (zero && x == target) || reach[x as usize][target as usize];
                            assert_eq!(search.reaches(TermId(x+1), || {}), yes, "{bits} {reverse:?} {target} {x}");
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn a_gap_is_dead_only_if_all_arms_are_empty() {
        let mut edges: Vec<_> = (100..612).map(|x| [1000,10,x]).collect();
        edges.extend((2000..2600).map(|x| [x,10,800]));
        edges.push([800,11,417]);
        let graph = Triples::new(&edges);
        let step = either(arm(10, false), arm(11, true));
        let links = Links::compile(&step, false).unwrap();
        let mut search = Membership::new(&graph, links, TermId(800), false, None);
        assert!(search.reaches(TermId(1000), || {}));
        assert!(search.reaches(TermId(417), || {}));
        assert!(!search.reaches(TermId(416), || {}));
    }

    #[test]
    fn only_bounded_choices_of_single_steps_admit_the_union_plan() {
        let mut step = either(P::Link(None), arm(1, false));
        for id in 2..=MAX_ARMS as u64 { step = either(step, arm(id, false)) }
        for _ in 0..10 { step = either(step, arm(1, false)) }
        assert!(Links::compile(&step, true).is_some());
        assert!(Links::compile(&either(step, arm(1, true)), false).is_none());
        let seq = P::Seq(Box::new(arm(1, false)), Box::new(arm(2, false)));
        assert!(Links::compile(&either(seq, arm(3, false)), false).is_none());
    }
}
