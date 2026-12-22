use super::{
    check,
    compiler::{self, Construction, Policy},
    read::{self, Window},
    word::{low, pack, LOW, PAGE},
};
use crate::contract::{Work, ORDERS};

const MODES: [Policy; 5] = [
    Policy::Literal,
    Policy::Posting,
    Policy::Single,
    Policy::Universal,
    Policy::Scheduled,
];

fn test_page(mut rows: Vec<u64>, mode: Policy) {
    rows.sort_unstable();
    let mut data = Vec::new();
    compiler::encode(&rows, mode, &mut data, &mut Construction::default());
    assert_eq!(
        check::page(&data, rows.len()).unwrap(),
        (rows[0], *rows.last().unwrap())
    );
    if mode != Policy::Scheduled {
        assert_ne!(data[0], 3);
    }
    for order in ORDERS {
        let mut got = Vec::new();
        let mut total = 0;
        assert!(read::page(
            &data,
            Window::ALL,
            order[2],
            &mut Work::default(),
            Some(&mut |x, _: &mut Work| {
                got.push(x);
                true
            }),
            &mut total
        ));
        assert_eq!(total, rows.len() as u64);
        got.sort_by_key(|&x| low(x, order[1]));
        got.sort_by_key(|&x| low(x, order[0]));
        let mut want = rows.clone();
        want.sort_unstable_by_key(|&x| order.map(|axis| low(x, axis)));
        assert_eq!(got, want);
        let mut limit = LOW;
        limit[order[1]] = 0;
        let mut count = 0;
        assert!(read::page::<fn(u64, &mut Work) -> bool>(
            &data,
            Window::clipped([0; 3], limit),
            order[2],
            &mut Work::default(),
            None,
            &mut count
        ));
        assert_eq!(
            count,
            rows.iter().filter(|&&x| low(x, order[1]) == 0).count() as u64
        );
    }
}

#[test]
fn every_boolean_cube_and_plane_page() {
    for dims in [[2u64, 2, 2], [3, 3, 1]] {
        let mut points = vec![];
        for s in 0..dims[0] {
            for p in 0..dims[1] {
                for o in 0..dims[2] {
                    points.push(pack([s, p, o]));
                }
            }
        }
        for code in 1..1usize << points.len() {
            let rows: Vec<_> = points
                .iter()
                .enumerate()
                .filter(|(i, _)| code & (1 << i) != 0)
                .map(|(_, x)| *x)
                .collect();
            for mode in MODES {
                test_page(rows.clone(), mode);
            }
        }
    }
}

#[test]
fn every_chunk_boundary_including_predicate_single_value_extensions() {
    for axis in 0..3 {
        for n in 1..=PAGE.min(LOW[axis] as usize + 1) {
            let rows: Vec<_> = (0..n)
                .map(|i| {
                    let mut item = LOW;
                    item[axis] = i as u64;
                    pack(item)
                })
                .collect();
            test_page(rows, Policy::Universal);
        }
    }
}

#[test]
fn rectangles_planes_and_irregular_planes() {
    let mut seed = 91714531u32;
    for test in 0..64 {
        let mut points = vec![];
        let need = 1 + test * 3;
        while points.len() < need {
            let mut x = [0; 3];
            for i in 0..3 {
                seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
                x[i] = u64::from((seed >> 10) % [15, 3, 13][i]);
            }
            if !points.contains(&pack(x)) {
                points.push(pack(x));
            }
        }
        for policy in MODES {
            test_page(points.clone(), policy);
        }
    }
}

fn exercise(mut input: Vec<[u64; 3]>, sparse: bool) {
    use super::{geometry::Geometry, Relation};
    use crate::contract::Index;
    input.extend_from_within(..input.len().min(11));
    input.sort_unstable();
    let mut distinct = input.clone();
    distinct.dedup();
    for policy in MODES {
        let (index, _) = Relation::construct(&input, policy);
        assert_eq!(matches!(index.geometry, Geometry::Sparse(_)), sparse);
        let mut bytes = vec![];
        index.write(&mut bytes).unwrap();
        let size = index.size();
        assert_eq!(
            size.payload + size.navigation + size.framing + size.replicas,
            bytes.len() as u64
        );
        drop(index);
        let reopened = Relation::open(&bytes).unwrap();
        assert_eq!(reopened.size(), size);
        for order in ORDERS {
            let key = |r: &[u64; 3]| order.map(|i| r[i]);
            distinct.sort_unstable_by_key(key);
            let pivots = [0, distinct.len() / 2, distinct.len() - 1];
            for i in pivots {
                let item = key(&distinct[i]);
                for n in 0..=3 {
                    let prefix = &item[..n];
                    let matches = |r: &&[u64; 3]| key(r).starts_with(prefix);
                    let mut w = Work::default();
                    let candidates = distinct.iter().filter(matches).copied().collect::<Vec<_>>();
                    assert_eq!(
                        reopened.count(order, prefix, &mut w),
                        candidates.len() as u64
                    );
                    let mut ranges = vec![(0, None)];
                    if n < 3 {
                        ranges.extend([
                            (item[n], item[n].checked_add(1)),
                            (item[n], None),
                            (0, Some(item[n])),
                            (u64::MAX, Some(0)),
                            (u64::MAX, None),
                        ]);
                    }
                    for (lo, hi) in ranges {
                        let mut answers = Vec::new();
                        reopened.visit(order, prefix, lo, hi, &mut w, &mut |r| {
                            answers.push(r);
                            true
                        });
                        let expected = candidates
                            .iter()
                            .filter(|r| {
                                n == 3 || key(r)[n] >= lo && hi.is_none_or(|x| key(r)[n] < x)
                            })
                            .copied()
                            .collect::<Vec<_>>();
                        assert_eq!(answers, expected);
                        if hi.is_none() {
                            assert_eq!(
                                reopened.seek(order, prefix, lo, &mut w),
                                expected.first().copied()
                            );
                        }
                    }
                }
            }
        }
    }
}

