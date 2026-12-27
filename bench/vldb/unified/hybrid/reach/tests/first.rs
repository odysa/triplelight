use super::*;

type Outcome = (Result<u128, Failure>, Stats);

fn invoke<const J: bool>(
    db: &Fibers<J>,
    mode: Projection,
    src: &[(u64, u64)],
    dst: &[(u64, u64)],
    star: bool,
    limit: usize,
) -> Outcome {
    let mut s = Stats::default();
    let nav = Navigator::prepare(db, mode, 0, 0, &mut Preparation::default())
        .unwrap()
        .positions()
        .retire()
        .guard(Guard::Selected);
    (
        nav.count([src, dst], 7, star, Schedule::Meeting, limit, &mut s),
        s,
    )
}

#[test]
fn round_savings_do_not_price_concurrent_cursor_storage() {
    let graph = [
        [0, 7, 0],
        [0, 7, 2],
        [0, 7, 3],
        [1, 7, 3],
        [2, 7, 0],
        [2, 7, 3],
        [3, 7, 1],
    ];
    let db = Fibers::<false>::build(&graph);
    let bag = [(0, 1), (1, 1), (2, 1), (3, 1)];
    let run = |mode, cap| invoke(&db, mode, &bag, &bag, false, cap);
    let (before, old) = run(Projection::Indexed, usize::MAX);
    let (after, new) = run(Projection::First, usize::MAX);
    assert_eq!(before, Ok(12));
    assert_eq!(before, after);
    assert_eq!((old.steps, new.steps), (13, 12));
    assert_eq!((old.peak_records, new.peak_records), (64, 66));
    assert_eq!(run(Projection::Indexed, old.peak_records).0, before);
    assert_eq!(
        run(Projection::First, old.peak_records).0,
        Err(Failure::Budget)
    );
    assert_eq!(run(Projection::First, new.peak_records).0, after);
}

fn verify_order<const J: bool>(graph: &[Triple], truth: &[u32; 4], weighted: bool) -> (bool, bool) {
    let db = Fibers::<J>::build(graph);
    let a = if weighted {
        vec![(2, 3), (0, 5), (1, 7), (3, 11), (0, 13)]
    } else {
        (0..4).map(|v| (v, 1)).collect()
    };
    let mut b = a.clone();
    if weighted {
        b.reverse()
    }
    let mut cost = (false, false);
    for star in [false, true].into_iter().take(1 + usize::from(weighted)) {
        let mut expected = 0;
        for &(s, m) in &a {
            for &(t, n) in &b {
                // This diagnostic projects a relation over active graph
                // nodes. A term occurring in neither endpoint has no diagonal.
                let active = graph.iter().any(|row| row[0] == s || row[2] == s);
                if (star && s == t && active) || truth[s as usize] & (1 << t) != 0 {
                    expected += u128::from(m) * u128::from(n);
                }
            }
        }
        let (base, indexed) = invoke(&db, Projection::Indexed, &a, &b, star, usize::MAX);
        let (observed, first) = invoke(&db, Projection::First, &a, &b, star, usize::MAX);
        assert_eq!(base, Ok(expected), "{graph:?} {J} {star}");
        assert_eq!(observed, base, "{graph:?} {J} {star}");
        let (actual, cover) = invoke(&db, Projection::Cover, &a, &b, star, usize::MAX);
        assert_eq!(actual, base, "{graph:?} {J} {star}");
        if !star {
            assert!(cover.steps <= first.steps, "{graph:?} {J}");
        }
        if !star {
            assert!(first.steps <= indexed.steps);
            let larger = first.peak_records > indexed.peak_records;
            cost = (larger, larger && first.steps < indexed.steps);
        }
    }
    cost
}

// A four-bit row per original literal gives an independent closure.
// High bits also cover self-loops, seed returns and empty graphs.
fn fixture(mask: u32) -> (Vec<Triple>, [u32; 4]) {
    let graph = (0..16)
        .filter(|b| mask & (1 << b) != 0)
        .map(|b| [b / 4, 7, b % 4])
        .collect();
    let mut paths: [u32; 4] = std::array::from_fn(|i| (mask >> (4 * i)) & 15);
    for k in 0..4 {
        let row = paths[k];
        for v in &mut paths {
            if *v & (1 << k) != 0 {
                *v |= row
            }
        }
    }
    (graph, paths)
}

