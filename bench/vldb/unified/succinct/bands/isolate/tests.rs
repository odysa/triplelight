use super::super::super::{
    tests::{check_intersections, check_intersections_with_budget, check_lookups, sorted},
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

fn coverage_fixture(interval: bool, overlap: bool) -> Vec<Triple> {
    let mut data = Vec::new();
    for i in 0..517u64 {
        let s = if i == 516 { u64::MAX } else { 17 * i };
        let active = if interval {
            (103..232).contains(&i)
        } else {
            i % 4 == 0
        };
        if active {
            for value in 0..8 {
                let o = if value == 7 { u64::MAX } else { value * 100 };
                data.extend([[s, u64::MAX, o]; 2]);
            }
        }
        if !active || overlap {
            data.push([s, u64::MAX, 1001 + i]);
        }
    }
    data.sort_unstable();
    data
}

#[test]
fn local_row_ranks_reopen_and_restore_all_four_shapes() {
    for interval in [false, true] {
        for overlap in [false, true] {
            let rows = coverage_fixture(interval, overlap);
            let old = image(
                &rows,
                Orientation::Detached {
                    toll: 0,
                    guard: false,
                },
                None,
            );
            let bytes = image(
                &rows,
                Orientation::Local {
                    toll: 0,
                    guard: false,
                },
                None,
            );
            assert_eq!(&bytes[..8], b"TLSUCC15");
            assert!(bytes.len() < old.len());
            let rel = Relation::open(&bytes).unwrap().with_alignment("fork-merge");
            let part = rel.bands.detached().unwrap();
            let target = if !overlap {
                1
            } else if interval {
                2
            } else {
                3
            };
            assert_eq!(part.support.tag(), target, "{interval:?} {overlap:?}");
            let mut w = Work::default();
            let mut j = 0;
            for i in 0..part.rows {
                let yes = if interval {
                    (103..232).contains(&i)
                } else {
                    i % 4 == 0
                };
                assert_eq!(part.direct(&(i..i + 1), &mut w), j..j + usize::from(yes));
                if yes {
                    assert_eq!(part.logical(j, &mut w), i);
                    j += 1;
                }
            }
            let probes = [
                [0, u64::MAX, 0],
                [17, u64::MAX, 101],
                [1700, u64::MAX, 100],
                [1768, u64::MAX, 600],
                [1785, u64::MAX, 1106],
                [u64::MAX, u64::MAX, u64::MAX],
            ];
            for order in ORDERS {
                let oracle = sorted(&rows, order);
                let mut actual = vec![];
                rel.visit(order, &[], 0, None, &mut w, &mut |t| {
                    actual.push(t);
                    true
                });
                assert_eq!(actual, oracle);
                for q in probes {
                    check_lookups(&rel, &oracle, order, q);
                }
            }
            check_intersections(&rel, &rows, &probes);
            let (values, cuts, _) = rel.bands.restore_forks(1 << 20, &mut w).unwrap();
            let expected = sorted(&rows, ORDERS[2]);
            assert_eq!(cuts.ones(), part.rows);
            assert_eq!(values.len(), expected.len());
            for (&o, t) in values.iter().zip(expected) {
                assert_eq!(rel.domain[2].get(o as usize, &mut w), t[2]);
            }
        }
    }
}

#[test]
fn local_support_declines_a_full_union_without_a_wire_change() {
    let data = fixture(true);
    for guard in [false, true] {
        assert_eq!(
            image(&data, Orientation::Local { toll: 0, guard }, None),
            image(&data, Orientation::Detached { toll: 0, guard }, None)
        );
    }
}

#[test]
fn sparse_support_and_hole_complement_use_identical_local_ordinals() {
    let m = 4103;
    let owners = [0, 1, 3, 55, 258, 1020, 4101, 4102];
    for overlap in [false, true] {
        let keep: Vec<usize> = (0..m)
            .filter(|row| overlap || !owners.contains(row))
            .collect();
        let live = Rows::build(m, &keep);
        let mut columns = vec![owners.map(|x| x as u32).to_vec(); 16];
        let (support, saved, g) = Support::plan(m, keep.len(), &mut columns, false);
        assert_eq!(g, 0);
        assert!(saved > 0);
        assert_eq!(support.tag(), if overlap { 3 } else { 1 });
        assert!(columns.iter().all(|v| v.iter().copied().eq(0..8)));
        let mut w = Work::default();
        for row in 0..=m {
            let j = owners.partition_point(|&x| x < row);
            assert_eq!(support.rank(row, &live, &mut w), j);
            if owners.contains(&row) {
                assert_eq!(support.owner(j, &live, &mut w), row);
            }
        }
    }
}

fn lane_fixture() -> Vec<Triple> {
    let mut data = Vec::new();
    for row in 0..517u64 {
        let s = if row == 516 { u64::MAX } else { 17 * row };
        for p in [0, u64::MAX] {
            if (row + u64::from(p > 0)) % 4 != 1 {
                for lane in 0..3u64 {
                    let size = if lane == 2 { 5 } else { 6 };
                    let symbol = (row * (1 + lane) + u64::from(p > 0)) % size;
                    let code = 3 * symbol + lane;
                    data.extend([[s, p, 100 * code]; 2]);
                }
            }
            data.push([
                s,
                p,
                if row == 516 {
                    u64::MAX
                } else {
                    10001 + row * 2 + u64::from(p > 0)
                },
            ]);
        }
    }
    data.sort_unstable();
    data
}

#[test]
fn colored_columns_preserve_both_axis_orders_and_same_lane_exclusion() {
    let original = Orientation::Lanes {
        toll: 0,
        guard: false,
    };
    check_functional(original, b"TLSUCC16");
}

#[test]
fn vertical_columns_reopen_all_orders_and_cross_lane_meet() {
    let vertical = Orientation::Planes {
        toll: 0,
        guard: false,
    };
    check_functional(vertical, b"TLSUCC17");
}

fn check_functional(axis: Orientation, magic: &[u8; 8]) {
    let rows = lane_fixture();
    for forest in [None, Some("cover")] {
        let base = image(
            &rows,
            Orientation::Local {
                toll: 0,
                guard: false,
            },
            forest,
        );
        let raw = image(&rows, axis, forest);
        // The old two-step decision rejected this noncontiguous
        // support when each column had to keep its own mask.
        assert_eq!(&base[..8], b"TLSUCC14");
        assert_eq!(&raw[..8], magic);
        assert!(raw.len() < base.len());
        let relation = Relation::open(&raw).unwrap().with_alignment("fork-merge");
        assert_eq!(relation.bands.detached().unwrap().lanes.count(), 3);
        let probes = [
            [0, 0, 0],
            [0, 0, 100],
            [0, 0, 300],
            [17, 0, 10003],
            [34, 0, 600],
            [51, u64::MAX, 300],
            [102, u64::MAX, 1200],
            [u64::MAX, u64::MAX, u64::MAX],
        ];
        for order in ORDERS {
            let oracle = sorted(&rows, order);
            let mut got = vec![];
            let mut w = Work::default();
            relation.visit(order, &[], 0, None, &mut w, &mut |r| {
                got.push(r);
                true
            });
            assert_eq!(got, oracle);
            for q in probes {
                check_lookups(&relation, &oracle, order, q);
            }
        }
        // COUNT needs no buffer. Each ordered emit merges at most
        // one candidate per function with the retained stream.
        check_intersections_with_budget(&relation, &rows, &probes, 3);
        let mut w = Work::default();
        let pos = ORDERS[3];
        assert_eq!(
            relation.intersect_count((pos, [0, 0]), (pos, [0, 300]), &mut w),
            0
        );
        assert_eq!((w.decoded, w.buffered, w.sorted), (0, 0, 0));
        let mut w = Work::default();
        let first = relation.intersect_count((ORDERS[0], [0, 0]), (ORDERS[0], [34, 0]), &mut w);
        let mut hits = vec![];
        assert_eq!((w.decoded, w.buffered, w.sorted), (0, 0, 0));
        relation.intersect(
            (ORDERS[0], [0, 0]),
            (ORDERS[0], [34, 0]),
            &mut w,
            &mut |x| {
                hits.push(x);
                true
            },
        );
        assert_eq!(first, hits.len() as u64);
        let mut w = Work::default();
        let (values, _, _) = relation.bands.restore_forks(1 << 20, &mut w).unwrap();
        let expected = sorted(&rows, ORDERS[2]);
        assert_eq!(values.len(), expected.len());
        for (&o, t) in values.iter().zip(expected) {
            assert_eq!(relation.domain[2].get(o as usize, &mut w), t[2]);
        }
    }
}

#[test]
fn shifted_columns_cover_variable_degrees_and_cross_predicate_ranges() {
    let mut rows = Vec::new();
    for row in 0..1033u64 {
        let s = if row == 1032 { u64::MAX } else { row * 17 };
        for p in [0, u64::MAX] {
            for lane in 0..3u64 {
                if lane == 0 && [1, 62, 63, 256, 1032].contains(&row) {
                    continue;
                }
                if lane == 1 && [0, 63, 1010].contains(&row) {
                    continue;
                }
                let digit = (row + lane + u64::from(p > 0)) % 7;
                let copies = if lane == 0 && [0, 64, 255].contains(&row) {
                    3
                } else if lane == 1 && row == 65 {
                    2
                } else {
                    1
                };
                for j in 0..copies {
                    rows.extend([[s, p, 100 * (3 * ((digit + j) % 7) + lane)]; 2]);
                }
            }
            rows.push([
                s,
                p,
                if row == 1032 {
                    u64::MAX
                } else {
                    10001 + 2 * row + u64::from(p > 0)
                },
            ]);
        }
    }
    rows.sort_unstable();
    let axis = Orientation::Shift {
        toll: 0,
        guard: false,
    };
    for forest in [None, Some("cover")] {
        let base = image(
            &rows,
            Orientation::Planes {
                toll: 0,
                guard: false,
            },
            forest,
        );
        let raw = image(&rows, axis, forest);
        assert_eq!(&raw[..8], b"TLSUCC18");
        assert!(raw.len() < base.len());
        let rel = Relation::open(&raw).unwrap().with_alignment("fork-merge");
        let d = rel.bands.detached().unwrap();
        assert_eq!(d.lanes.count(), 3);
        let probes = [
            [0, 0, 0],
            [0, 0, 300],
            [0, 0, 200],
            [17, 0, 10003],
            [34, u64::MAX, 600],
            [63 * 17, u64::MAX, 100],
            [64 * 17, 0, 1200],
            [u64::MAX, u64::MAX, u64::MAX],
        ];
        for order in ORDERS {
            let wanted = sorted(&rows, order);
            let mut got = vec![];
            rel.visit(order, &[], 0, None, &mut Work::default(), &mut |t| {
                got.push(t);
                true
            });
            assert_eq!(got, wanted);
            for q in probes {
                check_lookups(&rel, &wanted, order, q);
            }
        }
        check_intersections_with_budget(&rel, &rows, &probes, 6);
        let mut w = Work::default();
        let n = rel.intersect_count((ORDERS[3], [0, 0]), (ORDERS[3], [0, 300]), &mut w);
        assert!(n > 0);
        assert_eq!((w.decoded, w.buffered, w.sorted), (0, 0, 0));
        let (labels, cuts, _) = rel.bands.restore_forks(1 << 20, &mut w).unwrap();
        assert_eq!(cuts.ones(), 2066);
        let expected = sorted(&rows, ORDERS[2]);
        assert_eq!(labels.len(), expected.len());
        for (&x, r) in labels.iter().zip(expected) {
            assert_eq!(rel.domain[2].get(x as usize, &mut w), r[2]);
        }
    }
}
