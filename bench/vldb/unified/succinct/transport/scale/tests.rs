use super::super::super::{Orientation, Shape};
use super::super::{footprint, width};
use super::*;
use crate::contract::{Index, Triple, ORDERS};

#[test]
fn grants_never_wrap_or_replace_invalid_values_with_a_larger_grant() {
    assert_eq!(slots(None), SLOTS);
    assert_eq!(slots(Some("64")), SLOTS);
    assert_eq!(slots(Some("1792")), 469_745_664);
    for raw in ["", "-1", "0", "1.5", "1792MiB", "18446744073709551615"] {
        assert_eq!(slots(Some(raw)), 0);
    }
    let billion = 1_253_567_798;
    for m in [1, 99_999_999, 100_000_000, billion] {
        assert_eq!(4 * occupancy(billion, m), 4 * billion + 6 * m + 2 * (m % 2));
    }
}

fn build(rows: &[Triple], axis: Orientation, forest: Option<&str>) -> Relation {
    let index = Relation::residual::<u32>(
        rows,
        None,
        vec![],
        None,
        "off",
        None,
        Shape { axis, forest },
    );
    let mut image = Vec::new();
    index.write(&mut image).unwrap();
    Relation::open(&image).unwrap()
}

fn verify_ordinal(index: &Relation, rows: &[Triple], stops: &[usize]) {
    for compress in [false, true] {
        verify_directory(index, rows, stops, compress);
    }
}

fn verify_directory(index: &Relation, rows: &[Triple], stops: &[usize], compress: bool) {
    let n = index.bands.edges();
    let m = index.bands.axis().ones();
    let flat = index
        .bands
        .flat()
        .map(|objects| (index.bands.starts(), objects));
    let mut tmp = n / 2;
    if index.bands.is_detached() {
        // Increase only the carry grant. A51 can stage either side.
        let mut w = Work::default();
        while !index.bands.carry_admitted(&(0..m), n, tmp, &mut w) {
            tmp += 1;
        }
    }
    let size = if compress {
        pages::Plan::price(m, index.domain[0].len(), index.domain[1].len()).map(|p| p.words(m))
    } else {
        None
    };
    let exact = size.map_or_else(|| occupancy(n, m), |words| n + words) + tmp;
    for order in &ORDERS[4..] {
        let osp = order[1] == 0;
        let mut refuse = Work::default();
        assert!(!index.wide_scan(
            compress,
            flat,
            osp,
            exact - 1,
            &mut refuse,
            &mut |_, _| panic!("admission")
        ));
        assert_eq!(refuse, Work::default());
        let mut expected = rows.to_vec();
        expected.sort_unstable_by_key(|row| order.map(|i| row[i]));
        expected.dedup();
        for &cap in stops {
            let mut got = vec![];
            let mut w = Work::default();
            assert!(
                index.wide_scan(compress, flat, osp, exact, &mut w, &mut |codes, w| {
                    got.push(std::array::from_fn(|i| {
                        index.domain[i].get(codes[i] as usize, w)
                    }));
                    got.len() < cap
                })
            );
            assert_eq!(got, expected[..cap.min(n)]);
            assert_eq!(w.decoded, 0);
            assert!(w.read_bytes > 0 && w.buffered >= 2 * m as u64);
        }
    }
}

#[test]
fn wide_owner_carry_is_stable_across_flat_projected_and_split_images() {
    let mut rows = vec![];
    for s in 0..1031u64 {
        for p in [0u64, 3, 70, u64::MAX] {
            if p == 3 && s % 3 == 0 {
                continue;
            }
            let id = if s == 1030 { u64::MAX } else { 17 * s };
            for o in [0u64, 2, 7, 257 * (s % 17) + p % 7, 701 + s, u64::MAX] {
                rows.extend([[id, p, o]; 2]);
            }
        }
    }
    rows.sort_unstable();
    for axis in [
        Orientation::Rows,
        Orientation::Ternary(Some(5)),
        Orientation::Ternary(Some(usize::MAX)),
        Orientation::Detached {
            toll: 0,
            guard: false,
        },
        Orientation::Planes {
            toll: 0,
            guard: false,
        },
    ] {
        for forest in [None, Some("cover")] {
            let index = build(&rows, axis, forest);
            verify_ordinal(&index, &rows, &[1, 71, usize::MAX]);
        }
    }
}

