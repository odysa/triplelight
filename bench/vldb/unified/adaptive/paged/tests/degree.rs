use super::*;
use std::collections::BTreeMap;

type Legs = [(u64, bool); 2];
const PLANS: [DegreePlan; 8] = [
    DegreePlan::Separate,
    DegreePlan::Once,
    DegreePlan::Overlap,
    DegreePlan::Infer,
    DegreePlan::Natural,
    DegreePlan::Grouped(crate::adaptive::Grouping::Histogram),
    DegreePlan::Grouped(crate::adaptive::Grouping::Static),
    DegreePlan::Grouped(crate::adaptive::Grouping::Adaptive),
];

fn check(data: &[u8], rows: &[Triple], legs: Legs, plan: DegreePlan) -> (Traffic, DegreeStats) {
    let mut t = Traffic::default();
    let mut file = Archive::open(Cursor::new(data), &mut t).unwrap();
    let mut got = Vec::new();
    let r = degree_join(&mut file, legs, plan, &mut t, |id, m| got.push((id, m))).unwrap();
    let mut expected = BTreeMap::<u64, [u64; 2]>::new();
    for row in rows {
        for (i, (p, rev)) in legs.into_iter().enumerate() {
            if p == row[1] {
                expected.entry(row[2 * usize::from(rev)]).or_default()[i] += 1
            }
        }
    }
    let counts = std::array::from_fn(|i| expected.values().map(|d| d[i]).sum());
    let answer = expected
        .values()
        .map(|d| u128::from(d[0]) * u128::from(d[1]))
        .sum::<u128>();
    assert_eq!(got, expected.into_iter().collect::<Vec<_>>());
    assert_eq!(r.rows, counts);
    assert_eq!(r.joined, answer);
    assert_eq!(
        r.descriptor_rows + r.owner_rows + r.matrix_rows,
        u128::from(counts[0]) + u128::from(counts[1])
    );
    assert_eq!(t.local.decoded, 0);
    (t, r)
}

fn axes(rows: &[Triple], k: usize) -> Vec<u8> {
    let mut data = Vec::new();
    deferred(
        rows.iter().copied().map(Ok),
        &mut data,
        k,
        Plan::Known(rows.len() as u64),
        None,
        Strategy::Anchors,
    )
    .unwrap();
    data
}

#[test]
fn all_two_id_graphs_directions_and_aliasing() {
    let universe: Vec<_> = (0..8u8)
        .map(|i| [4, 2, 1].map(|bit| if i & bit != 0 { u64::MAX } else { 0 }))
        .collect();
    for m in 0..256 {
        let rows: Vec<_> = universe
            .iter()
            .copied()
            .enumerate()
            .filter_map(|(i, r)| (m & (1 << i) != 0).then_some(r))
            .collect();
        let data = axes(&rows, 3);
        for bits in 0..4 {
            for q in [0, u64::MAX] {
                for plan in PLANS {
                    check(&data, &rows, [(0, bits & 1 != 0), (q, bits & 2 != 0)], plan);
                }
            }
        }
    }
}

#[test]
fn opposite_marginals_do_not_need_the_lent_axis_and_full_owners_avoid_matrices() {
    let rows: Vec<_> = (0..128u64)
        .flat_map(|i| (0..4).map(move |j| [u64::MAX - 254 + 2 * i, 2, j]))
        .collect();
    let data = axes(&rows, 128);
    let (a, b) = check(&data, &rows, [(2, false), (2, true)], DegreePlan::Infer);
    assert!(a.schedule.projection.pages > 0);
    assert_eq!(a.leaves, 0);
    assert_eq!(b.owner_rows, 2 * rows.len() as u128);
    let (other, c) = check(&data, &rows, [(2, true); 2], DegreePlan::Infer);
    assert_eq!(other.schedule.projection.pages, 0);
    assert_eq!(other.leaves, 4);
    assert_eq!(c.matrix_rows, 2 * rows.len() as u128);
    assert_eq!(c.joined, 4 * 128 * 128);
    for plan in PLANS {
        check(&data, &rows, [(2, false); 2], plan);
        check(&data, &rows, [(2, false), (3, true)], plan);
    }
}

#[test]
fn constant_subtree_accumulates_degree_without_descending() {
    let rows: Vec<_> = (0..8192u64).map(|o| [u64::MAX, 7, o * 997]).collect();
    let data = axes(&rows, 32);
    let (t, report) = check(&data, &rows, [(7, false); 2], DegreePlan::Infer);
    assert_eq!(report.descriptor_rows, 2 * rows.len() as u128);
    assert_eq!(report.joined, 8192 * 8192);
    assert_eq!(t.leaves, 0);
    assert_eq!(t.schedule.directory_calls, 2);
    assert_eq!(t.schedule.projection.pages, 0);
}

