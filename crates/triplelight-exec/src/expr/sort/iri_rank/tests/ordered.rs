use super::super::project::compact;
use super::*;
use crate::UNBOUND;

#[test]
fn ordered223_differential_mixed_directions_and_projected_positions() {
    let words = ["urn:a0", "urn:a", "urn:%41", "urn:A", "urn:α", "urn:a"];
    let dict = Dict::new(words.iter().map(|s| node(s)).collect());
    let mut input = Vec::new();
    for i in 0..257 {
        let row = vec![
            id(i % 6),
            id(i / 6 % 6),
            id(i * 3 % 6),
            id(i / 36 % 6),
            TermId(i as u64),
        ];
        for _ in 0..=i % 3 {
            input.push(row.clone());
        }
    }
    for width in 1..=4 {
        let cols = [1, 0, 3, 2];
        let projection: Vec<_> = (0..width).rev().take(3).collect();
        for bits in 0usize..1 << width {
            let desc: Vec<_> = (0..width).map(|k| bits & (1 << k) != 0).collect();
            let keys: Vec<_> = cols.into_iter().zip(desc.iter().copied()).collect();
            let order = order(input.len(), &desc, None, |i, k| {
                Some(dict.term(input[i][cols[k]]).clone())
            });
            let mut expected = Vec::new();
            for i in order {
                for &k in &projection {
                    expected.push(input[i][cols[k]]);
                }
            }
            let actual = compact(&dict, &input, &keys, &projection, || {}).unwrap();
            assert_eq!(actual, expected, "width={width} bits={bits}");
        }
    }
}

#[test]
fn ordered223_equal_lexical_keys_preserve_distinct_ids_and_witness_order() {
    let dict = Dict::new(vec![node("urn:a0"), node("urn:a"), node("urn:a")]);
    let input = [2, 2, 0, 1, 2, 0, 1].map(|i| vec![id(i)]);
    for (desc, expected) in [
        (false, [2, 2, 1, 2, 1, 0, 0]),
        (true, [0, 0, 2, 2, 1, 2, 1]),
    ] {
        dict.1.set(0);
        let values = compact(&dict, &input, &[(0, desc)], &[0], || {}).unwrap();
        assert_eq!(values, expected.map(id));
        assert_eq!(dict.1.get(), 3);
    }
}

#[test]
fn ordered223_large_run_retains_bag_and_polls_during_expansion() {
    let dict = Dict::new(vec![node("urn:z"), node("urn:a")]);
    let mut rows = vec![vec![id(0)]; 65537];
    rows.push(vec![id(1)]);
    let after_lookup = Cell::new(0);
    let result = compact(&dict, &rows, &[(0, false)], &[0], || {
        if dict.1.get() == 2 {
            after_lookup.set(after_lookup.get() + 1);
        }
    })
    .unwrap();
    assert_eq!(result.len(), rows.len());
    assert_eq!(result[0], id(1));
    assert!(result[1..].iter().all(|&t| t == id(0)));
    assert!(after_lookup.get() >= 64);
}

#[test]
fn ordered223_invalid_or_oversize_declines_before_moving_rows() {
    let dict = Dict::new(vec![node("urn:a"), node("relative")]);
    for bad in [UNBOUND, TermId(crate::SCRATCH), TermId(2 << 60), id(1)] {
        let rows = vec![vec![id(0)], vec![bad]];
        assert!(compact(&dict, &rows, &[(0, false)], &[0], || {}).is_none());
    }
    let many: Vec<_> = (0..=65536).map(|i| vec![id(i)]).collect();
    dict.1.set(0);
    for (keys, projection) in [
        (vec![(0, false); 5], vec![0]),
        (vec![(1, false)], vec![0]),
        (vec![(0, false)], vec![1]),
        (vec![(0, false)], vec![0]),
    ] {
        assert!(compact(&dict, &many, &keys, &projection, || {}).is_none());
    }
    assert_eq!(dict.1.get(), 0);
}

#[test]
fn ordered223_partial_dictionary_error_and_cancellation_propagate() {
    let dict = Dict::new((0..BLOCK).map(|i| node(&format!("urn:{i}"))).collect());
    let input: Vec<_> = (0..=BLOCK).map(|i| vec![id(i)]).collect();
    let failure = catch_unwind(AssertUnwindSafe(|| {
        compact(&dict, &input, &[(0, false)], &[0], || {})
    }));
    assert!(failure.unwrap_err().is::<crate::StorageFailure>());
    assert_eq!(dict.1.get(), BLOCK + 1);
    let stopped = catch_unwind(AssertUnwindSafe(|| {
        compact(&dict, &input, &[(0, false)], &[0], || panic!("cancel"))
    }));
    assert!(stopped.is_err());
    assert_eq!(dict.1.get(), BLOCK + 1);
}
