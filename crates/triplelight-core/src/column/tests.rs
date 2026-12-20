use super::*;
use std::collections::{BTreeMap, BTreeSet};

type Edges = BTreeSet<(u64, u64)>;

fn batch(e: &[(u64, u64)]) -> io::Result<TripleBatch> {
    Ok(TripleBatch {
        cols: [
            vec![TermId(3); e.len()],
            e.iter().map(|r| TermId(r.0)).collect(),
            e.iter().map(|r| TermId(r.1)).collect(),
        ],
    })
}

fn encode(rows: &Edges) -> Arc<PredicateColumn> {
    let edges: Vec<_> = rows.iter().copied().collect();
    let column = PredicateColumn::encode(edges.chunks(37).map(batch), edges.len(), 16 << 20, true)
        .unwrap()
        .unwrap();
    assert_eq!(column.edge_bound(), edges.len());
    let bytes = column.heap_bytes();
    let at = |limit| {
        PredicateColumn::encode(edges.chunks(23).map(batch), edges.len(), limit, true).unwrap()
    };
    assert!(at(bytes).is_some());
    assert!(at(bytes - 1).is_none());
    Arc::new(column)
}

fn check(keys: &PredicateColumn, values: &PredicateColumn, k: &Edges, v: &Edges) {
    let mut expected = BTreeMap::new();
    for &(s, key) in k {
        for &(_, value) in v.range((s, 0)..=(s, u64::MAX)) {
            let pair = expected.entry(TermId(key)).or_insert((0u64, 0u64));
            pair.0 += 1;
            pair.1 += value;
        }
    }
    let mut totals = vec![(0u64, 0u64); keys.lanes()];
    let dict = values.translate(|id| Some(id.0)).unwrap();
    for join in keys.intersections(values) {
        join.fold(
            &mut totals,
            &|pair, c| {
                pair.0 += 1;
                pair.1 += dict[c];
            },
            &|pair, part| {
                pair.0 += part.0;
                pair.1 += part.1;
            },
        );
    }
    let got: BTreeMap<_, _> = keys.groups(totals).filter(|(_, p)| p.0 != 0).collect();
    assert_eq!(got, expected);
}

#[test]
fn mixed_page_kinds_match_an_independent_nested_join() {
    let mut cases: Vec<Edges> = Vec::new();
    for step in [1, 2, 7, 13] {
        let mut edges = Edges::new();
        for s in (4030..16600u64).step_by(step) {
            edges.insert((s, 1 + s % 31));
            if step > 2 && s % 11 == 0 {
                edges.insert((s, 101 + s % 7));
            }
        }
        if step != 1 {
            edges.extend([(u64::MAX - 1, 3), (u64::MAX, 2), (u64::MAX, 9)]);
        }
        cases.push(edges);
    }
    cases.push([(1, 66), (2, 66), (4097, 4), (u64::MAX, 3)].into());
    cases.push([(u64::MAX - 1, 7), (u64::MAX, 8)].into());
    let columns: Vec<_> = cases.iter().map(encode).collect();
    for (i, k) in cases.iter().enumerate() {
        for (j, v) in cases.iter().enumerate() {
            check(&columns[i], &columns[j], k, v);
        }
    }
}

fn edit(
    c: &Arc<PredicateColumn>,
    added: &[(u64, u64)],
    removed: &[(u64, u64)],
) -> Option<Arc<PredicateColumn>> {
    let triple = |&(s, o): &(u64, u64)| [TermId(3), TermId(s), TermId(o)];
    let a: Vec<_> = added.iter().map(triple).collect();
    let d: Vec<_> = removed.iter().map(triple).collect();
    c.patched(&a, &d, &|| {})
}

