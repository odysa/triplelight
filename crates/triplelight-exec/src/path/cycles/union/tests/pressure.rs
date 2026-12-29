//! Large boundary cases use actual endpoint and adjacency seeks. Materializing
//! a whole matching prefix on each seek would make the fixture quadratic.
use super::*;
use crate::model::TripleBatch;
use crate::storage::{Dictionary, StorageError};
use triplelight_rdf::{Term, TermRef};

struct Graph {
    subjects: Vec<[TermId; 3]>,
    objects: Vec<[TermId; 3]>,
}

impl Graph {
    fn new(rows: impl Iterator<Item = [u64; 3]>) -> Self {
        let mut subjects = Vec::new();
        let mut objects = Vec::new();
        for [s, p, o] in rows {
            subjects.push([p, s, o].map(TermId));
            objects.push([p, o, s].map(TermId));
        }
        subjects.sort_unstable();
        objects.sort_unstable();
        Self { subjects, objects }
    }

    // Every length-three chain supplies two acyclic candidates. For an
    // odd size include one additional positive, independent self-loop.
    fn chains(n: u64) -> Self {
        let rows = (0..n / 2).flat_map(|i| {
            let a = 4 * i + 1;
            [[a, 10, a + 1], [a + 1, 11, a + 2], [a + 2, 10, a + 3]]
        });
        Self::new(rows.chain((!n.is_multiple_of(2)).then_some([u64::MAX, 11, u64::MAX])))
    }

    fn ring(n: u64) -> Self {
        Self::new((1..=n).map(|x| [x, 10 + x % 2, 1 + x % n]))
    }

    fn run(&self, layout: Layout, budget: &MemoryBudget, stats: &mut Stats) -> Option<Vec<Row>> {
        let scope = Scope {
            graph: self,
            budget: Some(budget),
            interrupt: None,
        };
        let _input = budget.try_charge((size_of::<Row>() + 8) as u64).unwrap();
        evaluate(&scope, &step(), layout, &vec![UNBOUND], 0, 0, stats)
    }
}

impl Dictionary for Graph {
    fn lookup(&self, _: &Term) -> Result<Option<TermId>, StorageError> {
        unreachable!()
    }
    fn resolve(&self, _: TermId) -> Result<Term, StorageError> {
        unreachable!()
    }
    fn with_term(&self, _: TermId, _: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
        unreachable!()
    }
}

impl Snapshot for Graph {
    fn scan<'a>(
        &'a self,
        _: Perm,
        _: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        unreachable!()
    }
    fn count(&self, _: Perm, _: &[TermId]) -> Result<u64, StorageError> {
        unreachable!()
    }
    fn seek(
        &self,
        perm: Perm,
        prefix: &[TermId],
        from: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        let rows = match perm {
            Perm::Pso => &self.subjects,
            Perm::Pos => &self.objects,
            _ => unreachable!(),
        };
        let k = prefix.len();
        let at = rows.partition_point(|row| (&row[..k], row[k]) < (prefix, from));
        Ok(rows
            .get(at)
            .filter(|row| row.starts_with(prefix))
            .map(|row| row[k]))
    }
}

