use super::super::super::{bands::Terminal, Orientation, Shape};
use super::{Relation, Work, OPEN};
use crate::contract::{Index, Triple};

const MAX: u64 = u64::MAX;

fn build(rows: &[Triple], axis: Orientation) -> Relation {
    let relation = Relation::residual::<u32>(
        rows,
        None,
        vec![],
        None,
        "off",
        None,
        Shape { axis, forest: None },
    )
    .with_source_ranks();
    let mut bytes = vec![];
    relation.write(&mut bytes).unwrap();
    Relation::open_reader(&mut bytes.as_slice(), bytes.len(), 1 << 24).unwrap()
}

fn graph(n: u64) -> Vec<Triple> {
    let mut rows = vec![];
    for i in 0..n {
        let s = if i == n - 1 { MAX } else { i * 7 };
        rows.extend([[s, 0, i * 29]; 2]);
        if i % 97 == 0 {
            rows.extend((1..247).map(|p| [s, p, i * 11]));
        }
        if i % 31 == 0 {
            rows.extend((0..263).map(|o| [s, 0, o]));
        }
        if i % 7 == 0 || i == n - 1 {
            rows.push([s, 0, MAX]);
        } else {
            rows.push([s, MAX, 0]);
        }
    }
    rows.sort_unstable();
    rows
}

fn verify(index: &Relation, rows: &[Triple], pair: [u64; 2], bounds: (u64, Option<u64>)) {
    let mut expected: Vec<_> = rows
        .iter()
        .copied()
        .filter(|&[s, p, o]| [o, p] == pair && s >= bounds.0 && bounds.1.is_none_or(|x| s < x))
        .collect();
    expected.dedup();
    for stop in [1, 2, 63, 64, 65, 97, 288, usize::MAX] {
        let mut base = None;
        for policy in [
            "off",
            "pull",
            "carry",
            "paid",
            "quarter",
            "tree",
            "tree-quarter",
        ] {
            let mut i = 0;
            let mut w = Work::default();
            let trace = index
                .reverse_probe(pair, bounds, policy, &mut w, &mut |t| {
                    assert_eq!(t, expected[i]);
                    i += 1;
                    i < stop
                })
                .unwrap();
            assert_eq!(i, expected.len().min(stop));
            assert_eq!(trace[1], expected.len() as u64);
            assert_eq!(w.decoded, i as u64);
            let baseline = *base.get_or_insert(w);
            if trace[0] == 0 {
                assert_eq!(w, baseline);
                continue;
            }
            assert_eq!(trace[2] + trace[9], w.decoded);
            assert!(trace[4] <= OPEN && trace[4] + trace[7] <= trace[5]);
            assert!(trace[8] <= trace[2] && trace[10] <= 4096);
            if policy == "pull" && stop > i {
                assert_eq!(trace[4] + trace[7], trace[5]);
            }
            let beta = match policy {
                "paid" | "tree" => 1,
                "quarter" | "tree-quarter" => 4,
                _ => continue,
            };
            assert!(beta * w.read_bytes <= (beta + 1) * baseline.read_bytes);
            assert!(beta * (trace[4] + trace[7]) <= trace[3]);
            assert!(w.read_bytes <= baseline.read_bytes + trace[4] + trace[7]);
        }
    }
}

#[test]
fn transfer_crosses_long_groups_at_both_boundaries_and_respects_external_stops() {
    let rows = graph(1025);
    let index = build(&rows, Orientation::Rows);
    for pair in [[MAX, 0], [0, MAX], [0, 0], [22, 40], [17, 999]] {
        for bounds in [
            (0, None),
            (35, Some(2678)),
            (1, Some(MAX)),
            (MAX, None),
            (3, Some(2)),
        ] {
            verify(&index, &rows, pair, bounds);
        }
    }
}

#[test]
fn constant_gates_and_marker_elision_cover_each_word_tail() {
    for n in [1, 2, 63, 64, 65, 127, 128, 129] {
        for axes in [1, 2] {
            let rows = (0..n)
                .flat_map(|s| (0..axes).map(move |p| [s, p, 0]))
                .collect::<Vec<_>>();
            let rel = build(&rows, Orientation::Rows);
            verify(&rel, &rows, [0, 0], (0, None));
            verify(&rel, &rows, [0, 0], (3, Some(96)));
        }
    }
}

