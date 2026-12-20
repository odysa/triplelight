use super::*;

#[test]
fn rank_and_guard_preserve_sparse_and_tagged_keys() {
    let mut table = Layout::plan(4096).unwrap().allocate().unwrap();
    let mut rows = Vec::new();
    for page in [0, 1, 57, 64, 1 << 54, u64::MAX >> 8] {
        for offset in 0..256 {
            let key = TermId((page << 8) | offset);
            let mut labels = 1u128 << (offset % 128);
            if offset % 5 == 1 {
                labels |= (1 << 127) | 1;
            }
            if offset % 3 == 0 {
                table.append(key, labels).unwrap();
            } else {
                labels = 0;
            }
            rows.push((key, labels));
        }
    }
    for &(key, labels) in &rows {
        assert_eq!(table.get(key, false), labels);
        assert_eq!(table.get(key, true), 0);
        if key.0 & 1 != 0 {
            table.mark(key);
            table.mark(key);
        }
    }
    for &(key, labels) in rows.iter().rev() {
        assert_eq!(table.get(key, false), labels);
        assert_eq!(
            table.get(key, true),
            if key.0 & 1 == 0 { 0 } else { labels }
        );
    }
    assert_eq!(table.get(TermId(1977), false), 0);
}

#[test]
fn bounded_tables_fail_without_exposing_partial_codes() {
    assert!(Layout::plan(u64::MAX).is_none());
    assert!(Layout::plan(0).is_none());
    let mut sparse = Layout::plan(4096).unwrap().allocate().unwrap();
    assert!(sparse.append(TermId(1), 0).is_none());
    sparse.append(TermId(2), 1).unwrap();
    assert!(sparse.append(TermId(2), 2).is_none());
    assert!(sparse.append(TermId(1), 4).is_none());
    let stop = (1..4096)
        .find(|i| sparse.append(TermId(i << 8), 6).is_none())
        .unwrap();
    assert_eq!(sparse.get(TermId(stop << 8), false), 0);
    assert_eq!(sparse.get(TermId((stop - 1) << 8), false), 6);
    let mut multi = Layout::plan(40000).unwrap().allocate().unwrap();
    for i in 1..=32640 {
        multi.append(TermId(i), 3).unwrap();
    }
    assert!(multi.append(TermId(32641), 3).is_none());
    assert_eq!(multi.get(TermId(32641), false), 0);
    multi.append(TermId(32641), 1 << 127).unwrap();
    multi.mark(TermId(32640));
    assert_eq!(multi.get(TermId(32640), true), 3);
    assert_eq!(multi.get(TermId(32641), false), 1 << 127);
}

#[test]
fn every_small_relation_keeps_the_scalar_first_use_order_and_bags() {
    for edges in 0..512u32 {
        let mut table = Relations::default();
        let mut reference = Vec::new();
        let mut tested = Vec::new();
        for bits in [5, 1, 7, 0, 2, 6, 3, 4] {
            for i in [2, 0, 1, 0] {
                let mut expected = 0u128;
                for j in 0..3 {
                    if bits & (1 << j) != 0 {
                        if !reference.contains(&(i, j)) {
                            reference.push((i, j));
                        }
                        if edges & (1 << (i * 3 + j)) != 0 {
                            expected |= 1 << j;
                        }
                    }
                }
                let actual = table
                    .resolve(i, bits, Policy::Bits, |j| {
                        tested.push((i, j));
                        Some(edges & (1 << (i * 3 + j)) != 0)
                    })
                    .unwrap();
                assert_eq!(actual, expected);
                assert_eq!(tested, reference);
            }
        }
    }
}

#[test]
fn undecided_pair_aborts_the_stage() {
    for policy in [Policy::Bits, Policy::Scalar] {
        let mut table = Relations::default();
        let mut visited = Vec::new();
        assert!(
            table
                .resolve(127, 1 | (1 << 127), policy, |j| {
                    visited.push(j);
                    (j != 127).then_some(true)
                })
                .is_none()
        );
        assert_eq!(visited, [0, 127]);
    }
}
