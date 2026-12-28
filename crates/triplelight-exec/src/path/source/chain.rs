//! A bound key followed by (A / B*)* or (A / B*)+ is a Boolean test.
//! Every nonempty word starts in A. After it, each A starts a new
//! block and every B can extend that block, so the remaining language
//! is (A|B)*. Share one reachability proof across all first hops.
//! Keep the first hop separate even when its source is a known interior
//! vertex. A route starting with B alone does not satisfy this test.
use super::{Ctx, Row, Slot, Snapshot, UNBOUND};
use crate::{
    MemoryBudget,
    model::{Perm, TermId},
    path::{Endpoint, Links, Membership, P, Ppe, TermPattern},
    plan_trace,
    sparql::TriplePattern,
};

// Reject ordinary walks before resolving dictionary terms or interning
// scratch endpoints. This branch also runs in the combined experiment.
fn repeated_sequence(path: &Ppe) -> bool {
    fn strip(mut p: &Ppe) -> &Ppe {
        while let Ppe::Reverse(inner) = p {
            p = inner;
        }
        p
    }
    match strip(path) {
        Ppe::ZeroOrMore(step) | Ppe::OneOrMore(step) => matches!(strip(step), Ppe::Sequence(..)),
        _ => false,
    }
}

struct Chain {
    first: Links,
    rest: Links,
    zero: bool,
}

// Consume the temporary resolved tree so the union can reuse its arms.
fn orient(mut path: P, mut reverse: bool) -> (P, bool) {
    while let P::Rev(inner) = path {
        reverse = !reverse;
        path = *inner;
    }
    (path, reverse)
}

// Remember expensive first hops even when the BGP alternates between
// keys. A single recent entry covers runs without a hash table lookup.
// Every retained key cost at least 32 seek credits, so the whole table
// fits in at most 2^18 entries. Replaying a hit spends no seek credits.
const FIRST_SEEKS: usize = 1 << 23;

struct Guards<'a> {
    recent: Option<(TermId, bool)>,
    expensive: crate::id_hash::IdMap<bool>,
    charge: crate::Reservation<'a>,
    left: usize,
}

impl<'a> Guards<'a> {
    fn new(budget: &'a MemoryBudget, left: usize) -> Self {
        Self {
            recent: None,
            expensive: Default::default(),
            charge: budget.try_charge(0).expect("zero bytes fit every budget"),
            left,
        }
    }

    fn decide(
        &mut self,
        x: TermId,
        visit: impl FnOnce(&mut usize) -> Option<bool>,
    ) -> Option<bool> {
        if let Some((key, result)) = self.recent
            && key == x
        {
            return Some(result);
        }
        let result = if let Some(&cached) = self.expensive.get(&x) {
            cached
        } else {
            let before = self.left;
            let answer = visit(&mut self.left)?;
            if before - self.left >= 32 {
                // Include spare slots, control bytes and the previous table
                // at growth. The key and verdict occupy one 16-byte bucket.
                let entries = (self.expensive.len() + 1).max(4) as u64;
                self.charge.try_resize(entries * 96).ok()?;
                self.expensive.try_reserve(1).ok()?;
                self.expensive.insert(x, answer);
            }
            answer
        };
        self.recent = Some((x, result));
        Some(result)
    }
}

impl Chain {
    fn compile(path: P, reverse: bool) -> Option<Self> {
        let (body, reverse) = orient(path, reverse);
        let (step, zero) = match body {
            P::Star(step) => (step, true),
            P::Plus(step) => (step, false),
            _ => return None,
        };
        let (P::Seq(a, b), reverse) = orient(*step, reverse) else {
            return None;
        };
        let (head, tail) = if reverse { (b, a) } else { (a, b) };
        let (P::Star(inner), tail_reverse) = orient(*tail, reverse) else {
            return None;
        };
        let inner = if tail_reverse == reverse {
            inner
        } else {
            Box::new(P::Rev(inner))
        };
        let first = Links::compile(&head, reverse)?;
        let rest = Links::compile(&P::Alt(head, inner), reverse)?;
        Some(Self { first, rest, zero })
    }

