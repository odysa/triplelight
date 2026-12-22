//! Standalone validation for the numerical observer outside the native worker.
include!("role_bytes.rs");

#[test]
fn endpoint_pressure() {
    let mut ids = [
        0,
        1,
        2,
        3,
        4,
        5,
        6,
        7,
        8,
        15,
        63,
        126,
        127,
        128,
        u64::MAX - 1,
        u64::MAX,
    ];
    for delta in [0, 127, 128, 256, 1 << 62] {
        for id in &mut ids[..14] {
            *id += delta;
        }
        for n in 1..=16 {
            let keys: Vec<_> = (0..n).collect();
            let live = LaneCodes::build(&keys, &ids);
            for id in ids
                .into_iter()
                .chain([0, 125, 252, 500, 999, 1 << 63, u64::MAX])
            {
                let cut = ids[..n].partition_point(|&v| v <= id);
                for bits in [1, 2, 3, 0x5555, 0xaaaa, 0xffff] {
                    let active = bits & ((1u128 << n) - 1);
                    let expected = (0..n).find(|&i| ids[i] == id && active & (1 << i) != 0);
                    let result = Trial {
                        active,
                        keys: &keys,
                        ids: &ids,
                        id,
                        expected,
                        cut,
                    }
                    .measure(live);
                    if active == 0 {
                        assert_eq!(result, 0);
                    } else {
                        let same = (0..n)
                            .filter(|&i| {
                                active & (1 << i) != 0 && live.code(ids[i]) == live.code(id)
                            })
                            .count();
                        let expected_class = match same {
                            0 => 2,
                            1 => {
                                if expected.is_some() {
                                    4
                                } else {
                                    3
                                }
                            }
                            _ => 7,
                        };
                        assert!(
                            result % 8 == expected_class
                                || (same == 1 && result % 8 == expected_class + 2)
                        );
                    }
                }
            }
        }
    }
}

#[test]
fn guards_and_padding() {
    let ids: Vec<u64> = (0..=126).collect();
    for count in 1..=16 {
        for hi in count..=126 {
            let mut keys: Vec<_> = (0..count).collect();
            keys[count - 1] = hi;
            let table = LaneCodes::build(&keys, &ids);
            for x in 0..=130 {
                let target = table.code(x);
                let lt = keys
                    .iter()
                    .filter(|&&i| table.code(ids[i]) < target)
                    .count();
                let le = keys
                    .iter()
                    .filter(|&&i| table.code(ids[i]) <= target)
                    .count();
                let (a, b) = table.bounds(x);
                assert_eq!((a as usize, (b as usize).min(count)), (lt, le));
            }
        }
    }
}