#[test]
fn admission_is_sensitive_to_rank_width_and_live_depth() {
    let mib = 1 << 20;
    for (n, bytes, rank, stack) in [
        (40_960, mib, 2, 40_960),
        (40_961, mib, 2, 40_961),
        (65_534, mib, 2, 4),
        (65_535, mib, 2, 4),
        (65_536, 3 * mib / 2, 4, 4),
        (65_537, 3 * mib, 4, 65_537),
    ] {
        let graph = Graph::chains(n);
        let budget = MemoryBudget::new(bytes).with_accounting();
        let mut stats = Stats::default();
        let result = graph.run(Layout::Adaptive, &budget, &mut stats).unwrap();
        let expected: Vec<Row> = (!n.is_multiple_of(2))
            .then_some(vec![TermId(u64::MAX)])
            .into_iter()
            .collect();
        assert_eq!(result, expected);
        assert_eq!(stats.candidates as u64, n);
        // At 65,534 there may be one untrimmed slot. The row header
        // determines whether both copies fit on this target.
        assert!((n..=n + u64::from(n == 65_534)).contains(&(stats.id_capacity as u64)));
        assert_eq!((stats.rank_bytes, stats.stack_capacity), (rank, stack));
        assert_eq!(stats.scc_bytes, rank as u64 * (3 * n + 4 * stack as u64));
        assert_eq!(stats.count_seeks, 0);
        assert!(stats.fill_seeks > 0);
        let peak = budget.report().unwrap().peak_reserved_bytes;
        assert!(peak <= bytes && peak >= stats.scc_bytes + n * 8);
        assert_eq!(budget.used(), 0);
        eprintln!("adaptive chains n={n} bytes={bytes} rank={rank} stack={stack} peak={peak}");
        if n == 40_960 {
            for layout in [Layout::Packed, Layout::Compact, Layout::Single] {
                let mut declined = Stats::default();
                assert!(graph.run(layout, &budget, &mut declined).is_none());
                if layout == Layout::Single {
                    assert!(!declined.domain_complete);
                    assert!(declined.candidates < n as usize);
                    assert_eq!(declined.candidates, declined.id_capacity + 1);
                } else {
                    assert_eq!(declined.candidates as u64, n);
                }
                assert_eq!(declined.edge_seeks, 0);
                assert_eq!(declined.count_seeks == 0, layout == Layout::Single);
                assert_eq!(budget.used(), 0);
            }
        }
        if n == 65_536 {
            let smaller = MemoryBudget::new(mib);
            let mut declined = Stats::default();
            assert!(
                graph
                    .run(Layout::Adaptive, &smaller, &mut declined)
                    .is_none()
            );
            assert_eq!(declined.edge_seeks, 0);
            assert_eq!(smaller.used(), 0);
        }
    }
}

