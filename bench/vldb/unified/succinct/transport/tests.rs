use super::{footprint, Relation, Work, SLOTS};
use crate::contract::{Triple, ORDERS};

fn check(mut rows: Vec<Triple>) {
    rows.sort_unstable();
    let index = Relation::construct(&rows, 0);
    rows.dedup();
    check_index(&rows, &index);
}

fn check_index(rows: &[Triple], index: &Relation) {
    let n = rows.len();
    let m = index.bands.starts().ones();
    // First budget forces one-sided partitions on both majorities.
    for budget in [footprint(n).max(n + footprint(m)), SLOTS] {
        let sweep = index.sweep(budget).unwrap();
        for order in ORDERS {
            let mut values = vec![vec![]];
            if order[0] == 1 {
                values.extend([0, 1, 3, u64::MAX - 1, u64::MAX].map(|p| vec![p]));
            }
            for prefix in values {
                let mut expected: Vec<_> = rows
                    .iter()
                    .copied()
                    .filter(|t| prefix.is_empty() || t[1] == prefix[0])
                    .collect();
                expected.sort_unstable_by_key(|t| order.map(|j| t[j]));
                for stop in [1, 71, usize::MAX] {
                    let mut out = Vec::new();
                    let mut w = Work::default();
                    let handled = sweep.scan(order, &prefix, 1, &mut w, &mut |codes, w| {
                        out.push(std::array::from_fn(|j| {
                            index.domain[j].get(codes[j] as usize, w)
                        }));
                        out.len() < stop
                    });
                    if !handled {
                        assert!(budget < SLOTS);
                        assert!(out.is_empty());
                    } else {
                        assert_eq!(
                            out,
                            expected[..stop.min(expected.len())],
                            "{order:?} {prefix:?} {budget}"
                        );
                    }
                }
            }
        }
    }
}

#[test]
fn carries_preserve_arbitrary_ordered_u64_domains() {
    check(vec![[0, 0, u64::MAX]; 3]);
    check((0..128).map(|s| [s, 0, 0]).collect());
    for seed in [1, 4, 79] {
        let mut rows = vec![];
        for i in 0..2371u64 {
            let s = if i % 5 == 0 { u64::MAX } else { i % 67 };
            let p = if i % 3 == 0 { 0 } else { i % 13 };
            let o = i.wrapping_mul(0xf3e5a7b124281d1f).rotate_left(seed) % 271;
            rows.extend([[s, p, o], [s, u64::MAX, o], [s, p, o]]);
        }
        check(rows);
    }
}

#[test]
fn exact_memory_rejection_emits_nothing() {
    let rows = (0..4097).map(|o| [1, 3, o]).collect::<Vec<_>>();
    let index = Relation::construct(&rows, 0);
    let mut w = Work::default();
    // With the bounded transport path, a previously too-small
    // 128-slot allocation can stream the whole support in tiles.
    let mut count = 0;
    assert!(index
        .sweep(128)
        .unwrap()
        .tiled(ORDERS[5], &[], (17, 1, true), &mut w, &mut |_, _| {
            count += 1;
            true
        }));
    assert_eq!(count, rows.len());
    assert!(!index.sweep(1).unwrap().tiled(
        ORDERS[5],
        &[],
        (17, 1, true),
        &mut w,
        &mut |_, _| panic!("no two-plane tile")
    ));
    for order in ORDERS {
        assert!(!index
            .sweep(128)
            .unwrap()
            .scan(order, &[], 1, &mut w, &mut |_, _| panic!(
                "unexpected result"
            )));
        assert!(!index
            .sweep(SLOTS)
            .unwrap()
            .scan(order, &[], 5000, &mut w, &mut |_, _| panic!(
                "below threshold"
            )));
    }
    // The ordinary subject order materializes this entire SOP run.
    // The bounded reader can stream its only predicate in object order.
    let sweep = index.sweep(footprint(rows.len())).unwrap();
    assert!(!sweep.source().subjects_first(true, &mut w, &mut |_, _| {
        panic!("a materialized SOP run exceeds budget")
    }));
    let mut seen = 0;
    assert!(sweep.source().bounded(ORDERS[1], &mut w, &mut |row, _| {
        assert_eq!(row, [0, 0, seen]);
        seen += 1;
        true
    }));
    assert_eq!(seen as usize, rows.len());
    assert!(!index.sweep(footprint(rows.len()) - 1).unwrap().scan(
        ORDERS[1],
        &[],
        1,
        &mut w,
        &mut |_, _| panic!("below restore budget")
    ));
}

