use super::*;
use crate::{Interrupt, MemoryBudget, bgp::sorted_probe_tests::Triples};
use orbit::Method;
use transpose::Mode;

const PROJECTIONS: [Mode; 3] = [Mode::Transpose, Mode::Selective, Mode::Hybrid];

const METHODS: [Method; 5] = [
    Method::Chain,
    Method::Cover,
    Method::Recover,
    Method::Reciprocal,
    Method::Orbit,
];

fn shape(reverse: bool) -> Suffix {
    Suffix {
        walk: Walk {
            predicate: Some(TermId(8)),
            reverse,
            zero: true,
            once: false,
        },
        edge: TermId(9),
        columns: [0, 1, 2],
        width: 3,
        unit: 48,
    }
}

/// Enumerate a plain BFS over the full graph domain and scan the suffix
/// independently for every new endpoint. This also fixes expected order.
fn reference(data: &[[u64; 3]], reverse: bool) -> Vec<Row> {
    let mut out = Vec::new();
    for start in 1..=6 {
        let mut queue = vec![start];
        let mut i = 0;
        while i < queue.len() {
            let k = queue[i];
            let mut next = Vec::new();
            for &[s, p, t] in data {
                if p == 9 && s == k {
                    out.push(vec![TermId(start), TermId(k), TermId(t)]);
                }
                let (a, b) = if reverse { (t, s) } else { (s, t) };
                if p == 8 && a == k && !queue.contains(&b) {
                    next.push(b);
                }
            }
            next.sort_unstable();
            queue.extend(next);
            i += 1;
        }
    }
    out
}

#[test]
fn all_three_vertex_steps_keep_identity_overlap_and_hidden_witnesses_in_order() {
    let budget = MemoryBudget::new(65536);
    for mask in 0..512 {
        // Unequal suffix degrees, an isolated key, a subject-only start,
        // an object-only start under reversal and an unrelated predicate.
        let mut data = vec![[5, 8, 1], [2, 8, 6], [4, 9, 22], [4, 10, 1]];
        for s in 1..=3 {
            for t in 1..=3 {
                if mask & (1 << (3 * (s - 1) + t - 1)) != 0 {
                    data.push([s, 8, t]);
                }
                if t <= s {
                    data.push([s, 9, 20 + t]);
                }
            }
        }
        let graph = Triples::new(&data);
        let scope = Scope {
            graph: &graph,
            budget: Some(&budget),
            interrupt: None,
        };
        for reverse in [false, true] {
            let query = shape(reverse);
            let expected = reference(&data, reverse);
            for plan in [Plan::Witness, Plan::Overlap] {
                assert_eq!(
                    query.rows(&scope, plan).unwrap(),
                    expected,
                    "{mask} {reverse}"
                );
                assert_eq!(budget.used(), 0);
            }
            let n = expected.len() as u64;
            for method in METHODS {
                assert_eq!(
                    query.orbit(&scope, 7, method, None),
                    Some(n),
                    "{mask} {reverse} {}",
                    method.label()
                );
            }
            for projection in PROJECTIONS {
                assert_eq!(
                    query.aggregate(&scope, Plan::Transpose(projection)),
                    Some(n),
                    "{mask} {reverse}"
                );
                assert_eq!(budget.used(), 0);
            }
            assert!(query.one_step(&scope, 7).unwrap() <= n);
            assert_eq!(query.backwards(&scope, 7, None), Some(n));
            for compact in [false, true] {
                assert_eq!(query.lazy(&scope, 7, compact, None), Some(n));
            }
            assert_eq!(
                pivot::count_union(&scope, query.incoming(), TermId(8), TermId(9), 7, None),
                Some(n)
            );
            assert_eq!(budget.used(), 0);
        }
    }
}

#[test]
fn pivot_union_counts_repeated_leaves_cycles_and_maximum_ids_only_once() {
    let m = u64::MAX;
    let triples = [
        [m, 8, 1],
        [m, 8, 2],
        [m, 8, 3],
        [2, 8, 1],
        [3, 8, 1],
        [1, 8, 2],
        [1, 8, 1],
        [1, 9, 2],
        [1, 9, 3],
        [4, 9, 3],
    ];
    let graph = Triples::new(&triples);
    let budget = MemoryBudget::new(32768);
    let scope = Scope {
        graph: &graph,
        budget: Some(&budget),
        interrupt: None,
    };
    let query = shape(false);
    for method in METHODS {
        assert_eq!(query.orbit(&scope, 3, method, None), Some(9));
    }
    for plan in [
        Plan::Compact,
        Plan::Lazy,
        Plan::Count,
        Plan::Pivot,
        Plan::Transpose(Mode::Transpose),
    ] {
        assert_eq!(query.aggregate(&scope, plan), Some(9));
    }
    assert_eq!(budget.used(), 0);
}