/// More than 32 bits in both SP and OP, and enough predicates
/// that the largest subject's sort workspace controls admission.
fn wide_fixture() -> Vec<Triple> {
    let mut rows = Vec::new();
    for p in 1..=32768u64 {
        rows.push([0, p, 65536 - p]);
    }
    for i in 0..=65536u64 {
        rows.push([
            if i == 65536 { u64::MAX } else { i },
            0,
            if i == 65536 { u64::MAX } else { i },
        ]);
    }
    rows.sort_unstable();
    rows
}

#[test]
fn ordinal_and_wide_subject_orders_obey_true_33_bit_domains() {
    let rows = wide_fixture();
    let index = build(&rows, Orientation::Rows, None);
    let [s, p, o] = index.domain.each_ref().map(|d| d.len());
    assert_eq!([width(s) + width(p), width(o) + width(p)], [33, 33]);
    verify_ordinal(&index, &rows, &[usize::MAX]);
    let n = rows.len();
    let m = index.bands.axis().ones();
    let largest = 32769;
    let exact = n + m + p + 2 * largest;
    assert!(exact > n + footprint(m));
    let mut expected = rows;
    expected.sort_unstable_by_key(|r| [r[0], r[2], r[1]]);
    for (cap, allowed) in [(exact - 1, true), (exact, false), (exact, true)] {
        let mut w = Work::default();
        let mut got = vec![];
        let ok = index.sweep(cap).unwrap().source().subject_order(
            true,
            allowed,
            &mut w,
            &mut |codes, w| {
                got.push(std::array::from_fn(|i| {
                    index.domain[i].get(codes[i] as usize, w)
                }));
                true
            },
        );
        assert_eq!(ok, cap == exact && allowed);
        if ok {
            assert_eq!(got, expected);
            assert!(w.sorted >= largest as u64);
        } else {
            assert!(got.is_empty());
            if allowed {
                assert!(w.read_bytes > 0);
            } else {
                assert_eq!(w, Work::default());
            }
        }
    }
}

#[test]
fn wide_dispatch_runs_all_orders_when_selected() {
    if !allow()
        || std::env::var("TL_SUCCINCT_SWEEP").as_deref() != Ok("all")
        || std::env::var("TL_SUCCINCT_FORK_SCAN").as_deref() != Ok("all")
    {
        return;
    }
    let rows = wide_fixture();
    for axis in [Orientation::Rows, Orientation::Ternary(Some(4))] {
        let index = build(&rows, axis, None);
        for order in [ORDERS[1], ORDERS[4], ORDERS[5]] {
            let mut expected = rows.clone();
            expected.sort_unstable_by_key(|r| order.map(|i| r[i]));
            let mut got = Vec::new();
            let mut w = Work::default();
            let ok = index.try_transport(order, &[], &mut w, &mut |r| {
                got.push(r);
                true
            });
            if grant() >= 4 * rows.len() + 100_000 {
                assert!(ok);
                assert_eq!(got, expected);
                assert_eq!(w.decoded, rows.len() as u64);
            } else if grant() < footprint(rows.len()) {
                assert!(!ok);
                assert!(got.is_empty());
            }
        }
    }
}

#[test]
fn mixed_pages_cross_predicate_and_subject_boundaries_at_full_width() {
    let mut rows: Vec<_> = (0..=131072u64).map(|s| [s, u64::MAX, s % 5]).collect();
    // Consecutive singleton predicates produce pages with 63 changes.
    // The last singleton starts the dense run off the page boundary.
    rows.extend((0..=16384).map(|p| [91, p, 3]));
    rows.sort_unstable();
    for axis in [Orientation::Rows, Orientation::Ternary(Some(2))] {
        let index = build(&rows, axis, None);
        let [s, p, _] = index.domain.each_ref().map(|d| d.len());
        assert_eq!(width(s) + width(p), 33);
        let plan = pages::Plan::price(rows.len(), s, p).unwrap();
        assert!(plan.words(rows.len()) < occupancy(0, rows.len()));
        verify_directory(&index, &rows, &[1, usize::MAX], true);
    }
}

#[test]
fn page_bounds_charge_uniform_mixed_and_declined_cases() {
    let n = 1_253_567_798usize;
    let plan = pages::Plan::price(n, 92_498_623, 8604).unwrap();
    assert_eq!(plan.words(n), 694_966_284);
    assert_eq!(4 * (n + n / 2 + plan.words(n)) + 65536, 10_301_337_460);
    assert!(pages::Plan::price(1024, 1024, 1024).is_none());
    assert!(pages::Plan::price(1_000_000, 1000, 32769).is_none());
    assert!(pages::Plan::price(1_000_000, 1000, 32768).is_some());
    assert!(pages::Plan::price(1_000_000, 1usize << 32, 5).is_none());
    assert!(pages::Plan::price(0, 0, 0).is_none());
    assert_eq!(pages::Plan::price(513, 513, 1).unwrap().words(513), 257 + 9);
}

