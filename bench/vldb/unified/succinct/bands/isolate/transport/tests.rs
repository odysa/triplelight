use super::super::{Hits, Lanes, Mask, Orientation, Rows};
use super::*;

/// Partition by hand to exercise every live-row encoding regardless of
/// the builder's cost choices. Direct labels straddle the residual ones.
fn sample(mode: usize, depth: usize) -> (Bands, Vec<Vec<u32>>) {
    let rows = 1097;
    let labels = [1u32, 63, 130];
    let mut masks = labels.map(|_| vec![]);
    let mut all = vec![];
    let mut retained = vec![];
    let mut starts = vec![];
    let mut live = vec![];
    for i in 0..rows {
        let omitted = match mode {
            0 => false,
            1 => [0, 1, 65, 1095, 1096].contains(&i),
            2 => i % 5 == 2,
            _ => true,
        };
        let mut row = vec![];
        if !omitted {
            live.push(i);
            starts.push(retained.len());
            row.push(2 * (i as u32 % 65));
            if i % 19 == 0 {
                row.push(129);
            }
            retained.extend_from_slice(&row);
        }
        for (j, &o) in labels.iter().enumerate() {
            if (omitted && j == i % 3) || i % [7, 23, 1031][j] == 0 {
                masks[j].push(i as u32);
                row.push(o);
            }
        }
        row.sort_unstable();
        all.push(row);
    }
    let map = Rows::build(rows, &live);
    assert!(matches!(
        (&map, mode),
        (Rows::All, 0) | (Rows::Holes { .. }, 1) | (Rows::Dense(_), 2) | (Rows::Empty, 3)
    ));
    let mut edges = retained.len();
    let mut columns = vec![];
    for (&o, mask) in labels.iter().zip(masks) {
        let base = edges;
        edges += mask.len();
        columns.push(Column {
            code: o as usize,
            base,
            hits: Hits::Mask(Mask::build(rows, &mask)),
        });
    }
    let inner = Bands::forks(retained, starts, 131, Orientation::Ternary(Some(depth)));
    let part = Detached {
        rows,
        edges,
        inner,
        columns,
        lanes: Lanes::default(),
        live: map,
        support: super::super::Support::Global,
    };
    (Bands::isolated(part), all)
}

#[test]
fn inverse_interleave_preserves_both_planes_and_rejects_before_allocation() {
    for mode in 0..=3 {
        for depth in [0, 1, 3, 8] {
            if mode == 3 && depth > 0 {
                continue;
            }
            let (bands, rows) = sample(mode, depth);
            let part = bands.detached().unwrap();
            let n = part.edges;
            let budget = part.peak();
            let mut w = Work::default();
            assert!(bands.restore_forks(budget - 1, &mut w).is_none());
            assert_eq!(w, Work::default());
            let (items, marks, rest) = bands.restore_forks(budget, &mut w).unwrap();
            assert_eq!(items, rows.iter().flatten().copied().collect::<Vec<_>>());
            assert_eq!(rest, budget - (Bits::stream_bytes(n) / 4) as usize);
            let mut i = 0;
            marks.runs(0..n, &mut Work::default(), |run, _| {
                assert_eq!(items[run], rows[i]);
                i += 1;
                true
            });
            assert_eq!(i, rows.len());
            assert_eq!(w.decoded, 0);
            assert!(w.buffered > n as u64 && w.read_bytes > 0 && w.sorted > 0);
        }
    }
}

#[test]
fn bounded_carry_handles_saved_owners_and_saved_direct_columns() {
    for mode in 0..=3 {
        for depth in [0, 2, 8] {
            if mode == 3 && depth > 0 {
                continue;
            }
            let (bands, rows) = sample(mode, depth);
            for r in [0..rows.len(), 0..2, 65..1026, 57..68, 1095..1097] {
                let mut expected = vec![];
                for i in r.clone() {
                    for &code in &rows[i] {
                        expected.push((code, i as u32));
                    }
                }
                expected.sort_unstable();
                let edges = expected.len();
                let direct = expected
                    .iter()
                    .filter(|(o, _)| [1, 63, 130].contains(o))
                    .count();
                let least = direct.min(r.len());
                let mut w = Work::default();
                if least != 0 {
                    assert!(!bands.carry_admitted(&r, edges, least - 1, &mut w));
                }
                for slots in [least.max(edges / 2), edges] {
                    assert!(bands.carry_admitted(&r, edges, slots, &mut w));
                    for stop in [1, 53, usize::MAX] {
                        let mut tags = vec![u32::MAX; edges + 13];
                        for i in r.clone() {
                            tags[i - r.start] = i as u32;
                        }
                        let mut got = vec![];
                        let more = bands.carry_forks(
                            r.clone(),
                            &mut tags,
                            &mut vec![0; slots],
                            &mut w,
                            &mut |code, group, _| {
                                assert!(!group.is_empty());
                                for &owner in group.iter() {
                                    got.push((code, owner));
                                    if got.len() == stop {
                                        return false;
                                    }
                                }
                                true
                            },
                        );
                        assert_eq!(more, stop > edges);
                        assert_eq!(got, expected[..edges.min(stop)]);
                    }
                }
            }
        }
    }
}

