use super::super::super::{
    tests::{check_intersections, check_lookups, sorted},
    Relation, Shape,
};
use super::*;
use crate::contract::{Index, Triple, ORDERS};

fn image(data: &[Triple], axis: Orientation, forest: Option<&str>) -> Vec<u8> {
    let rel = Relation::residual::<u32>(
        data,
        None,
        vec![],
        None,
        "off",
        None,
        Shape { axis, forest },
    );
    let mut image = Vec::new();
    rel.write(&mut image).unwrap();
    let size = rel.size();
    assert_eq!(
        size.payload + size.navigation + size.framing,
        image.len() as u64
    );
    assert_eq!(size.replicas, 0);
    assert_eq!(Relation::open(&image).unwrap().size(), size);
    image
}

#[test]
fn live_rows_are_mutual_inverses_across_consecutive_holes() {
    for n in [1, 63, 64, 65, 512, 517, 1009] {
        for period in [0, 1, 2, 3, 6, 20, 40, 313, 1013] {
            let keep: Vec<_> = (0..n).filter(|&i| period == 0 || i % period >= 2).collect();
            let rows = Rows::build(n, &keep);
            let mut w = Work::default();
            for i in 0..=n {
                assert_eq!(rows.rank(i, &mut w), keep.partition_point(|&v| v < i));
            }
            for (j, &i) in keep.iter().enumerate() {
                assert_eq!(rows.owner(j, &mut w), i);
            }
        }
    }
}

#[test]
fn dense_and_monotone_hits_boundaries_merge_and_short_circuit() {
    let mut w = Work::default();
    for n in [1, 63, 64, 65, 511, 512, 513, 517, 4001, 16001] {
        let masks: Vec<_> = [1, 2, 3, 7, 31, 321, 99991]
            .map(|step| {
                let ones: Vec<u32> = (0..n as u32)
                    .filter(|i| i % step == 0 || *i == n as u32 - 1)
                    .collect();
                let mask = Mask::build(n, &ones);
                for i in 0..=n {
                    let index = ones.partition_point(|&v| v < i as u32);
                    assert_eq!(mask.rank(i, &mut w), index);
                    if i < n {
                        let hit = ones.get(index) == Some(&(i as u32));
                        assert_eq!(mask.hit(i, &mut w), hit);
                        assert_eq!(mask.map(i..i + 1, &mut w), index..index + usize::from(hit));
                        if hit {
                            assert_eq!(mask.owner(index, &mut w), i);
                        }
                    }
                }
                (mask, ones)
            })
            .into_iter()
            .collect();
        for (a, x) in &masks {
            for (b, y) in &masks {
                for range in [0..n, n / 5..n / 2, n - 1..n, 0..0] {
                    let sx = a.map(range.clone(), &mut w);
                    let sy = b.map(range, &mut w);
                    let shared: Vec<_> = x[sx.clone()]
                        .iter()
                        .filter_map(|v| {
                            y[sy.clone()]
                                .binary_search(v)
                                .is_ok()
                                .then_some(*v as usize)
                        })
                        .collect();
                    let count = a.intersect(sx.clone(), b, sy.clone(), &mut w, None);
                    assert_eq!(count, shared.len() as u64);
                    let mut out = Vec::new();
                    let seen = a.intersect(
                        sx,
                        b,
                        sy,
                        &mut w,
                        Some(&mut |r, _| {
                            out.push(r);
                            out.len() < 3
                        }),
                    );
                    assert_eq!(seen, out.len() as u64);
                    assert_eq!(out, shared[..shared.len().min(3)]);
                }
            }
        }
    }
    assert_eq!((w.decoded, w.sorted, w.buffered), (0, 0, 0));
}

fn fixture(repeated: bool) -> Vec<Triple> {
    let mut rows = vec![];
    for s in 0..131u64 {
        let subject = if s == 130 { u64::MAX } else { 2 * s };
        for p in 0..2 {
            for o in 0..(if repeated { 8 } else { 67 }) {
                if repeated
                    || (o == 0 && s % 8 < 6)
                    || (o == 3 && s % 4 == 0)
                    || ((o + s * 11 + 3 * p) % 67 < 3 && s % 11 != 2)
                {
                    let object = if o == 66 { u64::MAX } else { o };
                    rows.extend([[subject, p, object]; 2]);
                }
            }
        }
    }
    rows.sort_unstable();
    rows
}

#[test]
fn arbitrary_cuts_keep_ordered_prefixes_joins_and_no_duplicate_edges() {
    let probes = [
        [0, 0, 0],
        [2, 1, 3],
        [4, 0, 0],
        [60, 1, 6],
        [121, 0, 8],
        [u64::MAX, 1, u64::MAX],
    ];
    for repeated in [false, true] {
        let rows = fixture(repeated);
        for forest in [None, Some("cover")] {
            let forced = image(
                &rows,
                Orientation::Detached {
                    toll: 0,
                    guard: false,
                },
                forest,
            );
            assert_eq!(&forced[..8], b"TLSUCC14");
            let opened = Relation::open(&forced).unwrap();
            let part = opened.bands.detached().unwrap();
            assert_eq!(part.inner.edges() == 0, repeated);
            assert!(part.columns.len() > 1);
            for policy in ["off", "direct", "fork-merge"] {
                let rel = Relation::open(&forced).unwrap().with_alignment(policy);
                for order in ORDERS {
                    let oracle = sorted(&rows, order);
                    for &q in &probes {
                        check_lookups(&rel, &oracle, order, q);
                    }
                }
                check_intersections(&rel, &rows, &probes);
            }
            let reference = image(&rows, Orientation::Ternary(None), forest);
            let guarded = image(
                &rows,
                Orientation::Detached {
                    toll: 0,
                    guard: true,
                },
                forest,
            );
            assert_eq!(
                guarded,
                if forced.len() < reference.len() {
                    forced
                } else {
                    reference
                }
            );
        }
    }
}

#[test]
fn no_eligible_columns_and_one_symbol_decline_without_format_shift() {
    for rows in [
        vec![],
        vec![[0, 0, 0]],
        (0..123).map(|s| [s, s, s]).collect(),
        fixture(false),
    ] {
        assert_eq!(
            image(
                &rows,
                Orientation::Detached {
                    toll: u32::MAX,
                    guard: false
                },
                None
            ),
            image(&rows, Orientation::Ternary(None), None)
        );
    }
}

#[test]
fn every_truncation_fails() {
    let bytes = image(
        &fixture(false),
        Orientation::Detached {
            toll: 0,
            guard: false,
        },
        None,
    );
    assert_eq!(&bytes[..8], b"TLSUCC14");
    for i in 0..bytes.len() {
        assert!(Relation::open(&bytes[..i]).is_err());
    }
}