    fn predicate<'a, G: Snapshot + ?Sized>(
        self,
        graph: &'a G,
        target: TermId,
        budget: &'a MemoryBudget,
        check: impl Fn() + 'a,
    ) -> impl FnMut(TermId) -> bool + 'a {
        let mut forward = graph.probe(Perm::Pso);
        let mut backward = graph.probe(Perm::Pos);
        let mut shared = None;
        let mut guards = Guards::new(budget, FIRST_SEEKS);
        let mut debit = super::proof_meter(super::PROOF_SEEKS);
        let mut calls = 0usize;
        let mask = self.first.check_mask();
        move |source| {
            if calls & mask == 0 {
                check()
            }
            calls = calls.wrapping_add(1);
            if self.zero && source == target {
                return true;
            }
            if self.first.arms().is_empty() {
                return false;
            }
            guards
                .decide(source, |left| {
                    let mut last = UNBOUND;
                    loop {
                        // Negative evidence on the looser language is sufficient.
                        // Positive evidence cannot skip the compulsory first hop.
                        if shared
                            .as_ref()
                            .is_some_and(|s: &Membership<'_>| s.excludes(source))
                        {
                            return Some(false);
                        }
                        *left = left.checked_sub(self.first.arms().len())?;
                        let Some(y) =
                            self.first
                                .next(&mut *forward, &mut *backward, source, &mut last)
                        else {
                            return Some(false);
                        };
                        if y == target {
                            return Some(true);
                        }
                        if calls & mask == 0 {
                            check()
                        }
                        calls = calls.wrapping_add(1);
                        let search = shared.get_or_insert_with(|| {
                            let charge = budget.try_charge(0).expect("zero bytes fit every budget");
                            Membership::new(graph, self.rest, target, true, Some(charge))
                        });
                        if search.reaches_metered(y, &check, &mut debit) {
                            return Some(true);
                        }
                    }
                })
                .unwrap_or_else(|| {
                    // The flat producer expects a Boolean. Abort the complete
                    // speculation so a missing verdict can never filter a row.
                    check();
                    std::panic::resume_unwind(Box::new(super::Declined))
                })
        }
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(super) fn guarded_chain(
        &self,
        patterns: &[TriplePattern],
        subject: &TermPattern,
        path: &Ppe,
        object: &TermPattern,
    ) -> Option<Vec<Row>> {
        if !repeated_sequence(path) {
            return None;
        }
        #[cfg(feature = "rdf-12")]
        if matches!(subject, TermPattern::Triple(_)) || matches!(object, TermPattern::Triple(_)) {
            return None;
        }
        let mut trace = None;
        let rows = self.path_attempt(|| {
            let (key, target, reverse) = match (self.endpoint(subject)?, self.endpoint(object)?) {
                (Endpoint::Column(k), Endpoint::Term(t)) => (k, t, false),
                (Endpoint::Term(t), Endpoint::Column(k)) => (k, t, true),
                _ => return None,
            };
            let plan = Chain::compile(self.resolve_path(path), reverse)?;
            if !patterns
                .iter()
                .any(|p| self.slots(p).contains(&Slot::Var(key)))
            {
                return None;
            }
            trace = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, 1));
            // Even a caller without a query limit caps speculative proof state.
            // With a query limit the existing membership reservation grows
            // alongside the flat producer and releases before row conversion.
            let local = MemoryBudget::new(64 << 20);
            let budget = self.budget.unwrap_or(&local);
            let flat = on_data!(self, |g| {
                let test = plan.predicate(g, target, budget, || self.check());
                self.select_bgp_keys(patterns, key, test)
            });
            let _flat = self.reserve((flat.capacity() as u64).checked_mul(8)?);
            let width = self.vars.len();
            let mut out = self.list(self.row_bytes());
            out.stage_capacity(flat.len() / width)?;
            for (i, row) in flat.chunks_exact(width).enumerate() {
                if i.is_multiple_of(4096) {
                    self.check()
                }
                out.stage(|| row.to_vec())?;
            }
            Some(out.values)
        });
        if let Some(t) = trace {
            match &rows {
                Some(v) => t.finish("path-guarded-chain", v.len()),
                None => t.finish("path-guarded-chain-decline", 0),
            }
        }
        rows
    }
}

#[cfg(test)]
mod tests {
    use super::super::attempt;
    use super::*;
    use crate::{Interrupt, bgp::sorted_probe_tests::Triples};

    #[test]
    fn staged_refusal_keeps_the_outer_phase_and_releases_the_proof() {
        let budget = MemoryBudget::new(512);
        let (result, totals) = crate::phase::capture(|| {
            attempt(|| {
                let _held = budget.try_charge(128).unwrap();
                crate::phase::bgp(|| {
                    // Phase totals are truncated to microseconds.
                    std::thread::sleep(std::time::Duration::from_millis(1));
                    super::super::proof_meter(0)(1);
                    Some(())
                })
            })
        });
        assert_eq!(result, None);
        assert!(totals[1] > 0, "discarded BGP absent from {totals:?}");
        assert_eq!(budget.used(), 0);
    }