/// Build mixed-coverage lanes without depending on the planner's chosen
/// cut. Codes interleave with the retained even object codes.
fn functional(mode: usize, g: usize, vertical: bool) -> (Detached, Vec<Vec<u32>>) {
    functional_variant(mode, g, vertical, false)
}
fn functional_variant(
    mode: usize,
    g: usize,
    vertical: bool,
    shifted: bool,
) -> (Detached, Vec<Vec<u32>>) {
    use super::super::Support;
    let m = 1393;
    let local: Vec<u32> = (0..m as u32)
        .filter(|&r| match mode {
            0 => true,
            1 => r % 5 == 1,
            2 => (71..1102).contains(&r),
            _ => r % 13 == 7,
        })
        .collect();
    let d = local.len();
    let support = match mode {
        0 => Support::Global,
        1 => Support::Complement(d),
        2 => Support::Window {
            start: 71,
            len: d,
            derived: false,
        },
        _ => Support::Union(Mask::build(m, &local)),
    };
    let k = (g * 5) - 1;
    let mut labels = vec![vec![]; k];
    let mut all = vec![vec![]; m];
    for (i, &r) in local.iter().enumerate() {
        for b in 0..g {
            let q = (k - b).div_ceil(g);
            if shifted && b == 0 && i == 1 {
                continue;
            }
            let repeats = if shifted && b == 0 && i == 2 { 3 } else { 1 };
            for extra in 0..repeats {
                let col = ((i + 3 * b + extra) % q) * g + b;
                all[r as usize].push((2 * col + 1) as u32);
                labels[col].push(i as u32);
            }
        }
    }
    let live: Vec<_> = (0..m).filter(|&r| mode != 1 || all[r].is_empty()).collect();
    let mut residual = vec![];
    for &r in &live {
        let code = (2 * (r % k)) as u32;
        all[r].push(code);
        residual.push(code);
    }
    for row in &mut all {
        row.sort_unstable();
    }
    let count = live.len();
    let inner = Bands::forks(
        residual,
        (0..count).collect(),
        2 * k,
        Orientation::Ternary(Some(0)),
    );
    let lanes = if shifted {
        let plan = super::super::shift::Plan::price(d, &labels).unwrap();
        assert_eq!(plan.stats().0, g);
        Lanes::build_shifted(plan, &mut labels)
    } else {
        Lanes::build(g, d, &labels, vertical)
    };
    let mut edges = count;
    let columns = labels
        .iter()
        .enumerate()
        .map(|(j, v)| {
            let base = edges;
            edges += v.len();
            Column {
                code: 2 * j + 1,
                base,
                hits: lanes.column(j, d),
            }
        })
        .collect();
    (
        Detached {
            rows: m,
            edges,
            inner,
            columns,
            lanes,
            live: Rows::build(m, &live),
            support,
        },
        all,
    )
}

#[test]
fn lane_scans_restore_mixed_rows_with_exact_admission() {
    for mode in 0..4 {
        for g in [1, 3, 7] {
            let (part, rows) = functional(mode, g, false);
            let d = part.support.universe(part.rows);
            let full =
                part.edges + part.rows + (Bits::stream_bytes(part.edges) / 4) as usize + d + d / 2;
            assert!(full > part.peak());
            let wanted: Vec<_> = rows.iter().flatten().copied().collect();
            let mut scalar = Work::default();
            let baseline = part.restore_with(full, false, &mut scalar).unwrap();
            assert_eq!(baseline.0, wanted);
            for budget in [part.peak() - 1, part.peak(), full - 1, full] {
                let mut w = Work::default();
                let result = part.restore_with(budget, true, &mut w);
                if budget < part.peak() {
                    assert!(result.is_none());
                    assert_eq!(w, Work::default());
                    continue;
                }
                let (values, marks, free) = result.unwrap();
                assert_eq!(values, wanted);
                assert_eq!(free, budget - (Bits::stream_bytes(part.edges) / 4) as usize);
                assert_eq!(
                    marks.positions().collect::<Vec<_>>(),
                    baseline.1.positions().collect::<Vec<_>>()
                );
                if budget < full {
                    assert_eq!(w, scalar)
                } else {
                    assert_ne!(w, scalar)
                }
            }
        }
    }
}