#[test]
fn sparse_object_bitmap_keeps_external_ids_at_full_precision() {
    use crate::contract::Index;
    let mut rows = Vec::new();
    for s in 0..591u64 {
        for p in 0..4u64 {
            for k in 0..26u64 {
                let o = (s * 41 + p * 67 + k * 313) % 383;
                rows.push([s, p, u64::MAX - (o + o / 7)]);
            }
        }
    }
    rows.sort_unstable();
    let index = Relation::construct(&rows, 0);
    assert!(matches!(index.domain[2], super::Alphabet::Bitmap { .. }));
    for order in ORDERS {
        let mut expected = rows.clone();
        expected.sort_unstable_by_key(|t| order.map(|j| t[j]));
        let mut actual = vec![];
        index.visit(order, &[], 0, None, &mut Work::default(), &mut |t| {
            actual.push(t);
            true
        });
        assert_eq!(actual, expected);
    }
}

#[test]
fn support_reuse_preserves_pos_order_and_rejects_before_emission() {
    let mut source = Vec::new();
    for s in 0..193u64 {
        for p in 0..11u64 {
            // Complete, dense and tiny sets interleaved; at least one
            // unused scratch bit in each dense packet.
            if p % 3 == 0 || (p % 3 == 1 && s % 5 != 0) || (p % 3 == 2 && s == p) {
                for k in 0..if p == 0 { 9 } else { 1 } {
                    source.push([s, p, (37 * s + 71 * k + p * 149) % 380]);
                }
            }
        }
    }
    source.sort_unstable();
    let index = Relation::construct(&source, 0);
    source.sort_unstable_by_key(|&[s, p, o]| [p, o, s]);
    for stop in [1, 133, 193 * 9 + 10, usize::MAX] {
        for compact in [false, true] {
            let mut seen = Vec::new();
            assert!(index.sweep(SLOTS).unwrap().source().scatter(
                compact,
                &mut Work::default(),
                &mut |row, w| {
                    seen.push(std::array::from_fn(|j| {
                        index.domain[j].get(row[j] as usize, w)
                    }));
                    seen.len() < stop
                }
            ));
            assert_eq!(seen, source[..stop.min(source.len())]);
        }
    }
    let n = source.len();
    let sweep = index.sweep(n + n / 2 + 1200).unwrap();
    let mut w = Work::default();
    assert!(!sweep
        .source()
        .scatter(false, &mut w, &mut |_, _| panic!("lists should not fit")));
    assert!(sweep.source().scatter(true, &mut w, &mut |_, _| true));
    assert!(w.read_bytes > 0);
}

#[test]
fn monotone_tiles_cover_large_ties_small_ranges_and_early_stop() {
    let mut rows = Vec::new();
    for s in 0..137u64 {
        for p in [0, 10, 80, 901, u64::MAX] {
            if p == 0 || s % p.min(9) != 0 {
                rows.extend([[s, p, 1], [s, p, s % 8 + 42], [s, p, (s * 137) % 791 + 400]]);
            }
        }
    }
    rows.sort_unstable();
    let index = Relation::construct(&rows, 0);
    let sweep = index.sweep(SLOTS).unwrap();
    for order in [ORDERS[3], ORDERS[4], ORDERS[5]] {
        let mut prefixes = vec![vec![]];
        if order[0] == 1 {
            prefixes.extend([0, 10, 31, u64::MAX].map(|p| vec![p]));
        }
        for prefix in prefixes {
            let mut sorted: Vec<_> = rows
                .iter()
                .copied()
                .filter(|row| prefix.is_empty() || prefix[0] == row[1])
                .collect();
            sorted.sort_unstable_by_key(|row| order.map(|j| row[j]));
            for tile in [1, 23, 64, 197, 983, 2048] {
                for reuse in [false, true] {
                    for limit in [1, 67, usize::MAX] {
                        let mut seen = Vec::new();
                        let handled = sweep.tiled(
                            order,
                            &prefix,
                            (tile, 1, reuse),
                            &mut Work::default(),
                            &mut |codes, w| {
                                seen.push(std::array::from_fn(|j| {
                                    index.domain[j].get(codes[j] as usize, w)
                                }));
                                seen.len() < limit
                            },
                        );
                        if handled {
                            assert_eq!(seen, sorted[..limit.min(sorted.len())]);
                        } else {
                            assert!(seen.is_empty());
                            assert_eq!(order, ORDERS[4]);
                            assert!(tile < sorted.iter().filter(|row| row[2] == 1).count());
                        }
                    }
                }
            }
        }
    }
}

