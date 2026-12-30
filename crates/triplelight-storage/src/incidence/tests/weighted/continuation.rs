use super::*;

// Eleven positive PSO positions, three matching labels, 23 output rows.
// Long internal gaps occur before and after the desired address.
fn gaps(name: &str) -> (Fixture, Vec<Row>) {
    let outer = (0..1024)
        .map(|s| {
            let obj = match s {
                0 | 122 | 420 | 427 => 31,
                1 | 400 | 422 => 32,
                120 | 126 | 410 | 423 => 33,
                _ => 30,
            };
            (s, obj)
        })
        .collect();
    fixture(
        name,
        &[
            (3, outer),
            (
                5,
                vec![(0, 31), (0, 32), (0, 33), (1, 31), (1, 33), (2, 33)],
            ),
        ],
    )
}

fn bounded(
    graph: &dyn Snapshot,
    expected: &[Row],
    offset: usize,
    limit: usize,
    admit: bool,
) -> (WeightedPage, Option<usize>) {
    let mut rows = Vec::new();
    let written = Cell::new(0usize);
    let mut asked = None;
    let page = graph
        .visit_sparse_pso(
            [id(3), id(5)],
            offset,
            limit,
            &mut |bytes| {
                assert!(bytes > 0 && bytes.is_multiple_of(16));
                assert!(asked.replace((bytes, written.get())).is_none());
                admit
            },
            &|| {},
            &mut |i, row| {
                assert_eq!(i, rows.len());
                rows.push(row);
                written.set(rows.len());
            },
        )
        .unwrap()
        .unwrap();
    let start = offset.min(expected.len());
    let end = start.saturating_add(limit).min(expected.len());
    assert_eq!(rows, expected[start..end]);
    assert_eq!(page.rows, rows.len());
    assert_eq!(page.skipped, start);
    assert_eq!(page.scratch_denied, asked.is_some() && !admit);
    assert_eq!(page.scratch, asked.filter(|_| admit).map_or(0, |v| v.0));
    assert_eq!(page.frontier_rows > 0, page.frontier_labels > 0);
    assert_eq!(page.frontier_rows > 0, page.frontier_slots > 0);
    assert_eq!(page.scratch > 0, page.windows > 0 || page.frontier_rows > 0);
    assert!(page.frontier_rows <= page.rows as u64);
    (page, asked.map(|v| v.1))
}

#[test]
fn lazy_and_reused_heap_exhaust_offsets_and_declines() {
    let (tmp, triples) = gaps("bounded-gaps");
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    let all = oracle(&triples, [3, 5]);
    assert_eq!(all.len(), 23);
    for offset in (0..=all.len()).chain([usize::MAX]) {
        for limit in [0, 1, 2, 5, 13, usize::MAX] {
            for admit in [true, false] {
                let (page, _) = bounded(&graph, &all, offset, limit, admit);
                assert!(page.scratch <= 48);
                if admit {
                    // G=3 and S=8. Includes both address work and replay.
                    assert!(page.outer <= 3 * 3 + 4 * 8 + page.rows as u64);
                    assert!(page.groups <= 4 * 3 + 2 * 8);
                    assert!(page.frontier_slots <= 8 + 3 + page.frontier_rows);
                }
            }
        }
    }
    let (head, late) = bounded(&graph, &all, 0, 100, true);
    assert_eq!(late, Some(3));
    assert_eq!(head.windows, 0);
    assert_eq!(head.frontier_labels, 3);
    assert_eq!(head.frontier_rows, 9);
    let (middle, early) = bounded(&graph, &all, 9, 100, true);
    assert_eq!(early, Some(0));
    assert!(middle.windows > 0 && middle.frontier_rows > 0);
    assert_eq!(middle.scratch, 48);
    let (last, _) = bounded(&graph, &all, 22, 100, true);
    assert!(last.outer <= 12);
    assert_eq!(last.frontier_rows, 0);
    let (rejected, _) = bounded(&graph, &all, 0, 100, false);
    assert!(rejected.scratch_denied);
    // Even without a heap, stop at slot 427 once all 23 rows are known.
    assert_eq!(rejected.outer, 429);
}

