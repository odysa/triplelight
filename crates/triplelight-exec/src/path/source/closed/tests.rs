use super::*;
use crate::{Interrupt, MemoryBudget, Options, bgp::sorted_probe_tests::Triples, views::Views};

fn fixture(triples: &[[u64; 3]], budget: &MemoryBudget, run: impl FnOnce(&Ctx<'_, Triples>)) {
    let snap = Triples::new(triples);
    let query = triplelight_sparql::Query::Ask {
        dataset: None,
        pattern: GraphPattern::Bgp {
            patterns: Vec::new(),
        },
        base_iri: None,
    };
    let opts = Options {
        memory_budget: Some(budget),
        ..Options::default()
    };
    let views = Views::new(None, &snap, None, None, &[]).unwrap();
    let ctx = Ctx::for_query(
        &snap,
        None,
        &views,
        Vec::new(),
        &query,
        &opts,
        crate::udf::QueryExtensions::default(),
        Default::default(),
    );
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
            let graph = ctx.support(TermId(100), Policy::Components, None).unwrap();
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
                        |ranks| {
                            got.push(
                                ranks
                                    .iter()
                                    .map(|&i| graph.ids[i].0 as usize / 3)
                                    .collect::<Vec<_>>(),
                            );
                            Some(())
                        },
                    )
                    .unwrap();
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
            let graph = ctx.support(TermId(8), policy, None).unwrap();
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
            let graph = ctx.support(TermId(8), Policy::Components, None);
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
            let graph = ctx.support(TermId(8), Policy::Components, None).unwrap();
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
            ctx.support(TermId(8), Policy::Components, None)
                .unwrap()
                .ends
                .len(),
            64
        );
    });
}
