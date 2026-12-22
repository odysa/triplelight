use super::super::super::{bands::Terminal, Orientation, Shape};
use super::*;
use crate::contract::Index;
const MAX: u64 = u64::MAX;

fn build(rows: &[Triple], axis: Orientation) -> Relation {
    let rel = Relation::residual::<u32>(
        rows,
        None,
        vec![],
        None,
        "off",
        None,
        Shape { axis, forest: None },
    )
    .with_source_ranks();
    let mut image = vec![];
    rel.write(&mut image).unwrap();
    let streamed = Relation::open_reader(&mut image.as_slice(), image.len(), 1 << 24);
    if matches!(axis, Orientation::Objects) || rel.domain[1].len() > super::super::super::P_LIMIT {
        assert!(streamed.is_err());
        Relation::open(&image).unwrap()
    } else {
        streamed.unwrap()
    }
}

fn graph(n: u64) -> Vec<Triple> {
    let mut rows = Vec::new();
    for i in 0..n {
        let s = if i + 1 == n { MAX } else { i * 19 };
        for p in [0, 1 + i % 259, MAX] {
            if p == MAX && i % 2 == 0 {
                continue;
            }
            let objects = if i % 71 == 0 { 271 } else { i % 4 + 1 };
            for j in 0..objects {
                let o = (i * 13 + j * 47) % 271;
                let o = if o == 270 { MAX } else { o * 103 };
                rows.extend([[s, p, o]; 2]);
            }
        }
    }
    rows.sort_unstable();
    rows
}

fn check(index: &Relation, rows: &[Triple], p: Option<u64>, caps: &[usize]) {
    let mut expected: Vec<_> = rows
        .iter()
        .copied()
        .filter(|r| p.is_none_or(|v| v == r[1]))
        .collect();
    expected.sort_unstable_by_key(|&[s, p, o]| [o, p, s]);
    expected.dedup();
    for &limit in caps {
        let refused = |grant| {
            let mut w = Work::default();
            let data = index
                .monotone_probe(p, limit, grant, &mut w, &mut |_| panic!("refusal emitted"))
                .unwrap();
            assert_eq!(&data[5..11], &[0; 6]);
            assert_eq!((w.decoded, w.sorted, w.buffered), (0, 0, 0));
            data[2] as usize
        };
        let exact = refused(0);
        assert_eq!(refused(exact - 1), exact);
        for stop in [1, 127, usize::MAX] {
            let mut w = Work::default();
            let mut i = 0;
            let data = index
                .monotone_probe(p, limit, exact, &mut w, &mut |row| {
                    assert_eq!(row, expected[i]);
                    i += 1;
                    i < stop
                })
                .unwrap();
            assert_eq!(i, stop.min(expected.len()));
            assert_eq!(w.decoded, i as u64);
            assert_eq!(data[0], expected.len() as u64);
            assert_eq!(data[5], 1);
            if data[16] != 0 {
                assert_eq!((data[16], data[3], data[4]), (i as u64, 0, 0));
                assert!(data[17] <= w.read_bytes);
            }
            assert_eq!(data[10], u64::from(stop > i));
            assert!(data[7] <= data[6] && data[9] <= data[0]);
            assert!(data[3].max(data[4] + data[6]) + (64 << 10) <= data[2]);
            if stop > i {
                assert_eq!(
                    w.sorted,
                    data[0]
                        + u64::from(data[16] == 0 && p.is_none() && index.domain[1].len() > 1)
                            * data[1]
                );
            }
        }
    }
}

#[test]
fn an_exact_grant_covers_canonical_and_projected_streams_after_reopen() {
    let rows = graph(267);
    for axis in [
        Orientation::Rows,
        Orientation::BranchDepth(3),
        Orientation::Binary,
        Orientation::Ternary(Some(usize::MAX)),
        Orientation::Ternary(Some(2)),
        Orientation::Terminal(Terminal::Project),
        Orientation::Terminal(Terminal::First),
    ] {
        let index = build(&rows, axis);
        for p in [None, Some(0), Some(1), Some(MAX)] {
            check(&index, &rows, p, &[0, 1, 63, usize::MAX]);
        }
    }
}

