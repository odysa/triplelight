use super::{Csr, Factor, Products, Propagation, RowSpace, TermId, UNBOUND};
fn graph(mask: usize) -> Csr {
    let mut offsets = vec![0];
    let mut targets = Vec::new();
    for src in 0..3 {
        for dst in 0..3 {
            if mask & (1 << (3 * src + dst)) != 0 {
                targets.push(dst as u32)
            }
        }
        offsets.push(targets.len() as u32);
    }
    Csr {
        nodes: vec![TermId(1), TermId(2), TermId(3)].into(),
        offsets,
        targets,
    }
}

#[test]
fn every_three_vertex_positive_closure_and_transpose() {
    let terms = [TermId(1), TermId(2), TermId(3), TermId(4)];
    for mask in 0..512 {
        let mut truth = [[false; 4]; 4];
        for (i, row) in truth.iter_mut().take(3).enumerate() {
            for (j, bit) in row.iter_mut().take(3).enumerate() {
                *bit = mask & (1 << (3 * i + j)) != 0;
            }
        }
        for k in 0..3 {
            for i in 0..3 {
                for j in 0..3 {
                    truth[i][j] |= truth[i][k] && truth[k][j];
                }
            }
        }
        let g = graph(mask);
        for (reverse, csr) in [(false, &g), (true, &g.transpose())] {
            let mut got = [[false; 4]; 4];
            Propagation::default()
                .run(
                    csr,
                    &terms,
                    &terms,
                    || {},
                    |i, j| {
                        let (a, b) = if reverse { (j, i) } else { (i, j) };
                        assert!(!std::mem::replace(&mut got[a][b], true));
                        Some(())
                    },
                )
                .unwrap();
            assert_eq!(got, truth, "graph={mask} rev={reverse}");
        }
    }
}

#[test]
fn restart_each_word_and_keep_row_ordinals() {
    let roots: Vec<_> = (0..257).map(|i| TermId((i % 4 + 1) as u64)).collect();
    let mut found = vec![];
    let mut waves = Propagation::default();
    waves
        .run(
            &graph(2),
            &roots,
            &[TermId(2), TermId(2)],
            || {},
            |i, j| {
                found.push((i, j));
                Some(())
            },
        )
        .unwrap();
    let expected: Vec<_> = (0..257).step_by(4).flat_map(|i| [(i, 0), (i, 1)]).collect();
    found.sort_unstable();
    assert_eq!(found, expected);
    assert_eq!(waves.counts().1, 3);
}

#[test]
fn factors_preserve_the_bag_under_both_orientations() {
    for flip in [false, true] {
        let mut src = vec![vec![TermId(11), TermId(1), UNBOUND]; 3];
        let mut dst = vec![vec![TermId(11), UNBOUND, TermId(2)]; 2];
        if flip {
            src.push(vec![TermId(11), TermId(3), UNBOUND]);
        } else {
            dst.push(vec![TermId(11), UNBOUND, TermId(3)]);
        }
        let mut result = Products::default();
        result.accept_slots(src.len(), dst.len()).unwrap();
        let (s, t, reversed) = Factor::group(&mut src, 1, &|| {})
            .unwrap()
            .orient(Factor::group(&mut dst, 2, &|| {}).unwrap(), &mut result);
        assert_eq!(reversed, flip);
        let g = if flip { graph(2).transpose() } else { graph(2) };
        let mut wave = Propagation::default();
        let mut out = Vec::new();
        let mut space = RowSpace::default();
        s.propagate(
            &t,
            &g,
            &mut wave,
            || {},
            |(_, a), (_, b)| super::product(&mut space, &mut out, a, b, || {}),
        )
        .unwrap();
        assert_eq!(out, vec![vec![TermId(11), TermId(1), TermId(2)]; 6]);
    }
    let mut bad = vec![vec![TermId(1)], vec![UNBOUND]];
    assert!(Factor::group(&mut bad, 0, &|| {}).is_none());
    assert!(Products::default().accept_slots(1 << 18, 3).is_none());
    assert!(Products::default().accept_slots(usize::MAX, 2).is_none());
}