#[test]
fn exhaustive_four_vertex_positive_counts_and_peak_tradeoffs() {
    let (mut higher, mut fewer) = (0, 0);
    for m in 0..=u16::MAX {
        let (graph, paths) = fixture(u32::from(m));
        let (a, b) = verify_order::<false>(&graph, &paths, false);
        higher += usize::from(a);
        fewer += usize::from(b);
    }
    assert_eq!((higher, fewer), (139, 11));
}

#[test]
fn duplicated_factors_guarded_aliases_and_diagonal_checks() {
    // Select every 61st mask, plus a dense graph and the budget fixture.
    for m in (0..=65535).step_by(61).chain([10637, 65535]) {
        let (graph, paths) = fixture(m);
        verify_order::<false>(&graph, &paths, true);
        verify_order::<true>(&graph, &paths, true);
    }
}

#[test]
fn a_pruned_row_needs_a_full_direct_register_and_literal_meetings() {
    let db = Fibers::<false>::build(&[[0, 7, 1]]);
    for p in [Projection::Indexed, Projection::First, Projection::Cover] {
        let nav = || Navigator::prepare(&db, p, 0, 0, &mut Preparation::default()).unwrap();
        let args = [&[(0, 1)][..], &[(1, 1)][..]];
        for (reader, policy) in [
            (nav(), Schedule::Meeting),
            (nav().guard(Guard::Narrow), Schedule::Meeting),
            (nav().guard(Guard::Selected), Schedule::Forward),
            (
                nav().guard(Guard::Selected).reuse(Reuse::Oldest),
                Schedule::Meeting,
            ),
        ] {
            assert_eq!(
                reader.count(args, 7, false, policy, 100, &mut Stats::default()),
                Err(Failure::Incompatible)
            );
        }
    }
}

#[test]
fn coverage_can_skip_a_list_but_cannot_skip_direct_credit() {
    let mut graph = vec![
        [0, 7, 1],
        [0, 7, 2],
        [0, 7, 3],
        [1, 7, 4],
        [2, 7, 4],
        [2, 7, 5],
        [3, 7, 5],
    ];
    // The long opposing chain leaves time to exhaust the forward cursor.
    graph.extend((10..31).map(|i| [i, 7, i + 1]));
    let db = Fibers::<true>::build(&graph);
    let count = |mode| invoke(&db, mode, &[(0, 2)], &[(31, 3), (3, 5)], false, 1024);
    let (a, base) = count(Projection::First);
    let (b, cover) = count(Projection::Cover);
    assert_eq!((a, b), (Ok(10), Ok(10)));
    assert!(cover.lookahead.redundant > 0);
    assert!(cover.steps < base.steps);
}

#[test]
fn one_step_through_a_hub_still_pays_for_the_promises() {
    let mut graph = vec![[0, 7, 1]];
    graph.extend((2..130).map(|v| [1, 7, v]));
    // Give each successor a different incoming and outgoing class.
    graph.extend((2..130).map(|v| [v, 7, v]));
    let db = Fibers::<false>::build(&graph);
    let count = |mode, cap| invoke(&db, mode, &[(0, 1)], &[(1, 1)], false, cap);
    let (answer, s) = count(Projection::Cover, 512);
    assert_eq!(answer, Ok(1));
    assert_eq!(s.steps, 1);
    assert_eq!(s.lookahead.promised, 128);
    assert_eq!(count(Projection::First, 64).0, answer);
    assert_eq!(count(Projection::Cover, 64).0, Err(Failure::Budget));
    assert_eq!(
        count(Projection::Cover, s.peak_records - 1).0,
        Err(Failure::Budget)
    );
    assert_eq!(count(Projection::Cover, s.peak_records).0, answer);
}