    fn edge(id: u64) -> P {
        P::Link(Some(TermId(id)))
    }

    fn seq(a: P, b: P) -> P {
        P::Seq(Box::new(a), Box::new(b))
    }

    fn star(p: P) -> P {
        P::Star(Box::new(p))
    }

    fn rev(p: P) -> P {
        P::Rev(Box::new(p))
    }

    fn program(zero: bool) -> P {
        let body = seq(edge(10), star(edge(11)));
        if zero {
            star(body)
        } else {
            P::Plus(Box::new(body))
        }
    }

    // Compute the nested relation literally. First close B, then multiply
    // A by B*, then close the product. Never use the union identity here.
    fn close(mut m: [[bool; 2]; 2], zero: bool) -> [[bool; 2]; 2] {
        for k in 0..2 {
            if zero {
                m[k][k] = true
            }
            for i in 0..2 {
                for j in 0..2 {
                    m[i][j] = m[i][j] || (m[i][k] && m[k][j]);
                }
            }
        }
        m
    }

    #[test]
    fn every_two_vertex_pair_agrees_with_nested_boolean_products() {
        let ids = [1, u64::MAX];
        for bits in 0u16..256 {
            let mut edges = Vec::new();
            let mut links = [[[false; 2]; 2]; 2];
            for (l, matrix) in links.iter_mut().enumerate() {
                for (i, row) in matrix.iter_mut().enumerate() {
                    for (j, cell) in row.iter_mut().enumerate() {
                        *cell = bits & (1 << (4 * l + 2 * i + j)) != 0;
                        if *cell {
                            edges.push([ids[i], 10 + l as u64, ids[j]])
                        }
                    }
                }
            }
            let graph = Triples::new(&edges);
            let b = close(links[1], true);
            let mut product = [[false; 2]; 2];
            for (i, row) in product.iter_mut().enumerate() {
                for (j, cell) in row.iter_mut().enumerate() {
                    *cell = (0..2).any(|k| links[0][i][k] && b[k][j]);
                }
            }
            let budget = MemoryBudget::new(1 << 16).with_accounting();
            for zero in [false, true] {
                let expected = close(product, zero);
                for t in [0, 1] {
                    for order in [[0, 1, 1, 0], [1, 0, 1, 1]] {
                        let plan = Chain::compile(program(zero), false).unwrap();
                        let mut test = plan.predicate(&graph, TermId(ids[t]), &budget, || {});
                        for x in order {
                            assert_eq!(
                                test(TermId(ids[x])),
                                expected[x][t],
                                "{bits} {x} {t} {zero}"
                            );
                        }
                    }
                    assert_eq!(budget.used(), 0);
                }
            }
        }
    }

    #[test]
    fn first_hop_is_required_and_does_not_multiply_the_input() {
        // 1 has two good first hops. 2 has only a B edge despite being
        // a proven interior. The producer gives two keys for subject 8
        // and repeats the first key for a second subject.
        let graph = Triples::new(&[[1, 10, 2], [1, 10, 3], [2, 11, 4], [3, 11, 4]]);
        let budget = MemoryBudget::new(1 << 16);
        let plan = Chain::compile(program(true), false).unwrap();
        let mut test = plan.predicate(&graph, TermId(4), &budget, || {});
        let subjects: Vec<_> = [(8, 1), (8, 2), (8, 4), (9, 1)]
            .into_iter()
            .filter_map(|(s, x)| test(TermId(x)).then_some(s))
            .collect();
        assert_eq!(subjects, [8, 8, 9]);
    }

    #[test]
    fn reversed_sequence_directed_union_and_unsupported_paths() {
        let graph = Triples::new(&[[1, 10, 2], [3, 11, 2], [3, 12, 4]]);
        let budget = MemoryBudget::new(1 << 16);
        // Walk from the bound key towards the constant, reversing both
        // the sequence order and each link. Star commutes with inverse.
        let first = P::Alt(Box::new(rev(edge(10))), Box::new(rev(edge(12))));
        let tree = star(seq(star(edge(11)), first));
        let plan = Chain::compile(tree, true).unwrap();
        let mut test = plan.predicate(&graph, TermId(4), &budget, || {});
        assert!(test(TermId(1)));
        assert!(!test(TermId(2)));
        assert!(test(TermId(3)));
        assert!(Chain::compile(program(true), true).is_none());
        assert!(Chain::compile(star(seq(edge(10), edge(11))), false).is_none());
        assert!(Chain::compile(seq(edge(10), star(edge(11))), false).is_none());
        assert!(Chain::compile(star(seq(star(edge(10)), star(edge(11)))), false).is_none());
    }