#[test]
fn late_and_early_agree_and_never_mutate_input_on_fallback() {
    use super::Relation;
    let directions = std::cell::RefCell::new(Vec::new());
    let load = |reverse| {
        directions.borrow_mut().push(reverse);
        Some(std::sync::Arc::new(if reverse {
            graph(2).transpose()
        } else {
            graph(2)
        }))
    };
    let source = |x, y| vec![TermId(x), TermId(y)];
    for reverse in [true, false] {
        let relation = || Relation {
            columns: if reverse { [1, 0] } else { [0, 1] },
            reverse,
            trace: false,
        };
        let partitions = vec![
            [vec![source(1, 0); 2], vec![source(0, 2), source(0, 3)]],
            [vec![source(1, 0), source(2, 0)], vec![source(0, 2); 3]],
        ];
        let mut rows = vec![source(1, 2), source(1, 3), source(1, 2), source(1, 3)];
        rows.extend(vec![source(1, 2); 3]);
        rows.extend(vec![source(2, 2); 3]);
        let saved = rows.clone();
        assert!(relation().retain(&mut rows, |_| None, || {}).is_none());
        assert_eq!(rows, saved);
        relation().retain(&mut rows, load, || {}).unwrap();
        assert_eq!(rows, vec![source(1, 2); 5]);
        let iter = partitions
            .into_iter()
            .map(|[x, y]| Some(if reverse { [y, x] } else { [x, y] }));
        let mut out = Vec::new();
        let mut space = RowSpace::default();
        relation()
            .expand(
                iter,
                load,
                || {},
                |_, (_, a), (_, b)| super::product(&mut space, &mut out, a, b, || {}),
            )
            .unwrap();
        assert_eq!(out, rows);
        // The late control requests a forward graph. Early partitions
        // start on opposite sides, so the shared CSR policy sees one
        // request for each direction and accounts for both.
        assert_eq!(directions.take(), [false, false, true]);
        relation()
            .expand(
                std::iter::empty(),
                |_| panic!("empty"),
                || {},
                |_, _, _| panic!("no products"),
            )
            .unwrap();
    }
}

// Poll on the compacted ordinal while emitting original goal indices.
#[test]
fn sparse_goals_allow_interruption_during_output() {
    use std::cell::Cell;

    // Every original 2048th entry is absent from the graph.
    let root = TermId(1);
    let goals: Vec<_> = (2..=4102).map(TermId).collect();
    let present = |j: usize| !j.is_multiple_of(2048);
    let mut nodes = vec![root];
    let mut expected = Vec::new();
    for (j, &id) in goals.iter().enumerate() {
        if present(j) {
            nodes.push(id);
            expected.push((0, j));
        }
    }
    let mut offsets = vec![expected.len() as u32; nodes.len() + 1];
    offsets[0] = 0;
    let graph = Csr {
        targets: (1..nodes.len() as u32).collect(),
        nodes: nodes.into(),
        offsets,
    };
    let mut got = Vec::new();
    let delivered = Cell::new(0);
    let interrupted = Cell::new(false);
    Propagation::default()
        .run(
            &graph,
            &[root],
            &goals,
            || {
                if delivered.get() > 0 && delivered.get() < expected.len() {
                    interrupted.set(true);
                }
            },
            |i, j| {
                got.push((i, j));
                delivered.set(got.len());
                Some(())
            },
        )
        .unwrap();
    assert_eq!(got, expected);
    assert!(interrupted.get());
}

#[test]
fn cancellation_during_endpoint_comparisons_is_observed() {
    let interrupt = crate::Interrupt::new();
    let mut ids: Vec<_> = (1..=8192).rev().map(TermId).collect();
    let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        super::sort_endpoints(
            &mut ids,
            |&id| {
                interrupt.cancel();
                id
            },
            &|| interrupt.check(),
        );
    }));
    assert!(result.unwrap_err().is::<crate::limits::Interrupted>());
}

#[test]
fn equal_endpoints_poll_during_grouping() {
    let mut rows = vec![vec![TermId(1)]; 8193];
    let polls = std::cell::Cell::new(0);
    let poll = || polls.set(polls.get() + 1);
    super::sort_endpoints(&mut rows, |r| r[0], &poll);
    let sorting = polls.replace(0);
    let factor = Factor::group(&mut rows, 0, &poll).unwrap();
    assert_eq!(factor.groups.len(), 1);
    assert!(polls.get() >= sorting + 4);
}

#[test]
fn many_short_adjacencies_poll_by_total_visits() {
    // Fewer than 1024 queue pops and no adjacency reaches 2048 entries.
    let graph = Csr {
        nodes: (1..=128).map(TermId).collect::<Vec<_>>().into(),
        offsets: (0..=128).map(|i| i * 128).collect(),
        targets: (0..128).cycle().take(128 * 128).collect(),
    };
    let polls = std::cell::Cell::new(0);
    let mut work = Propagation::default();
    work.run(
        &graph,
        &[TermId(1)],
        &[],
        || polls.set(polls.get() + 1),
        |_, _| panic!("no goals"),
    )
    .unwrap();
    assert_eq!(work.counts().0, 128 * 128);
    assert!(polls.get() >= 8);
}