#[test]
fn implicit_inverse_crosses_a_zero_interval() {
    let outer = (0..400)
        .map(|s| {
            (
                s,
                if s < 8 {
                    30
                } else if s < 390 {
                    31
                } else {
                    32
                },
            )
        })
        .collect();
    let (tmp, triples) = fixture("bounded-unit", &[(3, outer), (5, vec![(0, 30), (0, 32)])]);
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    let all = oracle(&triples, [3, 5]);
    let (page, _) = bounded(&graph, &all, 0, usize::MAX, true);
    assert_eq!(page.frontier_labels, 1);
    assert_eq!(page.frontier_rows, 10);
    assert_eq!(page.frontier_slots, 10);
}

#[test]
fn dense_replay_and_dead_suffix_do_not_allocate_a_frontier() {
    let outer = (0..128).map(|s| (s, 30 + s % 2)).collect();
    let (tmp, triples) = fixture(
        "bounded-dense",
        &[(3, outer), (5, vec![(0, 30), (0, 31), (1, 31)])],
    );
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    let all = oracle(&triples, [3, 5]);
    for offset in [0, 1, 97, 191, 192] {
        let (page, _) = bounded(&graph, &all, offset, 200, true);
        let (ordinary, _) = compare(&graph, [3, 5], &all, offset, 200, true);
        assert_eq!(page, ordinary);
    }
    let outer = (0..128)
        .map(|s| (s, if s == 0 { 30 } else { 31 }))
        .collect();
    let (tmp, triples) = fixture("bounded-dead", &[(3, outer), (5, vec![(0, 30)])]);
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    let all = oracle(&triples, [3, 5]);
    let (page, _) = bounded(&graph, &all, 0, 200, true);
    assert_eq!(page.outer, 3);
    assert_eq!(page.scratch, 0);
}

#[test]
fn cancelled_after_prefix_before_successor_output() {
    let (tmp, _) = gaps("bounded-cancel");
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    let rows = Cell::new(0);
    let requested = Cell::new(false);
    let result = std::panic::catch_unwind(AssertUnwindSafe(|| {
        graph
            .visit_sparse_pso(
                [id(3), id(5)],
                0,
                100,
                &mut |_| {
                    requested.set(true);
                    true
                },
                &|| assert!(!requested.get()),
                &mut |i, _| rows.set(i + 1),
            )
            .unwrap()
    }));
    assert!(result.is_err() && requested.get());
    assert_eq!(rows.get(), 3);
}

#[test]
fn self_join_preserves_diagonals_and_projection_multiplicity() {
    let (tmp, triples) = skew("bounded-diagonal");
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    let all = oracle(&triples, [3, 3]);
    for offset in [0, 2, 7, 87, 173, 174, usize::MAX] {
        let mut rows = Vec::new();
        let page = graph
            .visit_sparse_pso(
                [id(3); 2],
                offset,
                200,
                &mut |_| true,
                &|| {},
                &mut |_, row| rows.push(row),
            )
            .unwrap()
            .unwrap();
        assert_eq!(rows, all[offset.min(all.len())..]);
        assert_eq!(page.frontier_rows, 0);
    }
}

#[test]
fn zero_baseline_bounds_storage_when_a_cheaper_address_would_need_more_cursors() {
    // Two high-degree positives of equal weight. Four singleton zeros
    // cost fewer posting bits than the positives but twice the space.
    let outer = (0..256)
        .map(|s| (s, if s < 4 { 30 + s } else { 40 + s % 2 }))
        .collect();
    let (tmp, triples) = fixture("bounded-cap", &[(3, outer), (5, vec![(0, 40), (0, 41)])]);
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    let all = oracle(&triples, [3, 5]);
    let (work, _) = bounded(&graph, &all, 100, 30, true);
    assert_eq!(work.scratch, 32);
    assert!(work.windows > 0 && work.frontier_rows == 0);
}
