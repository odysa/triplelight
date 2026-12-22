//! Direct checks of metadata layout, both packed comparisons and filtered suffixes.
include!("role_bytes.rs");
include!("role_nibbles.rs");

fn check(ids: &[u64], id: u64, active: u128) {
    assert!(active < (1u128 << ids.len()));
    let keys: Vec<usize> = (0..ids.len()).collect();
    let value = Precision::build(&keys, ids);
    let prior = LaneCodes::build(&keys, ids);
    let shift = value.first.shift();
    assert_eq!(prior.shift, shift);
    assert_eq!(prior.offset, value.first.origin);
    let collapse = |k: u64| -> u64 {
        ((u128::from(k.saturating_sub(value.first.origin)) * 32 >> shift).min(4095)) as u64
    };
    let z = collapse(id);
    assert_eq!(z, twelve(id, prior.offset, shift));
    assert_eq!(z >> 5, prior.code(id) as u64);
    let (begin, end) = value.first.bounds(z);
    let lo = ids.partition_point(|&k| collapse(k) >> 4 < z >> 4);
    let hi = ids.partition_point(|&k| collapse(k) >> 4 <= z >> 4);
    assert_eq!((begin.min(ids.len()), end.min(ids.len())), (lo, hi));
    if lo < hi {
        assert!(id >= prior.offset && z >> 4 <= 253);
        let (p, q, halves) = value.narrow(z, lo, hi);
        assert_eq!(p, ids.partition_point(|&k| collapse(k) < z));
        assert_eq!(q, ids.partition_point(|&k| collapse(k) <= z));
        assert_eq!(halves, 1 + usize::from(lo < 8 && hi > 8));
        if shift <= 1 {
            assert!(ids.binary_search(&id).is_ok() && lo + 1 == hi);
        }
        if shift <= 5 && p < q {
            assert_eq!((q, ids[p]), (p + 1, id));
        }
    }
    let job = Trial {
        active,
        keys: &keys,
        ids,
        id,
        expected: ids
            .binary_search(&id)
            .ok()
            .filter(|&i| active >> i & 1 != 0),
        cut: ids.partition_point(|&k| k <= id),
    };
    let baseline = job.measure(prior);
    let rec = job.both(&value, baseline);
    assert_eq!(rec & 2047, baseline);
    if active != 0 {
        assert_eq!(rec >> 19, shift as usize);
        let high = (rec >> 11) & 7;
        let low = (rec >> 14) & 7;
        let a = baseline & 7;
        assert!(high != 7 || a == 7);
        assert!(low != 7 || high == 7);
        assert!(high != 2 || low == 2);
        if a == 2 {
            assert_eq!(high, 2);
        }
    }
}

#[test]
fn full_byte_and_nibble_domains() {
    for b in [4u32, 8] {
        let mask = (1u128 << b) - 1;
        let unit = u128::MAX / mask;
        let size = 128 / b;
        let high = unit << (b - 1);
        for first in 0..=mask {
            let lanes = (0..size).fold(0u128, |a, i| {
                a | (((first + u128::from(i)) & mask) << (i * b))
            });
            for query in 0..=mask {
                let x = query * unit;
                let order = |u: u128, v: u128| {
                    (0..size)
                        .filter(|i| ((u >> (i * b)) & mask) < ((v >> (i * b)) & mask))
                        .count() as u32
                };
                assert_eq!(lt_count(x, lanes, high), order(x, lanes));
                assert_eq!(lt_count(lanes, x, high), order(lanes, x));
            }
        }
    }
}

#[test]
fn extrema_and_spans() {
    assert_eq!(std::mem::size_of::<Leading>(), 24);
    assert_eq!(std::mem::size_of::<Precision>(), 32);
    assert_eq!(std::mem::align_of::<Precision>(), 8);
    for shift in 0..=58 {
        let span = if shift == 0 {
            125
        } else {
            126u64 << (shift - 1)
        };
        for start in [0, 1, 2, 1u64 << shift, (1u64 << shift) + 1, u64::MAX - span] {
            if start > u64::MAX - span {
                continue;
            }
            let mut ids: Vec<_> = (0..14).map(|i| start + i).collect();
            ids.extend([start + span - 1, start + span]);
            for k in ids.iter().copied().chain([0, 1, u64::MAX]) {
                for x in [
                    k,
                    k.saturating_add(1),
                    k.saturating_sub(1),
                    k / 2,
                    k ^ (1 << 63),
                ] {
                    for mask in [0, 1, 65535, 256 + 128, u128::from(x & 65535)] {
                        check(&ids, x, mask);
                    }
                }
            }
        }
    }
    for ids in [
        vec![0],
        vec![1],
        vec![2],
        vec![u64::MAX],
        vec![0, 1, 2, 3, u64::MAX],
    ] {
        for k in [0, 1, 2, 3, 4, 125, 126, 127, 128, 254, 255, u64::MAX] {
            for mask in 0..(1 << ids.len()) {
                check(&ids, k, mask);
            }
        }
    }
}

#[test]
fn all_active_masks() {
    let mut ids: Vec<_> = (0..15).map(|i| i * 13).collect();
    ids.push(100_000);
    for mask in 0..=65535 {
        for id in [0, 1, 91, 102, 103, 111, 112, 183, 99_999, 100_000] {
            check(&ids, id, mask);
        }
    }
}
