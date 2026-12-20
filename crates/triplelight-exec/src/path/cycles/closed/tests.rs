use super::compressed::Plan;
use super::*;
use crate::{Interrupt, MemoryBudget, bgp::sorted_probe_tests::Triples};

const METHODS: [Plan; 4] = [
    Plan::Grouped,
    Plan::Interval,
    Plan::Regular,
    Plan::Compressed,
];

fn fixture(triples: &[[u64; 3]], budget: &MemoryBudget, run: impl FnOnce(&Scope<'_, Triples>)) {
    let snap = Triples::new(triples);
    let ctx = Scope {
        graph: &snap,
        budget: Some(budget),
        interrupt: None,
    };
    run(&ctx);
    assert_eq!(budget.used(), 0);
}

#[test]
fn every_three_vertex_prefix_matches_the_positive_transitive_closure_in_order() {
    let budget = MemoryBudget::new(65536);
    for mask in 0..512u32 {
        let mut triples = Vec::new();
        let mut reach = [0; 3];
        for (x, row) in reach.iter_mut().enumerate() {
            *row = (mask >> (3 * x)) & 7;
            for y in 0..3 {
                if *row & (1 << y) != 0 {
                    triples.push([3 * x as u64 + 2, 100, 3 * y + 2]);
                }
            }
            // Outgoing edges to sinks and incoming edges from sources
            // in the gaps must never be treated as returning walks.
            let x = 3 * x as u64 + 2;
            triples.extend([[x, 100, x + 1], [x - 1, 100, x], [x, 101, x]]);
        }
        for k in 0..3 {
            let through = reach[k];
            for row in &mut reach {
                if *row & (1 << k) != 0 {
                    *row |= through
                }
            }
        }
        fixture(&triples, &budget, |ctx| {
            let graph = Support::build(ctx, TermId(100), Policy::Components, None).unwrap();
            for k in 1..=4 {
                // Enumerate all assignments to every slot. Repeated IDs
                // are legal even when these are distinct SPARQL slots.
                let mut want = Vec::new();
                for code in 0..3usize.pow((k + 1) as u32) {
                    let ids: Vec<_> = (0..=k)
                        .rev()
                        .map(|i| code / 3usize.pow(i as u32) % 3)
                        .collect();
                    if ids.windows(2).all(|v| mask & (1 << (3 * v[0] + v[1])) != 0)
                        && reach[ids[k]] & (1 << ids[0]) != 0
                    {
                        want.push(ids);
                    }
                }
                let mut got = Vec::new();
                graph
                    .paths(
                        k,
                        || {},
                        |ids| {
                            got.push(ids.iter().map(|id| id.0 as usize / 3).collect::<Vec<_>>());
                            Some(())
                        },
                    )
                    .unwrap();
                assert_eq!(graph.walk_count(ctx, k), Some(want.len() as u64));
                for plan in METHODS {
                    assert_eq!(
                        Partition::count(ctx, TermId(100), k, plan, None),
                        Some(want.len() as u64),
                        "{plan:?}, bits {mask}, depth {k}"
                    );
                }
                assert_eq!(got, want, "bits {mask}, depth {k}");
            }
        });
    }
}

#[test]
fn separating_the_two_cyclic_components_removes_every_crossing_edge() {
    let budget = MemoryBudget::new(65536);
    let triples = [
        [1, 8, 3],
        [3, 8, 1],
        [2, 8, 4],
        [4, 8, 2],
        [1, 8, 2],
        [3, 8, 4],
        [3, 8, 5],
        [5, 8, 4],
        [6, 8, 6],
    ];
    fixture(&triples, &budget, |ctx| {
        for (policy, nodes, edges) in [
            (Policy::Domain, 6, 9),
            (Policy::Vertices, 5, 7),
            (Policy::Components, 5, 5),
        ] {
            let graph = Support::build(ctx, TermId(8), policy, None).unwrap();
            assert_eq!((graph.ids.len(), graph.ends.len()), (nodes, edges));
        }
    });
}

#[test]
fn every_failed_stage_and_cancelled_traversal_returns_its_reservation() {
    let edges: Vec<_> = (1..=8)
        .flat_map(|x| (1..=8).map(move |y| [x, 8, y]))
        .collect();
    let budget = MemoryBudget::new(65536);
    for free in (0..=2048).step_by(8) {
        fixture(&edges, &budget, |ctx| {
            let held = budget.try_charge(budget.limit() - free).unwrap();
            let graph = Support::build(ctx, TermId(8), Policy::Components, None);
            if let Some(g) = graph {
                assert_eq!(g.ends.len(), 64);
            } else {
                assert!(free < 2048);
            }
            drop(held);
        });
    }
    let result = std::panic::catch_unwind(|| {
        let stop = Interrupt::new();
        fixture(&edges, &budget, |ctx| {
            let graph = Support::build(ctx, TermId(8), Policy::Components, None).unwrap();
            graph
                .paths(
                    6,
                    || stop.check(),
                    |_| {
                        stop.cancel();
                        Some(())
                    },
                )
                .unwrap();
        });
    });
    assert!(result.unwrap_err().is::<crate::limits::Interrupted>());
    assert_eq!(budget.used(), 0);
    fixture(&edges, &budget, |ctx| {
        assert_eq!(
            Support::build(ctx, TermId(8), Policy::Components, None)
                .unwrap()
                .ends
                .len(),
            64
        );
    });
}

#[test]
fn count_can_cover_a_product_that_would_not_fit_and_declines_overflow() {
    let edges: Vec<_> = (1..=8)
        .flat_map(|x| (1..=8).map(move |y| [x, 8, y]))
        .collect();
    let budget = MemoryBudget::new(2048);
    fixture(&edges, &budget, |ctx| {
        let graph = Support::build(ctx, TermId(8), Policy::Components, None).unwrap();
        // 8^(20+1) fits. 8^(21+1) does not. A wrapped integer cannot
        // be used as a cardinality certificate.
        assert_eq!(graph.walk_count(ctx, 20), Some(1 << 63));
        assert!(graph.walk_count(ctx, 21).is_none());
        drop(graph);
        for plan in METHODS {
            assert_eq!(
                Partition::count(ctx, TermId(8), 20, plan, None),
                Some(1 << 63)
            );
            assert_eq!(Partition::count(ctx, TermId(8), 21, plan, None), None);
        }
    });
}

#[test]
fn a_long_negative_chain_fits_in_a_small_packed_workspace() {
    let triples: Vec<_> = (1..=2049).map(|i| [i, 8, i + 1]).collect();
    let budget = MemoryBudget::new(65536);
    fixture(&triples, &budget, |ctx| {
        assert!(Support::build(ctx, TermId(8), Policy::Components, None).is_none());
        assert_eq!(budget.used(), 0);
        let graph = Support::build(ctx, TermId(8), Policy::Packed, None).unwrap();
        assert!(graph.ids.is_empty());
        assert_eq!(graph.walk_count(ctx, 6), Some(0));
    });
}

#[test]
fn compact_certificates_fit_when_the_dense_target_vector_does_not() {
    let edges: Vec<_> = (1..=8)
        .flat_map(|x| (1..=8).map(move |y| [x, 8, y]))
        .collect();
    let budget = MemoryBudget::new(800);
    fixture(&edges, &budget, |ctx| {
        assert!(Support::build(ctx, TermId(8), Policy::Count, None).is_none());
        assert_eq!(
            Partition::count(ctx, TermId(8), 6, Plan::Grouped, None),
            None
        );
        for plan in [Plan::Regular, Plan::Interval, Plan::Compressed] {
            assert_eq!(
                Partition::count(ctx, TermId(8), 6, plan, None),
                Some(1 << 21)
            );
            assert_eq!(budget.used(), 0);
        }
    });
}

#[test]
fn contiguous_postings_at_the_id_ceiling_and_external_edges() {
    let top = u64::MAX;
    let xs = [top - 2, top - 1, top];
    let mut edges = Vec::new();
    for x in xs {
        for y in xs {
            edges.push([x, 1, y])
        }
    }
    // This row is dense but only two of its targets are internal.
    edges.extend([
        [4, 1, 4],
        [4, 1, 5],
        [4, 1, 6],
        [5, 1, 4],
        [5, 1, 5],
        [6, 1, 6],
    ]);
    let budget = MemoryBudget::new(65536);
    fixture(&edges, &budget, |ctx| {
        for plan in METHODS {
            assert_eq!(
                Partition::count(ctx, TermId(1), 3, plan, None),
                Some(81 + 16 + 1),
                "{plan:?}"
            );
        }
    });
}

#[test]
fn an_irregular_component_with_a_hole_must_restart_without_losing_sparse_targets() {
    let edges = [
        [1, 8, 1],
        [1, 8, 3],
        [2, 8, 1],
        [3, 8, 1],
        [3, 8, 2],
        [3, 8, 3],
        [1, 9, 2],
    ];
    let budget = MemoryBudget::new(65536);
    fixture(&edges, &budget, |ctx| {
        let plain = Support::build(ctx, TermId(8), Policy::Count, None).unwrap();
        for k in 1..=9 {
            for plan in METHODS {
                assert_eq!(
                    Partition::count(ctx, TermId(8), k, plan, None),
                    plain.walk_count(ctx, k),
                    "{plan:?}, depth {k}"
                );
            }
        }
    });
}