#[test]
fn disjoint_orders_reveal_the_one_read_memory_cost() {
    let n = 8193u64;
    let cap = 64;
    let rows: Vec<_> = (0..n).map(|i| [i, 13, u64::MAX - 2 * i]).collect();
    let (data, _) = packed(&rows, cap, Some(Plan::Known(n)));
    let legs = [(13, false), (13, true)];
    let (once, _) = check(&data, &rows, legs, DegreePlan::Once);
    let (split, report) = check(&data, &rows, legs, DegreePlan::Overlap);
    assert!(report.separated > 0);
    assert_eq!(once.directory + once.images, data.len() as u64);
    assert_eq!(split.images, 2 * once.images);
    assert!(once.schedule.peak_rows >= n as usize);
    assert!(split.schedule.peak_rows <= 2 * cap);
    let diagonal: Vec<_> = (0..n).map(|i| [i, 13, i]).collect();
    let (tied, _) = packed(&diagonal, cap, Some(Plan::Known(n)));
    let (joint, proof) = check(&tied, &diagonal, legs, DegreePlan::Overlap);
    assert_eq!(proof.separated, 0);
    assert_eq!(joint.directory + joint.images, tied.len() as u64);
}

#[test]
fn shared_pages_one_leg_injective_and_unrelated_predicates() {
    let rows: Vec<_> = (0..4096u64)
        .map(|i| [7 * i, if i % 11 == 0 { 0 } else { 1 }, i % 51])
        .collect();
    for n in [1, 63, 64, 65, 4096] {
        let rows = &rows[..n];
        let data = axes(rows, 64);
        for p in [0, 1, 2] {
            for plan in PLANS {
                check(&data, rows, [(1, true), (p, false)], plan);
            }
        }
    }
    let unique: Vec<_> = (0..2048u64).map(|i| [97 * i, 1, i % 277]).collect();
    let data = axes(&unique, 128);
    let (t, r) = check(&data, &unique, [(1, false); 2], DegreePlan::Infer);
    assert_eq!(r.owner_rows, 4096);
    assert_eq!(t.leaves, 0);
    assert_eq!(r.joined, 2048);
}

#[test]
fn one_hole_in_a_rectangle_requires_a_matrix_read() {
    let dense: Vec<_> = (0..32u64)
        .flat_map(|x| (0..8).map(move |y| [x, 9, u64::MAX - 7 + y]))
        .collect();
    let legs = [(9, false), (9, true)];
    let (full, _) = image(&dense, 128);
    let (t, bill) = check(&full, &dense, legs, DegreePlan::Infer);
    assert_eq!(t.leaves, 0);
    assert_eq!(bill.descriptor_rows, 512);
    let mut sparse = dense;
    sparse.remove(202);
    let (hole, _) = image(&sparse, 128);
    let (t, bill) = check(&hole, &sparse, legs, DegreePlan::Infer);
    assert_eq!(t.leaves, 2);
    assert_eq!(bill.matrix_rows, 254);
}

#[test]
fn aliased_and_different_queries_cover_all_layouts_and_plans() {
    let mut rows: Vec<_> = (0..8193u64)
        .map(|i| [i / 5, (i % 5) * 2, i.wrapping_mul(0x9e3779b97f4a7c15)])
        .collect();
    rows.extend([[u64::MAX, 0, 0], [u64::MAX, u64::MAX, u64::MAX]]);
    let n = rows.len() as u64;
    let mut pools = Vec::new();
    grouped(
        rows.iter().copied().map(Ok),
        &mut pools,
        128,
        Plan::Known(n),
        64,
    )
    .unwrap();
    for file in [
        axes(&rows, 128),
        pools,
        packed(&rows, 128, Some(Plan::Known(n))).0,
    ] {
        for q in [0, 2, 7, u64::MAX] {
            for dir in 0..4 {
                let legs = [(0, dir & 1 != 0), (q, dir & 2 != 0)];
                let charges = PLANS.map(|plan| {
                    let (stats, _) = check(&file, &rows, legs, plan);
                    (
                        stats.directory + stats.images,
                        stats.leaves + stats.schedule.directory_calls,
                    )
                });
                for (a, b) in [(1, 2), (2, 0), (3, 2)] {
                    assert!(charges[a].0 <= charges[b].0 && charges[a].1 <= charges[b].1);
                }
            }
        }
    }
}

#[test]
fn direct_degree_merges_match_identical_envelopes_and_aliased_legs() {
    let rows: Vec<_> = (0..1057)
        .map(|i| [65537 * i, 11 + (i / 540), i * 73 % 19])
        .collect();
    for fee in [None, Some(0), Some(64)] {
        let mut data = Vec::new();
        deferred(
            rows.iter().copied().map(Ok),
            &mut data,
            128,
            Plan::Known(rows.len() as u64),
            fee,
            Strategy::Occurrences,
        )
        .unwrap();
        let mut active = false;
        for q in [11, 12, 13] {
            for bits in 0..4 {
                let legs = [(11, bits & 1 != 0), (q, bits & 2 != 0)];
                let (older, _) = check(&data, &rows, legs, DegreePlan::Infer);
                let (new, bill) = check(&data, &rows, legs, DegreePlan::Natural);
                assert_eq!(
                    (older.leaves, older.images, older.directory),
                    (new.leaves, new.images, new.directory)
                );
                assert_eq!(new.schedule.synthesis.rows, 0);
                assert_eq!(older.schedule.synthesis.rows, bill.natural.events);
                active |= bill.natural.active_runs > 0;
            }
        }
        if fee == Some(64) {
            assert!(active);
        }
    }
}