    #[test]
    fn inner_inverse_missing_tail_and_arm_limit() {
        let graph = Triples::new(&[[1, 10, 2], [3, 11, 2], [2, 10, 4]]);
        let budget = MemoryBudget::new(1 << 16);
        let plan = Chain::compile(star(seq(edge(10), rev(star(edge(11))))), false).unwrap();
        assert!(plan.predicate(&graph, TermId(3), &budget, || {})(TermId(1)));
        let plan = Chain::compile(star(seq(edge(10), star(P::Link(None)))), false).unwrap();
        assert!(plan.predicate(&graph, TermId(4), &budget, || {})(TermId(1)));
        let wide = (1..=crate::path::links::MAX_ARMS as u64)
            .fold(edge(100), |a, p| P::Alt(Box::new(a), Box::new(edge(p))));
        assert!(Chain::compile(star(seq(wide, star(edge(11)))), false).is_none());
    }

    #[test]
    fn identity_missing_links_refusal_and_interrupt() {
        let graph = Triples::new(&[[1, 10, 2], [2, 11, 3]]);
        let budget = MemoryBudget::new(0);
        for zero in [false, true] {
            let path = if zero {
                star(seq(P::Link(None), star(edge(11))))
            } else {
                program(false)
            };
            let plan = Chain::compile(path, false).unwrap();
            let mut test = plan.predicate(&graph, TermId(77), &budget, || {});
            assert_eq!(test(TermId(77)), zero);
        }
        let test = || {
            let plan = Chain::compile(program(true), false).unwrap();
            let mut predicate = plan.predicate(&graph, TermId(3), &budget, || {});
            assert!(predicate(TermId(3)));
            Some(predicate(TermId(1)))
        };
        assert_eq!(attempt(test), None);
        assert_eq!(budget.used(), 0);
        let interrupt = Interrupt::new();
        interrupt.cancel();
        let stop = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            attempt(|| {
                let plan = Chain::compile(program(true), false).unwrap();
                let mut predicate =
                    plan.predicate(&graph, TermId(3), &budget, || interrupt.check());
                Some(predicate(TermId(1)))
            })
        }))
        .unwrap_err();
        assert!(stop.is::<crate::limits::Interrupted>());
    }

    #[test]
    fn expensive_guards_share_alternating_successes_and_failures() {
        let budget = MemoryBudget::new(384);
        let mut guards = Guards::new(&budget, 128);
        let mut misses = 0;
        for x in (1..=2).cycle().take(10_000) {
            let answer = guards.decide(TermId(x), |left| {
                misses += 1;
                *left = left.checked_sub(64)?;
                Some(x == 2)
            });
            assert_eq!(answer, Some(x == 2));
        }
        assert_eq!((misses, guards.left, budget.used()), (2, 0, 384));
        assert!(
            guards
                .decide(TermId(3), |left| Some(left.checked_sub(1)? == 0))
                .is_none()
        );
        drop(guards);
        assert_eq!(budget.used(), 0);
    }

    #[test]
    fn a_refused_cache_or_proof_never_selects_a_partial_bag() {
        let mut triples: Vec<_> = (10..80).map(|y| [2, 10, y]).collect();
        triples.extend([[1, 10, 9999], [2, 10, 9999]]);
        let graph = Triples::new(&triples);
        let budget = MemoryBudget::new(383);
        let mut guards = Guards::new(&budget, 33);
        assert_eq!(
            guards.decide(TermId(2), |left| {
                *left -= 32;
                Some(true)
            }),
            None
        );
        drop(guards);
        let plan = Chain::compile(program(false), false).unwrap();
        let out = attempt(|| {
            let mut test = plan.predicate(&graph, TermId(9999), &budget, || {});
            let mut rows = Vec::new();
            for x in [TermId(1), TermId(2)] {
                if test(x) {
                    rows.push(x)
                }
            }
            Some(rows)
        });
        assert!(out.is_none());
        assert_eq!(budget.used(), 0);
    }
}