#[test]
fn deep_search_is_complete_or_releases_all_storage() {
    for (n, bytes, expected) in [
        (40_960, 1 << 20, true),
        (65_535, 1 << 20, false),
        (65_535, 2 << 20, true),
        (65_536, 3 << 19, false),
        (65_536, 3 << 20, true),
    ] {
        let graph = Graph::ring(n);
        let budget = MemoryBudget::new(bytes).with_accounting();
        let scope = Scope {
            graph: &graph,
            budget: Some(&budget),
            interrupt: None,
        };
        let mut stats = Stats::default();
        let members = adaptive::search(&scope, &step(), Layout::Adaptive, &mut stats);
        assert_eq!(members.is_some(), expected);
        if let Some(ids) = members {
            assert!(ids.iter().copied().eq((1..=n).map(TermId)));
            assert_eq!(stats.stack_capacity as u64, n);
        } else {
            assert!(stats.edge_seeks > 16 && budget.report().unwrap().refusals > 0);
        }
        let peak = budget.report().unwrap().peak_reserved_bytes;
        eprintln!(
            "adaptive ring n={n} bytes={bytes} rank={} stack={} peak={peak} search={expected}",
            stats.rank_bytes, stats.stack_capacity
        );
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn single_pass_preserves_successor_skips_on_dense_components() {
    let graph = Graph::new((1..=80).flat_map(|a| (1..=80).map(move |b| [a, 10 + (a + b) % 2, b])));
    let budget = MemoryBudget::new(1 << 20);
    let mut packed = Stats::default();
    let baseline = graph.run(Layout::Packed, &budget, &mut packed).unwrap();
    for layout in [Layout::Single, Layout::Adaptive, Layout::Bits, Layout::Span] {
        let mut stats = Stats::default();
        assert_eq!(graph.run(layout, &budget, &mut stats).unwrap(), baseline);
        assert_eq!(stats.count_seeks, 0);
        assert_eq!(stats.fill_seeks, packed.fill_seeks);
        assert_eq!(stats.edge_seeks, packed.edge_seeks);
        assert_eq!(stats.order_seeks, packed.order_seeks);
        assert_eq!(budget.used(), 0);
    }
    let mut plain = Stats::default();
    let mut compact = Stats::default();
    assert_eq!(
        graph.run(Layout::Plain, &budget, &mut plain).unwrap(),
        baseline
    );
    assert_eq!(
        graph.run(Layout::Compact, &budget, &mut compact).unwrap(),
        baseline
    );
    assert_eq!(plain.edge_seeks, compact.edge_seeks);
    assert!(plain.edge_seeks > packed.edge_seeks);
    assert_eq!(budget.used(), 0);
}

#[test]
fn impossible_prefix_stops_both_single_pass_scans() {
    let graph = Graph::chains(4096);
    let ample = MemoryBudget::new(1 << 20);
    for layout in [Layout::Single, Layout::Adaptive] {
        let mut full = Stats::default();
        assert!(graph.run(layout, &ample, &mut full).unwrap().is_empty());
        assert!(full.domain_complete);
        let mut early = Stats::default();
        let budget = MemoryBudget::new(12 << 10).with_accounting();
        assert!(graph.run(layout, &budget, &mut early).is_none());
        assert!(!early.domain_complete);
        assert_eq!(early.candidates, early.id_capacity + 1);
        assert!(early.candidates > 1 && early.candidates < full.candidates / 4);
        assert!(early.fill_seeks * 2 < full.fill_seeks);
        assert_eq!(
            (early.rank_bytes, early.edge_seeks, early.scc_bytes),
            (0, 0, 0)
        );
        assert_eq!(budget.used(), 0);
        assert_eq!(ample.used(), 0);
    }
}

#[test]
fn declining_the_second_arm_drops_the_first_reservation() {
    let graph = Graph::chains(4);
    let links = step();
    let handles = (size_of::<Arm<'_>>() * links.arms().len()) as u64;
    let body = std::mem::size_of_val(&*graph.probe(Perm::Pso)) as u64;
    assert!(body > 0);
    for admitted in 0..=2 {
        let bytes = handles + admitted * body;
        let budget = MemoryBudget::new(bytes).with_accounting();
        let scope = Scope {
            graph: &graph,
            budget: Some(&budget),
            interrupt: None,
        };
        {
            let result = cursors(&scope, &links, Perm::Pso);
            assert_eq!(result.is_some(), admitted == 2);
            assert_eq!(budget.used(), if admitted == 2 { bytes } else { 0 });
        }
        assert_eq!(budget.used(), 0);
        let report = budget.report().unwrap();
        assert_eq!(report.peak_reserved_bytes, bytes);
        assert_eq!(report.refusals, u64::from(admitted < 2));
    }
}

#[test]
fn budgeted_membership_crosses_the_rank_and_resize_boundaries() {
    let mib = 1 << 20;
    for n in [65_535, 65_536, 65_537] {
        let graph = Graph::chains(n);
        for layout in [Layout::Plain, Layout::Bits] {
            let budget = MemoryBudget::new(mib).with_accounting();
            let mut stats = Stats::default();
            let rows = graph.run(layout, &budget, &mut stats).unwrap();
            let expected: Vec<Row> = (!n.is_multiple_of(2))
                .then_some(vec![TermId(u64::MAX)])
                .into_iter()
                .collect();
            assert_eq!(rows, expected);
            assert!(stats.domain_complete && stats.fill_seeks > 0);
            assert_eq!(stats.candidates as u64, n);
            assert_eq!(stats.count_seeks > 0, n > 65_536);
            if n > 65_536 {
                assert_eq!(stats.fill_seeks, stats.count_seeks);
                assert_eq!(stats.id_capacity as u64, n);
            }
            let fresh = match layout {
                Layout::Plain => 0,
                _ if n > 65_536 => 8344,
                _ => 8328,
            };
            assert_eq!(stats.fresh_bytes, fresh);
            assert_eq!(stats.stack_bytes, 64);
            assert_eq!(stats.scc_bytes, 4 * n + fresh + 64);
            assert!(budget.report().unwrap().peak_reserved_bytes <= mib);
            assert_eq!(budget.used(), 0);
        }
    }
}

#[test]
fn deep_guard_includes_both_cursor_sets_and_every_overlapping_byte() {
    let limit = 1 << 20;
    let link = |x| P::Link(Some(TermId(x)));
    let pair = |x, y| P::Alt(Box::new(x), Box::new(y));
    let step = pair(pair(link(10), link(11)), pair(link(12), link(13)));
    let links = Links::compile(&step, false).unwrap();
    // Join 4,097 of the independent candidate pairs into a single
    // acyclic path. Tail rewiring adds one rank without adding an edge.
    for n in [65_535, 65_536] {
        let pairs = (0..32_767).flat_map(|i| {
            let x = i * 4 + 1;
            [[x, 10, x + 1], [x + 1, 11, x + 2], [x + 2, 10, x + 3]]
        });
        let bridge = (0..4096).map(|i| [4 * i + 3, 12, 4 * i + 6]);
        let tail = [
            [200_000, 13, 200_001],
            [if n == 65_535 { 200_002 } else { 200_001 }, 13, 200_003],
            [u64::MAX, 13, u64::MAX],
        ];
        let graph = Graph::new(pairs.chain(bridge).chain(tail));
        let body = std::mem::size_of_val(&*graph.probe(Perm::Pso));
        let cursors = (links.arms().len() * (body + size_of::<Arm<'_>>())) as u64;
        let input = (size_of::<Row>() + 8) as u64;
        let budget = MemoryBudget::new(limit).with_accounting();
        let scope = Scope {
            graph: &graph,
            budget: Some(&budget),
            interrupt: None,
        };
        let held = budget.try_charge(input).unwrap();
        let mut stats = Stats::default();
        let rows = evaluate(
            &scope,
            &links,
            Layout::Bits,
            &vec![UNBOUND],
            0,
            0,
            &mut stats,
        )
        .unwrap();
        drop(held);
        assert_eq!(rows, vec![vec![TermId(u64::MAX)]]);
        assert_eq!((stats.candidates as u64, stats.id_capacity), (n, 65_536));
        assert_eq!(stats.count_seeks, 0);
        assert_eq!(stats.fresh_bytes, 8328);
        let collection = input + 2 * cursors + 8 * (32_768 + 65_536);
        let fixed = input + cursors + 8 * 65_536 + 4 * n + stats.fresh_bytes;
        let next = (limit - fixed - 16 * 8192) / 12;
        assert!((8194..16_384).contains(&next));
        assert_eq!(stats.stack_bytes, 16 * 8192 + 12 * next);
        let peak = fixed + stats.stack_bytes;
        assert_eq!(
            budget.report().unwrap().peak_reserved_bytes,
            peak.max(collection)
        );
        assert_eq!(budget.used(), 0);
        eprintln!(
            "bits guard n={n} input={input} cursors={cursors} collection={collection} next={next} peak={peak}"
        );
    }
}

#[test]
fn membership_refuses_the_prefix_or_the_active_stack_without_output() {
    let hub = Graph::new((2..=65_536).flat_map(|x| [[1, 10, x], [x, 11, 1]]));
    for (bytes, complete) in [(12 << 10, false), (1 << 20, true)] {
        let budget = MemoryBudget::new(bytes).with_accounting();
        let mut stats = Stats::default();
        assert!(hub.run(Layout::Bits, &budget, &mut stats).is_none());
        assert_eq!(stats.domain_complete, complete);
        if complete {
            // DFS depth stays at two, but all leaves remain unresolved.
            assert!(stats.edge_seeks > 0 && stats.stack_bytes > 0);
            assert!(budget.report().unwrap().refusals > 0);
        } else {
            assert!(stats.candidates < 65_536);
            assert_eq!((stats.edge_seeks, stats.scc_bytes), (0, 0));
        }
        assert_eq!(stats.order_seeks, 0);
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn compressed_survivors_keep_first_subject_order_across_blocks_and_extreme_gaps() {
    let n = 4_097;
    let id = |i| {
        if i + 1 == n {
            u64::MAX
        } else if i < 130 {
            i + 1
        } else {
            (1 << 61) + 5 * i
        }
    };
    let mut early = Vec::new();
    let mut late = Vec::new();
    let mut edges = Vec::new();
    for i in 0..n {
        let x = id(i);
        if i % 5 == 0 {
            // Acyclic candidates link only to a noncandidate sink.
            edges.extend([[100_000, 10, x], [x, 11, 100_001]]);
            continue;
        }
        edges.push([x, 11, x]);
        if i % 3 == 0 {
            // The first arm orders this subject even though its
            // only cyclic edge is in the second arm.
            edges.push([x, 10, 100_001]);
            early.push(vec![TermId(x)]);
        } else {
            late.push(vec![TermId(x)]);
        }
    }
    early.extend(late);
    let graph = Graph::new(edges.into_iter());
    let budget = MemoryBudget::new(1 << 20);
    let mut control = Stats::default();
    let mut span = Stats::default();
    assert_eq!(
        graph.run(Layout::Bits, &budget, &mut control).unwrap(),
        early
    );
    assert_eq!(graph.run(Layout::Span, &budget, &mut span).unwrap(), early);
    assert_eq!(span.candidates as u64, n);
    assert_eq!(span.count_seeks, 0);
    assert_eq!(span.fill_seeks, control.fill_seeks);
    assert_eq!(span.edge_seeks, control.edge_seeks);
    assert_eq!(span.order_seeks, control.order_seeks);
    assert_eq!(span.fresh_bytes, control.fresh_bytes);
    assert_eq!(
        span.output_bytes,
        early.len() as u64 * (size_of::<Row>() as u64 + 8)
    );
    assert_eq!(budget.used(), 0);
}

#[test]
fn compressed_admission_depends_on_actual_ids_and_live_stacks() {
    let n = 4096;
    let limit = 32 << 10;
    let chains = Graph::chains(n);
    let budget = MemoryBudget::new(limit);
    let mut control = Stats::default();
    assert!(chains.run(Layout::Bits, &budget, &mut control).is_none());
    assert!(!control.domain_complete);
    assert_eq!(budget.used(), 0);

    for (graph, bytes, expected) in [
        (chains, limit, Some(0)),
        (Graph::ring(n), limit, None),
        (Graph::ring(n), 1 << 20, Some(n as usize)),
    ] {
        let budget = MemoryBudget::new(bytes).with_accounting();
        let mut stats = Stats::default();
        let rows = graph.run(Layout::Span, &budget, &mut stats);
        assert_eq!(rows.as_ref().map(Vec::len), expected);
        assert_eq!(budget.used(), 0);
        assert!(stats.domain_complete && stats.id_bytes < 8 * n);
        assert!(stats.id_peak_bytes >= stats.id_bytes && stats.edge_seeks > 0);
        assert_eq!(stats.count_seeks, 0);
        assert_eq!(
            stats.scc_bytes,
            4 * n + stats.fresh_bytes + stats.stack_bytes
        );
        if expected.is_none() {
            assert_eq!((stats.order_seeks, stats.output_bytes), (0, 0));
            assert!(budget.report().unwrap().refusals > 0);
        }
        let input = (size_of::<Row>() + 8) as u64;
        let body = std::mem::size_of_val(&*graph.probe(Perm::Pso));
        let cursors = (step().arms().len() * (size_of::<Arm<'_>>() + body)) as u64;
        // In these cases search or output dominates the collection
        // even after counting the second cursor array.
        let peak = stats.component_peak_bytes();
        assert!(peak >= stats.id_peak_bytes + cursors);
        assert_eq!(
            budget.report().unwrap().peak_reserved_bytes,
            input + cursors + peak
        );
    }
}

#[test]
fn a_missing_arm_proves_which_successor_probe_to_omit() {
    for p in [10, 11] {
        let graph = Graph::new((1..=513).map(|x| [x, p, x]));
        let run = |layout| {
            let budget = MemoryBudget::new(1 << 20).with_accounting();
            let mut stats = Stats::default();
            let rows = graph.run(layout, &budget, &mut stats).unwrap();
            assert_eq!(rows.len(), 513);
            assert_eq!(budget.used(), 0);
            (stats, budget.report().unwrap().peak_reserved_bytes)
        };
        let (base, bytes) = run(Layout::Span);
        let (lazy, paid) = run(Layout::Route);
        let (survey, exact) = run(Layout::Survey);
        assert_eq!(paid, bytes);
        assert_eq!(exact, bytes);
        assert_eq!(lazy.fill_seeks, base.fill_seeks);
        assert_eq!(lazy.survey_seeks, 0);
        assert_eq!(survey.singleton, 513);
        assert!(survey.directed > 0);
        if p == 11 {
            // The first arm was exhausted before the first hit.
            assert_eq!(lazy.singleton, 513);
            assert_eq!(lazy.edge_seeks * 2, base.edge_seeks);
            assert_eq!(survey.edge_seeks, lazy.edge_seeks);
            assert_eq!(survey.survey_seeks, 0);
        } else {
            // Every first-arm match left a stale second cursor. Only
            // survey can certify its absence with one extra endpoint seek.
            assert_eq!(lazy.singleton, 0);
            assert_eq!(lazy.edge_seeks, base.edge_seeks);
            assert_eq!(survey.survey_seeks, 1);
            assert!(survey.edge_seeks < base.edge_seeks);
        }
    }
}

#[test]
fn block_boundaries_and_overlapping_predicates_preserve_order_and_work() {
    // Include sources with an edge to a noncandidate on the first arm
    // and an edge completing a cycle on the second.
    for n in [1, 2, 35, 36, 55, 56, 128, 129, 130, 259, 516, 2049] {
        let overlap = Graph::new((1..=n).flat_map(|x| {
            let back = 1 + x % n;
            let mut rows = vec![[x, 11, back]];
            if x % 7 == 0 {
                rows.push([x, 10, back]);
            }
            if x % 4 == 0 {
                rows.push([x, 10, n + x]);
            }
            rows
        }));
        for graph in [overlap, Graph::chains(n), Graph::ring(n)] {
            let run = |layout| {
                let budget = MemoryBudget::new(1 << 20).with_accounting();
                let mut counters = Stats::default();
                let answer = graph.run(layout, &budget, &mut counters).unwrap();
                assert_eq!(budget.used(), 0);
                (
                    answer,
                    counters,
                    budget.report().unwrap().peak_reserved_bytes,
                )
            };
            let (expected, base, bytes) = run(Layout::Span);
            for layout in [Layout::Route, Layout::Survey] {
                let (actual, stats, paid) = run(layout);
                assert_eq!(actual, expected);
                assert_eq!(paid, bytes);
                assert_eq!(stats.id_bytes, base.id_bytes);
                assert_eq!(stats.order_seeks, base.order_seeks);
                assert!(stats.edge_seeks <= base.edge_seeks);
                assert!(stats.singleton <= stats.candidates as u64);
                if layout == Layout::Route {
                    assert_eq!(stats.fill_seeks, base.fill_seeks);
                    assert_eq!(stats.survey_seeks, 0);
                }
            }
        }
    }
}

// Endpoints outside the intersection are visible to the two merge
// cursors, but only self-loops return. Verify the restored arm order.
#[test]
fn sparse_membership_over_scattered_subjects_stays_inside_one_mib() {
    let n = 179_616;
    let id = |i| 2 + 2_049 * i;
    let graph = Graph::new((0..n).flat_map(|i| {
        let v = id(i);
        let p = 10 + i % 2;
        [[v - 1, 10, v], [v, p, if i < 235 { v } else { v + 1 }]]
    }));
    let budget = MemoryBudget::new(1 << 20).with_accounting();
    let mut stats = Stats::default();
    let actual = graph.run(Layout::Sparse, &budget, &mut stats).unwrap();
    let expected: Vec<Row> = (0..2)
        .flat_map(|arm| (arm..235).step_by(2))
        .map(|i| vec![TermId(id(i))])
        .collect();
    assert_eq!(actual, expected);
    assert!(stats.domain_complete);
    assert_eq!(stats.candidates, n as usize);
    assert_eq!((stats.active_peak, stats.depth_peak), (1, 1));
    assert_eq!(stats.scc_bytes - stats.stack_bytes, 51_246);
    assert!(!stats.stack_full);
    let peak = budget.report().unwrap().peak_reserved_bytes;
    assert!((stats.component_peak_bytes()..=1 << 20).contains(&peak));
    assert_eq!(budget.used(), 0);
    let mut dense = Stats::default();
    assert!(graph.run(Layout::Span, &budget, &mut dense).is_none());
    assert_eq!(stats.id_bytes, dense.id_bytes);
    assert!(dense.domain_complete && dense.edge_seeks == 0);
    assert_eq!(budget.used(), 0);
}

// One extra arc joins two DFS trees without adding a candidate or
// changing a single positive answer. No private prefix may escape.
#[test]
fn a_single_bridge_can_exhaust_the_sparse_inverse() {
    let n = 65_536;
    for bridge in [false, true] {
        let edges = (3..=n + 1).map(|x| [x, 11, (x + 1).min(n + 1)]);
        let graph = Graph::new(
            [[1, 10, 2], [2, 10, 2], [1, 11, 3]]
                .into_iter()
                .chain(edges)
                .chain(bridge.then_some([2, 11, 3])),
        );
        let budget = MemoryBudget::new(1 << 20).with_accounting();
        let mut stats = Stats::default();
        let got = graph.run(Layout::Sparse, &budget, &mut stats);
        assert_eq!(stats.candidates, n as usize);
        assert_eq!(stats.stack_capacity, 65_535);
        assert_eq!(stats.active_peak, 65_535);
        assert_eq!(stats.stack_full, bridge);
        assert_eq!(budget.used(), 0);
        let answer = vec![vec![TermId(2)], vec![TermId(n + 1)]];
        if bridge {
            assert!(got.is_none());
            assert_eq!(stats.order_seeks, 0);
        } else {
            assert_eq!(got.unwrap(), answer);
        }
        let wide = MemoryBudget::new(4 << 20);
        assert_eq!(
            graph
                .run(Layout::Span, &wide, &mut Stats::default())
                .unwrap(),
            answer
        );
        assert_eq!(wide.used(), 0);
    }
}