#[test]
fn lane_scans_gather_partial_intervals_and_decline_without_mutation() {
    for mode in 0..4 {
        for g in [1, 3, 7] {
            let (part, rows) = functional(mode, g, false);
            for region in [0..rows.len(), 0..3, 64..129, 77..972, 101..1275, 1341..1393] {
                let direct = part.direct(&region, &mut Work::default());
                let d = direct.len();
                let needed = part.columns.len() + d + d / 2;
                let tags: Vec<_> = region.clone().map(|r| r as u32).collect();
                let mut expected = vec![];
                for r in region.clone() {
                    for &o in &rows[r] {
                        if o % 2 == 1 {
                            expected.push((o, r as u32));
                        }
                    }
                }
                expected.sort_unstable();
                let mut work = Work::default();
                let mut out = vec![u32::MAX; expected.len() + 3];
                assert!(part
                    .gather_lanes(
                        (&direct, region.start),
                        &tags,
                        &mut out,
                        &mut vec![0; needed - 1],
                        &mut work
                    )
                    .is_none());
                assert_eq!(work, Work::default());
                assert!(out.iter().all(|&v| v == u32::MAX));
                for tmp in [needed, needed + d] {
                    assert_eq!(
                        part.gather_lanes(
                            (&direct, region.start),
                            &tags,
                            &mut out,
                            &mut vec![0; tmp],
                            &mut work
                        ),
                        Some(expected.len())
                    );
                    assert_eq!(&out[..3], &[u32::MAX; 3]);
                    assert!(out[3..]
                        .iter()
                        .copied()
                        .eq(expected.iter().map(|&(_, r)| r)));
                }
            }
        }
    }
}

#[test]
fn lane_scans_keep_order_around_retained_codes_in_both_scratch_branches() {
    let (part, rows) = functional(3, 3, false);
    let mut expected = vec![];
    for (r, labels) in rows.iter().enumerate() {
        for &o in labels {
            expected.push((o, r as u32));
        }
    }
    expected.sort_unstable();
    let n = part.edges;
    let d = part.support.universe(part.rows);
    let needed = part.columns.len() + d + d / 2;
    let direct = d * part.lanes.count();
    assert!(direct + needed < rows.len());
    for slots in [n / 2, rows.len() - 1, rows.len(), rows.len() + needed] {
        for stop in [1, 53, usize::MAX] {
            let mut tags: Vec<_> = (0..n as u32).collect();
            let mut w = Work::default();
            let mut got = vec![];
            let more = part.carry(
                0..rows.len(),
                &mut tags,
                &mut vec![0; slots],
                &mut w,
                &mut |o, group, _| {
                    for &r in group.iter() {
                        got.push((o, r));
                        if got.len() == stop {
                            return false;
                        }
                    }
                    true
                },
            );
            assert_eq!(more, stop > n);
            assert_eq!(got, expected[..n.min(stop)]);
        }
    }
}

#[test]
fn vertical_scatter_reuses_only_directory_and_peak_slots() {
    for mode in 0..4 {
        let (part, rows) = functional(mode, 3, true);
        let mut w = Work::default();
        let (v, _, _) = part.restore_with(part.peak(), true, &mut w).unwrap();
        assert!(v.into_iter().eq(rows.iter().flatten().copied()));
        for r in [0..rows.len(), 0..4, 61..770, 928..1393] {
            let local = part.direct(&r, &mut w);
            let input: Vec<_> = r.clone().map(|i| i as u32).collect();
            let mut hits = vec![];
            for i in r.clone() {
                for &x in &rows[i] {
                    if x % 2 != 0 {
                        hits.push((x, i as u32));
                    }
                }
            }
            hits.sort_unstable();
            let mut out = vec![u32::MAX; hits.len()];
            let mut tmp = vec![0; part.columns.len()];
            assert!(part
                .gather_lanes((&local, r.start), &input, &mut out, &mut tmp[1..], &mut w)
                .is_none());
            assert_eq!(
                part.gather_lanes((&local, r.start), &input, &mut out, &mut tmp, &mut w),
                Some(hits.len())
            );
            assert!(out.into_iter().eq(hits.iter().map(|&(_, i)| i)));
        }
    }
}

#[test]
fn shifted_direct_counts_bound_both_orders_with_tight_budgets() {
    for mode in 0..4 {
        let (part, rows) = functional_variant(mode, 3, true, true);
        let expected = rows.iter().flatten().copied().collect::<Vec<_>>();
        let mut w = Work::default();
        for fast in [false, true] {
            assert!(part.restore_with(part.peak() - 1, fast, &mut w).is_none());
            let (got, cuts, _) = part.restore_with(part.peak(), fast, &mut w).unwrap();
            assert_eq!(got, expected);
            assert_eq!(cuts.ones(), rows.len());
        }
        for r in [0..rows.len(), 0..2, 1..57, 78..111, 501..1009] {
            let mut expect = Vec::new();
            for i in r.clone() {
                for &x in &rows[i] {
                    expect.push((x, i as u32));
                }
            }
            expect.sort_unstable();
            let direct = expect.iter().filter(|(x, _)| x % 2 == 1).count();
            let inner = part.direct(&r, &mut w);
            assert_eq!(part.lanes.mass(&inner, &mut w), direct);
            let n = expect.len();
            let mut ids = vec![0; n];
            let cols = part.columns.len();
            for budget in [r.len().min(direct).max(n / 2), r.len() + cols, n + cols] {
                for i in r.clone() {
                    ids[i - r.start] = i as u32;
                }
                let mut got = Vec::new();
                let ok = part.carry(
                    r.clone(),
                    &mut ids,
                    &mut vec![0; budget],
                    &mut w,
                    &mut |o, hits, _| {
                        got.extend(hits.iter().map(|&i| (o, i)));
                        true
                    },
                );
                assert!(ok);
                assert_eq!(got, expect);
            }
        }
        assert_eq!(w.decoded, 0);
    }
}
