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