#[test]
fn wide_tags_when_combined_role_width_exceeds_a_word() {
    let n = 65_537;
    let rows = (0..n)
        .map(|i| [u64::MAX - (n - 1 - i), (i * 257) % n, i % 257])
        .collect::<Vec<_>>();
    let index = Relation::construct(&rows, 0);
    let sweep = index.sweep(2048).unwrap();
    for order in [ORDERS[4], ORDERS[5]] {
        let mut expected = rows.clone();
        expected.sort_unstable_by_key(|t| order.map(|j| t[j]));
        let mut seen = Vec::new();
        assert!(sweep.tiled(
            order,
            &[],
            (2048, 1, true),
            &mut Work::default(),
            &mut |row, w| {
                seen.push(std::array::from_fn(|j| {
                    index.domain[j].get(row[j] as usize, w)
                }));
                true
            }
        ));
        assert_eq!(seen, expected);
    }
    assert!(!index.sweep(3).unwrap().tiled(
        ORDERS[5],
        &[],
        (64, 1, true),
        &mut Work::default(),
        &mut |_, _| panic!("u64 tags exceed budget")
    ));
}

#[test]
fn signed_programs_restore_all_orders_within_the_dispatch_budget() {
    let mut rows = Vec::new();
    for s in 0..2117u64 {
        for p in 0..8 {
            let present = match p {
                0 => s % 17 != 2,
                1 | 2 => s % 13 < 3,
                3 => s % 5 == 2 || s < 54,
                4 => s % 17 == 2,
                5 => s > 150 && s < 605 || s % 17 == 2,
                6 => !(64..=2110).contains(&s),
                _ => true,
            };
            if present {
                rows.extend([[s, p, 0], [s, p, s % 19 + 1]]);
            }
        }
    }
    for mode in ["direct", "positive", "strip", "cover"] {
        let index =
            Relation::residual::<u32>(&rows, None, vec![], None, "off", None, Some(mode).into());
        check_index(&rows, &index);
        let mut w = Work::default();
        assert!(!index
            .sweep(1)
            .unwrap()
            .scan(ORDERS[0], &[], 1, &mut w, &mut |_, _| panic!("no space")));
    }
    let one: Vec<_> = (0..300).map(|i| [i, 0, 0]).collect();
    let index =
        Relation::residual::<u32>(&one, None, vec![], None, "off", None, Some("cover").into());
    check_index(&one, &index);
}

#[test]
fn transpose_scan_obeys_budget_order_and_early_stop() {
    for (subjects, predicates) in [
        (1u64, 1u64),
        (63, 65),
        (64, 127),
        (65, 128),
        (129, 257),
        (191, 1024),
    ] {
        let mut rows = Vec::new();
        for s in 0..subjects {
            for p in 0..predicates {
                let seen = match p % 5 {
                    0 => s % 13 != 5,
                    1 => s % 11 < 3 || s == subjects - 1,
                    2 => s % (p + 2) == 0,
                    3 => s == subjects / 2 || s.is_multiple_of(4),
                    _ => true,
                };
                if seen {
                    rows.extend([[s, p, s % 36], [s, p, u64::MAX - (p % 17)]]);
                }
            }
        }
        for mode in ["positive", "strip", "cover"] {
            let index = Relation::residual::<u32>(
                &rows,
                None,
                vec![],
                None,
                "off",
                None,
                Some(mode).into(),
            );
            let mut w = Work::default();
            for (sop, order) in [(false, ORDERS[0]), (true, ORDERS[1])] {
                let mut expected = rows.clone();
                expected.sort_unstable_by_key(|t| order.map(|i| t[i]));
                let exact = footprint(rows.len()).max(
                    rows.len()
                        + predicates as usize
                        + index.forest.as_ref().unwrap().transpose_slots()
                        + if sop {
                            index.sweep(SLOTS).unwrap().source().sop_bound(&mut w)
                        } else {
                            0
                        },
                );
                assert!(!index.sweep(exact - 1).unwrap().source().transpose_scan(
                    sop,
                    &mut w,
                    &mut |_, _| panic!("budget")
                ));
                for stop in [1, 85, usize::MAX] {
                    let mut output = Vec::new();
                    assert!(index.sweep(exact).unwrap().source().transpose_scan(
                        sop,
                        &mut w,
                        &mut |codes, w| {
                            output.push(std::array::from_fn(|j| {
                                index.domain[j].get(codes[j] as usize, w)
                            }));
                            output.len() < stop
                        }
                    ));
                    assert_eq!(output, expected[..stop.min(expected.len())]);
                }
            }
        }
    }
}