#[test]
fn patches_shadow_deleted_pages_and_preserve_global_lanes_and_snapshots() {
    let before: Edges = [
        (100, 3),
        (100, 5),
        (4000, 5),
        (8192, 3),
        (8193, 6),
        (12288, 8),
    ]
    .into();
    let direct: Edges = (70..8300).map(|s| (s, 5 + s % 19)).collect();
    let base = encode(&before);
    let flat = encode(&direct);
    let adds = [(100, 8), (5000, 9), (5001, 3), (u64::MAX, 9)];
    let dels = [(100, 3), (8192, 3), (8193, 6)];
    let changed = edit(&base, &adds, &dels).unwrap();
    let new_flat = edit(&flat, &[(100, 55)], &[(70, 5 + 70 % 19)]).unwrap();
    let mut now = before.clone();
    for edge in dels {
        now.remove(&edge);
    }
    now.extend(adds);
    let mut new_direct = direct.clone();
    new_direct.remove(&(70, 5 + 70 % 19));
    new_direct.insert((100, 55));
    assert!(base.pinned() && flat.pinned());
    assert!(new_flat.functional().is_none());
    assert_eq!(base.lanes() + 1, changed.lanes());
    check(&changed, &changed, &now, &now);
    check(&new_flat, &changed, &new_direct, &now);
    check(&changed, &new_flat, &now, &new_direct);
    check(&base, &flat, &before, &direct);
    let all: Vec<_> = before.iter().copied().collect();
    let empty = edit(&base, &[], &all).unwrap();
    check(&empty, &flat, &Edges::new(), &direct);
    assert!(edit(&base, &[(100, 3)], &[]).is_none());
    assert!(edit(&base, &[], &[(101, 3)]).is_none());
    let scattered: Vec<_> = (1..=33).map(|i| (i * 4096, 100)).collect();
    assert!(edit(&base, &scattered, &[]).is_none());
}

#[test]
fn malformed_partial_cancelled_and_overflowing_runs_are_never_published() {
    for bad in [
        batch(&[(4, 1)]),
        batch(&[(1, 5)]),
        batch(&[(4, 0)]),
        batch(&[]),
    ] {
        assert!(
            PredicateColumn::encode([batch(&[(4, 1)]), bad].into_iter(), 2, 1024, true)
                .unwrap()
                .is_none()
        );
    }
    let fail = [
        batch(&[(1, 1), (1, 2)]),
        Err(io::Error::other("read failure")),
    ];
    assert!(PredicateColumn::encode(fail.into_iter(), 3, 1024, true).is_err());
    let huge: Vec<_> = (1..=65_537).map(|i| (7, i)).collect();
    assert!(
        PredicateColumn::encode(huge.chunks(1024).map(batch), huge.len(), 2 << 20, true)
            .unwrap()
            .is_none()
    );
}

#[test]
fn alignment_preserves_holes_offsets_and_local_dictionaries() {
    let column = |rows: &[_]| {
        FunctionalColumn::encode([batch(rows)].into_iter(), rows.len(), 128)
            .unwrap()
            .unwrap()
    };
    let a = column(&[(7, 50), (8, 60), (10, 50), (11, 60)]);
    let b = column(&[(8, 60), (9, 50), (10, 60), (11, 50), (12, 50)]);
    assert_eq!(a.aligned(&b), (&[2, 0, 1, 2][..], &[1, 2, 1, 2][..]));
    assert_eq!(a.get(TermId(9)), None);
    assert_eq!(a.get(TermId(10)), Some(TermId(50)));
    assert_eq!(a.get(TermId(6)), None);
    assert_eq!(a.get(TermId(u64::MAX)), None);
    assert_eq!(a.aligned(&column(&[(u64::MAX, 5)])), (&[][..], &[][..]));
}

#[test]
fn repeated_low_bit_collisions_keep_distinct_codes() {
    let rows = [(1, 1), (2, 5), (3, 9), (4, 5)];
    let col = FunctionalColumn::encode([batch(&rows)].into_iter(), 4, 128)
        .unwrap()
        .unwrap();
    assert_eq!(col.lanes(), 4);
    for (s, o) in rows {
        assert_eq!(col.get(TermId(s)), Some(TermId(o)));
    }
}

#[test]
fn never_publish_partial_multivalued_sparse_or_over_budget_columns() {
    for second in [batch(&[(1, 3)]), batch(&[(9, 4)]), batch(&[])] {
        assert!(
            FunctionalColumn::encode([batch(&[(1, 2)]), second].into_iter(), 2, 128)
                .unwrap()
                .is_none()
        );
    }
    assert!(
        FunctionalColumn::encode([batch(&[(1, 2)])].into_iter(), 1, 8)
            .unwrap()
            .is_none()
    );
    let failed = [batch(&[(1, 2)]), Err(io::Error::other("read failed"))];
    assert!(FunctionalColumn::encode(failed.into_iter(), 2, 128).is_err());
}
