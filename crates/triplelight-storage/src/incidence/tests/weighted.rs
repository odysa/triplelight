//! Independent ordered-pair oracle over the tiny writer's original triples.
use super::*;
use std::{cell::Cell, panic::AssertUnwindSafe};
use triplelight_core::storage::WeightedPage;

mod continuation;

fn skew(name: &str) -> (Fixture, Vec<Row>) {
    // The 16 x 4-bit inverse exactly fills one word.
    let outer = (0..16)
        .map(|s| {
            (
                s,
                match s {
                    5 | 14 => 31,
                    9 => 32,
                    _ => 30,
                },
            )
        })
        .collect();
    fixture(
        name,
        &[
            (3, outer),
            (
                5,
                vec![(0, 30), (0, 31), (0, 32), (1, 31), (1, 32), (2, 31)],
            ),
            (7, vec![(0, 30)]),
            (9, vec![(0, 31), (1, 31), (2, 32)]),
            (11, vec![(0, 29)]),
        ],
    )
}

fn oracle(triples: &[Row], predicates: [u64; 2]) -> Vec<Row> {
    let mut rows = Vec::new();
    let [a, b] = predicates.map(id);
    for &[s, p, o] in triples {
        for &[t, q, u] in triples {
            if p == a && q == b && o == u {
                rows.push([s, o, t]);
            }
        }
    }
    rows.sort_unstable();
    rows
}

fn compare(
    graph: &dyn Snapshot,
    predicates: [u64; 2],
    expected: &[Row],
    offset: usize,
    limit: usize,
    admit: bool,
) -> (WeightedPage, bool) {
    let mut asked = None;
    let mut actual = Vec::new();
    let work = graph
        .visit_weighted_pso(
            predicates.map(id),
            offset,
            limit,
            &mut |bytes| {
                assert!(bytes > 0 && bytes.is_multiple_of(16));
                assert!(asked.replace(bytes).is_none());
                admit
            },
            &|| {},
            &mut |i, row| {
                assert_eq!(i, actual.len());
                actual.push(row);
            },
        )
        .unwrap()
        .unwrap();
    let start = offset.min(expected.len());
    let end = start.saturating_add(limit).min(expected.len());
    assert_eq!(actual, expected[start..end]);
    assert_eq!(work.rows, actual.len());
    assert_eq!(work.skipped, start);
    assert_eq!(work.scratch, asked.filter(|_| admit).unwrap_or_default());
    assert_eq!(work.slots > 0, work.windows > 0);
    assert_eq!(work.scratch > 0, work.windows > 0);
    assert!(work.windows <= work.slots);
    (work, asked.is_some())
}

#[test]
fn directions_diagonal_missing_keys_and_workspace_decline() {
    let (tmp, triples) = skew("weighted-pairs");
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    for predicates in [
        [3, 3],
        [3, 5],
        [5, 3],
        [3, 7],
        [7, 5],
        [3, 9],
        [3, 11],
        [3, 12],
        [12, 3],
    ] {
        let expected = oracle(&triples, predicates);
        let mut used = false;
        let mut refused = false;
        for offset in (0..=expected.len()).chain([usize::MAX]) {
            for limit in [0, 1, 7, usize::MAX] {
                for admit in [true, false] {
                    let (work, asked) =
                        compare(&graph, predicates, &expected, offset, limit, admit);
                    used |= work.windows > 0;
                    refused |= asked && !admit;
                }
            }
        }
        if matches!(predicates, [3, 3 | 5 | 7]) {
            assert!(used && refused);
        }
    }
}

#[test]
fn direct_head_ranked_middle_direct_tail_and_weight_zero() {
    let (tmp, triples) = skew("weighted-steps");
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    let all = oracle(&triples, [3, 5]);
    let at = |offset| compare(&graph, [3, 5], &all, offset, 1, true).0;
    assert_eq!(at(0).groups, 0);
    let middle = at(10);
    assert_eq!(middle.scratch, 32);
    assert!(middle.windows > 0);
    assert_eq!(at(all.len() - 1).scratch, 0);
    let partial = oracle(&triples, [3, 7]);
    let middle = compare(&graph, [3, 7], &partial, 6, 1, true).0;
    assert_eq!(middle.scratch, 32);
    // Independent square includes every diagonal occurrence.
    let all = oracle(&triples, [3, 3]);
    assert_eq!(all.len(), 13 * 13 + 2 * 2 + 1);
    assert!(all.contains(&[id(5), id(31), id(5)]));
}