#[test]
fn large_equal_keys_and_absent_markers_do_not_require_an_output_sized_run() {
    let rows = (0..1301)
        .map(|i| [i, 0, if i < 1000 { 0 } else { i % 271 }])
        .collect::<Vec<_>>();
    for axis in [
        Orientation::Rows,
        Orientation::Terminal(Terminal::Singleton),
    ] {
        let index = build(&rows, axis);
        for p in [None, Some(0)] {
            check(&index, &rows, p, &[0, 5, 127, 1301]);
        }
    }
    let rows = vec![[0, 0, 0], [0, 0, 0], [1, 0, 0], [2, 0, 0], [3, 0, 0]];
    let index = build(&rows, Orientation::Rows);
    check(&index, &rows, None, &[0, 3]);
}

#[test]
fn absent_keys_and_unpriced_layouts_decline_before_output() {
    let rows = graph(17);
    for (axis, p) in [
        (Orientation::Objects, None),
        (Orientation::Rows, Some(6831)),
    ] {
        let rel = build(&rows, axis);
        assert!(rel
            .monotone_probe(p, 0, usize::MAX, &mut Work::default(), &mut |_| panic!(
                "unexpected output"
            ))
            .is_none());
    }
    assert_eq!(cap("0"), Some(0));
    assert_eq!(cap("128"), Some(128));
    for input in ["", "na", "-1", "4294967296"] {
        assert!(cap(input).is_none());
    }
}
#[test]
fn direct_recovery_does_not_truncate_an_extra_predicate_bit() {
    let mut rows = (0..65536u64).map(|p| [0, p, p % 3]).collect::<Vec<_>>();
    rows.push([MAX, MAX, MAX]);
    let index = build(&rows, Orientation::Rows);
    let mut emitted = Vec::new();
    let mut w = Work::default();
    let report = index.monotone_probe(Some(MAX), 131072, 1 << 20, &mut w, &mut |t| {
        emitted.push(t);
        true
    });
    if std::env::var("TL_SUCCINCT_MONOTONE_OWNERS").as_deref() == Ok("direct") {
        let data = report.unwrap();
        assert_eq!(emitted, [[MAX, MAX, MAX]]);
        assert_eq!(data[16], 1);
        assert!(data[17] > 0);
        assert_eq!(&data[3..5], &[0, 0]);
    } else {
        assert!(report.is_none() && emitted.is_empty());
    }
}
#[test]
fn ordered_source_frontiers_keep_numeric_ps_addresses_through_folded_layers() {
    let mut folded = false;
    for predicates in [1, 2, 5, 33, 131, 509] {
        let mut rows = vec![];
        for s in 0..1537 {
            // Include every predicate. Adjacent groups repeat a subject
            // inside the source queue but never within a final posting.
            for p in 0..predicates {
                if p == 0 || s == 0 || p < 3 && s % 5 > 0 || (p * 79 + s * 67) % 313 < 3 {
                    rows.push([s, p, (s + p) % 23]);
                }
            }
        }
        let mut expected = rows
            .iter()
            .map(|&[s, p, _]| (p as u32, s as u32))
            .collect::<Vec<_>>();
        expected.sort_unstable();
        for pivot in [None, Some("multi")] {
            let index = Relation::place::<u32>(
                &rows,
                None,
                vec![],
                None,
                "off",
                None,
                (
                    Shape {
                        axis: Orientation::Rows,
                        forest: None,
                    },
                    pivot,
                ),
            )
            .with_source_ranks();
            folded |= index.predicates.fold().is_some();
            let mut w = Work::default();
            let mut cost = Cost::default();
            let (stage, live) = Owners::charge(&index, None, Mode::Stream);
            let owners = Owners::new(&index, None, Mode::Stream, &mut cost, &mut w).unwrap();
            let m = rows.len() as u64;
            assert_eq!(cost.depth, index.predicates.remaining() as u64);
            assert_eq!(cost.peak == 0, predicates == 1);
            assert!(cost.peak <= cost.bound);
            assert!((m * u64::from(predicates != 1)..=m * (1 + cost.depth)).contains(&cost.appends));
            assert!(w.buffered >= cost.appends + m);
            assert!(stage >= live && stage as u64 * 4 >= 4 * m + cost.peak);
            for (i, &(p, s)) in expected.iter().enumerate() {
                assert_eq!(owners.resolve(i as u32, 73), [s, p, 73]);
            }
        }
    }
    assert!(folded);
}

