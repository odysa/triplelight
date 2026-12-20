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
    // Same offset within blocks that alias in any supported directory.
    let rows = [
        (1, 1),
        (2, (1 << 23) + 1),
        (3, (1 << 60) + 1),
        (4, (1 << 23) + 1),
    ];
    let col = FunctionalColumn::encode([batch(&rows)].into_iter(), 4, 128)
        .unwrap()
        .unwrap();
    assert_eq!(col.lanes(), 4);
    for (s, o) in rows {
        assert_eq!(col.get(TermId(s)), Some(TermId(o)));
    }
}

#[test]
fn block_limit_and_aliases_preserve_first_encounter_order() {
    let count = 10_000;
    let rows: Vec<_> = (0..count * 2)
        .map(|i| (i + 17, (i % count) * 128 + 1))
        .collect();
    let limit = 4 * rows.len() + 8 * (count as usize + 1);
    let encode =
        |bytes| FunctionalColumn::encode(rows.chunks(133).map(batch), rows.len(), bytes).unwrap();
    assert!(encode(limit - 1).is_none());
    let col = encode(limit).unwrap();
    assert_eq!(col.heap_bytes(), limit);
    for (i, (s, o)) in rows.iter().enumerate() {
        assert_eq!(col.get(TermId(*s)), Some(TermId(*o)));
        assert_eq!(col.codes[i], 1 + i as u32 % count as u32);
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

#[test]
fn splices_across_holes_boundaries_and_new_subjects_match_rebuilt_joins() {
    let delta = crate::model::id_tag::DELTA << 60;
    let mut sparse: Edges = (4020..8250).step_by(7).map(|s| (s, 11 + s % 7)).collect();
    sparse.extend([(4095, 4), (4095, 9), (4095, 17), (4096, 23), (u64::MAX, 5)]);
    let dense: Edges = (4000..8200)
        .filter(|s| s % 13 != 0)
        .map(|s| (s, 1 + s % 19))
        .collect();
    let mut cases = Vec::new();
    for old in [dense, sparse] {
        let base = encode(&old);
        // Edits on one side can skip over an earlier edit on the other.
        // Include full runs, holes in a flat page, partial deletions from
        // a many-valued run and two pages with no old slots.
        let mut now: Edges = old
            .iter()
            .copied()
            .filter(|&(s, o)| s % 11 != 0 && s != 4096 && (s != 4095 || o != 9))
            .collect();
        now.extend([
            (1, 21),
            (3999, 3),
            (4095, 1),
            (4095, 8),
            (4095, 22),
            (8191, 12),
            (8192, 31),
            (9000, 1),
            (delta, 7),
            (delta, 14),
            (u64::MAX, 20),
        ]);
        let adds: Vec<_> = now.difference(&old).copied().collect();
        let dels: Vec<_> = old.difference(&now).copied().collect();
        let changed = edit(&base, &adds, &dels).unwrap();
        assert_eq!(changed.edge_bound(), now.len());
        cases.push((base, old));
        cases.push((changed, now));
    }
    for (left, k) in &cases {
        for (right, v) in &cases {
            check(left, right, k, v);
        }
    }
}

#[test]
fn patch_payload_tracks_subject_runs_not_page_or_dictionary_size() {
    // One, then many replacements in each of 128 disjoint pages. Every
    // object introduced at one subject already has a lane elsewhere.
    let old: Edges = (0..8192)
        .map(|i| (4096 * (i / 64) + i % 64, i + 1))
        .collect();
    let base = encode(&old);
    for width in [1, 64] {
        let dels: Vec<_> = old
            .iter()
            .copied()
            .filter(|&(s, _)| s % 4096 < width)
            .collect();
        let adds: Vec<_> = dels.iter().map(|&(s, o)| (s, 1 + o % 8192)).collect();
        let changed = edit(&base, &adds, &dels).unwrap();
        assert_eq!(base.lanes(), changed.lanes());
        // Each replacement needs one 16-byte subject record and a code.
        assert_eq!(changed.heap_bytes() - base.heap_bytes(), 20 * dels.len());
        let mut now = old.clone();
        for e in dels {
            now.remove(&e);
        }
        now.extend(adds);
        check(&base, &changed, &old, &now);
        check(&changed, &base, &now, &old);
    }
    let adds: Vec<_> = (0..=PredicateColumn::MAX_PATCH_EDITS as u64)
        .map(|s| (s, 9000))
        .collect();
    assert!(edit(&base, &adds, &[]).is_none());
    assert!(!base.pinned());
}

#[test]
fn patch_budget_counts_old_and_new_degrees_and_rejects_bad_deltas() {
    let rows: Vec<_> = (1..=3)
        .flat_map(|i| (1..=50_000).map(move |o| (i * 4096, o)))
        .collect();
    let base = Arc::new(
        PredicateColumn::encode(rows.chunks(1024).map(batch), rows.len(), 4 << 20, true)
            .unwrap()
            .unwrap(),
    );
    let dels = [(4096, 1), (8192, 2), (12288, 3)];
    let two = edit(&base, &[], &dels[..2]).unwrap();
    assert_eq!(two.edge_bound(), rows.len() - 2);
    assert!(edit(&two, &[], &dels[2..]).is_none());
    assert!(edit(&base, &[], &dels).is_none());
    assert!(edit(&base, &[(10, 1), (10, 1)], &[]).is_none());
    assert!(edit(&base, &[(20, 1), (10, 1)], &[]).is_none());
    assert!(edit(&base, &[(10, 0)], &[]).is_none());
    assert!(edit(&base, &dels[..1], &dels[..1]).is_none());
    drop(two);
    assert!(!base.pinned());
}

#[test]
fn consecutive_blocks_validate_offsets_and_can_migrate_after_a_full_batch() {
    let start = u64::MAX - 32;
    let mut edges: Vec<_> = (0..=32).map(|i| (start + i, 1 + (i % 3) * 256)).collect();
    let collect = |edges: &[(u64, u64)]| {
        PredicateColumn::encode(edges.chunks(16).map(batch), edges.len(), 1 << 20, true).unwrap()
    };
    let dense = collect(&edges).unwrap().functional().unwrap();
    for &(s, o) in &edges {
        let object = dense.get(TermId(s)).unwrap();
        assert_eq!(object, TermId(o));
    }
    // An interior duplicate with a larger object is a valid multivalued
    // run even though its block endpoints look consecutive.
    edges[24] = (edges[23].0, 999);
    let paged = collect(&edges).unwrap();
    assert!(paged.functional().is_none());
    let expected: Edges = edges.iter().copied().collect();
    check(&paged, &paged, &expected, &expected);
    edges[24] = edges[23];
    assert!(collect(&edges).is_none());
    edges[24] = (start + 24, 0);
    assert!(collect(&edges).is_none());
    edges[24] = (start + 24, 1);
    edges[16] = edges[15];
    assert!(collect(&edges).is_none());
    edges[16] = (start + 16, 257);
    edges.push((0, 1));
    assert!(collect(&edges).is_none());
}