#[test]
fn every_refused_stage_releases_memory_and_cancelled_search_never_publishes_rows() {
    let data = [[1, 8, 2], [2, 8, 1], [1, 9, 4], [2, 9, 4], [2, 9, 5]];
    let graph = Triples::new(&data);
    let budget = MemoryBudget::new(65536);
    let query = shape(false);
    for available in (0..=8192).step_by(47) {
        let reservation = budget.try_charge(budget.limit() - available).unwrap();
        let scope = Scope {
            graph: &graph,
            budget: Some(&budget),
            interrupt: None,
        };
        for method in METHODS {
            if let Some(n) = query.orbit(&scope, 3, method, None) {
                assert_eq!(n, 6);
            }
        }
        for plan in [
            Plan::Compact,
            Plan::Lazy,
            Plan::Pivot,
            Plan::Count,
            Plan::Transpose(Mode::Transpose),
        ] {
            if let Some(n) = query.aggregate(&scope, plan) {
                assert_eq!(n, 6);
            }
        }
        if let Some(rows) = query.rows(&scope, Plan::Witness) {
            assert_eq!(rows.len(), 6);
        }
        drop(reservation);
        assert_eq!(budget.used(), 0);
    }
    for plan in [
        Plan::Transpose(Mode::Transpose),
        Plan::Transpose(Mode::Selective),
        Plan::Transpose(Mode::Hybrid),
        Plan::Orbit(Method::Orbit),
        Plan::Orbit(Method::Chain),
        Plan::Orbit(Method::Cover),
        Plan::Orbit(Method::Recover),
        Plan::Orbit(Method::Reciprocal),
        Plan::Compact,
        Plan::Lazy,
        Plan::Count,
        Plan::Pivot,
        Plan::Overlap,
        Plan::Witness,
    ] {
        let result = std::panic::catch_unwind(|| {
            let stop = Interrupt::new();
            stop.cancel();
            let scope = Scope {
                graph: &graph,
                budget: Some(&budget),
                interrupt: Some(&stop),
            };
            if !matches!(plan, Plan::Witness | Plan::Overlap) {
                query.aggregate(&scope, plan);
            } else {
                query.rows(&scope, plan);
            }
        });
        assert!(result.unwrap_err().is::<crate::limits::Interrupted>());
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn pivot_declines_excess_work_and_scalar_fallback_remains_exact() {
    let data = (1..=18)
        .flat_map(|s| (1..=18).map(move |t| [s, 8, t]).chain([[s, 9, 19]]))
        .collect::<Vec<_>>();
    let graph = Triples::new(&data);
    let scope = Scope {
        graph: &graph,
        budget: None,
        interrupt: None,
    };
    assert!(pivot::count_union(&scope, Perm::Pos, TermId(8), TermId(9), 18, None).is_none());
    assert!(shape(false).lazy(&scope, 18, false, None).is_none());
    for plan in [Plan::Pivot, Plan::Lazy, Plan::Compact] {
        assert_eq!(shape(false).aggregate(&scope, plan), Some(324));
    }
}

#[test]
fn every_four_vertex_step_matches_weighted_transitive_closure() {
    for bits in 0..(1_u32 << 16) {
        let mut data = Vec::new();
        let mut reach = [0u32; 4];
        for (i, row) in reach.iter_mut().enumerate() {
            let targets = (bits >> (4 * i)) & 15;
            *row = targets | (1 << i);
            for j in 0..4 {
                if targets & (1 << j) != 0 {
                    data.push([i as u64 + 1, 8, j + 1])
                }
            }
            for endpoint in 0..=i {
                data.push([i as u64 + 1, 9, 20 + endpoint as u64]);
            }
        }
        for k in 0..4 {
            let via = reach[k];
            for row in &mut reach {
                if *row & (1 << k) != 0 {
                    *row |= via
                }
            }
        }
        let expected = (0..4)
            .map(|j| (j + 1) * reach.iter().filter(|&&r| r & (1 << j) != 0).count() as u64)
            .sum::<u64>();
        let graph = Triples::new(&data);
        let scope = Scope {
            graph: &graph,
            budget: None,
            interrupt: None,
        };
        assert_eq!(
            shape(false).orbit(&scope, 10, Method::Orbit, None),
            Some(expected),
            "mask {bits}"
        );
        for compact in [false, true] {
            assert_eq!(
                shape(false).lazy(&scope, 10, compact, None),
                Some(expected),
                "mask {bits}"
            );
        }
        assert_eq!(
            pivot::count_union(&scope, Perm::Pos, TermId(8), TermId(9), 10, None),
            Some(expected),
            "mask {bits}"
        );
    }
}

#[test]
fn lazy_skips_both_inactive_targets_and_a_leaf_range_larger_than_the_budget() {
    let mut data = vec![[1, 9, 2], [1, 9, 3], [2, 8, 1], [1, 8, 2]];
    for i in 0..700 {
        data.push([100 + i, 8, 1]);
        data.push([900 + i, 8, 1700 + i]);
    }
    let graph = Triples::new(&data);
    let budget = MemoryBudget::new(4096);
    let scope = Scope {
        graph: &graph,
        budget: Some(&budget),
        interrupt: None,
    };
    let query = shape(false);
    assert!(pivot::count_union(&scope, Perm::Pos, TermId(8), TermId(9), 2, None).is_none());
    assert!(query.backwards(&scope, 2, None).is_none());
    for compact in [false, true] {
        assert_eq!(query.lazy(&scope, 2, compact, None), Some(1404));
        assert!(query.lazy(&scope, u64::MAX, compact, None).is_none());
    }
    assert_eq!(budget.used(), 0);
}

#[test]
fn linked_frontier_reuses_only_a_small_geometrically_growing_allocation() {
    // Every root needs all 40 cycle postings and an arbitrary number of
    // leaves. Duplicate transitions test the implicit stack's membership.
    let mut data = Vec::new();
    for i in 1..=40 {
        data.extend([[i, 8, i % 40 + 1], [i, 8, (i + 1) % 40 + 1]]);
        for j in 1..=100 {
            data.push([1000 + j, 8, i]);
        }
        if i <= 3 {
            data.push([i, 9, 500]);
        }
    }
    let graph = Triples::new(&data);
    for bytes in [1535, 1536] {
        let budget = MemoryBudget::new(bytes);
        let scope = Scope {
            graph: &graph,
            budget: Some(&budget),
            interrupt: None,
        };
        let query = shape(false);
        assert_eq!(
            query.lazy(&scope, 3, true, None),
            (bytes >= 1536).then_some(420)
        );
        assert_eq!(query.lazy(&scope, 3, false, None), None);
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn excessive_registry_shifts_cancel_compaction_without_losing_the_answer() {
    let mut data = vec![[1, 9, 2]];
    // 200 keys arrive in decreasing order. The active edges and result
    // would fit, but quadratic movement exceeds the shift allowance.
    for i in 1..=200 {
        let pair = [if i == 1 { 200 } else { i - 1 }, 8, i];
        data.push(pair);
    }
    let graph = Triples::new(&data);
    let budget = MemoryBudget::new(65536);
    let scope = Scope {
        graph: &graph,
        budget: Some(&budget),
        interrupt: None,
    };
    let query = shape(false);
    assert_eq!(query.lazy(&scope, 1, true, None), None);
    assert_eq!(query.lazy(&scope, 1, false, None), Some(200));
    assert_eq!(query.aggregate(&scope, Plan::Compact), Some(200));
    assert_eq!(budget.used(), 0);
}

#[test]
fn a_long_private_chain_and_a_closed_cycle_fit_without_their_vertex_sets() {
    for cycle in [false, true] {
        let n = 32_768;
        let mut data = (1..n).map(|i| [i, 8, i + 1]).collect::<Vec<_>>();
        data.extend([[n, 9, 99], [n, 9, 100], [n + 1, 9, 101]]);
        if cycle {
            data.push([n, 8, 1]);
        }
        let graph = Triples::new(&data);
        let budget = MemoryBudget::new(512);
        let scope = Scope {
            graph: &graph,
            budget: Some(&budget),
            interrupt: None,
        };
        for method in [Method::Chain, Method::Cover, Method::Recover, Method::Orbit] {
            assert_eq!(shape(false).orbit(&scope, 3, method, None), Some(2 * n + 1));
            assert_eq!(budget.used(), 0);
        }
        assert!(shape(false).lazy(&scope, 3, true, None).is_none());
        assert!(shape(false).backwards(&scope, 3, None).is_none());
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn certify_weighted_roots_on_a_lasso_and_an_interior_chain_anchor() {
    let budget = MemoryBudget::new(512);
    // 1 <- 2 <- 3 <- 4 <- 3. The starts per key are 4, 3, 2 and 2.
    // 1 -> 3 -> 2 -> 4. First overlap key 2 needs a forward extension.
    for (edges, expected) in [
        (
            vec![[2, 8, 1], [3, 8, 2], [4, 8, 3], [3, 8, 4]],
            4 + 6 + 6 + 8,
        ),
        (vec![[1, 8, 3], [3, 8, 2], [2, 8, 4]], 1 + 6 + 6 + 16),
    ] {
        let mut data = edges;
        for id in 1..=4 {
            for j in 1..=id {
                data.push([id, 9, 20 + j]);
            }
        }
        // Unrelated vertices, including a nonfunctional component.
        data.extend([[101, 8, 104], [102, 8, 104], [104, 8, 101]]);
        let graph = Triples::new(&data);
        let scope = Scope {
            graph: &graph,
            budget: Some(&budget),
            interrupt: None,
        };
        for method in METHODS {
            assert_eq!(shape(false).orbit(&scope, 10, method, None), Some(expected));
            assert_eq!(budget.used(), 0);
        }
    }
}

#[test]
fn a_nonreciprocal_neighbor_and_partial_cover_cannot_inherit_a_count() {
    let mut data = vec![[1, 8, 2], [2, 8, 1], [2, 8, 3], [4, 8, 3], [u64::MAX, 8, 1]];
    data.extend([[1, 9, 21], [2, 9, 21], [3, 9, 21], [3, 9, 22]]);
    let graph = Triples::new(&data);
    let scope = Scope {
        graph: &graph,
        budget: None,
        interrupt: None,
    };
    for method in METHODS {
        // R(1) = R(2) = {1, 2, max}. R(3) additionally contains 3 and 4.
        assert_eq!(shape(false).orbit(&scope, 4, method, None), Some(16));
        assert!(shape(false).orbit(&scope, u64::MAX, method, None).is_none());
    }
}

#[test]
fn a_single_residual_key_can_be_recovered_without_replaying_the_cycle() {
    // Distinct incoming keys are 1..=100 plus the largest possible key.
    // A 512-byte budget cannot fit the cycle's compact posting frontier.
    let mut data = Vec::new();
    for id in 1..=100 {
        data.extend([[id, 8, id % 100 + 1], [id, 9, 500]]);
    }
    data.extend([[101, 8, u64::MAX], [u64::MAX, 9, 501], [u64::MAX, 9, 502]]);
    let graph = Triples::new(&data);
    let budget = MemoryBudget::new(512);
    let scope = Scope {
        graph: &graph,
        budget: Some(&budget),
        interrupt: None,
    };
    let query = shape(false);
    assert_eq!(query.orbit(&scope, 102, Method::Cover, None), None);
    for method in [Method::Recover, Method::Orbit] {
        assert_eq!(query.orbit(&scope, 102, method, None), Some(10_004));
        assert_eq!(budget.used(), 0);
    }

    // Two missing keys cannot be combined using their exclusive-or. Their
    // apparent singleton under XOR is itself a genuine covered key.
    data.extend([[102, 8, u64::MAX - 1], [u64::MAX - 1, 9, 503]]);
    let both = Triples::new(&data);
    for method in [Method::Recover, Method::Orbit] {
        let tight = Scope {
            graph: &both,
            ..scope
        };
        assert_eq!(query.orbit(&tight, 103, method, None), None);
        let loose = Scope {
            budget: None,
            ..tight
        };
        // The compact work guard may also decline. The fallback must
        // return the original bag, including both disjoint witnesses.
        assert_eq!(query.aggregate(&loose, Plan::Orbit(method)), Some(10_006));
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn two_tails_sharing_a_cycle_straddle_brent_checkpoint_boundaries() {
    let query = shape(false);
    let budget = MemoryBudget::new(512);
    for n in [64, 65, 128, 129] {
        // The first tail certifies itself and the entire cycle. Recover
        // the other tail, whose reverse walk traverses the same cycle.
        let mut data = vec![[3, 8, 1], [3, 8, 2], [1, 9, 500], [2, 9, 500]];
        for i in 0..n {
            data.extend([[3 + i, 8, 3 + (i + 1) % n], [3 + i, 9, 500]]);
        }
        let graph = Triples::new(&data);
        let scope = Scope {
            graph: &graph,
            budget: Some(&budget),
            interrupt: None,
        };
        let expected = n * n + 2 * (n + 1);
        for method in [Method::Recover, Method::Orbit] {
            let (actual, lines) = crate::plan_trace::capture(|| {
                let mut trace = Diagnostics::open().unwrap();
                let answer = query.orbit(&scope, n + 2, method, Some(&mut trace));
                trace.finish(method.label(), usize::from(answer.is_some()));
                answer
            });
            assert_eq!(actual, Some(expected), "cycle {n}");
            // A tail of one and period n repeats a checkpoint after P-1+n
            // hops. Recovery pays twice for discovery, then 2n+2 for
            // weighted replay and the last suffix degree.
            let probes = 4 * n.next_power_of_two() + 8 * n + 2;
            let trace = lines.join(" ");
            assert!(
                trace.contains(&format!("orbit_probes={probes} ")),
                "{trace}"
            );
            assert!(trace.contains("recovered_roots=1 "), "{trace}");
            assert_eq!(budget.used(), 0);
        }
    }
}

#[test]
fn sparse_predecessors_preserve_full_leaf_postings_and_aliased_suffix_weights() {
    let n = 64;
    let mut data = Vec::new();
    for i in 1..=n {
        let x = 100 + i;
        let hub = 200 + i;
        data.extend([
            [i, 8, x],
            [x, 8, hub],
            [hub, 8, 300 + i],
            [hub, 9, 401],
            [hub, 9, 402],
        ]);
        for j in 1..=n {
            data.push([1000 + n * i + j, 8, hub]);
        }
    }
    let graph = Triples::new(&data);
    let budget = MemoryBudget::new(16_384);
    let scope = Scope {
        graph: &graph,
        budget: Some(&budget),
        interrupt: None,
    };
    for projection in PROJECTIONS {
        for (q, expected) in [(9, 2 * n * (n + 3)), (8, n * (2 * n + 6))] {
            let mut query = shape(false);
            query.edge = TermId(q);
            let (actual, lines) =
                crate::plan_trace::capture(|| query.aggregate(&scope, Plan::Transpose(projection)));
            assert_eq!(actual, Some(expected));
            assert_eq!(budget.used(), 0);
            let trace = lines.join(" ");
            for key in [
                "strategy=open-transpose",
                "transpose_passes=2",
                "transpose_keys=128",
                "transpose_edges=128",
                "transpose_bytes=2048",
                "induced_seeks=0",
                "transpose_declined=false",
            ] {
                assert!(trace.contains(key), "missing {key} in {trace}");
            }
        }
    }
}

#[test]
fn a_wide_active_source_declines_during_sizing_and_the_retry_fits() {
    let mut data = vec![[2, 8, 1], [100, 9, 7]];
    for i in 100..600 {
        data.push([1, 8, i]);
    }
    let graph = Triples::new(&data);
    let budget = MemoryBudget::new(2048);
    let scope = Scope {
        graph: &graph,
        budget: Some(&budget),
        interrupt: None,
    };
    for projection in PROJECTIONS {
        let (answer, lines) = crate::plan_trace::capture(|| {
            shape(false).aggregate(&scope, Plan::Transpose(projection))
        });
        let trace = lines.join(" ");
        assert_eq!(answer, Some(3));
        assert_eq!(budget.used(), 0);
        assert!(trace.contains("transpose_declined=true"), "{trace}");
        assert!(trace.contains("transpose_bytes=0"), "{trace}");
        if projection == Mode::Transpose {
            assert!(trace.contains("transpose_passes=1"), "{trace}");
            assert!(trace.contains("transpose_edges=500"), "{trace}");
        } else {
            assert!(trace.contains("transpose_passes=0"), "{trace}");
        }
    }
}