fn bounded_fixture(rows: &[Triple], axis: Orientation) {
    let index = build(rows, axis, None);
    let mut reference = rows.to_vec();
    reference.dedup();
    let n = reference.len();
    let m = index.bands.axis().ones();
    let p = index.domain[1].len();
    let bins = index.domain[0].len().div_ceil(1 << 16);
    let marks = (Bits::stream_bytes(n) / 4) as usize;
    let half = m.div_ceil(2);
    for (i, &order) in ORDERS[..3].iter().enumerate() {
        let extra = [p, 4 * p, half + p * (bins + 1)][i];
        let needs = n + half + half.max(extra);
        let projected = index.bands.is_forked();
        let exact = if projected {
            (needs + marks).max(footprint(n) + 2 * marks)
        } else {
            needs.max(footprint(n))
        };
        reference.sort_unstable_by_key(|row| order.map(|j| row[j]));
        for (budget, stop) in [(exact - 1, 0), (exact, 1), (exact, 17), (exact, usize::MAX)] {
            let mut w = Work::default();
            let mut seen = 0;
            let mut sink = |codes: [u32; 3], w: &mut Work| {
                assert!(stop > 0, "rejected plan emitted a row");
                assert_eq!(
                    reference[seen],
                    std::array::from_fn(|j| index.domain[j].get(codes[j] as usize, w))
                );
                seen += 1;
                seen < stop
            };
            let admitted = if projected {
                if let Some((items, cuts, budget)) = index.bands.restore_forks(budget, &mut w) {
                    let mut source = super::super::Source {
                        index: &index,
                        cuts: &cuts,
                        budget,
                        values: super::super::Values::Expanded(items),
                    };
                    source.bounded(order, &mut w, &mut sink)
                } else {
                    false
                }
            } else {
                index
                    .sweep(budget)
                    .unwrap()
                    .source()
                    .bounded(order, &mut w, &mut sink)
            };
            assert_eq!(admitted, stop != 0);
            assert_eq!(seen, stop.min(n));
        }
    }
}

#[test]
fn bounded_source_restores_sparse_high_halves_and_merges_tied_lists() {
    let mut rows: Vec<_> = (0..=131072).map(|s| [s, 1, s % 7]).collect();
    rows.extend([
        [0, 0, 11],
        [0, 0, 15],
        [0, 0, 15],
        [0, 1, 11],
        [131072, 0, 9],
        [131072, u64::MAX, 9],
    ]);
    rows.sort_unstable();
    for axis in [Orientation::Rows, Orientation::Ternary(Some(3))] {
        bounded_fixture(&rows, axis);
    }
}

#[test]
fn bounded_source_charges_the_active_front_even_for_a_giant_star() {
    let mut rows: Vec<_> = (0..=131072).map(|o| [u64::MAX, o % 3, o]).collect();
    rows.extend([[0, 0, 0], [u64::MAX, 1, 0], [u64::MAX, 2, 0]]);
    rows.sort_unstable();
    bounded_fixture(&rows, Orientation::Rows);
    bounded_fixture(&rows, Orientation::Ternary(None));
    bounded_fixture(&wide_fixture(), Orientation::Rows);
    bounded_fixture(&[[0, 0, 0]], Orientation::Rows);
}

#[test]
fn six_orders_with_stream_configuration_do_not_need_a_scalar_fallback() {
    if !super::super::source::limited()
        || policy() != Some(true)
        || std::env::var("TL_SUCCINCT_SWEEP").as_deref() != Ok("carry")
        || std::env::var("TL_SUCCINCT_FORK_SCAN").as_deref() != Ok("merge")
        || grant() < 400_000
    {
        return;
    }
    let mut rows: Vec<_> = (0..=131072).map(|s| [s, 1, s % 7]).collect();
    rows.extend((0..=16384).map(|p| [91, p + 2, 3]));
    rows.sort_unstable();
    for axis in [Orientation::Rows, Orientation::Ternary(Some(2))] {
        let index = build(&rows, axis, None);
        let mut expected = rows.clone();
        for order in ORDERS {
            expected.sort_unstable_by_key(|row| order.map(|j| row[j]));
            let mut seen = 0;
            let mut w = Work::default();
            assert!(index.try_transport(order, &[], &mut w, &mut |row| {
                assert_eq!(row, expected[seen]);
                seen += 1;
                true
            }));
            assert_eq!(seen, rows.len());
            assert_eq!(w.decoded, seen as u64);
        }
    }
}