#[test]
fn packed_subjects_pay_for_the_exact_missing_owner_then_resume() {
    let mut rows = vec![];
    for s in 0..131072 {
        rows.push([s, 0, s % 89]);
        if s <= 4096 || s >= 126977 {
            rows.push([s, 1, s % 89]);
        }
    }
    let index = build(&rows, Orientation::Rows);
    let mut w = Work::default();
    let mut cost = Cost::default();
    let quote = Quote::new(&index, true, false, &mut w).unwrap();
    let (stage, live) = quote.slots(&index);
    let packed = Packed::new(&index, quote, &mut cost, &mut w).unwrap();
    assert_eq!(stage * 4, live * 4 + cost.bound as usize);
    assert!(cost.peak <= cost.bound && stage * 4 < 4 * rows.len());
    let before = w.read_bytes;
    rows.sort_unstable_by_key(|&[s, p, _]| (p, s));
    for (i, &[s, p, o]) in rows.iter().enumerate().rev() {
        let actual = packed.resolve(&index, i as u32, o as u32, &mut cost, &mut w);
        assert_eq!(actual, [s as u32, p as u32, o as u32]);
    }
    assert_eq!(cost.packed.fallback, 63);
    assert_eq!(cost.packed.anchors, 8192);
    assert!(cost.packed.reads > 0 && w.read_bytes - before == cost.packed.reads);
    let slab = Quote::new(&index, true, true, &mut w).unwrap();
    let (slab_stage, slab_live) = slab.slots(&index);
    assert!(slab_stage < stage && slab_live < live);
    let mut ledger = Cost::default();
    let exact = Packed::new(&index, slab, &mut ledger, &mut w).unwrap();
    let before = w.read_bytes;
    for (i, &[s, p, o]) in rows.iter().enumerate().rev() {
        assert_eq!(
            exact.resolve(&index, i as u32, o as u32, &mut ledger, &mut w),
            [s as u32, p as u32, o as u32]
        );
    }
    assert_eq!(ledger.packed.fallback, 0);
    assert_eq!(w.read_bytes, before);
    assert_eq!(
        ledger.packed.stores + cost.packed.samples,
        cost.packed.stores + ledger.packed.samples
    );
}

#[test]
fn shared_x_splits_price_each_occupied_prefix_once_and_fill_numeric_bins() {
    let mut reduced = false;
    let mut folded = false;
    for predicates in [1, 2, 3, 7, 19, 63, 71, 257, 541, 8604, 65536] {
        let mut rows = Vec::new();
        for p in 0..predicates {
            let count = if p < 3 { 1117 } else { 1 + p % 3 };
            for i in 0..count {
                rows.push([(p * 23 + i * 93) % 1117, p, (p + i) % 67]);
            }
        }
        rows.sort_unstable();
        rows.dedup();
        let mut expected = rows
            .iter()
            .map(|&[s, p, _]| (p as u32, s as u32))
            .collect::<Vec<_>>();
        expected.sort_unstable();
        expected.dedup();
        for pivot in [None, Some("multi")] {
            let index = Relation::place::<u32>(
                &rows,
                None,
                vec![],
                None,
                "off",
                None,
                (
                    Shape {
                        axis: Orientation::Rows,
                        forest: None,
                    },
                    pivot,
                ),
            )
            .with_source_ranks();
            folded |= index.predicates.fold().is_some();
            let mut reports = vec![];
            for leaves in [false, true] {
                let mut cost = Cost::default();
                let mut w = Work::default();
                let plan = Quote::new(&index, leaves, false, &mut w).unwrap();
                let charge = plan.slots(&index);
                let census = w.read_bytes;
                assert_eq!((w.buffered, w.sorted, w.decoded), (0, 0, 0));
                let packed = Packed::new(&index, plan, &mut cost, &mut w).unwrap();
                let build = w.read_bytes;
                for (i, &(p, s)) in expected.iter().enumerate().rev() {
                    assert_eq!(
                        packed.resolve(&index, i as u32, 53, &mut cost, &mut w),
                        [s, p, 53]
                    );
                }
                reports.push((charge, census, build, w.buffered, w.read_bytes - build));
            }
            let [old, new] = reports.as_slice() else {
                unreachable!()
            };
            assert_eq!(new.0, old.0);
            assert!(new.1 <= old.1);
            reduced |= new.1 < old.1;
            assert_eq!(old.2 - 2 * old.1, new.2 - new.1);
            assert_eq!(old.3 + predicates, new.3);
            assert_eq!(old.4, new.4);
        }
    }
    assert!(folded && reduced);
}