#[test]
fn constant_runs_and_cancellation_during_page_output() {
    let pairs = (0..1024).map(|s| (s, 4)).collect();
    let (tmp, _) = fixture("weighted-cancel", &[(3, pairs)]);
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    let p = [id(3); 2];
    let mut last = Vec::new();
    let work = graph
        .visit_weighted_pso(
            p,
            1024 * 1024 - 1,
            usize::MAX,
            &mut |_| panic!("constant address must not allocate"),
            &|| {},
            &mut |_, row| last.push(row),
        )
        .unwrap()
        .unwrap();
    assert_eq!(last, [[id(1023), id(4), id(1023)]]);
    assert_eq!(work.outer, 2);
    let seen = Cell::new(0);
    let interrupted = std::panic::catch_unwind(AssertUnwindSafe(|| {
        graph
            .visit_weighted_pso(
                p,
                0,
                1024,
                &mut |_| panic!("head must not allocate"),
                &|| assert!(seen.get() < 512),
                &mut |i, _| seen.set(i + 1),
            )
            .unwrap()
    }));
    assert!(interrupted.is_err());
    assert_eq!(seen.get(), 512);
}

#[test]
fn missing_predicate_keeps_both_weighted_routes_cold() {
    // ID 1 is present as a subject, so dictionary lookup alone cannot
    // prove that it never occurs as a predicate.
    let (tmp, _) = fixture("weighted-missing", &[(3, vec![(1, 4)])]);
    for visit in [
        IncidenceSnapshot::visit_weighted_pso,
        IncidenceSnapshot::visit_sparse_pso,
    ] {
        for predicates in [[id(1), id(3)], [id(3), id(1)]] {
            let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
            for offset in [0, usize::MAX] {
                let result = visit(
                    &graph,
                    predicates,
                    offset,
                    1,
                    &mut |_| panic!("empty join requested scratch"),
                    &|| {},
                    &mut |_, _| panic!("empty join emitted a row"),
                )
                .unwrap();
                assert_eq!(result, Some(WeightedPage::default()));
                assert_eq!(graph.table.initialized_frames(), 0);
            }
            // Positive control for the cache observation.
            let rows = graph.scan(Perm::Pso, &[id(3)]).next().unwrap().unwrap();
            assert_eq!(rows.len(), 1);
            assert_eq!(graph.table.initialized_frames(), 1);
        }
    }
}

#[test]
fn bad_inner_frame_is_an_error_before_the_first_row() {
    let (tmp, _) = small("weighted-bad-inner");
    let path = tmp.0.join("graph.seg");
    let mut bytes = fs::read(&path).unwrap();
    bytes[0] ^= 1;
    fs::write(path, bytes).unwrap();
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    let err = graph
        .visit_weighted_pso(
            [id(5), id(3)],
            0,
            1,
            &mut |_| panic!("charge before validation"),
            &|| {},
            &mut |_, _| panic!("unverified pair"),
        )
        .unwrap_err();
    assert_eq!(err.kind(), std::io::ErrorKind::InvalidData);
}

#[test]
fn monotone_outer_without_an_inverse_and_absent_middle_weight() {
    let pairs = (0..16)
        .map(|s| (s, 30 + u64::from(s >= 7) + u64::from(s >= 9)))
        .collect();
    let (tmp, triples) = fixture(
        "weighted-monotone",
        &[(3, pairs), (5, vec![(0, 30), (0, 32)])],
    );
    let graph = IncidenceSnapshot::open(&tmp.0).unwrap();
    let expected = oracle(&triples, [3, 5]);
    let mut visited = false;
    for offset in 0..=expected.len() {
        let (work, _) = compare(&graph, [3, 5], &expected, offset, 3, true);
        visited |= work.windows > 0;
    }
    assert!(visited);
}