#[test]
fn dense_and_sparse_overflow_extremes_ranges_and_deduplication() {
    let mut dense = vec![[u64::MAX; 3], [0; 3], LOW];
    for i in 0..1387 {
        dense.push([i * 41, 7, 8]);
        dense.push([((i % 3) << 19) + i * 7, i % 175, ((i % 4) << 20) + i * 129]);
    }
    exercise(dense, false);
    let mut sparse = vec![[0; 3], [u64::MAX; 3]];
    sparse.extend((1..41).map(|i| [(i << 19) + 13, (i << 7) + 2, (i << 20) + 1]));
    exercise(sparse, true);
}

#[test]
fn skew_rods_need_a_schedule() {
    use super::word::emit;
    let mut data = vec![3];
    for (head, axis) in [([0, 0, 1], 1), ([1, 0, 0], 2), ([0, 1, 0], 0)] {
        emit(pack(head) | ((axis + 1) as u64) << 46, 6, &mut data);
        emit(1, super::word::BYTES[axis], &mut data);
    }
    check::page(&data, 6).unwrap();
    for order in ORDERS {
        let mut got = Vec::new();
        let mut bill = Work::default();
        assert!(read::page(
            &data,
            Window::ALL,
            order[2],
            &mut bill,
            Some(&mut |x, _: &mut Work| {
                got.push(x);
                true
            }),
            &mut 0
        ));
        got.sort_by_key(|&v| (low(v, order[0]), low(v, order[1])));
        let mut want: Vec<_> = (1u64..7)
            .map(|i| pack([i & 1, (i >> 1) & 1, i >> 2]))
            .collect();
        want.sort_unstable_by_key(|&v| order.map(|a| low(v, a)));
        assert_eq!(got, want);
        assert_eq!(bill.sorted, 3);
        assert_eq!(bill.buffered, 3);
        assert_eq!(bill.read_bytes, 1 + 3 * 18 + 2 * (3 + 3 + 1));
    }
    data[0] = 2;
    assert!(check::page(&data, 6).is_err());
}

#[test]
fn malformed_records_headers_directories_and_fences() {
    use super::Relation;
    use crate::contract::Index;
    let input: Vec<_> = (1..=300).map(|x| [x, 3, 7]).collect();
    let (index, _) = Relation::construct(&input, Policy::Posting);
    let mut data = Vec::new();
    index.write(&mut data).unwrap();
    Relation::open(&data).unwrap();
    for n in 0..data.len() {
        assert!(Relation::open(&data[..n]).is_err());
    }
    let mut longer = data.clone();
    longer.push(0);
    assert!(Relation::open(&longer).is_err());
    for at in (0..=88).step_by(8) {
        let mut broken = data.clone();
        broken[at..at + 8].fill(255);
        assert!(Relation::open(&broken).is_err(), "header {at}");
    }
    let body = 96;
    let run = body + 28;
    let mut corrupt = |i: usize, value: u8| {
        let old = data[i];
        data[i] = value;
        assert!(Relation::open(&data).is_err(), "body {i}");
        data[i] = old;
    };
    for i in [body, body + 8, body + 14, body + 22, run] {
        corrupt(i, 255);
    }
    corrupt(run, 0);
    corrupt(run + 7, 1);
    corrupt(run + 9, 0);
    corrupt(run + 12, 255);
    let mut points = vec![];
    compiler::encode(
        &[0, 1],
        Policy::Literal,
        &mut points,
        &mut Construction::default(),
    );
    for mode in 0..=3 {
        points[0] = mode;
        points[7] = 0;
        assert!(check::page(&points, 2).is_err());
    }
}