#[test]
fn row_projections_and_clipped_final_planes_emit_the_same_stable_cuts() {
    let rows = graph(399);
    for axis in [
        Orientation::Binary,
        Orientation::BranchDepth(3),
        Orientation::Ternary(Some(3)),
        Orientation::Ternary(Some(usize::MAX)),
        Orientation::Terminal(Terminal::First),
        Orientation::Terminal(Terminal::Last),
        Orientation::Terminal(Terminal::Project),
    ] {
        let index = build(&rows, axis);
        assert!(index.bands.is_forked() || index.bands.is_clipped());
        let trace = index
            .reverse_probe(
                [MAX, 0],
                (0, None),
                "pull",
                &mut Work::default(),
                &mut |_| true,
            )
            .unwrap();
        assert_eq!(trace[0], 1);
        assert_eq!(trace[9], trace[1]);
        for pair in [
            [MAX, 0],
            [0, MAX],
            [0, 0],
            [32, 0],
            [33, 0],
            [262, 0],
            [0, 2],
        ] {
            verify(&index, &rows, pair, (0, None));
            verify(&index, &rows, pair, (11, Some(2099)));
        }
    }
}

#[test]
fn markerless_packets_have_identity_owner_but_nontrivial_low_digits() {
    let rows = (0..4107)
        .map(|i| [i, i % 3, i * 37 % 271])
        .collect::<Vec<_>>();
    let index = build(&rows, Orientation::Terminal(Terminal::Singleton));
    assert!(index.bands.is_singleton());
    for value in [0, 1, 2, 3, 16, 127, 270] {
        verify(&index, &rows, [value, 1], (5, Some(4021)));
    }
}

#[test]
fn funded_projection_recovers_dense_answers_after_scalar_launch() {
    let rows = graph(4019);
    let index = build(&rows, Orientation::Rows);
    let run = |policy, early: bool| {
        let mut w = Work::default();
        let trace = index
            .reverse_probe([MAX, 0], (0, None), policy, &mut w, &mut |_| !early)
            .unwrap();
        eprintln!("{policy} early={early} {} {trace:?}", w.read_bytes);
        (w, trace)
    };
    let (small, _) = run("off", true);
    let (guard, fee) = run("paid", true);
    assert_eq!(small, guard);
    assert_eq!(fee[4], 0);
    let (old, _) = run("off", false);
    let (new, bill) = run("paid", false);
    assert_eq!(bill[6], 1);
    assert!(new.read_bytes < old.read_bytes);
    let (pull, _) = run("pull", false);
    assert!(pull.read_bytes <= new.read_bytes);
    let _ = run("carry", false);
}

#[test]
fn one_far_hit_defeats_the_uncharged_stream() {
    let rows = (0..65537)
        .map(|s| [s, 0, if s == 65536 { MAX } else { 0 }])
        .collect::<Vec<_>>();
    let index = build(&rows, Orientation::Rows);
    let run = |policy| {
        let mut w = Work::default();
        index
            .reverse_probe([MAX, 0], (0, None), policy, &mut w, &mut |t| {
                assert_eq!(t, [65536, 0, MAX]);
                false
            })
            .unwrap();
        assert_eq!(w.decoded, 1);
        w
    };
    let off = run("off");
    let pull = run("pull");
    assert!(pull.read_bytes > 8 * off.read_bytes);
    assert_eq!(off, run("paid"));
    eprintln!("single far hit {} -> {}", off.read_bytes, pull.read_bytes);
}

#[test]
fn dense_certificates_pay_only_for_navigation_before_an_external_stop() {
    let n = 2049;
    let rows = (0..n)
        .flat_map(|s| {
            let mut row = vec![[s, 0, s + 1]];
            if s % 3 != 1 {
                row.push([s, 5, MAX]);
            }
            if s != n - 2 {
                row.push([s, 7, 0]);
            }
            if s < n / 2 {
                row.push([s, 8, 0]);
            }
            row
        })
        .collect::<Vec<_>>();
    for axis in [
        Orientation::Rows,
        Orientation::Binary,
        Orientation::Ternary(Some(4)),
        Orientation::Terminal(Terminal::First),
    ] {
        let index = build(&rows, axis);
        for pair in [[MAX, 5], [0, 7], [0, 8]] {
            verify(&index, &rows, pair, (0, None));
            verify(&index, &rows, pair, (19, Some(n - 1)));
            let mut first = Work::default();
            let early = index
                .reverse_probe(pair, (0, None), "tree", &mut first, &mut |_| false)
                .unwrap();
            assert_eq!(early[0], 1);
            assert_eq!(early[2], 1);
            assert_eq!(&early[4..10], &[0; 6]);
            let mut full = Work::default();
            let bill = index
                .reverse_probe(pair, (0, None), "tree", &mut full, &mut |_| true)
                .unwrap();
            if pair == [MAX, 5] {
                assert_eq!(bill[6], 1);
                assert_eq!(bill[4] + bill[7], bill[5]);
                assert_eq!(bill[2] + bill[9], bill[1]);
            } else if pair == [0, 8] {
                assert_eq!(bill[4], 0);
                assert_eq!(bill[2], bill[1]);
            }
        }
    }
}
